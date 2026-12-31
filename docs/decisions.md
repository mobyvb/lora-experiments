# Decisions and open questions

## Confirmed

| Status | Decision |
|---|---|
| Confirmed | All workflow code is Python |
| Confirmed | Official Meshtastic firmware over community forks |
| Confirmed | Gateway mini PC runs Ubuntu 24.04 LTS; automated updates on, no auto-reboot |
| Confirmed | Multi-hop relaying is left to Meshtastic; dedicated relay nodes are out of scope until after v1 |
| Confirmed | Help Box is a T3 on official Meshtastic plus a companion board; no custom T3 firmware |
| Confirmed | Prototype companion is an Arduino Uno with its built-in LED and an active buzzer ([WIRING.md](../help-box/WIRING.md)); a XIAO RP2040 is the candidate for a finished box |
| Confirmed | Box-to-T3 link is the Serial module, TEXTMSG mode, 9600 baud |
| Confirmed | HELP and INJURED need a one-second hold; OK is a tap |
| Confirmed | Drills: `RollCallInput.drill` sends `RCD` and never escalates or dispatches |
| Confirmed | One long-running `BoxHealthWorkflow` (continue-as-new) holds per-node last packet, battery, BOOT and last press of any code. The bridge signals it, at most about once per node per 10 min; a daily sweep texts the technical contact's Cardputer. An OK never clears an open HELP or HURT |
| Confirmed | One roster CSV at `/opt/mesh/roster.csv`, keyed by node ID: role, `device` (box or cardputer), household, address, people, notes, lat, lon. The board and the workflows each parse it |
| Confirmed | T3 roles: t3-gw gateway, t3-help Help Box, t3-relay a crew member's radio like the Cardputers. The gateway T3's short name is `GW1` |
| Confirmed | Private channel `mesh-lab`, with `lora.channel_num 103` pinned on every node |
| Confirmed | Beelink BIOS: State After G3 set to S0, so it powers on after AC loss |
| Confirmed | A silent household, HELP or HURT in a roll-call starts a `DispatchRequestWorkflow` |
| Confirmed | Message codes and replies as in [protocol.md](protocol.md) |
| Confirmed | The Help Box accepts text from any sender; it does not check for `GW1` |
| Confirmed | Volunteers on Cardputers reply with a bare `Y`, `N` or `DONE`; the gateway matches it to the request waiting on them and asks for a code only when several are open |
| Confirmed | The INJURED button sends the wire code HURT (shorter on air) |
| Confirmed | The T3s are the combined 868/915 board, run as region US |
| Confirmed | All Cardputers run the same Cardputer-ADV build ([inventory](../radios/README.md#inventory)) |

## Open

### Protocol and workflows

| Status | Question |
|---|---|
| Open | Request codes: 16 bits of the packet ID can collide with an old request. Use a workflow-assigned counter? |
| Open | Should handhelds use Meshtastic preset messages for replies? |
| Open | What send retry backoff respects airtime on US 915 MHz? |
| Open | How a roll-call or drill is started besides the coordinator page |

### Hardware and gateway

| Status | Question |
|---|---|
| Open | T3 header positions of IO4 and IO34 (read the silkscreen) |
| Open | T3 current draw and Help Box battery size |
| Open | T3 battery connector: sources say 1.25 mm, the schematic says PH 2.0 mm. Measure, and check polarity |
| Open | Is SQLite `synchronous=FULL` needed? |
