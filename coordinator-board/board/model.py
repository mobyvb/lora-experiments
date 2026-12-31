import csv
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

OK = "OK"
HELP = "HELP"
HURT = "HURT"
WAITING = "WAITING"
NO_ANSWER = "NO_ANSWER"
SILENT = "SILENT"
NONE = "NONE"

# Help request statuses, as the dispatch workflow reports them.
PENDING = "PENDING"
ASSIGNED = "ASSIGNED"
UNASSIGNED = "UNASSIGNED"
COMPLETED = "COMPLETED"
STALE = "STALE"
UNKNOWN = "UNKNOWN"

# Help line on a tile for each open request status.
REQUEST_LINES = {
    PENDING: "Finding a volunteer",
    UNASSIGNED: "No volunteer found",
    ASSIGNED: "Volunteer on the way",
    STALE: "Volunteer on the way",
}

log = logging.getLogger(__name__)


@dataclass
class Household:
    """One household from the roster."""

    node: str
    name: str
    address: str
    people: str
    notes: str
    radio: str = ""  # short name of the radio, e.g. cp-1
    can_assist: bool = False  # also holds the volunteer role


@dataclass
class HouseholdStatus:
    """What the current roll-call knows about a household."""

    node: str
    state: str = NONE
    last_press: datetime | None = None
    help: str | None = None
    visited: bool = False
    request: str | None = None


@dataclass
class Health:
    """Radio box health."""

    node: str
    last_heard: datetime | None = None
    battery: int | None = None


@dataclass
class RollCall:
    """The running or most recent roll-call."""

    active: bool = False
    roll_call_id: str | None = None
    drill: bool = False
    started_at: datetime | None = None


@dataclass
class HelpRequest:
    """A help request, from a roll-call or outside one."""

    code: str
    status: str
    volunteer: str | None
    started_at: datetime
    node: str | None = None
    kind: str | None = None
    detail: str = ""
    volunteer_name: str | None = None
    assigned_at: datetime | None = None
    closed_at: datetime | None = None


@dataclass
class Snapshot:
    """Everything a backend knows right now."""

    roll_call: RollCall = field(default_factory=RollCall)
    statuses: dict[str, HouseholdStatus] = field(default_factory=dict)
    health: dict[str, Health] = field(default_factory=dict)
    notices: list[str] = field(default_factory=list)
    requests: list[HelpRequest] = field(default_factory=list)
    requests_known: bool = True


def apply_requests(snap: Snapshot) -> None:
    """Show open help requests on the requester's card, whatever the roll-call says."""
    # Oldest first, so the newest request wins.
    for r in sorted(snap.requests, key=lambda r: r.started_at):
        status = snap.statuses.get(r.node or "")
        line = REQUEST_LINES.get(r.status)
        if status is None or line is None:
            continue
        # A silent household asked for nothing, so its state stays.
        if r.kind != SILENT and status.state != HURT:
            status.state = HURT if r.kind == HURT else HELP
        if r.status in (ASSIGNED, STALE) and r.volunteer_name:
            line = f"Help coming from {r.volunteer_name}"
        status.help = f"{line}: {r.detail}" if r.detail else line
        status.request = r.code


def load_roster(path: str | Path) -> list[Household]:
    """Read the nodes with the household role from the roster CSV, in file order."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not {"node", "role"} <= set(reader.fieldnames or []):
            raise ValueError(f"{path}: the roster needs node and role columns")
        households = []
        for row in reader:
            row = {k: (v or "").strip() for k, v in row.items() if k}
            node = row["node"]
            roles = set(re.split(r"[;+|\s]+", row["role"].lower()))
            if not node or "household" not in roles:
                continue
            households.append(
                Household(
                    node=node,
                    name=row.get("household") or row.get("people") or node,
                    address=row.get("address", ""),
                    people=row.get("people", ""),
                    notes=row.get("notes", ""),
                    radio=row.get("radio", ""),
                    can_assist="volunteer" in roles,
                )
            )
        return households


class RosterFile:
    """The roster on disk, read again whenever the file changes."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._stamp = self._stat()
        self._households = load_roster(self._path)
        self.stale = False

    def _stat(self) -> tuple[int, int]:
        info = os.stat(self._path)
        return info.st_mtime_ns, info.st_size

    def households(self) -> list[Household]:
        """Return the current households, or the last good ones if the file is unreadable."""
        try:
            stamp = self._stat()
            if stamp != self._stamp:
                self._households = load_roster(self._path)
                self._stamp = stamp
            self.stale = False
        except (OSError, ValueError, csv.Error):
            log.warning("could not reload %s", self._path, exc_info=True)
            self.stale = True
        return self._households
