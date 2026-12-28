"""Environment shared by the mesh-* services (see gateway/config/mesh.env)."""

import os

from temporalio.client import Client

from meshflows import models as m


def workflow_queue() -> str:
    return os.environ.get("WORKFLOW_TASK_QUEUE", m.MESH_QUEUE)


def radio_queue() -> str:
    return os.environ.get("RADIO_TASK_QUEUE", m.RADIO_QUEUE)


async def connect() -> Client:
    return await Client.connect(
        os.environ.get("TEMPORAL_ADDRESS", "localhost:7233"),
        namespace=os.environ.get("TEMPORAL_NAMESPACE", "default"),
    )
