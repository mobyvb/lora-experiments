import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from board import model as m
from board.app import create_app
from board.backend import ActionError
from board.model import load_roster
from board.stub import StubBackend
from board.temporal_backend import TemporalBackend

ROSTER = Path(__file__).resolve().parent.parent / "roster.example.csv"


@pytest.fixture
def client():
    return TestClient(create_app(StubBackend(), load_roster(ROSTER), "stub"))


def test_board_has_a_tile_with_a_word_per_household(client):
    tiles = client.get("/api/board").json()["tiles"]
    assert len(tiles) == 5
    assert all(t["word"] for t in tiles)
    assert tiles[4]["word"] == "BOX SILENT"


def test_health_lists_silent_and_low_battery_boxes(client):
    health = client.get("/api/board").json()["health"]
    assert [(p["name"], p["message"]) for p in health] == [
        ("R2-D2", "Battery 22%"),
        ("Lando Calrissian", "Not heard for 9 hours"),
    ]


def test_second_roll_call_is_refused(client):
    assert client.post("/api/rollcall", json={"drill": False}).status_code == 200
    again = client.post("/api/rollcall", json={"drill": False})
    assert again.status_code == 409
    assert again.json() == {"message": "A roll-call is already running."}


def test_mark_visited(client):
    assert client.post("/api/visited", json={"node": "!h3"}).status_code == 200
    tiles = client.get("/api/board").json()["tiles"]
    assert [t["node"] for t in tiles if t["visited"]] == ["!h3"]


def test_requests_are_sorted_and_old_done_ones_hidden():
    now = datetime.now(timezone.utc)
    backend = StubBackend()
    backend.requests = [
        m.HelpRequest(code, status, None, now - timedelta(minutes=age))
        for code, status, age in [
            ("done", m.COMPLETED, 30),
            ("gone", m.COMPLETED, 180),
            ("stal", m.STALE, 1),
            ("old-", m.PENDING, 20),
            ("new-", m.PENDING, 5),
            ("asgn", m.ASSIGNED, 2),
            ("none", m.UNASSIGNED, 600),
        ]
    ]
    client = TestClient(create_app(backend, load_roster(ROSTER), "stub"))
    codes = [r["code"] for r in client.get("/api/board").json()["requests"]]
    assert codes == ["none", "new-", "old-", "asgn", "stal", "done"]


def test_temporal_drill_is_refused_without_connecting(tmp_path):
    backend = TemporalBackend("localhost:1", "default", str(tmp_path / "state.json"))
    with pytest.raises(ActionError):
        asyncio.run(backend.start_roll_call(drill=True))
    assert backend._client is None


def test_reset_restores_the_starting_state(client):
    client.post("/api/visited", json={"node": "!h3"})
    assert client.post("/api/reset").json() == {"message": "Board reset."}
    tiles = client.get("/api/board").json()["tiles"]
    assert not any(t["visited"] for t in tiles)


def test_open_request_shows_on_the_requesters_card():
    from board.temporal_backend import apply_requests

    now = datetime.now(timezone.utc)
    snap = m.Snapshot(statuses={"!h1": m.HouseholdStatus("!h1", m.OK), "!h2": m.HouseholdStatus("!h2")})
    snap.requests = [
        m.HelpRequest("a", m.PENDING, None, now, node="!h1", kind="HELP", detail="water"),
        m.HelpRequest("b", m.COMPLETED, "v1", now, node="!h2", kind="HURT"),
    ]
    apply_requests(snap)
    assert (snap.statuses["!h1"].state, snap.statuses["!h1"].help) == (m.HELP, "Finding a volunteer: water")
    assert snap.statuses["!h2"].state == m.NONE
