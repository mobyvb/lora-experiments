import asyncio
import random

from meshflows import models as m
from meshflows.simulator import SimNode, replies, volunteer
from meshflows.health import record_heard
from meshflows.workflows import (
    BoxHealthWorkflow, DispatchRequestWorkflow, HouseholdCheckWorkflow, RollCallWorkflow,
)

from conftest import rig

QUIET = {"!coord": SimNode(), "!res1": SimNode()}


ROSTER_H2 = m.Household("h2", "Two", "!h2", 0.0, 0.0)


async def run_dispatch(r, packet_id=None, **kw):
    packet_id = packet_id or random.randrange(1 << 16)
    outcome = await r.route(
        "!res1", "NEED water", packet_id, lat=0.0, lon=0.0, **kw
    )
    handle = r.client.get_workflow_handle(
        f"req-{packet_id & 0xFFFF:04x}", result_type=m.DispatchResult
    )
    return outcome, handle


def result_code(r):
    return m_code(r.rc_id, "!h2")


def m_code(rc, node):
    from meshflows.workflows import roll_call_request_code
    return roll_call_request_code(rc, node)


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
    assert len(r.radio.texts_to("!h2")) == 2  # pings only; a silent node hears nothing else
    assert r.radio.texts_to("!v1")[0].endswith("Two: no answer to roll call. Reply Y or N")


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
    assert len(r.radio.texts_to("!v1")) == 2  # the offer, then the assignment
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
    assert ok == "recorded"  # an OK with no roll-call only updates box health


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


async def test_roll_call_help_hands_off_to_a_dispatch_request(env):
    nodes = {
        **QUIET,
        "!h1": SimNode(responder=replies("HELP water")),
        "!h2": SimNode(responder=replies("OK")),
        "!v1": SimNode(responder=volunteer(True, delay=0.2, done_after=0.2)),
        "!v2": SimNode(), "!v3": SimNode(),
    }
    async with rig(env, nodes) as r:
        async with r.mesh_worker():
            handle = await r.start_rollcall()
            result = await handle.result()
            code = m_code(r.rc_id, "!h1")
            households = await handle.query(RollCallWorkflow.households)
            req = r.client.get_workflow_handle(f"req-{code}", result_type=m.DispatchResult)
            dispatch = await req.result()
            status = await req.query(DispatchRequestWorkflow.status)
    assert result.statuses == {"h1": m.HELP, "h2": m.OK}
    assert households["!h1"]["status"] == m.HELP
    assert households["!h1"]["request"] == code
    assert households["!h1"]["last_press_code"] == m.HELP
    assert households["!h1"]["last_press_at"]
    assert households["!h2"]["request"] == ""
    assert dispatch.status == m.COMPLETED and dispatch.volunteer_id == "v1"
    assert (status["volunteer_name"], status["node"]) == ("Ana", "!h1")
    assert status["assigned_at"] and status["closed_at"]
    assert "One: HELP water" in r.radio.texts_to("!v1")[0]


async def test_drill_records_answers_and_pages_nobody(env):
    nodes = {
        **QUIET,
        "!h1": SimNode(responder=replies("HELP water")),
        "!h2": SimNode(),
        "!v1": SimNode(), "!v2": SimNode(), "!v3": SimNode(),
    }
    async with rig(env, nodes) as r:
        async with r.mesh_worker():
            handle = await r.start_rollcall(drill=True)
            result = await handle.result()
    assert result.statuses == {"h1": m.HELP, "h2": m.NO_ANSWER}
    assert r.radio.texts_to("!h1")[0] == f"RCD {r.rc_id}"  # h1 is a box
    assert r.radio.texts_to("!h2")[0].startswith("Drill roll call")
    for v in ("!v1", "!v2", "!v3"):
        assert r.radio.texts_to(v) == []
    assert r.radio.texts_to("!coord") == ["Drill done: 1 HELP, 1 NO_ANSWER"]


async def test_box_gets_rc_line_in_a_real_roll_call(env):
    nodes = {**QUIET, "!h1": SimNode(responder=replies("OK")), "!h2": SimNode(responder=replies("OK")),
             "!v1": SimNode(), "!v2": SimNode(), "!v3": SimNode()}
    async with rig(env, nodes) as r:
        async with r.mesh_worker():
            await (await r.start_rollcall()).result()
    assert r.radio.texts_to("!h1") == [f"RC {r.rc_id}"]


async def test_box_health_keeps_presses_and_never_clears_an_alert(env):
    nodes = {**QUIET, "!h1": SimNode(), "!v1": SimNode(), "!v2": SimNode(), "!v3": SimNode()}
    async with rig(env, nodes) as r:
        async with r.mesh_worker():
            await r.route("!h1", "HURT", 11, lat=0.0, lon=0.0)
            await r.route("!h1", "OK", 12)
            await r.route("!h1", "OK", 12)  # resend
            await r.route("!h1", "BOOT 3", 13)
            health = r.client.get_workflow_handle(r.health_id)
            boxes = {}
            while "last_boot" not in boxes.get("!h1", {}):
                await asyncio.sleep(0.1)
                boxes = await health.query(BoxHealthWorkflow.boxes)
    box = boxes["!h1"]
    assert (box["last_press_code"], box["last_alert_code"]) == (m.OK, m.HURT)
    assert box["last_packet"] == 12


async def test_box_health_sweep_texts_the_technical_contact(env):
    nodes = {**QUIET, "!tech": SimNode(), "!v1": SimNode(), "!v2": SimNode(), "!v3": SimNode()}
    async with rig(env, nodes) as r:
        async with r.mesh_worker():
            await r.client.start_workflow(
                BoxHealthWorkflow.run,
                m.BoxHealthInput(r.tuning, sweep_interval=1, battery_below=30),
                id=r.health_id,
                task_queue=r.mesh_queue,
            )
            await record_heard(r.client, "!h1", battery=22, tuning=r.tuning,
                               mesh_queue=r.mesh_queue, health_id=r.health_id)
            while not r.radio.texts_to("!tech"):
                await asyncio.sleep(0.1)
            health = r.client.get_workflow_handle(r.health_id)
            boxes = await health.query(BoxHealthWorkflow.boxes)  # state survives continue-as-new
            await health.terminate("test done")
    assert r.radio.texts_to("!tech")[0] == "Box check: One battery 22%"
    assert boxes["!h1"]["battery"] == 22


async def test_hurt_after_ok_in_a_roll_call_still_starts_a_request(env):
    nodes = {
        **QUIET,
        "!h1": SimNode(responder=replies("OK")),
        "!h2": SimNode(responder=replies("OK", 3)),
        "!v1": SimNode(responder=volunteer(True, done_after=0.2)), "!v2": SimNode(), "!v3": SimNode(),
    }
    async with rig(env, nodes, reply_timeout=5) as r:
        async with r.mesh_worker():
            handle = await r.start_rollcall()
            while not r.radio.texts_to("!h1"):
                await asyncio.sleep(0.05)
            await asyncio.sleep(0.5)  # h1's check has closed as OK
            await r.route("!h1", "HURT", 77)
            result = await handle.result()
            code = m_code(r.rc_id, "!h1")
            dispatch = await r.client.get_workflow_handle(
                f"req-{code}", result_type=m.DispatchResult
            ).result()
            households = await handle.query(RollCallWorkflow.households)
            drill = await handle.query(RollCallWorkflow.drill)
    assert result.statuses["h1"] == m.HURT
    assert households["!h1"]["request"] == code and drill is False
    assert dispatch.volunteer_id == "v1"


async def test_repeated_alert_after_ok_does_not_fail_the_roll_call(env):
    nodes = {
        **QUIET,
        "!h1": SimNode(responder=replies("OK")),
        "!h2": SimNode(responder=replies("OK", 3)),
        "!v1": SimNode(responder=volunteer(True, done_after=0.2)), "!v2": SimNode(), "!v3": SimNode(),
    }
    async with rig(env, nodes, reply_timeout=5) as r:
        async with r.mesh_worker():
            handle = await r.start_rollcall()
            while not r.radio.texts_to("!h1"):
                await asyncio.sleep(0.05)
            await asyncio.sleep(0.5)
            await r.route("!h1", "HELP", 81)
            await r.route("!h1", "HELP", 82)  # a box resend carries a new packet id
            result = await handle.result()
    assert result.statuses["h1"] == m.HELP


def test_non_code_text_is_not_parsed():
    from meshflows.router import parse

    for text in ["\x00", "", "  ", "\x00 OK", "hello", "\ufffd"]:
        assert parse(text) is None


async def offers_out(r, node, count):
    query = f"ExecutionStatus = 'Running' AND TaskQueue = '{r.mesh_queue}' AND MeshOfferNode = '{node}'"
    for _ in range(100):
        if (await r.client.count_workflows(query)).count >= count:
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"no {count} offers out to {node}")


async def test_bare_replies_without_an_open_request_are_ignored(env):
    async with rig(env, {**QUIET, "!v1": SimNode()}) as r:
        async with r.mesh_worker():
            assert await r.route("!v1", "Y", 1) == "ignored"
            assert await r.route("!v1", "N", 2) == "ignored"
            assert await r.route("!v1", "DONE", 3) == "ignored"


async def test_bare_replies_with_several_open_requests_ask_for_a_code(env):
    nodes = {**QUIET, "!v1": SimNode(), "!v2": SimNode(), "!v3": SimNode()}
    async with rig(env, nodes, offer_timeout=30) as r:
        async with r.mesh_worker():
            _, first = await run_dispatch(r, 0x1111)
            _, second = await run_dispatch(r, 0x2222)
            await offers_out(r, "!v1", 2)
            assert await r.route("!v1", "Y", 10) == "ambiguous"
            for _ in range(100):
                if any("Several open requests" in t for t in r.radio.texts_to("!v1")):
                    break
                await asyncio.sleep(0.05)
            notice = [t for t in r.radio.texts_to("!v1") if "Several" in t][0]
            assert notice == "Several open requests. Reply Y <code>: 1111, 2222"
            assert await r.route("!v1", "Y 1111", 11) == "signaled"
            await asyncio.sleep(0.5)
            assert (await first.query(DispatchRequestWorkflow.status))["volunteer"] == "v1"
            assert await r.route("!v1", "Y", 12) == "signaled"  # only 2222 is still waiting
            await asyncio.sleep(0.5)
            assert (await second.query(DispatchRequestWorkflow.status))["volunteer"] == "v1"
            assert await r.route("!v1", "DONE", 13) == "ambiguous"
            assert await r.route("!v1", "DONE 1111", 14) == "signaled"
            assert (await first.result()).status == m.COMPLETED
            await asyncio.sleep(0.5)
            assert await r.route("!v1", "DONE", 15) == "signaled"
            assert (await second.result()).status == m.COMPLETED


async def test_reply_during_a_slow_ping_is_acted_on_at_once(env):
    nodes = {**QUIET, "!h2": SimNode(ack_delay=3)}  # the ping's radio ack is slow
    async with rig(env, nodes, reply_timeout=30) as r:
        async with r.mesh_worker():
            handle = await r.client.start_workflow(
                HouseholdCheckWorkflow.run,
                m.HouseholdInput(ROSTER_H2, r.tuning, r.rc_id),
                id=f"check-{r.rc_id}", task_queue=r.mesh_queue,
            )
            await asyncio.sleep(0.5)
            await handle.signal(HouseholdCheckWorkflow.reply, m.Msg("!h2", 1, m.OK))
            result = await asyncio.wait_for(handle.result(), 2)
    assert result.status == m.OK and result.pings == 1


async def test_answer_during_a_slow_offer_is_acted_on_at_once(env):
    nodes = {**QUIET, "!v1": SimNode(ack_delay=3), "!v2": SimNode(), "!v3": SimNode()}
    async with rig(env, nodes, offer_timeout=30) as r:
        async with r.mesh_worker():
            _, handle = await run_dispatch(r)
            await offers_out(r, "!v1", 1)
            await asyncio.sleep(0.3)
            assert await r.route("!v1", "Y", 5) == "signaled"
            for _ in range(30):
                status = await handle.query(DispatchRequestWorkflow.status)
                if status["volunteer"]:
                    break
                await asyncio.sleep(0.05)
    assert status["volunteer"] == "v1"
