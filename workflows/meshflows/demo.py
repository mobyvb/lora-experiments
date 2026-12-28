"""Starts a roll-call or a help request and prints progress: demo.py rollcall | dispatch."""

import asyncio
import os
import random
import sys
import time

from temporalio.client import Client

from meshflows import models as m
from meshflows.router import request_code, route_inbound
from meshflows.worker import DEMO_TUNING
from meshflows.workflows import DispatchRequestWorkflow, RollCallWorkflow

UI = os.environ.get("TEMPORAL_UI", "http://localhost:8233")


def link(workflow_id: str) -> str:
    return f"{UI}/namespaces/default/workflows/{workflow_id}"


async def rollcall(client: Client) -> None:
    roll_call_id = f"rc-{int(time.time())}"
    handle = await client.start_workflow(
        RollCallWorkflow.run,
        m.RollCallInput(roll_call_id, DEMO_TUNING),
        id=m.ROLLCALL_ID,
        task_queue=m.MESH_QUEUE,
    )
    print(f"roll call {roll_call_id}\n{link(handle.id)}")
    while True:
        print("tally:", await handle.query(RollCallWorkflow.tally))
        try:
            result = await asyncio.wait_for(asyncio.shield(handle.result()), 2)
            print("final:", result.statuses)
            return
        except asyncio.TimeoutError:
            pass


async def dispatch(client: Client) -> None:
    packet_id = random.randrange(1 << 16)
    outcome = await route_inbound(
        client, "!res1", "NEED water", packet_id,
        lat=37.7751, lon=-122.4189, tuning=DEMO_TUNING,
    )
    workflow_id = f"req-{request_code(packet_id)}"
    print(f"NEED water -> {outcome}\n{link(workflow_id)}")
    handle = client.get_workflow_handle(workflow_id, result_type=m.DispatchResult)
    while True:
        print("status:", await handle.query(DispatchRequestWorkflow.status))
        try:
            print("final:", await asyncio.wait_for(asyncio.shield(handle.result()), 2))
            return
        except asyncio.TimeoutError:
            pass


async def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd not in ("rollcall", "dispatch"):
        sys.exit("usage: python -m meshflows.demo rollcall|dispatch")
    client = await Client.connect(os.environ.get("TEMPORAL_ADDRESS", "localhost:7233"))
    await (rollcall if cmd == "rollcall" else dispatch)(client)


if __name__ == "__main__":
    asyncio.run(main())
