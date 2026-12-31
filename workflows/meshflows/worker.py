"""Runs the mesh-workflows worker and the simulated radio-gw1 worker in one process."""

import asyncio
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

from temporalio.client import Client
from temporalio.worker import Worker

from meshflows import models as m
from meshflows.activities import MeshActivities
from meshflows.router import route_inbound
from meshflows.simulator import SimNode, SimRadio, radio_worker, replies, volunteer
from meshflows.workflows import WORKFLOWS

ROSTER_PATH = Path(__file__).with_name("roster.example.csv")

DEMO_TUNING = m.Tuning(reply_timeout=12, offer_timeout=10, send_initial_backoff=1)


def demo_nodes() -> dict[str, SimNode]:
    return {
        "!h1": SimNode(responder=replies("OK", 2)),
        "!h2": SimNode(responder=replies("OK", 2), drop_first=2),
        "!h3": SimNode(),
        "!h4": SimNode(responder=replies("HELP water", 3)),
        "!v1": SimNode(),
        "!v2": SimNode(responder=volunteer(True, delay=2, done_after=8)),
        "!v3": SimNode(responder=volunteer(True, delay=2)),
        "!coord": SimNode(),
        "!tech": SimNode(),
        "!res1": SimNode(),
    }


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    client = await Client.connect(os.environ.get("TEMPORAL_ADDRESS", "localhost:7233"))
    acts = MeshActivities(ROSTER_PATH)
    radio = SimRadio(
        demo_nodes(), partial(route_inbound, client, tuning=DEMO_TUNING)
    )
    with ThreadPoolExecutor(max_workers=4) as pool:
        mesh = Worker(
            client,
            task_queue=m.MESH_QUEUE,
            workflows=WORKFLOWS,
            activities=[acts.load_roster, acts.rank_volunteers],
            activity_executor=pool,
        )
        print("workers up: mesh-workflows + simulated radio-gw1")
        await asyncio.gather(mesh.run(), radio_worker(client, radio).run())


if __name__ == "__main__":
    asyncio.run(main())
