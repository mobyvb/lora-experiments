# Radio bridge

One process owns the gateway T3's serial port (Meshtastic Python library) and
does both directions:

- **Out:** hosts `send_text(node, text)` on `RADIO_TASK_QUEUE` (concurrency 1). It
  sends a DM with want_ack and returns when the destination acks. A NAK or no
  ack within `ACK_TIMEOUT` raises, so the workflow retries. An ack from the
  local radio only means a relay was heard; it is not enough unless
  `ACCEPT_IMPLICIT_ACK=1`.
- **In:** each received text goes to `meshflows.router.route_inbound` with the
  sender's last known position. Repeats of the same (sender, packet id) within
  10 minutes are dropped, recorded only after the signal call succeeds.
- If the serial connection drops, the process exits non-zero and systemd
  restarts it.

Help Box presses (`OK|HELP|HURT|BOOT <n>`) are signaled once per (sender, code, `<n>`)
within 10 minutes and answered with `ACK <code> <n>` after the signal succeeds, on
every resend. Not here yet: [the other gaps](../docs/protocol.md#what-the-workflows-do-today).

Known limitation: sends go one at a time and each holds the radio until the
destination's ack (up to 25 s), so a slow or offline device delays later messages.

## Install and run

```bash
python3 -m venv /opt/mesh/venv
/opt/mesh/venv/bin/pip install ./workflows ./bridge
```

Launcher: [bin/radio-bridge](bin/radio-bridge), installed as
`/opt/mesh/bin/radio-bridge`. It runs `python -m meshbridge` and reads
`RADIO_PORT`, `TEMPORAL_ADDRESS`, `TEMPORAL_NAMESPACE`, `WORKFLOW_TASK_QUEUE`,
`RADIO_TASK_QUEUE`, plus optional `ACK_TIMEOUT` (seconds, keep it below the
workflow's 30 s send timeout) and `ACCEPT_IMPLICIT_ACK`.

## Tests

```bash
cd workflows && python3 -m venv .venv && .venv/bin/pip install -e '.[test]' -e '../bridge[test]'
cd ../bridge && ../workflows/.venv/bin/python -m pytest -q
```

They use `meshbridge.fake.FakeInterface` instead of a serial port; one test runs
the real workflows against it.

## Run on a laptop with a T3

Install as under [Tests](#tests) first, and set `ROSTER_PATH` to a roster with your
node IDs.

1. `temporal server start-dev --db-filename state.db --search-attribute MeshOfferNode=Keyword --search-attribute MeshVolunteerNode=Keyword`
2. `cd workflows && .venv/bin/python -m meshflows.workflow_worker`
3. `RADIO_PORT=/dev/cu.usbserial-XXXX .venv/bin/python -m meshbridge`
4. From a Cardputer, send `NEED water`; watch `req-<code>` in http://localhost:8233.
