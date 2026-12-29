import asyncio
import threading

import pytest
from temporalio.exceptions import ActivityError
from temporalio.testing import ActivityEnvironment

from meshbridge.bridge import Deduper, RadioBridge
from meshbridge.fake import LOCAL_NUM, FakeInterface, text_packet


def later(delay, fn, *args):
    threading.Timer(delay, fn, args).start()


def make(routed, **kw):
    iface = FakeInterface()
    bridge = RadioBridge(iface, client=None, ack_timeout=0.3, **kw)
    return iface, bridge


async def send(bridge, node="!aa", text="hi"):
    return await ActivityEnvironment().run(bridge.send_text, node, text)


async def test_send_succeeds_on_ack_from_destination():
    iface, bridge = make(None)
    iface.on_send = lambda rid, node, text: later(
        0.05, iface.deliver_response, rid, 0xAA
    )
    await send(bridge)
    assert iface.sent == [("!aa", "hi")]


async def test_send_fails_without_ack():
    iface, bridge = make(None)
    with pytest.raises(Exception, match="no ack"):
        await send(bridge)
    assert iface.responseHandlers == {}


async def test_send_fails_on_nak():
    iface, bridge = make(None)
    iface.on_send = lambda rid, *_: later(
        0.05, iface.deliver_response, rid, 0xAA, "MAX_RETRANSMIT"
    )
    with pytest.raises(Exception, match="MAX_RETRANSMIT"):
        await send(bridge)


async def test_implicit_ack_is_not_enough_but_real_ack_after_it_is():
    iface, bridge = make(None)

    def script(rid, *_):
        later(0.05, iface.deliver_response, rid, LOCAL_NUM)
        later(0.10, iface.deliver_response, rid, 0xAA)

    iface.on_send = script
    await send(bridge)


async def test_implicit_ack_alone_fails_unless_accepted():
    for accept, ok in ((False, False), (True, True)):
        iface, bridge = make(None, accept_implicit_ack=accept)
        iface.on_send = lambda rid, *_, i=iface: later(
            0.05, i.deliver_response, rid, LOCAL_NUM
        )
        if ok:
            await send(bridge)
        else:
            with pytest.raises(Exception, match="no ack"):
                await send(bridge)


@pytest.fixture(autouse=True)
def heard(monkeypatch):
    calls = []

    async def fake_heard(client, node, **kw):
        calls.append((node, kw.get("battery")))

    monkeypatch.setattr("meshbridge.bridge.record_heard", fake_heard)
    return calls


def telemetry(node, level, packet_id=1):
    return {
        "id": packet_id, "from": 0xA1, "fromId": node,
        "decoded": {"portnum": "TELEMETRY_APP",
                    "telemetry": {"deviceMetrics": {"batteryLevel": level}}},
    }


@pytest.fixture
def routed(monkeypatch):
    calls = []

    async def fake_route(client, node, text, packet_id, **kw):
        calls.append((node, text, packet_id, kw.get("lat"), kw.get("lon")))
        return "signaled"

    monkeypatch.setattr("meshbridge.bridge.route_inbound", fake_route)
    return calls


async def test_inbound_text_is_routed_with_position(routed):
    iface, bridge = make(routed)
    await bridge.handle_packet({
        "id": 1, "from": 0xA1, "fromId": "!a1",
        "decoded": {"portnum": "POSITION_APP", "position": {"latitude": 1.5, "longitude": 2.5}},
    })
    assert await bridge.handle_packet(text_packet("!a1", "NEED water", 7)) == "signaled"
    assert routed == [("!a1", "NEED water", 7, 1.5, 2.5)]


async def test_duplicate_packet_routed_once(routed):
    iface, bridge = make(routed)
    assert await bridge.handle_packet(text_packet("!a1", "OK", 9)) == "signaled"
    assert await bridge.handle_packet(text_packet("!a1", "OK", 9)) == "duplicate"
    assert len(routed) == 1


async def test_failed_route_is_retried_on_resend(monkeypatch):
    iface, bridge = make(None)
    attempts = []

    async def flaky(client, node, text, packet_id, **kw):
        attempts.append(packet_id)
        if len(attempts) == 1:
            raise RuntimeError("server down")
        return "signaled"

    monkeypatch.setattr("meshbridge.bridge.route_inbound", flaky)
    with pytest.raises(RuntimeError):
        await bridge.handle_packet(text_packet("!a1", "OK", 9))
    assert await bridge.handle_packet(text_packet("!a1", "OK", 9)) == "signaled"


async def test_own_and_non_text_packets_are_ignored(routed):
    iface, bridge = make(routed)
    assert await bridge.handle_packet(text_packet("!me", "OK", 1, num=LOCAL_NUM)) is None
    assert await bridge.handle_packet({"id": 2, "from": 5, "fromId": "!x", "decoded": {"portnum": "TELEMETRY_APP"}}) is None
    assert routed == []


def test_deduper_expires():
    now = [0.0]
    d = Deduper(ttl=10, clock=lambda: now[0])
    d.add(("a", 1))
    assert d.seen(("a", 1))
    now[0] = 11
    assert not d.seen(("a", 1))


async def test_on_receive_schedules_on_the_loop(routed):
    iface, bridge = make(routed)
    bridge.loop = asyncio.get_running_loop()
    await asyncio.to_thread(bridge.on_receive, text_packet("!a1", "OK", 3), iface)
    await asyncio.sleep(0.1)
    assert [c[1] for c in routed] == ["OK"]


async def test_heard_is_throttled_but_battery_reports_pass(heard):
    now = [0.0]
    iface, bridge = make(None, clock=lambda: now[0])
    await bridge.handle_packet(text_packet("!a1", "chat", 1))
    await bridge.handle_packet(text_packet("!a1", "chat", 2))  # inside the interval
    await bridge.handle_packet(telemetry("!a1", 41))  # carries a battery level
    await bridge.handle_packet(telemetry("!a1", 101))  # 101 means externally powered
    now[0] = 601
    await bridge.handle_packet(text_packet("!a1", "chat", 3))
    assert heard == [("!a1", None), ("!a1", 41), ("!a1", None)]


async def test_own_packets_are_not_heard(heard):
    iface, bridge = make(None)
    await bridge.handle_packet(text_packet("!me", "chat", 1, num=LOCAL_NUM))
    assert heard == []
