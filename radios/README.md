# Radios

Flash the T3s and Cardputers, put them on one private channel, and test messaging
and range. Two T3s and two Cardputers are flashed and on one channel, `packet_logger.py` is
verified on real packets, and a gateway-only walk test is done. `plot_map.py` still needs a
walk with working positions. Inventory:
[docs/hardware.md](../docs/hardware.md).

## Setup (laptop)

From this folder:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt   # installs the `meshtastic` CLI too
```

## 0. Check each T3 before powering it

- Read the sticker/silkscreen on each board and module: 868 or 915 (and the
  antenna label). Only 915 is legal for region US. Do not use an 868 board as US:
  park it, or bench it with region `EU_868` (it can't talk to the 915 nodes).
- **Always screw the antenna on before connecting USB or battery.**

## 1. Flash

Web flasher in Chrome/Edge: https://flasher.meshtastic.org. Use the same official,
stable (not alpha/beta) firmware version on all nodes.

| Device | Target and notes |
|---|---|
| LILYGO T3 v1.6.1 | "LILYGO T-LoRa V2.1-1.6". Choose "update" if already Meshtastic, "full erase and install" if it misbehaves. |
| Cardputer Mesh Kit | Usually already flashed: check with `meshtastic --info` and only reflash if it doesn't work. If you must, use the target matching the hardware. Detach the Cap LoRa-1262 before flashing (M5Stack advice), then reattach. Hold G0 while plugging in if it doesn't enumerate. |
| Cardputer with Meshtastic preinstalled | Run `meshtastic --info` first. The flasher has a single Cardputer target. Across a large version gap use "full erase and install" (below), after `meshtastic --export-config > <file outside the repo>` since the file holds the channel key. |

Verify with `meshtastic --info` (firmware version, hardware model, region).

Troubleshooting:

- **Boot loop after a web flash** (`flash read err, 1000` repeating): usually the wrong
  board was selected in the flasher. Pick "LILYGO T-LoRa V2.1-1.6" for the T3 v1.6.1 and flash
  again with "full erase and install". If it still loops, erase and write the factory image with
  esptool: download `firmware-tlora-v2-1-1_6-<version>.factory.bin` from the release zip, then
  `esptool --port <port> erase-flash` and
  `esptool --port <port> --baud 115200 write-flash 0x0 <file>`.
- **Cardputer boot loop after an "update" across a big version gap** (log says
  `Image length ... doesn't fit in partition length ...`): the old partition table is too
  small for the new image. Hold G0 while plugging in USB-C and flash again with "full erase and
  install", then restore the config (`--configure <backup>`, or the steps below).
- **"The port is already open" in the flasher:** reload the page and close other tabs or
  programs using the port. The log stopping at "Hard resetting via RTS pin" is normal:
  replug the device without G0.
- **`Resource busy` from the CLI:** a browser flasher tab or another program still holds the
  port. Disconnect or close it.
- The T3 v1.6.1 has only a reset button, so the on-screen menus are unusable; use the CLI.
- A preinstalled Cardputer may report an odd `hwModel` (seen: `HELTEC_MESH_SOLAR`) yet
  still message normally.

**Record each radio's node ID right after flashing.** `meshtastic --info` prints it
as `!xxxxxxxx` (the `"id"` under `Owner`/`My info`); copy it into the inventory
below. The roster and the Help Box gateway check need the real IDs.

## 2. Common config

Run per device over USB (add `--port` if several are plugged in). Verify setting
names on your firmware. A region change reboots the node; wait about 30 s between
commands.

```bash
meshtastic --set lora.region US
meshtastic --set lora.modem_preset LONG_FAST   # default; keep it
meshtastic --set device.role CLIENT
meshtastic --set-owner "t3-gw"                 # and --set-owner-short
```

Names: `t3-gw`, `t3-relay`, `t3-spare`, `cp-1`, `cp-2`, `cp-3`.

**Proposed, not confirmed:** fix the gateway T3's short name to `GW1` so Help
Boxes can recognise it. Short names are 4 characters max; other nodes need
distinct ones.

```bash
meshtastic --port <gateway T3> --set-owner-short GW1
```

## 3. Private channel

Never write the PSK or channel URL into this repo or your notes.

1. On one node (the gateway T3), replace the primary channel:
   ```bash
   meshtastic --ch-index 0 --ch-set name mesh-lab --ch-set psk random
   meshtastic --info          # copy the "Primary channel URL"
   ```
2. On every other node: `meshtastic --seturl "<url>"`. The URL also carries the
   LoRa region and preset; re-check with `--info`.
3. On every node, pin the frequency slot: `meshtastic --set lora.channel_num 103`.
   The slot is normally hashed from the channel name; one Cardputer-ADV (firmware
   2.7.22) tuned to the default slot instead and heard nothing. 103 is the 1-indexed
   slot for `mesh-lab` (927.625 MHz) and must be recomputed if the name changes. Compare
   the frequency in the Cardputer menu across nodes.

- The Cardputer can't join channels on-device (docs: phone/web only), but the CLI
  over USB-C works.
- All nodes must show identical channel name and key; a mismatch means silent
  no-traffic.
- It must stay the primary channel: nothing leaks to the public LongFast mesh, the
  Cardputer keyboard sends to it by default, and the
  [Help Box](../help-box/README.md) always sends on channel 0.

## 4. Basic messaging

- Cardputer to Cardputer: type on the main page, Enter sends. Check the delivery
  indicator on the sender and arrival on the other. Keep them a few metres apart.
- Cardputer to T3: with the T3 on the laptop,
  `meshtastic --port <T3> --sendtext "ping" --ack`, reply from the Cardputer,
  watch `meshtastic --port <T3> --listen`.
- Record quirks (menus only scroll forward, stray keypresses, screen stays on
  while serial is attached).

## 5. Logger smoke test

```bash
python packet_logger.py --out smoke.csv     # gateway T3 on USB
```

Send a few messages from a Cardputer and confirm rows with SNR and RSSI. On macOS
the port is `/dev/cu.usbserial-*` or `/dev/cu.usbmodem*`; compare `ls /dev/cu.*`
before and after plugging in.

CSV columns: `time_utc, packet_id, from, to, portnum, channel, rssi, snr,
hop_start, hop_limit, hops_taken, relay_node, via_mqtt, lat, lon, text`.
`lat`/`lon` are the sender's last seen position.

## 6. Solo range test

One person, fixed nodes left in place, walking with a GPS Cardputer.

| Node | Setup |
|---|---|
| Gateway T3 | On laptop USB, fixed spot: `meshtastic --setlat <lat> --setlon <lon> --setalt <m>` |
| Relay T3 | On a power bank at the candidate spot, as high as practical, antenna vertical, outdoors or in a window. Set its position the same way. Role `CLIENT` already rebroadcasts. |
| Walker Cardputer | GPS on, antenna clear of the body (commands below) |

```bash
meshtastic --set position.gps_mode ENABLED
meshtastic --set position.position_broadcast_smart_enabled false
meshtastic --set position.position_broadcast_secs 30
meshtastic --set position.gps_update_interval 30
meshtastic --ch-index 0 --ch-set module_settings.position_precision 32
```

The last line matters: a private channel defaults to position precision 13, which
blurs every broadcast to one cell of about a kilometre, so the map shows one dot.

Verify the key names with `meshtastic --get position` on your firmware;
smart-position options may suppress broadcasts while stationary. Wait for a GPS
fix (position visible in `--info` on another node, or on the Cardputer GPS page)
before leaving.

Optional numbered packets with the Range Test module (private channel only, and
turn it off afterwards on both):

| Node | Command |
|---|---|
| Walker | `meshtastic --set range_test.enabled true --set range_test.sender 30` |
| Gateway | `meshtastic --set range_test.enabled true` |
| Both, afterwards | `range_test.sender 0`, `range_test.enabled false` |

Runs, one variable at a time, same route, walker height and orientation:

| Run | Setup | Log |
|---|---|---|
| A | Gateway only. Walk out until packets stop, then about 200 m past last contact. | `rangeA.csv` |
| B | Relay at spot 1 | `rangeB1.csv` |
| C | Relay at spot 2 | `rangeC1.csv` |

Log per run: date/time, weather, gateway and relay positions and heights, antenna
type, preset, route. Then:

```bash
python plot_map.py rangeA.csv --out rangeA.html
```

Map tiles need internet. Compare the maximum distance of direct points
(`hops_taken` 0) with relayed ones (`hops_taken` > 0 or `relay_node` not the
gateway), and SNR against distance.

Caveats:

- The logger only records packets the gateway hears.
- A row's position is the walker's last broadcast: keep the 30 s interval and walk
  under about 1.5 m/s, or a point can be off by up to 45 m.
- A packet heard both directly and via relay shows as whichever copy arrived first.
- `hops_taken` needs the sender's `hop_start` (firmware 2.3 or later).

## Inventory

| ID | Type | Variant | Firmware | Node ID | Name | Notes |
|---|---|---|---|---|---|---|
| T3-1 | T3 v1.6.1 | 868/915 combined, run as US | 2.7.26 | `!06d59fa0` | t3-gw | Gateway |
| T3-2 | T3 v1.6.1 | 868/915 combined, run as US | 2.7.26 | `!06d78300` | t3-relay | Relay |
| T3-3 | T3 v1.6.1 | ? | ? | `!?` | | Help Box radio (likely) |
| CP-1 | Cardputer-ADV build | n/a | 2.7.26 | `!02e96640` | cp-1 | Arrived with a non-stock Meshtastic build (hwModel `HELTEC_MESH_SOLAR`); reflashed with official firmware |
| CP-2 | Cardputer-ADV build | n/a | 2.7.22 | `!857853d0` | cp-2 | |
| CP-3 | Cardputer-ADV build | n/a | 2.7.22 | `!857627cc` | cp-3 | |

## Results

| Result | Value |
|---|---|
| T3 frequency variants | first T3 is the combined 868/915 board; runs as region US |
| Cardputer to Cardputer messaging | works (cp-1, cp-2) on `mesh-lab` with `lora.channel_num 103` |
| Cardputer to T3 messaging | works, both directions, private channel, a few metres apart (SNR about 10, RSSI about -78 dBm) |
| Max range, gateway only | Texts from cp-1 reached the gateway T3 (in a window, moderately high) at -121 to -135 dBm, SNR down to -16 dB, i.e. the edge of LongFast decode. Farthest points were about 1 to 2 blocks in one direction and a low-lying field in another. All links direct (0 hops). Edge links were intermittent between walks. |
| Max range, with relay | not yet measured |
| Range limit | Looks set by the gateway end (ground-level clutter) more than the walker's elevation; a hill did not help. Unconfirmed until a relay at a high spot is tried. A car run is unnecessary: signal was lost on foot. |
| Position packets | Single-shot, so mostly lost near the edge; texts still arrive (retried) but carry a stale position. Use a phone location track by timestamp for true distances. |
| Interference | None evident near an electrical substation: noise floor estimate (`rssi - snr`) about -115 to -122 dBm at the far stops. A few early readings were higher. |
