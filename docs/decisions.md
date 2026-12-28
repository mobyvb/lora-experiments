# Decisions and open questions

Research notes (private): https://claude.ai/artifact/QLNeKpEZMpFoLKSEYc1iqn

## Confirmed

| Status | Decision |
|---|---|
| Confirmed | All workflow code is Python |
| Confirmed | Official Meshtastic firmware over community forks |
| Confirmed | Gateway mini PC runs Ubuntu 24.04 LTS; automated updates on, no auto-reboot |
| Confirmed | Relay T3s run on USB-C power only; handhelds are Cardputers |
| Confirmed | Help Box is a T3 on official Meshtastic plus a companion board; no custom T3 firmware |
| Confirmed | Prototype companion is the SparkFun RedBoard (Uno-compatible) with MIDI Shield; XIAO RP2040 is the target for the finished box |
| Confirmed | Box-to-T3 link is the Serial module, TEXTMSG mode, 9600 baud |
| Confirmed | HELP and INJURED need a one-second hold; OK is a tap |

## Working assumptions

| Status | Assumption |
|---|---|
| Assumed, open | US region, 915 MHz (T3 variants unchecked) |
| Assumed, open | Cardputers are the ADV variant |
| Assumed, open | T3 USB id is `10c4:ea60` |

## Open

### Protocol and workflows

| Status | Question |
|---|---|
| Open | Message codes (OK/HELP/HURT/BOOT and replies): proposed only, see [protocol.md](protocol.md) |
| Open | The button reads INJURED but the wire code is HURT. Keep both, or rename one? |
| Open | Gateway short name `GW1`: proposed; the sketch currently accepts any sender |
| Open | Should a household escalation start a `DispatchRequestWorkflow` child? (Proposal: yes; drills skip it) |
| Open | Where per-box state lives (last OK, BOOT, battery, silence). Proposal: one long-lived `BoxStateWorkflow` per node |
| Open | One shared roster. Proposal: a CSV with node ID, role, household, address, people, notes, lat, lon. Today `workflows/meshflows/roster.json` and `coordinator-board/roster.example.csv` are separate and differ |
| Open | Request codes: 16 bits of the packet ID can collide with an old request. Use a workflow-assigned counter? |
| Open | Should handhelds use Meshtastic preset messages for replies? |
| Open | What send retry backoff respects airtime on US 915 MHz? |
| Open | How a roll-call or drill is started besides the coordinator page |

Details and suggested order: [workflows/context.txt](../workflows/context.txt).

### Coordinator board requests to the workflows

All open proposals.

| # | Request | Board constant in `board/temporal_backend.py` |
|---|---|---|
| 1 | `RollCallInput` drill flag that sends RCD and never escalates | `DRILL_INPUT_FIELD` |
| 2 | Per-household query keyed by node ID: status, last press time and code, escalated-to and accepted | `HOUSEHOLDS_QUERY` |
| 3 | "visited" signal to stop escalating | `VISITED_SIGNAL` |
| 4 | Dispatch status query adds requester node, need, timestamps, volunteer name; optionally a `RequesterNode` search attribute | |
| 5 | Box health source: last heard and battery per node | |
| 6 | Storage for last OK outside a roll-call | |
| 7 | One roster read by both board and workflows | |

### Hardware and gateway

| Status | Question |
|---|---|
| Open | Are the T3s 915 MHz? |
| Open | Which T3 is the Help Box, and is there then a second gateway or a spare? |
| Open | Range-test area and route |
| Open | T3 header positions of IO4 and IO34 (read the silkscreen) |
| Open | T3 current draw and Help Box battery size |
| Open | T3 battery connector: sources say 1.25 mm, the schematic says PH 2.0 mm. Measure, and check polarity |
| Open | Beelink BIOS setting for power-on after AC loss |
| Open | Is SQLite `synchronous=FULL` needed? |
| Open | Private channel name: the radio runbook uses `mesh-lab`, the Help Box wiring doc `Community`. Pick one |

## Known gaps between components

From a cross-check of all components (Dec 28, 2026). Fix these before an end-to-end test.

| Gap | Where | Owner |
|---|---|---|
| No radio bridge: serial ownership, `send_text` with ack, `route_inbound`, ACK, dedupe, telemetry | contract in [workflows/](../workflows/README.md) | Unassigned |
| Workflows don't speak the box protocol yet: ping text isn't `RC <id>`, nothing sends `ACK`, BOOT ignored, HELP/HURT outside a roll-call dropped | `workflows/meshflows/router.py`, `workflows.py` vs `help-box/help_box/protocol.h` | Workflows, after the message codes are decided |
| The parser must still accept free text (`HELP water`, `NEED ...`) from Cardputers | `workflows/meshflows/router.py` | Workflows |
| Workflows still generate roll-call IDs as `rc-<unix time>` (13 chars); boxes accept at most 8. Agreed format: base36 of the Unix time, 6 lowercase alphanumerics, as `roll_call_id()` in the coordinator board | `workflows/meshflows/demo.py` | Workflows |
| The worker is a simulator demo: runs a fake radio on `radio-gw1`, ignores `mesh.env` queues; `/opt/mesh/bin/workflow-worker` doesn't exist | `workflows/meshflows/worker.py`, `gateway/config/` | Workflows |
| Second-gateway failover via `radio-gw2` is described but not implemented | `gateway/README.md`, `workflows/meshflows/models.py` | Gateway (drop the claim) or workflows (build it) |
| Roster has no device type, so a Cardputer household would get a bare `RC ab12` | roster plan | Workflows |
| Nobody records each radio's real node ID (`!xxxxxxxx`) for the roster | `radios/README.md` inventory | Radios |
| `setup.sh` doesn't create `/opt/mesh/venv` or install the Python packages | `gateway/scripts/setup.sh` | Gateway |
| Gateway short name `GW1` proposed but not set anywhere; the box accepts any sender | `radios/README.md`, `help-box/help_box/help_box.ino` | Confirm, then radios and help-box |
| No owner for an end-to-end test of radio, bridge, workflows and board | | Unassigned |
