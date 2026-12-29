import asyncio
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

with workflow.unsafe.imports_passed_through():
    from meshflows import models as m


async def send_text(node: str, text: str, t: m.Tuning) -> bool:
    """Calls send_text on the radio queue; False once its retries are exhausted."""
    try:
        await workflow.execute_activity(
            "send_text",
            args=[node, text],
            task_queue=t.radio_queue,
            start_to_close_timeout=timedelta(seconds=t.send_timeout),
            retry_policy=RetryPolicy(
                initial_interval=timedelta(seconds=t.send_initial_backoff),
                maximum_interval=timedelta(seconds=t.send_max_backoff),
                maximum_attempts=t.send_attempts,
            ),
        )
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
            if not await send_text(h.node, "Roll call: reply OK, HELP <need> or HURT", t):
                continue
            try:
                await workflow.wait_condition(
                    lambda: self._reply is not None,
                    timeout=timedelta(seconds=t.reply_timeout),
                )
            except asyncio.TimeoutError:
                pass

        if self._reply is not None and self._reply.kind == m.OK:
            self._status = m.OK
            return m.HouseholdResult(h.id, m.OK, pings)

        if self._reply is None:
            self._status = m.ESCALATED
            text = f"Welfare check: {h.name} did not answer roll call"
        else:
            self._status = self._reply.kind
            text = f"{h.name} reports {self._reply.kind} {self._reply.arg}".strip()
        volunteer = None
        for v in await rank_volunteers(h.lat, h.lon):
            if await send_text(v.node, text, t):
                volunteer = v.id
                break
        detail = self._reply.arg if self._reply is not None else ""
        return m.HouseholdResult(h.id, self._status, pings, volunteer, detail)


@workflow.defn
class RollCallWorkflow:
    def __init__(self) -> None:
        self._children: dict[str, workflow.ChildWorkflowHandle] = {}
        self._started = False
        self._seen: set[int] = set()
        self._tally: dict[str, str] = {}
        self._details: dict[str, str] = {}

    @workflow.signal
    async def reply(self, msg: m.Msg) -> None:
        """Forwards a household reply to that household's child."""
        if msg.packet_id in self._seen:
            return
        self._seen.add(msg.packet_id)
        await workflow.wait_condition(lambda: self._started)
        child = self._children.get(msg.node)
        if child is None:
            workflow.logger.warning("reply from unknown node %s", msg.node)
            return
        try:
            await child.signal(HouseholdCheckWorkflow.reply, msg)
        except Exception:
            workflow.logger.info("child for %s already closed", msg.node)

    @workflow.query
    def tally(self) -> dict[str, str]:
        return self._tally

    @workflow.query
    def details(self) -> dict[str, str]:
        """Free text that came with each household's HELP or HURT reply."""
        return self._details

    @workflow.run
    async def run(self, inp: m.RollCallInput) -> m.RollCallResult:
        roster = await load_roster()
        for h in roster.households:
            self._tally[h.id] = m.PENDING
            self._children[h.node] = await workflow.start_child_workflow(
                HouseholdCheckWorkflow.run,
                m.HouseholdInput(h, inp.tuning),
                id=f"{inp.roll_call_id}-{h.id}",
            )
        self._started = True

        async def finish(h: m.Household) -> None:
            res: m.HouseholdResult = await self._children[h.node]
            self._tally[h.id] = res.status
            if res.detail:
                self._details[h.id] = res.detail

        await asyncio.gather(*(finish(h) for h in roster.households))

        counts: dict[str, int] = {}
        for status in self._tally.values():
            counts[status] = counts.get(status, 0) + 1
        summary = ", ".join(f"{n} {s}" for s, n in sorted(counts.items()))
        await send_text(roster.coordinator_node, f"Roll call done: {summary}", inp.tuning)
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
        }

    @workflow.run
    async def run(self, inp: m.DispatchInput) -> m.DispatchResult:
        t, code = inp.tuning, inp.code
        await workflow.wait_condition(lambda: self._request is not None)
        req = self._request
        assert req is not None
        await send_text(req.node, f"Request {code} received, finding help", t)
        what = req.arg if req.kind == m.NEED else f"{req.kind} {req.arg}".strip()

        for v in await rank_volunteers(req.lat, req.lon):
            if v.node == req.node:
                continue
            self._offered_to, self._answer = v.node, None
            offer = f"Request {code}: {what}. Reply Y {code} or N {code}"
            if not await send_text(v.node, offer, t):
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

        if self._assigned is None:
            self._status = m.UNASSIGNED
            await send_text(req.node, f"Request {code}: no volunteer available", t)
            roster = await load_roster()
            await send_text(roster.coordinator_node, f"Request {code} unassigned: {what}", t)
            return m.DispatchResult(code, self._status, None, self._offered)

        self._status = m.ASSIGNED
        await send_text(req.node, f"Request {code}: {self._assigned.name} is on the way", t)
        try:
            await workflow.wait_condition(
                lambda: self._done is not None,
                timeout=timedelta(seconds=t.done_timeout),
            )
            self._status = m.COMPLETED
            await send_text(req.node, f"Request {code} closed", t)
        except asyncio.TimeoutError:
            self._status = m.STALE
        await workflow.wait_condition(workflow.all_handlers_finished)
        return m.DispatchResult(code, self._status, self._assigned.id, self._offered)
