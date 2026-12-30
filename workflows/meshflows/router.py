"""Inbound text to workflow signals; the radio bridge calls this per received packet."""

from temporalio.client import Client
from temporalio.common import WorkflowIDConflictPolicy, WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RPCError, RPCStatusCode

from meshflows import models as m
from meshflows.health import record_heard, record_press
from meshflows.workflows import DispatchRequestWorkflow, NoticeWorkflow, RollCallWorkflow

_KINDS = {m.OK, m.HELP, m.HURT, m.NEED, m.YES, m.NO, m.DONE, m.BOOT}
_PRESSES = {m.OK, m.HELP, m.HURT}


def parse(text: str) -> tuple[str, str] | None:
    parts = text.strip().split(None, 1)
    if not parts or parts[0].upper() not in _KINDS:
        return None
    return parts[0].upper(), parts[1].strip() if len(parts) > 1 else ""


def request_code(packet_id: int) -> str:
    return f"{packet_id & 0xFFFF:04x}"


async def open_requests(client: Client, kind: str, node: str, mesh_queue: str) -> list[str]:
    """Running requests waiting on this sender: an offer out to them (Y, N) or their job (DONE)."""
    attr = "MeshVolunteerNode" if kind == m.DONE else "MeshOfferNode"
    query = (
        f"WorkflowType = 'DispatchRequestWorkflow' AND ExecutionStatus = 'Running' "
        f"AND TaskQueue = '{mesh_queue}' AND {attr} = '{node}'"
    )
    return [w.id.removeprefix("req-") async for w in client.list_workflows(query)]


async def route_inbound(
    client: Client,
    node: str,
    text: str,
    packet_id: int,
    *,
    lat: float | None = None,
    lon: float | None = None,
    tuning: m.Tuning | None = None,
    mesh_queue: str = m.MESH_QUEUE,
    rollcall_id: str = m.ROLLCALL_ID,
    health_id: str = m.BOX_HEALTH_ID,
) -> str:
    """Returns what happened: signaled, started, duplicate, recorded, ambiguous, ignored or no_workflow."""
    parsed = parse(text)
    if parsed is None:
        return "ignored"
    kind, arg = parsed
    msg = m.Msg(node, packet_id, kind, arg, lat, lon)
    health = dict(tuning=tuning, mesh_queue=mesh_queue, health_id=health_id)
    if kind == m.BOOT:
        await record_heard(client, node, boot=True, **health)
        return "recorded"
    if kind in _PRESSES:
        await record_press(client, node, kind, packet_id, **health)

    try:
        if kind in (m.OK, m.HELP, m.HURT):
            try:
                await client.get_workflow_handle(rollcall_id).signal(RollCallWorkflow.reply, msg)
                return "signaled"
            except RPCError as e:
                no_roll_call = e.status in (RPCStatusCode.NOT_FOUND, RPCStatusCode.FAILED_PRECONDITION)
                if kind == m.OK and no_roll_call:
                    return "recorded"
                if not no_roll_call:
                    raise
            # Outside a roll-call, HELP and HURT are handled as a help request.
            kind = m.NEED
        if kind == m.NEED:
            await client.start_workflow(
                DispatchRequestWorkflow.run,
                m.DispatchInput(request_code(packet_id), tuning or m.Tuning()),
                id=f"req-{request_code(packet_id)}",
                task_queue=mesh_queue,
                id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
                id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE,
                start_signal="requested",
                start_signal_args=[msg],
            )
            return "started"
        code = arg.lower()
        if not code:
            codes = await open_requests(client, kind, node, mesh_queue)
            if not codes:
                return "ignored"
            if len(codes) > 1:
                text = f"Several open requests. Reply {kind} <code>: " + ", ".join(sorted(codes)[:6])
                try:
                    await client.start_workflow(
                        NoticeWorkflow.run,
                        m.NoticeInput(node, text, tuning or m.Tuning()),
                        id=f"notice-{node}-{packet_id}",
                        task_queue=mesh_queue,
                    )
                except WorkflowAlreadyStartedError:
                    pass
                return "ambiguous"
            code = codes[0]
        handle = client.get_workflow_handle(f"req-{code}")
        signal = DispatchRequestWorkflow.done if kind == m.DONE else DispatchRequestWorkflow.volunteer_reply
        await handle.signal(signal, msg)
        return "signaled"
    except WorkflowAlreadyStartedError:
        return "duplicate"
    except RPCError as e:
        if e.status in (RPCStatusCode.NOT_FOUND, RPCStatusCode.FAILED_PRECONDITION):
            return "no_workflow"
        raise
