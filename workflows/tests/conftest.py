import shutil
import uuid
from contextlib import asynccontextmanager
from functools import partial

import pytest
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from meshflows import models as m
from meshflows.activities import MeshActivities
from meshflows.router import route_inbound
from meshflows.simulator import SimNode, SimRadio, radio_worker
from meshflows.workflows import WORKFLOWS, RollCallWorkflow

ROSTER = m.Roster(
    "!coord",
    [
        m.Household("h1", "One", "!h1", 0.0, 0.0, m.BOX),
        m.Household("h2", "Two", "!h2", 0.0, 0.0),
    ],
    [
        m.Volunteer("v1", "Ana", "!v1", 0.001, 0.0),
        m.Volunteer("v2", "Ben", "!v2", 0.010, 0.0),
        m.Volunteer("v3", "Cy", "!v3", 0.100, 0.0),
    ],
    "!tech",
)


@pytest.fixture(scope="session")
async def env():
    async with await WorkflowEnvironment.start_local(
        dev_server_existing_path=shutil.which("temporal"),
        search_attributes=m.SEARCH_ATTRIBUTES,
    ) as env:
        yield env


class Rig:
    """One isolated mesh: unique queues, a simulated radio, restartable mesh worker."""

    def __init__(self, env, nodes: dict[str, SimNode], tuning: m.Tuning):
        self.client = env.client
        uid = uuid.uuid4().hex[:8]
        self.mesh_queue = f"mesh-{uid}"
        self.rollcall_id = f"rollcall-{uid}"
        self.rc_id = uid[:6]
        self.health_id = f"box-health-{uid}"
        self.tuning = tuning
        self.tuning.radio_queue = f"radio-{uid}"
        self.radio = SimRadio(
            nodes,
            partial(
                route_inbound,
                self.client,
                tuning=tuning,
                mesh_queue=self.mesh_queue,
                rollcall_id=self.rollcall_id,
                health_id=self.health_id,
            ),
        )

    def mesh_worker(self) -> Worker:
        acts = MeshActivities(ROSTER)
        return Worker(
            self.client,
            task_queue=self.mesh_queue,
            workflows=WORKFLOWS,
            activities=[acts.load_roster, acts.rank_volunteers],
            activity_executor=_pool,
        )

    async def route(self, node, text, packet_id, **kw):
        return await route_inbound(
            self.client, node, text, packet_id,
            tuning=self.tuning, mesh_queue=self.mesh_queue, rollcall_id=self.rollcall_id,
            health_id=self.health_id, **kw,
        )

    async def start_rollcall(self, drill: bool = False):
        return await self.client.start_workflow(
            RollCallWorkflow.run,
            m.RollCallInput(self.rc_id, self.tuning, drill),
            id=self.rollcall_id,
            task_queue=self.mesh_queue,
        )


from concurrent.futures import ThreadPoolExecutor  # noqa: E402

_pool = ThreadPoolExecutor(max_workers=4)


@asynccontextmanager
async def rig(env, nodes, **tuning):
    defaults = dict(
        reply_timeout=1, offer_timeout=1, send_initial_backoff=0.1, send_max_backoff=0.2
    )
    r = Rig(env, nodes, m.Tuning(**{**defaults, **tuning}))
    async with radio_worker(env.client, r.radio, r.tuning.radio_queue):
        try:
            yield r
        finally:
            await r.radio.aclose()
