# Coordinator board

A local web page for the neighbourhood coordinator: one tile per household
(OK / needs help / injured / no answer / radio silent), help requests, device
problems, and buttons to start or cancel a roll-call or a drill, cancel a help
request, and mark a household visited. It refreshes every 5 seconds.

## Run it on a laptop (fake data, no radio or Temporal needed)

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[test]'
```

```bash
.venv/bin/python -m board
```

Open http://localhost:8080. Tests: `.venv/bin/python -m pytest -q`.

## Run it against Temporal

Needs the dev server and the `meshflows` workflow worker running
(see [../workflows/README.md](../workflows/README.md)).

```bash
BOARD_BACKEND=temporal .venv/bin/python -m board
```

## On the gateway (mini PC)

The gateway runs `mesh-coordinator-board.service`, which starts
`/opt/mesh/bin/coordinator-board` as user `mesh` with `/etc/mesh/mesh.env`
(see [../gateway/README.md](../gateway/README.md)).

1. Copy this folder to `/opt/mesh/coordinator-board`.
2. Into `/opt/mesh/venv`: `pip install /opt/mesh/coordinator-board`
   (or from the wheelhouse when offline).
3. `install -m 0755 -o mesh -g mesh bin/coordinator-board /opt/mesh/bin/`
4. `sudo systemctl restart mesh-coordinator-board`

Then open `http://<mini-pc-ip>:8080` from a phone on the gateway's Wi-Fi.

## Settings (environment)

| Variable | Default | Meaning |
|---|---|---|
| `BOARD_BACKEND` | `stub` (`temporal` in the launcher) | where data comes from |
| `COORDINATOR_PORT` / `BOARD_PORT` | 8080 | port |
| `BOARD_HOST` | 0.0.0.0 | listen address |
| `BOARD_ROSTER` | `roster.example.csv` here | roster CSV |
| `BOARD_STATE` | `board-state.json` (launcher: `/opt/mesh/coordinator-board-state.json`) | visited marks |
| `TEMPORAL_ADDRESS`, `TEMPORAL_NAMESPACE`, `WORKFLOW_TASK_QUEUE` | localhost:7233, default, mesh-workflows | Temporal |

## Roster

One CSV keyed by node ID, shared with the workflows (`/opt/mesh/roster.csv` on the
gateway): `node,role,device,household,address,people,notes,lat,lon`. The board shows
a tile for each node with the `household` role (join several roles with `;`), named
from `household`. It re-reads the file when it changes.

`roster.example.csv` holds a sample crew (the Millennium Falcon). For real ones, copy it to
`roster.csv` (ignored by git) and set `BOARD_ROSTER` to that file; on the gateway,
set it in `/etc/mesh/mesh.env`. Never commit a real roster.

## Data sources (Temporal backend)

| Shown | Source |
|---|---|
| Roll-call state and drill flag | `rollcall-active` description and `drill` query |
| Tiles: status, last press, linked request | `households` and `details` queries on the roll-call |
| Help requests | `status` query on each `DispatchRequestWorkflow` from the last day |
| Device problems | `boxes` query on `box-health` |
| Visited marks | `BOARD_STATE` file |

A drill never pages volunteers; a silent household ends as NO ANSWER. A drill
started outside the board is not labelled as one.

Workflow names and queries are in the constants at the top of
`board/temporal_backend.py`.
