"""Owns the gateway radio: send_text on the radio queue, inbound packets to route_inbound."""

import asyncio
import logging
import time
from concurrent.futures import Future
from typing import Any

from temporalio import activity
from temporalio.client import Client
from temporalio.exceptions import ApplicationError

from meshflows import models as m
from meshflows.health import record_heard
from meshflows.router import route_inbound

log = logging.getLogger("bridge")


class Deduper:
    """Remembers handled (sender, packet id) pairs for a while."""

    def __init__(self, ttl: float = 600.0, clock=time.monotonic):
        self._ttl, self._clock = ttl, clock
        self._seen: dict[tuple, float] = {}

    def seen(self, key: tuple) -> bool:
        self._expire()
        return key in self._seen

    def add(self, key: tuple) -> None:
        self._seen[key] = self._clock()

    def _expire(self) -> None:
        cutoff = self._clock() - self._ttl
        for k in [k for k, t in self._seen.items() if t < cutoff]:
            del self._seen[k]


class RadioBridge:
    def __init__(
        self,
        iface: Any,
        client: Client,
        *,
        tuning: m.Tuning | None = None,
        mesh_queue: str = m.MESH_QUEUE,
        ack_timeout: float = 25.0,
        accept_implicit_ack: bool = False,
        heard_interval: float = 600.0,
        clock=time.monotonic,
    ):
        self.iface = iface
        self.client = client
        self.tuning = tuning or m.Tuning()
        self.mesh_queue = mesh_queue
        self.ack_timeout = ack_timeout
        self.accept_implicit_ack = accept_implicit_ack
        self.loop: asyncio.AbstractEventLoop | None = None
        self.dedupe = Deduper()
        self.heard_interval = heard_interval
        self._clock = clock
        self._heard_at: dict[str, float] = {}
        self._positions: dict[int, tuple[float, float]] = {}

    # Outbound

    @activity.defn(name="send_text")
    async def send_text(self, node: str, text: str) -> None:
        """Sends a DM and returns once the destination acks; raises (retryable) otherwise."""
        loop = asyncio.get_running_loop()
        done: asyncio.Future[str] = loop.create_future()

        def resolve(outcome: str) -> None:
            if not done.done():
                done.set_result(outcome)

        def onAckNak(packet: dict) -> None:  # name makes the library deliver ACKs too
            """Runs on the library thread."""
            routing = packet.get("decoded", {}).get("routing", {})
            reason = routing.get("errorReason", "NONE")
            if reason != "NONE":
                outcome = f"nak {reason}"
            elif packet.get("from") == self._local_num() and not self.accept_implicit_ack:
                # A relay was heard; the real ack may still come. The library
                # drops the handler after one call, so register it again.
                self._rearm(packet, onAckNak)
                return
            else:
                outcome = "ack"
            loop.call_soon_threadsafe(resolve, outcome)

        sent = await asyncio.to_thread(
            self.iface.sendText, text, destinationId=node, wantAck=True, onResponse=onAckNak
        )
        try:
            outcome = await asyncio.wait_for(done, self.ack_timeout)
        except asyncio.TimeoutError:
            self._forget(sent)
            raise ApplicationError(f"no ack from {node}") from None
        if outcome != "ack":
            raise ApplicationError(f"{outcome} from {node}")

    def _local_num(self) -> int | None:
        node = getattr(self.iface, "localNode", None)
        return getattr(node, "nodeNum", None)

    def _rearm(self, packet: dict, handler) -> None:
        request_id = packet.get("decoded", {}).get("requestId")
        if request_id is not None:
            self.iface._addResponseHandler(request_id, handler, ackPermitted=True)

    def _forget(self, sent: Any) -> None:
        handlers = getattr(self.iface, "responseHandlers", None)
        if handlers is not None and sent is not None:
            handlers.pop(getattr(sent, "id", None), None)

    # Inbound

    def on_receive(self, packet: dict, interface: Any = None) -> None:
        """Library callback (not the event loop): hands the packet to the loop."""
        if self.loop is None:
            return
        fut = asyncio.run_coroutine_threadsafe(self.handle_packet(packet), self.loop)
        fut.add_done_callback(_log_failure)

    async def handle_packet(self, packet: dict) -> str | None:
        decoded = packet.get("decoded", {})
        port = decoded.get("portnum")
        num = packet.get("from")
        if packet.get("fromId") and num != self._local_num():
            await self._heard(packet["fromId"], decoded)
        if port == "POSITION_APP":
            pos = decoded.get("position", {})
            if "latitude" in pos and "longitude" in pos:
                self._positions[num] = (pos["latitude"], pos["longitude"])
            return None
        text = decoded.get("text")
        node = packet.get("fromId")
        if port != "TEXT_MESSAGE_APP" or not text or not node or num == self._local_num():
            return None

        packet_id = packet.get("id")
        key = (node, packet_id)
        if self.dedupe.seen(key):
            return "duplicate"
        lat, lon = self._position(node, num)
        outcome = await route_inbound(
            self.client, node, text, packet_id, lat=lat, lon=lon,
            tuning=self.tuning, mesh_queue=self.mesh_queue,
        )
        self.dedupe.add(key)
        log.info("inbound %s %r -> %s", node, text, outcome)
        return outcome

    async def _heard(self, node: str, decoded: dict) -> None:
        """Tells BoxHealthWorkflow a node was heard: once per interval, or when it reports a battery."""
        level = decoded.get("telemetry", {}).get("deviceMetrics", {}).get("batteryLevel")
        battery = level if isinstance(level, int) and 0 <= level <= 100 else None
        now = self._clock()
        if battery is None and now - self._heard_at.get(node, float("-inf")) < self.heard_interval:
            return
        self._heard_at[node] = now
        await record_heard(
            self.client, node, battery=battery, tuning=self.tuning, mesh_queue=self.mesh_queue
        )

    def _position(self, node: str, num: int | None) -> tuple[float | None, float | None]:
        if num in self._positions:
            return self._positions[num]
        info = (getattr(self.iface, "nodesByNum", {}).get(num) or {}).get("position") or {}
        if "latitude" in info and "longitude" in info:
            return info["latitude"], info["longitude"]
        return None, None


def _log_failure(fut: Future) -> None:
    if fut.exception():
        log.error("inbound handling failed", exc_info=fut.exception())
