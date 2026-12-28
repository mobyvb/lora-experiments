"""Simulated radio: send_text on radio-gw1 delivers to scripted nodes instead of a T3."""

import asyncio
import itertools
import logging
import random
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from temporalio import activity
from temporalio.client import Client
from temporalio.exceptions import ApplicationError
from temporalio.worker import Worker

from meshflows import models as m

log = logging.getLogger("sim")

Replies = list[tuple[float, str]]
Responder = Callable[[str], Replies]
Inject = Callable[[str, str, int], Awaitable[object]]


@dataclass
class SimNode:
    responder: Responder | None = None
    loss: float = 0.0
    drop_first: int = 0
    ack_delay: float = 0.0
    duplicate_replies: bool = False


@dataclass
class Delivery:
    node: str
    text: str


def replies(text: str, delay: float = 0.0) -> Responder:
    """Answers every delivered message with one fixed reply."""
    return lambda _: [(delay, text)]


def volunteer(accept: bool = True, delay: float = 0.0, done_after: float | None = None) -> Responder:
    """Answers an offer with Y or N, and optionally DONE later."""

    def respond(text: str) -> Replies:
        found = re.match(r"Request (\w+):", text)
        if not found:
            return []
        code = found.group(1)
        out: Replies = [(delay, f"{'Y' if accept else 'N'} {code}")]
        if accept and done_after is not None:
            out.append((delay + done_after, f"DONE {code}"))
        return out

    return respond


class SimRadio:
    def __init__(self, nodes: dict[str, SimNode], inject: Inject, seed: int = 1):
        self.nodes = nodes
        self.delivered: list[Delivery] = []
        self.attempts: dict[str, int] = {}
        self._inject = inject
        self._rng = random.Random(seed)
        self._packet_ids = itertools.count(0x1000)
        self._tasks: set[asyncio.Task] = set()

    @activity.defn(name="send_text")
    async def send_text(self, node: str, text: str) -> None:
        sim = self.nodes.get(node)
        if sim is None:
            raise ApplicationError(f"unknown node {node}", non_retryable=True)
        self.attempts[node] = self.attempts.get(node, 0) + 1
        await asyncio.sleep(sim.ack_delay)
        if self.attempts[node] <= sim.drop_first or self._rng.random() < sim.loss:
            log.info("LOST      -> %s: %s", node, text)
            raise ApplicationError(f"no ack from {node}")
        log.info("DELIVERED -> %s: %s", node, text)
        self.delivered.append(Delivery(node, text))
        if sim.responder:
            for delay, reply in sim.responder(text):
                self._spawn(self._reply_later(node, sim, delay, reply))

    def texts_to(self, node: str) -> list[str]:
        return [d.text for d in self.delivered if d.node == node]

    def _spawn(self, coro: Awaitable[None]) -> None:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _reply_later(self, node: str, sim: SimNode, delay: float, text: str) -> None:
        await asyncio.sleep(delay)
        packet_id = next(self._packet_ids)
        log.info("REPLY     <- %s: %s", node, text)
        try:
            await self._inject(node, text, packet_id)
            if sim.duplicate_replies:
                await self._inject(node, text, packet_id)
        except Exception:
            log.exception("inject failed")

    async def aclose(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)


def radio_worker(client: Client, radio: SimRadio, queue: str = m.RADIO_QUEUE) -> Worker:
    """One packet at a time, like the real radio."""
    return Worker(
        client,
        task_queue=queue,
        activities=[radio.send_text],
        max_concurrent_activities=1,
    )
