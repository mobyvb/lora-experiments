"""Production entry point: only the workflow worker; the radio lives in the bridge."""

import asyncio
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from temporalio.worker import Worker

from meshflows import config
from meshflows import models as m
from meshflows.activities import MeshActivities
from meshflows.worker import ROSTER_PATH, load_roster
from meshflows.workflows import DispatchRequestWorkflow, HouseholdCheckWorkflow, RollCallWorkflow

log = logging.getLogger("workflow-worker")


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    if config.radio_queue() != m.RADIO_QUEUE:
        log.warning(
            "RADIO_TASK_QUEUE=%s: workflows started without an explicit Tuning still use %s",
            config.radio_queue(),
            m.RADIO_QUEUE,
        )
    roster_path = Path(os.environ.get("ROSTER_PATH", ROSTER_PATH))
    acts = MeshActivities(load_roster(roster_path))
    client = await config.connect()
    with ThreadPoolExecutor(max_workers=4) as pool:
        worker = Worker(
            client,
            task_queue=config.workflow_queue(),
            workflows=[RollCallWorkflow, HouseholdCheckWorkflow, DispatchRequestWorkflow],
            activities=[acts.load_roster, acts.rank_volunteers],
            activity_executor=pool,
        )
        log.info("workflow worker up on %s (roster %s)", config.workflow_queue(), roster_path)
        await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
