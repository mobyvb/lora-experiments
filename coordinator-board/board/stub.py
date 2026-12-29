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
        self.requests = [
            m.HelpRequest("3f2a", m.PENDING, None, now - timedelta(minutes=3)),
            m.HelpRequest("9c10", m.ASSIGNED, "v1", now - timedelta(minutes=18)),
            m.HelpRequest("b7e4", m.UNASSIGNED, None, now - timedelta(minutes=50)),
        ]
        self._begin(now - timedelta(minutes=25), drill=False)

    def _begin(self, started: datetime, drill: bool) -> None:
        self._runs += 1
        self._started = started
        self._drill = drill
        self._visited: set[str] = set()

    def _elapsed(self) -> float:
        return (datetime.now(timezone.utc) - self._started).total_seconds()

    def _status(self, node: str, script: Script, elapsed: float) -> m.HouseholdStatus:
        status = m.HouseholdStatus(node, m.WAITING, visited=node in self._visited)
        if script.state == m.SILENT:
            status.state = m.SILENT
        elif script.state == m.NO_ANSWER:
            if elapsed >= NO_ANSWER_SECONDS:
                status.state = m.NO_ANSWER
                if not self._drill:
                    status.help = "Volunteer asked to check"
        elif elapsed >= script.press:
            status.state = script.state
            status.last_press = self._started + timedelta(seconds=script.press)
            if not self._drill and script.help_at and elapsed >= script.help_at:
                status.help = "Help coming: Ana"
        return status

    async def snapshot(self, roster: list[m.Household]) -> m.Snapshot:
        """Return the scripted state for this moment."""
        now = datetime.now(timezone.utc)
        elapsed = self._elapsed()
        snap = m.Snapshot(
            roll_call=m.RollCall(
                active=elapsed < ACTIVE_SECONDS,
                roll_call_id=f"stub-{self._runs}",
                drill=self._drill,
                started_at=self._started,
            ),
            requests=list(self.requests),
        )
        for i, h in enumerate(roster):
            script = SCRIPTS[i % len(SCRIPTS)]
            snap.statuses[h.node] = self._status(h.node, script, elapsed)
            snap.health[h.node] = m.Health(h.node, now - script.heard_ago, script.battery)
        return snap

    async def start_roll_call(self, drill: bool) -> str:
        """Restart the script."""
        if self._elapsed() < ACTIVE_SECONDS:
            raise ActionError("A roll-call is already running.")
        self._begin(datetime.now(timezone.utc), drill)
        return "Drill started." if drill else "Roll-call started."

    async def reset(self) -> str:
        """Back to the starting demo state."""
        self.__init__()
        return "Board reset."

    async def mark_visited(self, node: str) -> str:
        """Remember the visit until the next roll-call."""
        self._visited.add(node)
        return "Marked as visited."
