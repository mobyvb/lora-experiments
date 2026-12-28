import math

from temporalio import activity

from meshflows.models import Roster, Volunteer


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 12742 * math.asin(math.sqrt(a))


class MeshActivities:
    """Local activities on mesh-workflows: roster lookup and volunteer ranking."""

    def __init__(self, roster: Roster):
        self._roster = roster

    @activity.defn
    def load_roster(self) -> Roster:
        return self._roster

    @activity.defn
    def rank_volunteers(self, lat: float | None, lon: float | None) -> list[Volunteer]:
        """Nearest first; roster order when the position is unknown."""
        if lat is None or lon is None:
            return list(self._roster.volunteers)
        return sorted(
            self._roster.volunteers, key=lambda v: _km(lat, lon, v.lat, v.lon)
        )
