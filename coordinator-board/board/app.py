import logging
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from board import model as m
from board.backend import ActionError, Backend

SILENT_AFTER = timedelta(hours=6)
LOW_BATTERY = 30
DONE_VISIBLE = timedelta(hours=2)

# Display words, most urgent first.
WORDS = {
    m.HURT: "INJURED",
    m.HELP: "NEEDS HELP",
    m.NO_ANSWER: "NO ANSWER",
    m.SILENT: "RADIO SILENT",
    m.WAITING: "NO ANSWER YET",
    m.OK: "OK",
    m.NONE: "NOT HEARD FROM",
}

# Also the display order.
REQUEST_WORDS = {
    m.UNASSIGNED: "NO VOLUNTEER FOUND",
    m.UNKNOWN: "STATUS UNKNOWN",
    m.PENDING: "FINDING A VOLUNTEER",
    m.ASSIGNED: "HELP COMING",
    m.STALE: "NOT CLOSED",
    m.COMPLETED: "DONE",
}

INDEX = Path(__file__).parent / "static" / "index.html"

log = logging.getLogger(__name__)


class RollCallRequest(BaseModel):
    """Body of POST /api/rollcall."""

    drill: bool


class CancelRequest(BaseModel):
    """Body of POST /api/cancel-request."""

    code: str


class VisitedRequest(BaseModel):
    """Body of POST /api/visited."""

    node: str


def _is_silent(health: m.Health | None, now: datetime) -> bool:
    return bool(health and health.last_heard and now - health.last_heard > SILENT_AFTER)


def build_requests(requests: list[m.HelpRequest], now: datetime) -> list[dict]:
    """Order help requests by urgency then newest, dropping old finished ones."""
    order = list(REQUEST_WORDS)
    shown = [
        r
        for r in requests
        if r.status != m.COMPLETED or now - (r.closed_at or r.started_at) <= DONE_VISIBLE
    ]
    shown.sort(key=lambda r: r.started_at, reverse=True)
    shown.sort(key=lambda r: order.index(r.status if r.status in REQUEST_WORDS else m.UNKNOWN))
    result = []
    for r in shown:
        status = r.status if r.status in REQUEST_WORDS else m.UNKNOWN
        times = {
            k: v.isoformat() if v else None
            for k, v in (
                ("started_at", r.started_at),
                ("assigned_at", r.assigned_at),
                ("closed_at", r.closed_at),
            )
        }
        result.append(asdict(r) | times | {"status": status, "word": REQUEST_WORDS[status]})
    return result


def build_board(roster: list[m.Household], snap: m.Snapshot, now: datetime) -> dict:
    """Turn a snapshot into the JSON the page renders."""
    tiles, problems = [], []
    requests = build_requests(snap.requests, now)
    listed = {r["code"] for r in requests}
    for h in roster:
        status = snap.statuses.get(h.node) or m.HouseholdStatus(h.node)
        health = snap.health.get(h.node)
        state = status.state
        if _is_silent(health, now):
            hours = int((now - health.last_heard).total_seconds() // 3600)
            problems.append(
                {"kind": "silent", "name": h.name, "message": f"Not heard for {hours} hours"}
            )
            if state not in (m.OK, m.HELP, m.HURT):
                state = m.SILENT
        if health and health.battery is not None and health.battery < LOW_BATTERY:
            problems.append(
                {"kind": "battery", "name": h.name, "message": f"Battery {health.battery}%"}
            )
        tiles.append(
            {
                "node": h.node,
                "name": h.name,
                "address": h.address,
                "people": h.people,
                "notes": h.notes,
                "radio": h.radio,
                "can_assist": h.can_assist,
                "state": state,
                "word": WORDS[state],
                "last_press": status.last_press.isoformat() if status.last_press else None,
                "help": status.help,
                "visited": status.visited,
                "request": status.request if status.request in listed else None,
            }
        )
    counts = Counter(t["state"] for t in tiles)
    started = snap.roll_call.started_at
    return {
        "updated_at": now.isoformat(),
        "roll_call": asdict(snap.roll_call)
        | {"started_at": started.isoformat() if started else None},
        "tiles": tiles,
        "counts": [
            {"state": s, "word": w, "count": counts[s]} for s, w in WORDS.items() if counts[s]
        ],
        "health": problems,
        "health_known": bool(snap.health),
        "notices": snap.notices,
        "requests": requests,
        "requests_known": snap.requests_known,
    }


def _message(text: str, status: int = 200) -> JSONResponse:
    return JSONResponse({"message": text}, status_code=status)


def _unreachable() -> JSONResponse:
    log.exception("backend unreachable")
    return _message("Can't reach the gateway", 503)


def create_app(backend: Backend, roster: m.RosterFile, backend_name: str) -> FastAPI:
    """Build the web app around a backend."""
    app = FastAPI(title="Coordinator board")

    async def act(action) -> JSONResponse:
        try:
            return _message(await action)
        except ActionError as e:
            return _message(str(e), 409)
        except Exception:
            return _unreachable()

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(INDEX)

    @app.get("/api/board")
    async def board():
        households = roster.households()
        try:
            snap = await backend.snapshot(households)
        except Exception:
            return _unreachable()
        if roster.stale:
            snap.notices.append("Couldn't read the roster file; showing the last good one.")
        now = datetime.now(timezone.utc)
        return build_board(households, snap, now) | {"backend": backend_name}

    @app.post("/api/rollcall")
    async def rollcall(req: RollCallRequest):
        return await act(backend.start_roll_call(req.drill))

    @app.post("/api/cancel-rollcall")
    async def cancel_rollcall():
        return await act(backend.cancel_roll_call())

    @app.post("/api/cancel-request")
    async def cancel_request(req: CancelRequest):
        return await act(backend.cancel_request(req.code))

    @app.post("/api/reset")
    async def reset():
        return await act(backend.reset())

    @app.post("/api/visited")
    async def visited(req: VisitedRequest):
        if req.node not in {h.node for h in roster.households()}:
            return _message("That household isn't on the list.", 404)
        return await act(backend.mark_visited(req.node))

    return app
