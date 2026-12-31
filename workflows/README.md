# Workflows

Python Temporal workflows. Run against a simulated radio for demos, or against the
real [radio bridge](../bridge/README.md) in production.

| Workflow | What it does |
|---|---|
| `RollCallWorkflow` | Starts one child per household, keeps the live tally, a per-node `households` query and a `drill` query, texts the coordinator a summary. `drill: true` sends `RCD`, records answers and pages nobody |
| `HouseholdCheckWorkflow` | Pings, waits, re-pings (2 pings). A silent household, HELP or HURT starts a `DispatchRequestWorkflow` (`req-<code>`) that outlives the roll-call |
| `DispatchRequestWorkflow` | Offers a request to volunteers nearest first; a bare `Y`, `N` or `DONE` from a volunteer finds its request by search attribute (several open: the sender is texted the codes); no taker texts the coordinator. `status` query reports requester, need, volunteer, assigned and closed times |
| `BoxHealthWorkflow` | One long-running workflow (`box-health`): last heard, battery, BOOT and last press per node. A daily sweep texts the technical contact about boxes never heard, silent over 6 h or under 30% battery. Continues as new |
| `NoticeWorkflow` | Sends one text for the router, such as the "Several open requests" prompt |

## Run

Needs Python 3.11+ and the `temporal` CLI. From this folder:

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[test]'
```

| Terminal | Command |
|---|---|
| 1, dev server | `temporal server start-dev --db-filename state.db --search-attribute MeshOfferNode=Keyword --search-attribute MeshVolunteerNode=Keyword` |
| 2, worker + simulated radio | `.venv/bin/python -m meshflows.worker` |
| 3, demos | `.venv/bin/python -m meshflows.demo rollcall`, then `.venv/bin/python -m meshflows.demo dispatch` |

Web UI: http://localhost:8233. Send a reply by hand:
`.venv/bin/python -m meshflows.inject '!h3' OK`.

Tests (they spawn their own dev server): `.venv/bin/python -m pytest -q`.

## Roster

One CSV keyed by node ID, shared with the board (`/opt/mesh/roster.csv`):
`node,role,device,household,address,people,notes,lat,lon,radio`. Roles are `household`,
`volunteer`, `coordinator` and `technical`; a node may hold several, joined with `;`.
`device` is `box` or `cardputer`: boxes get the short `RC <id>` line, Cardputers
get readable text. The activities re-read the file when it changes. The roster
is CSV (the board requires it). `meshflows/roster.example.csv` is sample data; keep real rosters
out of git.

## Production worker

`python -m meshflows.workflow_worker` (launcher [bin/workflow-worker](bin/workflow-worker),
installed as `/opt/mesh/bin/workflow-worker`) runs only the workflow worker. It reads
`TEMPORAL_ADDRESS`, `TEMPORAL_NAMESPACE`, `WORKFLOW_TASK_QUEUE`, `RADIO_TASK_QUEUE`
and `ROSTER_PATH` (CSV, default is the sample roster). Workflows started without an
explicit `Tuning` send on `radio-gw1`, so `RADIO_TASK_QUEUE` must stay at that
default until the starters pass a queue.

Roll-call IDs come from `models.new_roll_call_id()`: base36 of the unix time, 6
characters, within the Help Box's 8-character limit.

## Radio bridge contract

Implemented by [bridge/](../bridge/README.md); `meshflows/simulator.py` stands in for it in demos:

- Register `send_text(node: str, text: str) -> None` on task queue `radio-gw1`,
  concurrency 1. Raise a retryable error on no ack. The workflows retry 5 times
  with 2 s to 30 s backoff.
- For each inbound text, call
  `router.route_inbound(client, node, text, packet_id, lat=..., lon=...)`. The
  router owns parsing and the routing table.
- Roll-call replies signal the fixed ID `rollcall-active`.
- Bare `Y`, `N` and `DONE` are resolved with the search attributes `MeshOfferNode` and
  `MeshVolunteerNode`, which the dev server must register (flags in the table above).
  `Y <code>` always works.
- `NEED` signal-with-starts `req-<4 hex of packet ID>` and rejects duplicates.
- Workflows also dedupe by packet ID.
- `OK`, `HELP` and `HURT` are also recorded as the node's last press in `BoxHealthWorkflow`
  (signal-with-start on `box-health`); an `OK` outside a roll-call only does that.
  `BOOT` and any other packet heard are recorded there too, at most once per node per
  10 minutes unless the packet carries a battery level.

Gaps in the Help Box protocol: [protocol](../docs/protocol.md#what-the-workflows-do-today).
