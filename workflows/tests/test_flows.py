import asyncio
import random

from meshflows import models as m
from meshflows.simulator import SimNode, replies, volunteer
from meshflows.workflows import DispatchRequestWorkflow, RollCallWorkflow

from conftest import rig

QUIET = {"!coord": SimNode(), "!res1": SimNode()}


async def run_dispatch(r, packet_id=None, **kw):
    packet_id = packet_id or random.randrange(1 << 16)
    outcome = await r.route(
        "!res1", "NEED water", packet_id, lat=0.0, lon=0.0, **kw
    )
    handle = r.client.get_workflow_handle(
        f"req-{packet_id & 0xFFFF:04x}", result_type=m.DispatchResult
    )
    return outcome, handle


async def test_lost_ping_is_retried(env):
    nodes = {
        **QUIET,
        "!h1": SimNode(responder=replies("OK"), drop_first=2),
        "!h2": SimNode(responder=replies("OK")),
        "!v1": SimNode(), "!v2": SimNode(), "!v3": SimNode(),
    }
    async with rig(env, nodes, reply_timeout=5) as r:
        async with r.mesh_worker():
            result = await (await r.start_rollcall()).result()
    assert result.statuses == {"h1": m.OK, "h2": m.OK}
    assert r.radio.attempts["!h1"] == 3
    assert r.radio.texts_to("!coord") == ["Roll call done: 2 OK"]


async def test_help_detail_is_queryable(env):
    nodes = {
        **QUIET,
        "!h1": SimNode(responder=replies("HELP water")),
        "!h2": SimNode(responder=replies("OK")),
        "!v1": SimNode(), "!v2": SimNode(), "!v3": SimNode(),
    }
    async with rig(env, nodes) as r:
        async with r.mesh_worker():
            handle = await r.start_rollcall()
            await handle.result()
            assert await handle.query(RollCallWorkflow.details) == {"h1": "water"}


async def test_silent_household_escalates_to_nearest_volunteer(env):
    nodes = {
        **QUIET,
        "!h1": SimNode(responder=replies("OK")),
        "!h2": SimNode(),
        "!v1": SimNode(), "!v2": SimNode(), "!v3": SimNode(),
    }
    async with rig(env, nodes) as r:
        async with r.mesh_worker():
            result = await (await r.start_rollcall()).result()
    assert result.statuses == {"h1": m.OK, "h2": m.ESCALATED}
    assert len(r.radio.texts_to("!h2")) == 2
    assert r.radio.texts_to("!v1") == ["Welfare check: Two did not answer roll call"]
    assert r.radio.texts_to("!v2") == []


async def test_offer_timeout_reassigns(env):
    nodes = {
        **QUIET,
        "!v1": SimNode(),
        "!v2": SimNode(responder=volunteer(True, done_after=0.2)),
        "!v3": SimNode(),
    }
    async with rig(env, nodes) as r:
        async with r.mesh_worker():
            outcome, handle = await run_dispatch(r)
            result = await handle.result()
    assert outcome == "started"
    assert result.status == m.COMPLETED
    assert result.volunteer_id == "v2"
    assert result.offered == ["v1", "v2"]
    assert r.radio.texts_to("!v3") == []


async def test_decline_reassigns_and_exhaustion_is_unassigned(env):
    nodes = {
        **QUIET,
        "!v1": SimNode(responder=volunteer(False)),
        "!v2": SimNode(responder=volunteer(False)),
        "!v3": SimNode(responder=volunteer(False)),
    }
    async with rig(env, nodes) as r:
        async with r.mesh_worker():
            _, handle = await run_dispatch(r)
            result = await handle.result()
    assert result.status == m.UNASSIGNED
    assert result.offered == ["v1", "v2", "v3"]
    assert "unassigned" in r.radio.texts_to("!coord")[0]


async def test_duplicate_inbound_packet_is_ignored(env):
    nodes = {
        **QUIET,
        "!v1": SimNode(responder=volunteer(True, delay=0.5, done_after=0.5), duplicate_replies=True),
        "!v2": SimNode(), "!v3": SimNode(),
    }
    async with rig(env, nodes) as r:
        async with r.mesh_worker():
            pid = random.randrange(1 << 16)
            first, handle = await run_dispatch(r, pid)
            second, _ = await run_dispatch(r, pid)
            result = await handle.result()
            late, _ = await run_dispatch(r, pid)
    assert first == "started"
    assert second == "started"  # signal-with-start reaches the running request
    assert late == "duplicate"  # a closed request is never restarted
    assert result.status == m.COMPLETED
    assert len(r.radio.texts_to("!v1")) == 1
    assert len(r.radio.texts_to("!res1")) == 3  # received, on the way, closed


async def test_help_outside_a_roll_call_starts_a_request(env):
    nodes = {
        **QUIET,
        "!v1": SimNode(responder=volunteer(True, delay=0.5, done_after=0.5)),
        "!v2": SimNode(), "!v3": SimNode(),
    }
    async with rig(env, nodes) as r:
        async with r.mesh_worker():
            pid = random.randrange(1 << 16)
            outcome = await r.route("!res1", "HELP water", pid, lat=0.0, lon=0.0)
            result = await r.client.get_workflow_handle(
                f"req-{pid & 0xFFFF:04x}", result_type=m.DispatchResult
            ).result()
            ok = await r.route("!res1", "OK", pid + 1)
    assert outcome == "started"
    assert "HELP water" in r.radio.texts_to("!v1")[0]
    assert result.status == m.COMPLETED
    assert ok == "no_workflow"  # an OK with no roll-call needs no action


async def test_requester_is_never_offered_their_own_request(env):
    nodes = {
        **QUIET,
        "!v1": SimNode(),
        "!v2": SimNode(responder=volunteer(True, delay=0.5, done_after=0.5)),
        "!v3": SimNode(),
    }
    async with rig(env, nodes) as r:
        async with r.mesh_worker():
            pid = random.randrange(1 << 16)
            await r.route("!v1", "HURT", pid, lat=0.0, lon=0.0)
            await r.client.get_workflow_handle(
                f"req-{pid & 0xFFFF:04x}", result_type=m.DispatchResult
            ).result()
    assert not any("Reply Y" in t for t in r.radio.texts_to("!v1"))  # no offer to the requester
    assert "HURT" in r.radio.texts_to("!v2")[0]


async def test_worker_restart_mid_rollcall(env):
    nodes = {
        **QUIET,
        "!h1": SimNode(responder=replies("OK", 1.0)),
        "!h2": SimNode(),
        "!v1": SimNode(), "!v2": SimNode(), "!v3": SimNode(),
    }
    async with rig(env, nodes, reply_timeout=2) as r:
        async with r.mesh_worker():
            handle = await r.start_rollcall()
            while not r.radio.texts_to("!h2"):
                await asyncio.sleep(0.05)
        # h1's reply and both reply timers land while no workflow worker runs
        await asyncio.sleep(3)
        async with r.mesh_worker():
            result = await handle.result()
    assert result.statuses == {"h1": m.OK, "h2": m.ESCALATED}


def test_roll_call_id_fits_the_help_box_limit():
    rc = m.new_roll_call_id(1798477004)
    assert int(rc, 36) == 1798477004
    assert rc.isalnum() and len(rc) <= 8
