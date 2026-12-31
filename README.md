# lora-experiments

Off-grid community emergency communications. Meshtastic LoRa radios carry short
text; Temporal workflows on a gateway machine run the multi-step processes on top
(welfare roll-call, help-request dispatch).

**Status:** six radios (three T3s, three Cardputers) are flashed and message each
other on a private channel. The gateway runs on a Beelink with its T3 and comes
back by itself after a power cut or a replugged radio. Roll-calls and help
requests have run end to end with the Cardputers
([gateway/README.md](gateway/README.md#8-end-to-end-demo)). The
Help Box prototype's presses reach the gateway and are acknowledged; its
roll-call and drill handling is tested in simulation only.

## Why Temporal

Meshtastic already does mesh routing, encryption and a few seconds of retries. It
leaves to you any process with timeouts, escalation, reassignment or state that
has to outlast a gateway restart: re-pinging a silent household and then paging a
volunteer, or re-offering an unaccepted help request. People usually write that as
ad-hoc stateful bot code. Here it is Temporal workflows with timers, retries and
escalation.

It is overkill for forwarding telemetry, simple reactive rules or single-message
reliability. On a single gateway box it survives crashes and reboots, not a dead
disk.

A roll-call started with the radio unplugged resumed by itself after the gateway
was power-cycled.

## Architecture

```mermaid
flowchart LR
  subgraph field[Field radios]
    cp[Cardputer handhelds]
    subgraph hb[Help Box]
      btn[Arduino Uno + buttons] <-->|serial| hbt3[T3]
    end
  end
  gwt3[Gateway T3]
  subgraph gw[Gateway machine]
    bridge["Radio bridge"]
    server[(Temporal dev server + SQLite)]
    worker[Workflow worker]
    board[Coordinator web page]
  end
  cp <-->|LoRa| gwt3
  hbt3 <-->|LoRa| gwt3
  gwt3 <-->|USB serial| bridge
  bridge <-->|signals / send_text| server
  worker <--> server
  board <--> server
```

Meshtastic relays messages across hops on its own; this project adds no relay
logic. The radios and handhelds never run Temporal code. Only the bridge owns the serial
port.

## Components

| Folder | What it is | Status |
|---|---|---|
| [radios/](radios/README.md) | Radio setup runbook, packet logger, range-test map | Six radios set up; gateway-only range measured; map needs a walk with positions |
| [gateway/](gateway/README.md) | Mini PC OS, systemd services, udev rule, setup scripts | Running on the Beelink; reboot, power-pull, no-internet and replug tests pass |
| [workflows/](workflows/README.md) | Roll-call, dispatch and box-health workflows, plus a simulated radio | Run on hardware with Cardputers |
| [bridge/](bridge/README.md) | Radio bridge: owns the gateway T3, `send_text` with ack, inbound text to the workflows | Running on the Beelink with the gateway T3 |
| [help-box/](help-box/README.md) | Three-button household box: sketch, wiring, gateway simulator | Uno prototype on a breadboard; presses acknowledged by the gateway |
| [coordinator-board/](coordinator-board/README.md) | Web page with one tile per household | Running on the Beelink |

Design notes: [accessibility/](accessibility/README.md). Reference:
[demo flows](docs/flows.md), [hardware](docs/hardware.md), [protocol](docs/protocol.md),
[decisions and open questions](docs/decisions.md).

## Build it yourself

These docs target the author's hardware ([inventory](docs/hardware.md)). Other
hardware is left as an exercise for the reader.

1. **Radios.** Check each T3's 868/915 variant, attach antennas, flash, put every
   node on one private channel, test messaging and range:
   [radios/](radios/README.md).
2. **Gateway machine.** Install Ubuntu 24.04 and the services:
   [gateway/](gateway/README.md). Then replace the node IDs in
   `/opt/mesh/roster.csv` with your own (`meshtastic --info` shows them), including
   the Help Box T3 with `device=box`.
3. **Workflows in simulation.** Run the dev server, worker, demos and tests; no
   radio needed: [workflows/](workflows/README.md).
4. **Connect the radio bridge.** Plug the gateway T3 into the gateway machine
   and run the bridge: [bridge/](bridge/README.md).
5. **Help Box.** Wire, configure the T3, flash the sketch:
   [help-box/](help-box/README.md).
6. **Coordinator page.** Run it on a laptop, then on the gateway:
   [coordinator-board/](coordinator-board/README.md).

Never commit channel keys, channel URLs or a real household roster.

## License

[MIT](LICENSE). `bridge/` and `radios/packet_logger.py` depend on the
[meshtastic](https://github.com/meshtastic/python) Python library, which is
licensed GPL-3.0. Check its terms before redistributing them together.
