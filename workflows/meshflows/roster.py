"""Reads the shared roster: one CSV keyed by node ID (a .json roster is still accepted)."""

import csv
import json
import re
from pathlib import Path

from meshflows import models as m

ROLES = {"household", "volunteer", "coordinator", "technical"}


def load_roster(path: str | Path) -> m.Roster:
    path = Path(path)
    return _from_json(path) if path.suffix == ".json" else _from_csv(path)


def _from_csv(path: Path) -> m.Roster:
    """Columns: node, role, device, household, address, people, notes, lat, lon.

    A node may hold several roles, separated by ; + or |.
    """
    coordinator = technical = ""
    households: list[m.Household] = []
    volunteers: list[m.Volunteer] = []
    with path.open(newline="") as f:
        for n, row in enumerate(csv.DictReader(f), start=2):
            row = {k: (v or "").strip() for k, v in row.items() if k}
            node = row.get("node", "")
            if not node:
                continue
            roles = set(re.split(r"[;+|\s]+", row.get("role", "").lower())) - {""}
            if unknown := roles - ROLES:
                raise ValueError(f"{path}:{n}: unknown role {sorted(unknown)} for {node}")
            name = row.get("household") or row.get("people") or node
            lat, lon = _coord(row.get("lat")), _coord(row.get("lon"))
            if "coordinator" in roles and not coordinator:
                coordinator = node
            if "technical" in roles and not technical:
                technical = node
            if "household" in roles:
                device = row.get("device", "").lower() or m.CARDPUTER
                households.append(m.Household(node, name, node, lat, lon, device))
            if "volunteer" in roles:
                volunteers.append(m.Volunteer(node, row.get("people") or name, node, lat, lon))
    if not coordinator:
        raise ValueError(f"{path}: no node has the coordinator role")
    return m.Roster(coordinator, households, volunteers, technical)


def _coord(value: str | None) -> float:
    return float(value) if value else 0.0


def _from_json(path: Path) -> m.Roster:
    raw = json.loads(path.read_text())
    return m.Roster(
        raw["coordinator_node"],
        [m.Household(**h) for h in raw["households"]],
        [m.Volunteer(**v) for v in raw["volunteers"]],
        raw.get("technical_node", ""),
    )
