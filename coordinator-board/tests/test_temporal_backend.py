import asyncio
from datetime import datetime, timezone

from temporalio.client import WorkflowExecutionStatus
from temporalio.service import RPCError, RPCStatusCode

from board import model as m
from board.temporal_backend import TemporalBackend

HOUSEHOLDS = [m.Household(n, n, "", "", "") for n in ("!a", "!b", "!c")]
STARTED = datetime(2026, 1, 1, tzinfo=timezone.utc)


class FakeDescription:
    status = WorkflowExecutionStatus.RUNNING
    run_id = "run"
    start_time = STARTED


class FakeHandle:
    terminated: list = []

    def __init__(self, queries):
        self.queries = queries

    async def describe(self, **kwargs):
        return FakeDescription()

    async def terminate(self, reason=None, **kwargs):
        self.terminated.append(reason)

    async def query(self, name, **kwargs):
        result = self.queries[name]
        if isinstance(result, Exception):
            raise result
        return result


class FakeClient:
    def __init__(self, queries=None):
        self.queries = queries or {}
        self.started = []

    def get_workflow_handle(self, workflow_id, run_id=None):
        return FakeHandle(self.queries)

    async def list_workflows(self, *args, **kwargs):
        for run in ():
            yield run

    async def start_workflow(self, workflow, arg, **kwargs):
        self.started.append((arg, kwargs))


def make(tmp_path, client):
    backend = TemporalBackend("localhost:1", "default", str(tmp_path / "state.json"))
    backend._client = client
    return backend


def entry(status, request="", at=""):
    return {"status": status, "last_press_code": "", "last_press_at": at, "request": request}


def test_households_query_maps_to_statuses(tmp_path):
    households = {
        "!a": entry("HELP", "00ab", "2026-01-01T00:01:00+00:00"),
        "!b": entry("NO_ANSWER"),
    }
    client = FakeClient({"households": households, "details": {"!a": "water"}, "boxes": {}})
    snap = asyncio.run(make(tmp_path, client).snapshot(HOUSEHOLDS))
    a, b, c = (snap.statuses[n] for n in ("!a", "!b", "!c"))
    assert (a.state, a.request, a.help) == (m.HELP, "00ab", "Volunteer told: water")
    assert a.last_press == datetime(2026, 1, 1, 0, 1, tzinfo=timezone.utc)
    assert (b.state, b.request, b.help, b.last_press) == (m.NO_ANSWER, None, None, None)
    assert c.state == m.NONE


def test_boxes_query_maps_epoch_seconds_to_datetimes(tmp_path):
    boxes = {"!a": {"last_heard": STARTED.timestamp(), "battery": 20}, "!b": {}}
    client = FakeClient({"households": {}, "details": {}, "boxes": boxes})
    snap = asyncio.run(make(tmp_path, client).snapshot(HOUSEHOLDS))
    assert snap.health["!a"] == m.Health("!a", STARTED, 20)
    assert snap.health["!b"] == m.Health("!b")


def test_missing_box_health_workflow_is_not_a_problem(tmp_path):
    missing = RPCError("not found", RPCStatusCode.NOT_FOUND, b"")
    client = FakeClient({"households": {}, "details": {}, "boxes": missing})
    snap = asyncio.run(make(tmp_path, client).snapshot(HOUSEHOLDS))
    assert snap.health == {} and snap.notices == []


def test_drill_is_set_on_the_roll_call_input(tmp_path):
    client = FakeClient()
    backend = make(tmp_path, client)
    asyncio.run(backend.start_roll_call(drill=True))
    asyncio.run(backend.start_roll_call(drill=False))
    (drill, drill_opts), (real, _) = client.started
    assert drill["drill"] is True
    assert "memo" not in drill_opts
    assert "drill" not in real


def test_drill_label_comes_from_the_drill_query(tmp_path):
    client = FakeClient({"households": {}, "details": {}, "boxes": {}, "drill": True})
    snap = asyncio.run(make(tmp_path, client).snapshot(HOUSEHOLDS))
    assert snap.roll_call.drill is True


class FakePoller:
    def __init__(self, age):
        from google.protobuf.timestamp_pb2 import Timestamp

        self.last_access_time = Timestamp()
        self.last_access_time.FromDatetime(datetime.now(timezone.utc) - age)


class FakeService:
    def __init__(self, pollers):
        self.pollers = pollers

    async def describe_task_queue(self, request, **kwargs):
        from types import SimpleNamespace

        assert request.task_queue.name == "radio-gw1"
        return SimpleNamespace(pollers=self.pollers)


def radio_notices(tmp_path, pollers):
    from datetime import timedelta

    client = FakeClient({"households": {}, "boxes": {}})
    client.workflow_service = FakeService([FakePoller(timedelta(seconds=s)) for s in pollers])
    return asyncio.run(make(tmp_path, client).snapshot(HOUSEHOLDS)).notices


def test_radio_notice_when_nothing_polls_the_radio_queue(tmp_path):
    assert any("radio" in n for n in radio_notices(tmp_path, []))
    assert any("radio" in n for n in radio_notices(tmp_path, [600]))


def test_no_radio_notice_while_the_bridge_polls(tmp_path):
    assert not any("radio" in n for n in radio_notices(tmp_path, [10]))


def test_reset_forgets_what_was_heard_before_it(tmp_path):
    boxes = {"!a": {"last_heard": STARTED.timestamp(), "battery": 20}}
    client = FakeClient({"households": {}, "details": {}, "boxes": boxes})
    backend = make(tmp_path, client)
    backend._reset_path.write_text(datetime(2026, 2, 1, tzinfo=timezone.utc).isoformat())
    assert asyncio.run(backend.snapshot(HOUSEHOLDS)).health == {}


def test_cancel_roll_call_terminates_the_active_roll_call(tmp_path):
    FakeHandle.terminated = []
    message = asyncio.run(make(tmp_path, FakeClient()).cancel_roll_call())
    assert message == "Roll-call cancelled." and FakeHandle.terminated == ["Cancelled from the board"]


def test_cancel_request_rejects_odd_codes(tmp_path):
    from board.backend import ActionError

    for code in ("", "a b", "x' OR 1=1"):
        try:
            asyncio.run(make(tmp_path, FakeClient()).cancel_request(code))
        except ActionError:
            continue
        raise AssertionError(code)
