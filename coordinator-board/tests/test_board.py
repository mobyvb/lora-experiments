from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from board import model as m
from board.app import create_app
from board.model import RosterFile
from board.stub import StubBackend

ROSTER = Path(__file__).resolve().parent.parent / "roster.example.csv"


@pytest.fixture
def client():
    return TestClient(create_app(StubBackend(), RosterFile(ROSTER), "stub"))


def test_board_has_a_tile_with_a_word_per_household(client):
    tiles = client.get("/api/board").json()["tiles"]
    assert len(tiles) == 4
    assert all(t["word"] for t in tiles)
    assert tiles[3]["word"] == "NO ANSWER"


def test_health_lists_silent_and_low_battery_radios(tmp_path):
    # The stub's silent script is the fifth, one more than the sample crew.
    path = tmp_path / "roster.csv"
    path.write_text(ROSTER.read_text() + "!h5,household,box,Oak St 5,,,,,,\n")
    client = TestClient(create_app(StubBackend(), RosterFile(path), "stub"))
    assert client.get("/api/board").json()["tiles"][4]["word"] == "RADIO SILENT"
    health = client.get("/api/board").json()["health"]
    assert [(p["name"], p["message"]) for p in health] == [
        ("Chewbacca", "Battery 22%"),
        ("Oak St 5", "Not heard for 9 hours"),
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
    client = TestClient(create_app(backend, RosterFile(ROSTER), "stub"))
    client.post("/api/rollcall", json={"drill": True})  # a drill adds no requests of its own
    codes = [r["code"] for r in client.get("/api/board").json()["requests"]]
    assert codes == ["none", "new-", "old-", "asgn", "stal", "done"]


def test_reset_restores_the_starting_state(client):
    client.post("/api/visited", json={"node": "!h3"})
    assert client.post("/api/reset").json() == {"message": "Board reset."}
    tiles = client.get("/api/board").json()["tiles"]
    assert not any(t["visited"] for t in tiles)


def test_open_request_shows_on_the_requesters_card():
    now = datetime.now(timezone.utc)
    snap = m.Snapshot(
        statuses={
            "!h1": m.HouseholdStatus("!h1", m.OK),
            "!h2": m.HouseholdStatus("!h2"),
            "!h3": m.HouseholdStatus("!h3", m.NO_ANSWER),
        }
    )
    snap.requests = [
        m.HelpRequest("a", m.PENDING, None, now, node="!h1", kind="HELP", detail="water"),
        m.HelpRequest("b", m.COMPLETED, "v1", now, node="!h2", kind="HURT"),
        m.HelpRequest("c", m.ASSIGNED, "v1", now, node="!h3", kind="SILENT", volunteer_name="Ana"),
    ]
    m.apply_requests(snap)
    first, second, third = (snap.statuses[n] for n in ("!h1", "!h2", "!h3"))
    assert (first.state, first.help, first.request) == (m.HELP, "Finding a volunteer: water", "a")
    assert (second.state, second.request) == (m.NONE, None)
    assert (third.state, third.help, third.request) == (m.NO_ANSWER, "Help coming from Ana", "c")


def test_stub_tiles_link_to_listed_requests(client):
    board = client.get("/api/board").json()
    linked = {t["request"] for t in board["tiles"]} - {None}
    assert len(linked) == 3
    assert linked <= {r["code"] for r in board["requests"]}


def test_stub_drill_ends_in_no_answer_without_requests():
    backend = StubBackend()
    backend._begin(datetime.now(timezone.utc) - timedelta(minutes=5), drill=True)
    client = TestClient(create_app(backend, RosterFile(ROSTER), "stub"))
    board = client.get("/api/board").json()
    assert board["tiles"][3]["state"] == m.NO_ANSWER
    assert not any(t["request"] or t["help"] for t in board["tiles"])


HEADER = "node,role,device,household,address,people,notes,lat,lon\n"


def test_roster_keeps_only_households(tmp_path):
    path = tmp_path / "roster.csv"
    path.write_text(
        HEADER
        + "!a,household;volunteer,box,Ng,1 Elm,Kim,,0,0\n"
        + "!b,volunteer;coordinator,cardputer,,,Ana,,0,0\n"
        + "!c,Household,box,,2 Elm,Lee,,,\n"
    )
    assert [(h.node, h.name) for h in m.load_roster(path)] == [("!a", "Ng"), ("!c", "Lee")]


def test_roster_reloads_on_change_and_keeps_the_last_good_one(tmp_path):
    path = tmp_path / "roster.csv"
    path.write_text(HEADER + "!a,household,box,Ng,,,,,\n")
    roster = RosterFile(path)
    client = TestClient(create_app(StubBackend(), roster, "stub"))
    path.write_text(HEADER + "!a,household,box,Ng,,,,,\n!b,household,box,Diaz,,,,,\n")
    assert [t["name"] for t in client.get("/api/board").json()["tiles"]] == ["Ng", "Diaz"]
    path.write_text("")
    board = client.get("/api/board").json()
    assert len(board["tiles"]) == 2
    assert any("roster" in n for n in board["notices"])


def test_roster_radio_name_reaches_the_tile(tmp_path):
    path = tmp_path / "roster.csv"
    path.write_text("node,role,household,radio\n!a,household;volunteer,Han,cp-1\n!b,household,Leia,\n")
    houses = m.load_roster(path)
    assert [h.radio for h in houses] == ["cp-1", ""]
    assert [h.can_assist for h in houses] == [True, False]


def test_cancel_roll_call_stops_a_running_drill(client):
    assert client.post("/api/cancel-rollcall").status_code == 409
    client.post("/api/rollcall", json={"drill": True})
    assert client.get("/api/board").json()["roll_call"]["active"]
    assert client.post("/api/cancel-rollcall").json() == {"message": "Roll-call cancelled."}
    assert not client.get("/api/board").json()["roll_call"]["active"]


def test_cancel_request_removes_it_from_the_board(client):
    assert client.post("/api/cancel-request", json={"code": "3f2a"}).status_code == 200
    codes = [r["code"] for r in client.get("/api/board").json()["requests"]]
    assert "3f2a" not in codes
    assert client.post("/api/cancel-request", json={"code": "3f2a"}).status_code == 409
