# Workflows

Python Temporal workflows. Run against a simulated radio for demos, or against the
real [radio bridge](../bridge/README.md) in production.

| Workflow | What it does |
|---|---|
| `RollCallWorkflow` | Starts one child per household, keeps the live tally, texts the coordinator a summary |
| `HouseholdCheckWorkflow` | Pings, waits, re-pings (2 pings), then texts the nearest reachable volunteer; HELP/HURT also escalate |
| `DispatchRequestWorkflow` | Offers a `NEED` request to volunteers nearest first; accept waits for DONE; no taker texts the coordinator |

## Run

Needs Python 3.11+ and the `temporal` CLI. From this folder:

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[test]'
```

| Terminal | Command |
|---|---|
| 1, dev server | `temporal server start-dev --db-filename state.db` |
| 2, worker + simulated radio | `.venv/bin/python -m meshflows.worker` |
| 3, demos | `.venv/bin/python -m meshflows.demo rollcall`, then `.venv/bin/python -m meshflows.demo dispatch` |

Web UI: http://localhost:8233. Send a reply by hand:
`.venv/bin/python -m meshflows.inject '!h3' OK`.

Tests (they spawn their own dev server): `.venv/bin/python -m pytest -q`.

`meshflows/roster.json` is sample data. Keep real rosters out of git.

## Production worker

`python -m meshflows.workflow_worker` (launcher [bin/workflow-worker](bin/workflow-worker),
installed as `/opt/mesh/bin/workflow-worker`) runs only the workflow worker. It reads
`TEMPORAL_ADDRESS`, `TEMPORAL_NAMESPACE`, `WORKFLOW_TASK_QUEUE`, `RADIO_TASK_QUEUE`
and `ROSTER_PATH` (JSON, default is the sample roster). Workflows started without an
explicit `Tuning` send on `radio-gw1`, so `RADIO_TASK_QUEUE` must stay at that
default until the starters pass a queue.

Roll-call IDs come from `models.new_roll_call_id()`: base36 of the unix time, 6
characters, within the Help Box's 8-character limit.

## Radio bridge contract

Implemented by [bridge/](../bridge/README.md); it replaces `meshflows/simulator.py`:

- Register `send_text(node: str, text: str) -> None` on task queue `radio-gw1`,
  concurrency 1. Raise a retryable error on no ack. The workflows retry 5 times
  with 2 s to 30 s backoff.
- For each inbound text, call
  `router.route_inbound(client, node, text, packet_id, lat=..., lon=...)`. The
  router owns parsing and the routing table.
- Roll-call replies signal the fixed ID `rollcall-active`.
- `NEED` signal-with-starts `req-<4 hex of packet ID>` and rejects duplicates.
- Workflows also dedupe by packet ID.

The Help Box needs more from the bridge and workflows than this:
[protocol](../docs/protocol.md). Design notes and the pending-changes plan are in
[context.txt](context.txt).
