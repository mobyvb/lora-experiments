import asyncio
import json
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from temporalio.client import (
    Client,
    WorkflowExecution,
    WorkflowExecutionDescription,
    WorkflowExecutionStatus,
)
from temporalio.api.enums.v1 import TaskQueueType
from temporalio.api.taskqueue.v1 import TaskQueue
from temporalio.api.workflowservice.v1 import DescribeTaskQueueRequest
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RPCError, RPCStatusCode

from board import model as m
from board.backend import ActionError

_BASE36 = "0123456789abcdefghijklmnopqrstuvwxyz"


def roll_call_id(now: float) -> str:
    """Base36 of the Unix time: 6 alphanumerics, within the Help Box's 8-character limit."""
    n, out = int(now), ""
    while True:
        n, r = divmod(n, 36)
        out = _BASE36[r] + out
        if n == 0:
            return out

ROLLCALL_WORKFLOW = "RollCallWorkflow"
ROLLCALL_ID = "rollcall-active"
TASK_QUEUE = "mesh-workflows"
RADIO_QUEUE = "radio-gw1"
RADIO_POLL_MAX_AGE = timedelta(minutes=2)  # the bridge polls its queue while it holds the T3
DETAILS_QUERY = "details"  # node -> free text sent with HELP or HURT
DISPATCH_WORKFLOW = "DispatchRequestWorkflow"
DISPATCH_STATUS_QUERY = "status"
REQUEST_WINDOW = timedelta(hours=24)
REQUEST_LIMIT = 50
DRILL_INPUT_FIELD = "drill"  # RollCallInput field that makes a run a drill
DRILL_QUERY = "drill"
VISITED_SIGNAL = None  # signal recording a coordinator visit
HOUSEHOLDS_QUERY = "households"  # node -> status, last_press_code, last_press_at, request
HEALTH_ID = "box-health"
HEALTH_QUERY = "boxes"  # node -> last_heard (epoch seconds), battery

CONNECT_TIMEOUT = 5
RPC_TIMEOUT = timedelta(seconds=3)

# household status -> (tile state, help line once there is a request)
STATUSES = {
    "PENDING": (m.WAITING, None),
    "OK": (m.OK, None),
    "HELP": (m.HELP, "Volunteer told"),
    "HURT": (m.HURT, "Volunteer told"),
    "ESCALATED": (m.NO_ANSWER, "Volunteer asked to check"),
    "NO_ANSWER": (m.NO_ANSWER, None),
}

log = logging.getLogger(__name__)


def _parse_time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class TemporalBackend:
    """Reads and starts roll-calls on the gateway's Temporal server."""

    def __init__(
        self,
        address: str,
        namespace: str,
        state_path: str,
        task_queue: str | None = None,
        radio_queue: str | None = None,
    ) -> None:
        self._task_queue = task_queue or TASK_QUEUE
        self._radio_queue = radio_queue or RADIO_QUEUE
        self._address = address
        self._namespace = namespace
        self._state_path = Path(state_path)
        self._reset_path = self._state_path.with_name(self._state_path.name + ".reset")
        self._client: Client | None = None

    async def _connect(self) -> Client:
        if self._client is None:
            self._client = await asyncio.wait_for(
                Client.connect(self._address, namespace=self._namespace), CONNECT_TIMEOUT
            )
        return self._client

    async def _describe(self) -> WorkflowExecutionDescription | None:
        handle = (await self._connect()).get_workflow_handle(ROLLCALL_ID)
        try:
            return await handle.describe(rpc_timeout=RPC_TIMEOUT)
        except RPCError as e:
            if e.status == RPCStatusCode.NOT_FOUND:
                return None
            raise

    async def snapshot(self, roster: list[m.Household]) -> m.Snapshot:
        """Return the roll-call, help requests and box health."""
        snap = m.Snapshot(statuses={h.node: m.HouseholdStatus(h.node) for h in roster})
        await self._connect()
        # Concurrent, so a missing worker costs one timeout rather than one per source.
        await asyncio.gather(
            self._add_roll_call(snap, roster),
            self._add_requests(snap),
            self._add_health(snap),
            self._add_radio(snap),
        )
        m.apply_requests(snap)
        return snap

    async def _add_roll_call(self, snap: m.Snapshot, roster: list[m.Household]) -> None:
        desc = await self._describe()
        if desc is None or desc.start_time < self._reset_at():
            return
        snap.roll_call = m.RollCall(
            active=desc.status == WorkflowExecutionStatus.RUNNING,
            roll_call_id=desc.run_id,
            started_at=desc.start_time,
        )
        # Pinned to the described run so a new roll-call can't mix in.
        handle = self._client.get_workflow_handle(ROLLCALL_ID, run_id=desc.run_id)
        try:
            households = await handle.query(HOUSEHOLDS_QUERY, rpc_timeout=RPC_TIMEOUT)
        except Exception:
            log.warning("households query failed", exc_info=True)
            snap.notices.append("The gateway didn't answer. Is the workflow worker running?")
            return
        try:
            snap.roll_call.drill = bool(await handle.query(DRILL_QUERY, rpc_timeout=RPC_TIMEOUT))
        except Exception:
            log.warning("drill query failed", exc_info=True)
        try:
            details = await handle.query(DETAILS_QUERY, rpc_timeout=RPC_TIMEOUT)
        except Exception:
            details = {}  # a worker without the query still shows the statuses
        visited = self._load_visited().get(desc.run_id, [])
        for h in roster:
            status = snap.statuses[h.node]
            entry = households.get(h.node, {})
            status.state, line = STATUSES.get(entry.get("status"), (m.NONE, None))
            status.last_press = _parse_time(entry.get("last_press_at"))
            status.request = entry.get("request") or None
            line = line if status.request else None
            detail = details.get(h.node, "")[:80]
            status.help = f"{line}: {detail}" if line and detail else line or detail or None
            status.visited = h.node in visited

    async def _add_radio(self, snap: m.Snapshot) -> None:
        """Notice when nothing is polling the radio queue, i.e. the bridge has lost the T3."""
        request = DescribeTaskQueueRequest(
            namespace=self._namespace,
            task_queue=TaskQueue(name=self._radio_queue),
            task_queue_type=TaskQueueType.TASK_QUEUE_TYPE_ACTIVITY,
        )
        try:
            reply = await self._client.workflow_service.describe_task_queue(
                request, timeout=RPC_TIMEOUT
            )
        except Exception:
            log.warning("describing the radio queue failed", exc_info=True)
            return
        cutoff = datetime.now(timezone.utc) - RADIO_POLL_MAX_AGE
        if not any(p.last_access_time.ToDatetime(timezone.utc) > cutoff for p in reply.pollers):
            snap.notices.append("The radio isn't connected. Check the T3's USB cable and power.")

    async def _add_health(self, snap: m.Snapshot) -> None:
        handle = self._client.get_workflow_handle(HEALTH_ID)
        try:
            boxes = await handle.query(HEALTH_QUERY, rpc_timeout=RPC_TIMEOUT)
        except Exception as e:
            # Not found only means no box has been heard yet.
            if not (isinstance(e, RPCError) and e.status == RPCStatusCode.NOT_FOUND):
                log.warning("box health query failed", exc_info=True)
                snap.notices.append("Couldn't read box health from the gateway.")
            return
        reset_at = self._reset_at()
        for node, box in boxes.items():
            heard = box.get("last_heard")
            # A reset forgets what was heard before it.
            if heard and datetime.fromtimestamp(heard, timezone.utc) < reset_at:
                continue
            snap.health[node] = m.Health(
                node,
                datetime.fromtimestamp(heard, timezone.utc) if heard else None,
                box.get("battery"),
            )

    async def _add_requests(self, snap: m.Snapshot) -> None:
        since = max(datetime.now(timezone.utc) - REQUEST_WINDOW, self._reset_at())
        query = (
            f"WorkflowType = '{DISPATCH_WORKFLOW}' "
            f"AND StartTime > '{since:%Y-%m-%dT%H:%M:%SZ}'"
        )
        try:
            found = self._client.list_workflows(query, limit=REQUEST_LIMIT, rpc_timeout=RPC_TIMEOUT)
            runs = [run async for run in found]
        except Exception:
            log.warning("listing help requests failed", exc_info=True)
            snap.requests_known = False
            snap.notices.append("Couldn't list help requests from the gateway.")
            return
        # A cancelled request is gone, not an unknown one.
        runs = [
            r
            for r in runs
            if r.status not in (WorkflowExecutionStatus.TERMINATED, WorkflowExecutionStatus.CANCELED)
        ]
        # Concurrent, so a missing worker costs one timeout rather than one per request.
        snap.requests = list(await asyncio.gather(*(self._request(run) for run in runs)))

    async def _request(self, run: WorkflowExecution) -> m.HelpRequest:
        request = m.HelpRequest(run.id.removeprefix("req-"), m.UNKNOWN, None, run.start_time)
        handle = self._client.get_workflow_handle(run.id, run_id=run.run_id)
        try:
            result = await handle.query(DISPATCH_STATUS_QUERY, rpc_timeout=RPC_TIMEOUT)
        except Exception:
            log.warning("status query for %s failed", run.id, exc_info=True)
            return request
        request.volunteer = result.get("volunteer") or None
        request.node = result.get("node") or None
        request.kind = result.get("kind") or None
        request.detail = result.get("detail") or ""
        request.volunteer_name = result.get("volunteer_name") or None
        request.assigned_at = _parse_time(result.get("assigned_at"))
        request.closed_at = _parse_time(result.get("closed_at"))
        # A terminated or failed run still answers with its last status.
        if run.status in (WorkflowExecutionStatus.RUNNING, WorkflowExecutionStatus.COMPLETED):
            request.status = result.get("status", m.UNKNOWN)
        return request

    async def start_roll_call(self, drill: bool) -> str:
        """Start a roll-call or a drill."""
        arg = {"roll_call_id": roll_call_id(time.time())}
        if drill:
            arg[DRILL_INPUT_FIELD] = True
        client = await self._connect()
        try:
            await client.start_workflow(
                ROLLCALL_WORKFLOW,
                arg,
                id=ROLLCALL_ID,
                task_queue=self._task_queue,
                rpc_timeout=RPC_TIMEOUT,
            )
        except WorkflowAlreadyStartedError:
            raise ActionError("A roll-call is already running.") from None
        return "Drill started." if drill else "Roll-call started."

    async def cancel_roll_call(self) -> str:
        """Stop the running roll-call or drill."""
        await self._terminate(ROLLCALL_ID, "Cancelled from the board", "No roll-call is running.")
        return "Roll-call cancelled."

    async def cancel_request(self, code: str) -> str:
        """Stop one help request."""
        if not re.fullmatch(r"[0-9a-z]{1,16}", code):
            raise ActionError("That request isn't open.")
        await self._terminate(f"req-{code}", "Cancelled from the board", "That request isn't open.")
        return f"Request {code} cancelled."

    async def _terminate(self, workflow_id: str, reason: str, not_running: str) -> None:
        client = await self._connect()
        try:
            await client.get_workflow_handle(workflow_id).terminate(reason, rpc_timeout=RPC_TIMEOUT)
        except RPCError as e:
            if e.status in (RPCStatusCode.NOT_FOUND, RPCStatusCode.FAILED_PRECONDITION):
                raise ActionError(not_running) from None
            raise

    async def reset(self) -> str:
        """Stop running roll-calls and requests, and hide everything started before now."""
        client = await self._connect()
        running = f"ExecutionStatus = 'Running' AND (WorkflowId = '{ROLLCALL_ID}' OR WorkflowType = '{DISPATCH_WORKFLOW}')"
        try:
            async for run in client.list_workflows(running, rpc_timeout=RPC_TIMEOUT):
                await client.get_workflow_handle(run.id, run_id=run.run_id).terminate(
                    "Board reset", rpc_timeout=RPC_TIMEOUT
                )
        except Exception:
            log.warning("reset could not stop every workflow", exc_info=True)
            raise ActionError("Couldn't stop everything. Check that the gateway is running.") from None
        self._reset_path.write_text(datetime.now(timezone.utc).isoformat())
        self._save_visited({})
        return "Board reset."

    def _reset_at(self) -> datetime:
        try:
            return datetime.fromisoformat(self._reset_path.read_text().strip())
        except (FileNotFoundError, ValueError):
            return datetime.min.replace(tzinfo=timezone.utc)

    async def mark_visited(self, node: str) -> str:
        """Record a visit against the current roll-call."""
        desc = await self._describe()
        if desc is None:
            raise ActionError("There is no roll-call yet.")
        if VISITED_SIGNAL:
            handle = self._client.get_workflow_handle(ROLLCALL_ID, run_id=desc.run_id)
            await handle.signal(VISITED_SIGNAL, node, rpc_timeout=RPC_TIMEOUT)
        else:
            visited = self._load_visited()
            nodes = visited.setdefault(desc.run_id, [])
            if node not in nodes:
                nodes.append(node)
                self._save_visited(visited)
        return "Marked as visited."

    def _load_visited(self) -> dict[str, list[str]]:
        try:
            return json.loads(self._state_path.read_text())
        except FileNotFoundError:
            return {}
        except ValueError:
            log.warning("ignoring unreadable %s", self._state_path)
            return {}

    def _save_visited(self, visited: dict[str, list[str]]) -> None:
        tmp = self._state_path.with_name(self._state_path.name + ".tmp")
        tmp.write_text(json.dumps(visited))
        os.replace(tmp, self._state_path)
