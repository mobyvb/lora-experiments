import asyncio
import zlib
from collections.abc import Callable
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ChildWorkflowError, WorkflowAlreadyStartedError
from temporalio.workflow import ParentClosePolicy

with workflow.unsafe.imports_passed_through():
    from meshflows import models as m


def _start_send(node: str, text: str, t: m.Tuning) -> workflow.ActivityHandle:
    return workflow.start_activity(
        "send_text",
        args=[node, text],
        task_queue=t.radio_queue,
        start_to_close_timeout=timedelta(seconds=t.send_timeout),
        cancellation_type=workflow.ActivityCancellationType.TRY_CANCEL,
        retry_policy=RetryPolicy(
            initial_interval=timedelta(seconds=t.send_initial_backoff),
            maximum_interval=timedelta(seconds=t.send_max_backoff),
            maximum_attempts=t.send_attempts,
        ),
    )


async def send_text(node: str, text: str, t: m.Tuning) -> bool:
    """Calls send_text on the radio queue; False once its retries are exhausted."""
    try:
        await _start_send(node, text, t)
        return True
    except ActivityError:
        workflow.logger.warning("send to %s failed after retries", node)
        return False


async def send_until(node: str, text: str, t: m.Tuning, interrupted: Callable[[], bool]) -> bool:
    """Like send_text, but cancels the send as soon as interrupted() is true (True then)."""
    handle = _start_send(node, text, t)
    await workflow.wait_condition(lambda: handle.done() or interrupted())
    if not handle.done():
        handle.cancel()
        try:
            await handle
        except (asyncio.CancelledError, ActivityError):
            pass
        return True
    try:
        await handle
        return True
    except ActivityError:
        workflow.logger.warning("send to %s failed after retries", node)
        return False


async def rank_volunteers(lat: float | None, lon: float | None) -> list[m.Volunteer]:
    return await workflow.execute_local_activity(
        "rank_volunteers",
        args=[lat, lon],
        result_type=list[m.Volunteer],
        start_to_close_timeout=timedelta(seconds=10),
    )


async def load_roster() -> m.Roster:
    return await workflow.execute_local_activity(
        "load_roster",
        result_type=m.Roster,
        start_to_close_timeout=timedelta(seconds=10),
    )


def ping_text(h: m.Household, roll_call_id: str, drill: bool) -> str:
    """Boxes get the short RC line; Cardputers get readable text."""
    if h.device == m.BOX:
        return f"{'RCD' if drill else 'RC'} {roll_call_id}"
    lead = "Drill roll call" if drill else "Roll call"
    return f"{lead}: reply OK, HELP <need> or HURT"


def roll_call_request_code(roll_call_id: str, node: str) -> str:
    return f"{zlib.crc32(f'{roll_call_id}{node}'.encode()) & 0xFFFF:04x}"


@workflow.defn
class HouseholdCheckWorkflow:
    def __init__(self) -> None:
        self._reply: m.Msg | None = None
        self._seen: set[int] = set()
        self._status = m.PENDING

    @workflow.signal
    def reply(self, msg: m.Msg) -> None:
        if msg.packet_id in self._seen:
            return
        self._seen.add(msg.packet_id)
        if self._reply is None:
            self._reply = msg

    @workflow.query
    def status(self) -> str:
        return self._status

    @workflow.run
    async def run(self, inp: m.HouseholdInput) -> m.HouseholdResult:
        h, t = inp.household, inp.tuning
        pings = 0
        while self._reply is None and pings < t.max_pings:
            pings += 1
            if not await send_until(
                h.node, ping_text(h, inp.roll_call_id, inp.drill), t, lambda: self._reply is not None
            ):
                continue
            try:
                await workflow.wait_condition(
                    lambda: self._reply is not None,
                    timeout=timedelta(seconds=t.reply_timeout),
                )
            except asyncio.TimeoutError:
                pass

        reply = self._reply
        detail = reply.arg if reply is not None else ""
        if reply is not None and reply.kind == m.OK:
            self._status = m.OK
            return m.HouseholdResult(h.id, m.OK, pings)
        if inp.drill:
            self._status = reply.kind if reply is not None else m.NO_ANSWER
            return m.HouseholdResult(h.id, self._status, pings, detail=detail)

        self._status = reply.kind if reply is not None else m.ESCALATED
        request = await hand_off(h, inp.tuning, inp.roll_call_id, reply)
        return m.HouseholdResult(h.id, self._status, pings, request, detail)


async def hand_off(
    h: m.Household, tuning: m.Tuning, roll_call_id: str, reply: m.Msg | None
) -> str:
    """Starts a DispatchRequestWorkflow that outlives the roll-call."""
    code = roll_call_request_code(roll_call_id, h.node)
    silent = reply is None
    kind, arg = (m.SILENT, "") if reply is None else (reply.kind, reply.arg)
    what = f"{h.name}: " + ("no answer to roll call" if silent else f"{kind} {arg}".strip())
    pos = (h.lat, h.lon) if (h.lat or h.lon) else (None, None)
    msg = m.Msg(h.node, 0 if reply is None else reply.packet_id, kind, arg, *pos)
    try:
        handle = await workflow.start_child_workflow(
            DispatchRequestWorkflow.run,
            m.DispatchInput(code, tuning, what, notify_requester=not silent),
            id=f"req-{code}",
            parent_close_policy=ParentClosePolicy.ABANDON,
        )
        await handle.signal(DispatchRequestWorkflow.requested, msg)
    except (ChildWorkflowError, WorkflowAlreadyStartedError):
        workflow.logger.warning("request %s was already started", code)
    return code


@workflow.defn
class RollCallWorkflow:
    def __init__(self) -> None:
        self._children: dict[str, workflow.ChildWorkflowHandle] = {}
        self._started = False
        self._seen: set[int] = set()
        self._tally: dict[str, str] = {}
        self._details: dict[str, str] = {}
        self._households: list[m.Household] = []
        self._last_press: dict[str, dict[str, str]] = {}
        self._requests: dict[str, str] = {}
        self._input: m.RollCallInput | None = None

    @workflow.signal
    async def reply(self, msg: m.Msg) -> None:
        """Forwards a household reply to that household's child."""
        if msg.packet_id in self._seen:
            return
        self._seen.add(msg.packet_id)
        self._last_press[msg.node] = {"code": msg.kind, "at": workflow.now().isoformat()}
        await workflow.wait_condition(lambda: self._started)
        child = self._children.get(msg.node)
        if child is None:
            workflow.logger.warning("reply from unknown node %s", msg.node)
            return
        try:
            await child.signal(HouseholdCheckWorkflow.reply, msg)
        except Exception:
            workflow.logger.info("child for %s already closed", msg.node)
        await self._late_alert(msg)

    async def _late_alert(self, msg: m.Msg) -> None:
        """A HELP or HURT after the household's check closed as OK still needs a request."""
        inp = self._input
        if inp is None or inp.drill or msg.kind not in (m.HELP, m.HURT):
            return
        household = next((h for h in self._households if h.node == msg.node), None)
        if household is None:
            return
        res: m.HouseholdResult = await self._children[msg.node]
        if res.status == m.OK:
            self._requests[msg.node] = await hand_off(household, inp.tuning, inp.roll_call_id, msg)
            self._tally[household.id] = msg.kind
            if msg.arg:
                self._details[household.id] = msg.arg

    @workflow.query
    def tally(self) -> dict[str, str]:
        return self._tally

    @workflow.query
    def details(self) -> dict[str, str]:
        """Free text that came with each household's HELP or HURT reply."""
        return self._details

    @workflow.query
    def drill(self) -> bool:
        return bool(self._input and self._input.drill)

    @workflow.query
    def households(self) -> dict[str, dict[str, str]]:
        """Per node: status, last press (code and ISO time) and the dispatch request code."""
        return {
            h.node: {
                "status": self._tally.get(h.id, m.PENDING),
                "last_press_code": self._last_press.get(h.node, {}).get("code", ""),
                "last_press_at": self._last_press.get(h.node, {}).get("at", ""),
                "request": self._requests.get(h.node, ""),
            }
            for h in self._households
        }

    @workflow.run
    async def run(self, inp: m.RollCallInput) -> m.RollCallResult:
        roster = await load_roster()
        self._input, self._households = inp, roster.households
        for h in roster.households:
            self._tally[h.id] = m.PENDING
            self._children[h.node] = await workflow.start_child_workflow(
                HouseholdCheckWorkflow.run,
                m.HouseholdInput(h, inp.tuning, inp.roll_call_id, inp.drill),
                id=f"{inp.roll_call_id}-{h.id}",
            )
        self._started = True

        async def finish(h: m.Household) -> None:
            res: m.HouseholdResult = await self._children[h.node]
            if self._tally[h.id] == m.PENDING:
                self._tally[h.id] = res.status
            if res.detail:
                self._details[h.id] = res.detail
            if res.request:
                self._requests[h.node] = res.request

        await asyncio.gather(*(finish(h) for h in roster.households))

        counts: dict[str, int] = {}
        for status in self._tally.values():
            counts[status] = counts.get(status, 0) + 1
        summary = ", ".join(f"{n} {s}" for s, n in sorted(counts.items()))
        lead = "Drill done" if inp.drill else "Roll call done"
        await send_text(roster.coordinator_node, f"{lead}: {summary}", inp.tuning)
        await workflow.wait_condition(workflow.all_handlers_finished)
        return m.RollCallResult(inp.roll_call_id, dict(self._tally))


@workflow.defn
class DispatchRequestWorkflow:
    def __init__(self) -> None:
        self._request: m.Msg | None = None
        self._seen: set[int] = set()
        self._offered_to: str | None = None
        self._answer: m.Msg | None = None
        self._assigned: m.Volunteer | None = None
        self._done: m.Msg | None = None
        self._offered: list[str] = []
        self._status = m.PENDING
        self._assigned_at = ""
        self._closed_at = ""

    def _first_sight(self, msg: m.Msg) -> bool:
        if msg.packet_id in self._seen:
            return False
        self._seen.add(msg.packet_id)
        return True

    @workflow.signal
    def requested(self, msg: m.Msg) -> None:
        if self._first_sight(msg) and self._request is None:
            self._request = msg

    @workflow.signal
    def volunteer_reply(self, msg: m.Msg) -> None:
        if self._first_sight(msg) and msg.node == self._offered_to and self._answer is None:
            self._answer = msg

    @workflow.signal
    def done(self, msg: m.Msg) -> None:
        if self._first_sight(msg) and self._assigned and msg.node == self._assigned.node:
            self._done = msg

    @workflow.query
    def status(self) -> dict[str, str]:
        req = self._request
        return {
            "status": self._status,
            "volunteer": self._assigned.id if self._assigned else "",
            "offered": ",".join(self._offered),
            "node": req.node if req else "",
            "kind": req.kind if req else "",
            "detail": req.arg if req else "",
            "volunteer_name": self._assigned.name if self._assigned else "",
            "assigned_at": self._assigned_at,
            "closed_at": self._closed_at,
        }

    @workflow.run
    async def run(self, inp: m.DispatchInput) -> m.DispatchResult:
        t, code = inp.tuning, inp.code
        await workflow.wait_condition(lambda: self._request is not None)
        req = self._request
        assert req is not None

        async def tell_requester(text: str) -> None:
            if inp.notify_requester:
                await send_text(req.node, text, t)

        await tell_requester(f"Request {code} received, finding help")
        what = inp.what or (req.arg if req.kind == m.NEED else f"{req.kind} {req.arg}".strip())

        for v in await rank_volunteers(req.lat, req.lon):
            if v.node == req.node:
                continue
            self._offered_to, self._answer = v.node, None
            workflow.upsert_search_attributes([m.OFFER_NODE.value_set(v.node)])
            if not await send_until(
                v.node, f"Request {code}: {what}. Reply Y or N", t, lambda: self._answer is not None
            ):
                continue
            self._offered.append(v.id)
            try:
                await workflow.wait_condition(
                    lambda: self._answer is not None,
                    timeout=timedelta(seconds=t.offer_timeout),
                )
            except asyncio.TimeoutError:
                continue
            if self._answer is not None and self._answer.kind == m.YES:
                self._assigned = v
                break
        self._offered_to = None
        workflow.upsert_search_attributes([m.OFFER_NODE.value_unset()])

        if self._assigned is None:
            self._status = m.UNASSIGNED
            self._closed_at = workflow.now().isoformat()
            await tell_requester(f"Request {code}: no volunteer available")
            roster = await load_roster()
            await send_text(roster.coordinator_node, f"Request {code} unassigned: {what}", t)
            return m.DispatchResult(code, self._status, None, self._offered)

        self._status = m.ASSIGNED
        self._assigned_at = workflow.now().isoformat()
        workflow.upsert_search_attributes([m.VOLUNTEER_NODE.value_set(self._assigned.node)])
        await send_text(self._assigned.node, f"Request {code} is yours. Reply DONE when finished", t)
        await tell_requester(f"Request {code}: {self._assigned.name} is on the way")
        try:
            await workflow.wait_condition(
                lambda: self._done is not None,
                timeout=timedelta(seconds=t.done_timeout),
            )
            self._status = m.COMPLETED
            self._closed_at = workflow.now().isoformat()
            await tell_requester(f"Request {code} closed")
        except asyncio.TimeoutError:
            self._status = m.STALE
            self._closed_at = workflow.now().isoformat()
        workflow.upsert_search_attributes([m.VOLUNTEER_NODE.value_unset()])
        await workflow.wait_condition(workflow.all_handlers_finished)
        return m.DispatchResult(code, self._status, self._assigned.id, self._offered)


@workflow.defn
class NoticeWorkflow:
    """Sends one text; the router uses it to answer an inbound message."""

    @workflow.run
    async def run(self, inp: m.NoticeInput) -> bool:
        return await send_text(inp.node, inp.text, inp.tuning)


@workflow.defn
class BoxHealthWorkflow:
    """One long-running record per node, plus a periodic sweep that texts the technical contact."""

    @workflow.init
    def __init__(self, inp: m.BoxHealthInput) -> None:
        self._boxes: dict[str, dict] = dict(inp.boxes)

    def _box(self, node: str) -> dict:
        return self._boxes.setdefault(node, {})

    @workflow.signal
    def heard(self, h: m.Heard) -> None:
        box = self._box(h.node)
        box["last_heard"] = max(box.get("last_heard", 0), h.at)
        if h.battery is not None:
            box["battery"] = h.battery
        if h.boot:
            box["last_boot"] = h.at

    @workflow.signal
    def pressed(self, p: m.Press) -> None:
        box = self._box(p.node)
        if box.get("last_packet") == p.packet_id:
            return
        box["last_packet"] = p.packet_id
        box["last_heard"] = max(box.get("last_heard", 0), p.at)
        box["last_press_code"], box["last_press_at"] = p.code, p.at
        if p.code in (m.HELP, m.HURT):
            # Kept apart from the last press so a later OK cannot hide it.
            box["last_alert_code"], box["last_alert_at"] = p.code, p.at

    @workflow.query
    def boxes(self) -> dict[str, dict]:
        return self._boxes

    @workflow.run
    async def run(self, inp: m.BoxHealthInput) -> None:
        next_sweep = inp.next_sweep_at or workflow.now().timestamp() + inp.sweep_interval
        wait = max(next_sweep - workflow.now().timestamp(), 1)
        try:
            await workflow.wait_condition(
                lambda: workflow.info().is_continue_as_new_suggested(),
                timeout=timedelta(seconds=wait),
            )
        except asyncio.TimeoutError:
            await self._sweep(inp)
            next_sweep += inp.sweep_interval
        await workflow.wait_condition(workflow.all_handlers_finished)
        inp.boxes, inp.next_sweep_at = self._boxes, next_sweep
        workflow.continue_as_new(inp)

    async def _sweep(self, inp: m.BoxHealthInput) -> None:
        roster = await load_roster()
        if not roster.technical_node:
            return
        now = workflow.now().timestamp()
        problems = []
        for h in roster.households:
            if h.device != m.BOX:
                continue
            box = self._boxes.get(h.node, {})
            heard = box.get("last_heard")
            if heard is None:
                problems.append(f"{h.name} never heard")
            elif now - heard > inp.silent_after:
                problems.append(f"{h.name} silent {int((now - heard) // 3600)}h")
            battery = box.get("battery")
            if battery is not None and battery < inp.battery_below:
                problems.append(f"{h.name} battery {battery}%")
        if problems:
            text = "Box check: " + "; ".join(problems)
            await send_text(roster.technical_node, text[:200], inp.tuning)


WORKFLOWS = [RollCallWorkflow, HouseholdCheckWorkflow, DispatchRequestWorkflow, BoxHealthWorkflow, NoticeWorkflow]
