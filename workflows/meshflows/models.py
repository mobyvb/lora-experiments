import string
import time
from dataclasses import dataclass, field

MESH_QUEUE = "mesh-workflows"
RADIO_QUEUE = "radio-gw1"
ROLLCALL_ID = "rollcall-active"

OK, HELP, HURT, NEED, YES, NO, DONE = "OK", "HELP", "HURT", "NEED", "Y", "N", "DONE"

ESCALATED = "ESCALATED"
PENDING = "PENDING"
ASSIGNED = "ASSIGNED"
UNASSIGNED = "UNASSIGNED"
COMPLETED = "COMPLETED"
STALE = "STALE"


@dataclass
class Household:
    id: str
    name: str
    node: str
    lat: float
    lon: float


@dataclass
class Volunteer:
    id: str
    name: str
    node: str
    lat: float
    lon: float


@dataclass
class Roster:
    coordinator_node: str
    households: list[Household]
    volunteers: list[Volunteer]


@dataclass
class Tuning:
    """Timer and retry knobs, in seconds; tests shrink them."""

    reply_timeout: float = 30
    max_pings: int = 2
    offer_timeout: float = 30
    done_timeout: float = 3600
    send_attempts: int = 5
    send_timeout: float = 30
    send_initial_backoff: float = 2
    send_max_backoff: float = 30
    radio_queue: str = RADIO_QUEUE


@dataclass
class Msg:
    """A parsed inbound text; the routing table maps kind to a workflow signal."""

    node: str
    packet_id: int
    kind: str
    arg: str = ""
    lat: float | None = None
    lon: float | None = None


@dataclass
class RollCallInput:
    roll_call_id: str
    tuning: Tuning = field(default_factory=Tuning)


@dataclass
class HouseholdInput:
    household: Household
    tuning: Tuning = field(default_factory=Tuning)


@dataclass
class HouseholdResult:
    household_id: str
    status: str
    pings: int
    escalated_to: str | None = None
    detail: str = ""


@dataclass
class RollCallResult:
    roll_call_id: str
    statuses: dict[str, str]


@dataclass
class DispatchInput:
    code: str
    tuning: Tuning = field(default_factory=Tuning)


@dataclass
class DispatchResult:
    code: str
    status: str
    volunteer_id: str | None
    offered: list[str]


_BASE36 = string.digits + string.ascii_lowercase


def new_roll_call_id(now: float | None = None) -> str:
    """Base36 of the unix time: 6 alphanumerics, within the Help Box's 8-char RC id limit."""
    n = int(time.time() if now is None else now)
    out = ""
    while n:
        n, r = divmod(n, 36)
        out = _BASE36[r] + out
    return out or "0"
