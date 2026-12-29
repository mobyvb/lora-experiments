"""Client side of BoxHealthWorkflow: signal-with-start, so the workflow starts on first use."""

import logging
import time

from temporalio.client import Client
from temporalio.common import WorkflowIDConflictPolicy

from meshflows import models as m
from meshflows.workflows import BoxHealthWorkflow

log = logging.getLogger("health")


async def _signal(client: Client, signal: str, arg, tuning: m.Tuning, mesh_queue: str, health_id: str):
    await client.start_workflow(
        BoxHealthWorkflow.run,
        m.BoxHealthInput(tuning),
        id=health_id,
        task_queue=mesh_queue,
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
        start_signal=signal,
        start_signal_args=[arg],
    )


async def record_heard(
    client: Client,
    node: str,
    *,
    battery: int | None = None,
    boot: bool = False,
    tuning: m.Tuning | None = None,
    mesh_queue: str = m.MESH_QUEUE,
    health_id: str = m.BOX_HEALTH_ID,
) -> None:
    """Best effort: health data never blocks message handling."""
    try:
        heard = m.Heard(node, time.time(), battery, boot)
        await _signal(client, "heard", heard, tuning or m.Tuning(), mesh_queue, health_id)
    except Exception:
        log.warning("could not record %s in box health", node, exc_info=True)


async def record_press(
    client: Client,
    node: str,
    code: str,
    packet_id: int,
    *,
    tuning: m.Tuning | None = None,
    mesh_queue: str = m.MESH_QUEUE,
    health_id: str = m.BOX_HEALTH_ID,
) -> None:
    try:
        press = m.Press(node, code, packet_id, time.time())
        await _signal(client, "pressed", press, tuning or m.Tuning(), mesh_queue, health_id)
    except Exception:
        log.warning("could not record press from %s", node, exc_info=True)
