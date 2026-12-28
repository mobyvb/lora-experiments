# Hardware

The author's inventory. Other hardware is left as an exercise for the reader.

**Antennas before power**, on every radio: powering a node without its antenna can
damage it.

## Inventory and roles

| Device | Qty | Details | Role |
|---|---|---|---|
| LILYGO LoRa32 T3 v1.6.1 | 3 | SX1276, 868 or 915 variant (unchecked), screen, no battery fitted, USB | Gateway radio; fixed relay/household; Help Box radio, second gateway or spare |
| M5Stack Cardputer-ADV Mesh Kit | 2-3 | ESP32-S3, Cap LoRa-1262 (SX1262), GPS, keyboard, speaker, battery. Meshtastic preinstalled on one. ADV variant per M5Stack docs, unconfirmed | Handhelds: resident, volunteer, coordinator |
| Beelink Mini S PC | 1 | Ubuntu 24.04 LTS installed | Primary gateway machine |
| Personal Ubuntu laptop | 1 | | Optional second gateway |
| Work Mac laptop | 1 | Sleeps and roams | Development only |
| SparkFun RedBoard + MIDI Shield v1.5 | 1 | ATmega328P, 5 V, Uno-compatible | Help Box companion |
| 3D printer | 1 | | Cases and input parts |

A 2011-era Raspberry Pi is also on hand but too old to use.

Three T3s cannot cover gateway, relay, Help Box and a second gateway at once; see
[decisions.md](decisions.md).

## T3 868/915 check

Read the sticker or silkscreen on each board and module, and the antenna label.
US region needs 915 MHz hardware. Do not configure an 868 board as US.

| ID | Type | Variant | Firmware | Name | Notes |
|---|---|---|---|---|---|
| T3-1 | T3 v1.6.1 | ? | ? | | |
| T3-2 | T3 v1.6.1 | ? | ? | | |
| T3-3 | T3 v1.6.1 | ? | ? | | |
| CP-1 | Cardputer | n/a | ? | | Meshtastic preinstalled |
| CP-2 | Cardputer | n/a | ? | | |
| CP-3? | Cardputer | n/a | ? | | |

## Notes

| Topic | Note |
|---|---|
| Interop | SX1276 and SX1262 nodes interoperate with the same region and modem preset |
| T3 USB | CP210x, assumed `10c4:ea60`. Identical boards may share a serial number |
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

Planning figures from research, **not measured**. LongFast, stock antennas;
antenna height matters more than transmit power.

| Setup | Typical range |
|---|---|
| Urban, buildings in the way | About 1-3 km |
| Handheld to handheld, clear line of sight, about 1 m up | A couple of km |
| Suburban planning band | About 1.9-6.7 km |
| One node elevated about 10 m | Radio horizon about 11.3 km |
