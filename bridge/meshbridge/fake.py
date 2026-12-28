"""Stand-in for meshtastic.serial_interface.SerialInterface, for tests and dry runs."""

import itertools
from types import SimpleNamespace
from typing import Callable

LOCAL_NUM = 0x11111111


class FakeInterface:
    def __init__(self):
        self.localNode = SimpleNamespace(nodeNum=LOCAL_NUM)
        self.nodesByNum: dict[int, dict] = {}
        self.responseHandlers: dict[int, Callable] = {}
        self.sent: list[tuple[str, str]] = []
        self.closed = False
        self._ids = itertools.count(100)
        # Called as hook(request_id, node, text) after each send; tests script acks here.
        self.on_send: Callable[[int, str, str], None] | None = None

    def sendText(self, text, destinationId="^all", wantAck=False, onResponse=None, **_):
        request_id = next(self._ids)
        self.sent.append((destinationId, text))
        if onResponse is not None:
            self.responseHandlers[request_id] = onResponse
        if self.on_send:
            self.on_send(request_id, destinationId, text)
        return SimpleNamespace(id=request_id)

    def _addResponseHandler(self, request_id, callback, ackPermitted=False):
        self.responseHandlers[request_id] = callback

    def deliver_response(self, request_id: int, from_num: int, reason: str = "NONE") -> None:
        """Mimics the library: pops the handler, then calls it."""
        handler = self.responseHandlers.pop(request_id, None)
        if handler:
            handler({
                "from": from_num,
                "decoded": {"requestId": request_id, "routing": {"errorReason": reason}},
            })

    def close(self) -> None:
        self.closed = True


def text_packet(node_id: str, text: str, packet_id: int, num: int = 0xA1) -> dict:
    return {
        "id": packet_id, "from": num, "fromId": node_id,
        "decoded": {"portnum": "TEXT_MESSAGE_APP", "text": text},
    }
