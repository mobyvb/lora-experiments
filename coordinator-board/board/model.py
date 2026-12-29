import csv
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


@dataclass
class Household:
    """One household from the roster."""

    node: str
    household_id: str
    name: str
    address: str
    people: str
    notes: str


@dataclass
class HouseholdStatus:
    """What the current roll-call knows about a household."""

    node: str
    state: str = NONE
    last_press: datetime | None = None
    help: str | None = None
    visited: bool = False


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
    """A help request made outside a roll-call."""

    code: str
    status: str
    volunteer: str | None
    started_at: datetime
    node: str | None = None
    kind: str | None = None
    detail: str = ""


@dataclass
class Snapshot:
    """Everything a backend knows right now."""

    roll_call: RollCall = field(default_factory=RollCall)
    statuses: dict[str, HouseholdStatus] = field(default_factory=dict)
    health: dict[str, Health] = field(default_factory=dict)
    notices: list[str] = field(default_factory=list)
    requests: list[HelpRequest] = field(default_factory=list)
    requests_known: bool = True


def load_roster(path: str | Path) -> list[Household]:
    """Read households from a CSV file, in file order."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [
            Household(
                node=row["node"],
                household_id=row.get("household_id") or row["node"],
                name=row["name"],
                address=row["address"],
                people=row["people"],
                notes=row["notes"],
            )
            for row in csv.DictReader(f)
        ]
