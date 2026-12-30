# Hardware

The author's inventory. Other hardware is left as an exercise for the reader.

**Antennas before power**, on every radio: powering a node without its antenna can
damage it.

## Inventory and roles

| Device | Qty | Details | Role |
|---|---|---|---|
| LILYGO LoRa32 T3 v1.6.1 | 3 | SX1276, combined 868/915 board run as US, screen, no battery fitted, USB | Gateway (t3-gw), relay (t3-relay), Help Box radio (t3-help) |
| M5Stack Cardputer Mesh Kit | 3 | ESP32-S3, Cap LoRa-1262 (SX1262), GPS, keyboard, speaker, battery. All run the same Cardputer-ADV build ([inventory](../radios/README.md#inventory)) | Handhelds: resident, volunteer, coordinator |
| Beelink Mini S PC | 1 | Ubuntu 24.04 LTS installed | Primary gateway machine |
| Personal Ubuntu laptop | 1 | | Optional second gateway |
| Work Mac laptop | 1 | Sleeps and roams | Development only |
| Arduino Uno | 1 | ATmega328P, 5 V; built-in LED, active buzzer, push switches on a breadboard | Help Box companion |
| 3D printer | 1 | | Cases and input parts |

A spare or second gateway needs a fourth T3; two more are planned.

## T3 band

These T3s print both 868 and 915, so the label doesn't settle the band; the region
is a firmware setting. Check before powering one in [radios/README.md](../radios/README.md#0-check-each-t3-before-powering-it).

Per-radio inventory (variant, firmware, node ID) lives in [radios/README.md](../radios/README.md#inventory).

## Notes

| Topic | Note |
|---|---|
| Interop | SX1276 and SX1262 nodes interoperate with the same region and modem preset |
| T3 USB | The gateway T3 is a CH9102 (`1a86:55d4`); others may be CP210x. See [gateway/README.md](../gateway/README.md) |
| Relay power | USB-C only (power bank or charger). Check the power bank does not switch off at low draw. No phone interfacing |
| T3 current draw | No published figure found; measure with a USB power meter |
| Cardputer | Use a T3, not a Cardputer ADV, as gateway: firmware issue #10960 (closed) reports reboots when a USB serial connection drops |
| Cardputer | Issue #10550 (open at research time): no keyboard lock, so a pocketed unit can send stray text |

Cardputer controls, per the M5Stack guide (menus only scroll forward):

| Action | Control |
|---|---|
| Next / previous page | Short-press G0 / Backspace |
| Open menu, select | Enter, or long-press G0 |
| Move down in a menu | Short-press G0 |
| Start a message | Type on a main page; Tab picks channel or recipient; Enter sends |

Help Box wiring and pins: [help-box/WIRING.md](../help-box/WIRING.md).

## Range expectations

Planning figures from research. Measured gateway-only range is far shorter: see
[radios results](../radios/README.md#results). LongFast, stock antennas;
antenna height matters more than transmit power.

| Setup | Typical range |
|---|---|
| Urban, buildings in the way | About 1-3 km |
| Handheld to handheld, clear line of sight, about 1 m up | A couple of km |
| Suburban planning band | About 1.9-6.7 km |
| One node elevated about 10 m | Radio horizon about 11.3 km |
