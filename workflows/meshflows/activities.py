import math
from pathlib import Path

from temporalio import activity

from meshflows.models import Roster, Volunteer
from meshflows.roster import load_roster


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 12742 * math.asin(math.sqrt(a))


class MeshActivities:
    """Local activities on mesh-workflows: roster lookup and volunteer ranking."""

    def __init__(self, roster: Roster | Path):
        """A Path is re-read whenever the file changes."""
        self._source = roster
        self._mtime = 0.0
        self._roster = roster if isinstance(roster, Roster) else None

    def _current(self) -> Roster:
        if not isinstance(self._source, Path):
            return self._roster
        mtime = self._source.stat().st_mtime
        if self._roster is None or mtime != self._mtime:
            self._roster, self._mtime = load_roster(self._source), mtime
        return self._roster

    @activity.defn
    def load_roster(self) -> Roster:
        return self._current()

    @activity.defn
    def rank_volunteers(self, lat: float | None, lon: float | None) -> list[Volunteer]:
        """Nearest first; roster order when the position is unknown."""
        volunteers = self._current().volunteers
        if lat is None or lon is None:
            return list(volunteers)
        return sorted(volunteers, key=lambda v: _km(lat, lon, v.lat, v.lon))
