"""Inbound text -> real workflows -> send_text through the bridge onto a fake radio."""

import asyncio
import shutil
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from meshbridge.bridge import RadioBridge
from meshbridge.fake import FakeInterface, text_packet
from meshflows import models as m
from meshflows.activities import MeshActivities
from meshflows.workflows import DispatchRequestWorkflow, HouseholdCheckWorkflow, RollCallWorkflow

ROSTER = m.Roster(
    "!coord",
    [m.Household("h1", "One", "!h1", 0.0, 0.0)],
    [m.Volunteer("v1", "Ana", "!v1", 0.0, 0.0)],
)


async def wait_for(pred, timeout=10):
    async with asyncio.timeout(timeout):
        while not pred():
            await asyncio.sleep(0.05)


async def test_dispatch_through_bridge():
    uid = uuid.uuid4().hex[:8]
    tuning = m.Tuning(radio_queue=f"radio-{uid}", send_initial_backoff=0.1, send_timeout=5)
    async with await WorkflowEnvironment.start_local(
        dev_server_existing_path=shutil.which("temporal")
    ) as env:
        iface = FakeInterface()
        iface.on_send = lambda rid, *_: threading.Timer(0.05, iface.deliver_response, (rid, 0xBB)).start()
        bridge = RadioBridge(iface, env.client, tuning=tuning, mesh_queue=f"mesh-{uid}", ack_timeout=5)
        bridge.loop = asyncio.get_running_loop()
        acts = MeshActivities(ROSTER)
        with ThreadPoolExecutor(max_workers=2) as pool:
            async with Worker(
                env.client, task_queue=f"mesh-{uid}",
                workflows=[RollCallWorkflow, HouseholdCheckWorkflow, DispatchRequestWorkflow],
                activities=[acts.load_roster, acts.rank_volunteers], activity_executor=pool,
            ), Worker(
                env.client, task_queue=tuning.radio_queue,
                activities=[bridge.send_text], max_concurrent_activities=1,
            ):
                packet_id = 0x2468
                code = f"{packet_id:04x}"
                assert await bridge.handle_packet(text_packet("!res1", "NEED water", packet_id)) == "started"
                await wait_for(lambda: any(n == "!v1" for n, _ in iface.sent))
                assert await bridge.handle_packet(text_packet("!v1", f"Y {code}", 1)) == "signaled"
                await wait_for(lambda: any("on the way" in t for _, t in iface.sent))
                assert await bridge.handle_packet(text_packet("!v1", f"DONE {code}", 2)) == "signaled"
                result = await env.client.get_workflow_handle(
                    f"req-{code}", result_type=m.DispatchResult
                ).result()
    assert result.status == m.COMPLETED
    assert [n for n, _ in iface.sent][:2] == ["!res1", "!v1"]
