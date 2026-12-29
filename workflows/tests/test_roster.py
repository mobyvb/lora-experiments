import os
from pathlib import Path

import pytest

from meshflows import models as m
from meshflows.activities import MeshActivities
from meshflows.roster import load_roster

HEADER = "node,role,device,household,address,people,notes,lat,lon\n"


def write(tmp_path: Path, rows: str) -> Path:
    p = tmp_path / "roster.csv"
    p.write_text(HEADER + rows)
    return p


def test_csv_roles_devices_and_multiple_roles(tmp_path):
    r = load_roster(write(tmp_path, (
        "!c,coordinator,cardputer,,,Coord,,1,2\n"
        "!t,technical,cardputer,,,Tech,,,\n"
        "!h,household;volunteer,box,Oak,1 Oak,Ana,,3,4\n"
    )))
    assert (r.coordinator_node, r.technical_node) == ("!c", "!t")
    assert [(h.node, h.name, h.device) for h in r.households] == [("!h", "Oak", m.BOX)]
    assert [(v.node, v.name, v.lat) for v in r.volunteers] == [("!h", "Ana", 3.0)]


def test_csv_needs_a_coordinator_and_known_roles(tmp_path):
    with pytest.raises(ValueError, match="coordinator"):
        load_roster(write(tmp_path, "!h,household,box,Oak,,,,1,2\n"))
    with pytest.raises(ValueError, match="unknown role"):
        load_roster(write(tmp_path, "!c,coordinator,,,,,,,\n!h,boss,box,Oak,,,,1,2\n"))


def test_packaged_roster_loads():
    from meshflows.worker import ROSTER_PATH
    assert load_roster(ROSTER_PATH).households


def test_activity_rereads_a_changed_file(tmp_path):
    p = write(tmp_path, "!c,coordinator,,,,,,,\n")
    acts = MeshActivities(p)
    assert acts._current().households == []
    p.write_text(HEADER + "!c,coordinator,,,,,,,\n!h,household,box,Oak,,,,1,2\n")
    os.utime(p, (1, 2_000_000_000))
    assert [h.node for h in acts._current().households] == ["!h"]
