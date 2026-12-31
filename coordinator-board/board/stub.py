from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from board import model as m
from board.backend import ActionError

ACTIVE_SECONDS = 60
NO_ANSWER_SECONDS = 40


@dataclass
class Script:
    """How one demo household behaves, in seconds after the start."""

    state: str
    press: int | None = None
    help_at: int | None = None
    battery: int = 90
    heard_ago: timedelta = timedelta(minutes=5)


# Matched to households by roster position.
SCRIPTS = [
    Script(m.OK, press=4, battery=92),
    Script(m.HELP, press=10, help_at=20, battery=85),
    Script(m.HURT, press=12, help_at=25, battery=66),
    Script(m.NO_ANSWER, battery=22, heard_ago=timedelta(minutes=40)),
    Script(m.SILENT, battery=60, heard_ago=timedelta(hours=9)),
]


class StubBackend:
    """In-memory demo backend that plays out a scripted roll-call."""

    def __init__(self) -> None:
        self._runs = 0
        now = datetime.now(timezone.utc)
        ago = lambda minutes: now - timedelta(minutes=minutes)
        self.requests = [
            m.HelpRequest("3f2a", m.PENDING, None, ago(3)),
            m.HelpRequest(
                "9c10", m.ASSIGNED, "v1", ago(18), volunteer_name="Ana", assigned_at=ago(16)
            ),
            m.HelpRequest("b7e4", m.UNASSIGNED, None, ago(50), closed_at=ago(48)),
        ]
        self._begin(now - timedelta(minutes=25), drill=False)

    def _begin(self, started: datetime, drill: bool) -> None:
        self._runs += 1
        self._started = started
        self._drill = drill
        self._visited: set[str] = set()
        self._cancelled = False

    def _running(self) -> bool:
        return self._elapsed() < ACTIVE_SECONDS and not self._cancelled

    def _elapsed(self) -> float:
        return (datetime.now(timezone.utc) - self._started).total_seconds()

    def _status(self, node: str, script: Script, elapsed: float) -> m.HouseholdStatus:
        status = m.HouseholdStatus(node, m.WAITING, visited=node in self._visited)
        if script.state == m.SILENT:
            status.state = m.SILENT
        elif script.state == m.NO_ANSWER:
            if elapsed >= NO_ANSWER_SECONDS:
                status.state = m.NO_ANSWER
        elif elapsed >= script.press:
            status.state = script.state
            status.last_press = self._started + timedelta(seconds=script.press)
        return status

    def _request(
        self, code: str, status: m.HouseholdStatus, script: Script, elapsed: float
    ) -> m.HelpRequest | None:
        if self._drill or status.state not in (m.HELP, m.HURT, m.NO_ANSWER):
            return None
        silent = status.state == m.NO_ANSWER
        at = status.last_press or self._started + timedelta(seconds=NO_ANSWER_SECONDS)
        request = m.HelpRequest(
            code, m.PENDING, None, at, node=status.node, kind=m.SILENT if silent else status.state
        )
        if script.help_at and elapsed >= script.help_at:
            request.status, request.volunteer, request.volunteer_name = m.ASSIGNED, "v1", "Ana"
            request.assigned_at = self._started + timedelta(seconds=script.help_at)
        return request

    async def snapshot(self, roster: list[m.Household]) -> m.Snapshot:
        """Return the scripted state for this moment."""
        now = datetime.now(timezone.utc)
        elapsed = self._elapsed()
        snap = m.Snapshot(
            roll_call=m.RollCall(
                active=elapsed < ACTIVE_SECONDS and not self._cancelled,
                roll_call_id=f"stub-{self._runs}",
                drill=self._drill,
                started_at=self._started,
            ),
            requests=list(self.requests),
        )
        for i, h in enumerate(roster):
            script = SCRIPTS[i % len(SCRIPTS)]
            status = snap.statuses[h.node] = self._status(h.node, script, elapsed)
            snap.health[h.node] = m.Health(h.node, now - script.heard_ago, script.battery)
            if request := self._request(f"a{i:03x}", status, script, elapsed):
                snap.requests.append(request)
        m.apply_requests(snap)
        return snap

    async def start_roll_call(self, drill: bool) -> str:
        """Restart the script."""
        if self._running():
            raise ActionError("A roll-call is already running.")
        self._begin(datetime.now(timezone.utc), drill)
        return "Drill started." if drill else "Roll-call started."

    async def cancel_roll_call(self) -> str:
        """Mark the scripted roll-call as stopped."""
        if not self._running():
            raise ActionError("No roll-call is running.")
        self._cancelled = True
        return "Roll-call cancelled."

    async def cancel_request(self, code: str) -> str:
        """Drop one of the fixed demo requests."""
        kept = [r for r in self.requests if r.code != code]
        if len(kept) == len(self.requests):
            raise ActionError("That request isn't open.")
        self.requests = kept
        return f"Request {code} cancelled."

    async def reset(self) -> str:
        """Back to the starting demo state."""
        self.__init__()
        return "Board reset."

    async def mark_visited(self, node: str) -> str:
        """Remember the visit until the next roll-call."""
        self._visited.add(node)
        return "Marked as visited."
