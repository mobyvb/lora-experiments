# Decisions and open questions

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
| Confirmed | Drills: `RollCallInput.drill` sends `RCD` and never escalates or dispatches |
| Confirmed | One long-running `BoxHealthWorkflow` (continue-as-new) holds per-node last packet, battery, BOOT and last press of any code. The bridge signals it, at most about once per node per 10 min; a daily sweep texts the technical contact's Cardputer. An OK never clears an open HELP or HURT |
| Confirmed | One roster CSV at `/opt/mesh/roster.csv`, keyed by node ID: role, `device` (box or cardputer), household, address, people, notes, lat, lon. The board and the workflows each parse it |
| Confirmed | Roll-call escalation will hand off to a `DispatchRequestWorkflow`; until then the board shows only who was paged |

## Working assumptions

| Status | Assumption |
|---|---|
| Confirmed | Cardputers are mixed: one original build, one ADV ([inventory](../radios/README.md#inventory)) |
| Assumed, open | T3 USB id is `10c4:ea60` |

## Open

### Protocol and workflows

| Status | Question |
|---|---|
| Open | Message codes (OK/HELP/HURT/BOOT and replies): proposed only, see [protocol.md](protocol.md) |
| Confirmed | The INJURED button sends the wire code HURT (shorter on air) |
| Open | Gateway short name `GW1`: proposed; the sketch currently accepts any sender |
| Open | Request codes: 16 bits of the packet ID can collide with an old request. Use a workflow-assigned counter? |
| Open | Should handhelds use Meshtastic preset messages for replies? |
| Open | What send retry backoff respects airtime on US 915 MHz? |
| Open | How a roll-call or drill is started besides the coordinator page |

### Hardware and gateway

| Status | Question |
|---|---|
| Confirmed | The T3s are the combined 868/915 board, run as region US |
| Open | Which T3 is the Help Box, and is there then a second gateway or a spare? |
| Open | T3 header positions of IO4 and IO34 (read the silkscreen) |
| Open | T3 current draw and Help Box battery size |
| Open | T3 battery connector: sources say 1.25 mm, the schematic says PH 2.0 mm. Measure, and check polarity |
| Open | Beelink BIOS setting for power-on after AC loss |
| Open | Is SQLite `synchronous=FULL` needed? |
| Open | Confirm the private channel name `mesh-lab` |
