# Help Box prototype: wiring and T3 setup

Prototype hardware: SparkFun RedBoard (Uno-compatible) with the SparkFun MIDI Shield v1.5
(three buttons, green and red LEDs, MIDI OUT), wired to a LILYGO T3 v1.6.1 running official
Meshtastic. Alarm sounds go out of the shield's MIDI OUT to a synthesizer (`SOUND_MODE
SOUND_MIDI`, the default). A NeoPixel strip is an optional add-on, off by default
(`PIXEL_COUNT 0`). A piezo option (`SOUND_PIEZO`) is for the later XIAO box.

The RedBoard is an ATmega328P at 5 V and 16 MHz, Uno-compatible: build for "Arduino Uno".
Depending on revision its USB chip is an FTDI FT231X or a CH340. Either way it shows up as a
`/dev/cu.usbserial-*` port on macOS; `sim_gateway.py --list` shows which.

## Pins

| RedBoard pin | Goes to | Notes |
|---|---|---|
| D2 | Shield button 1: **OK** (tap) | On the shield, active low |
| D3 | Shield button 2: **HELP** (hold 1 s) | On the shield, active low |
| D4 | Shield button 3: **INJURED** (hold 1 s) | On the shield, active low |
| D6 | Shield green LED | On the shield, active low, PWM for the idle "breathing" |
| D7 | Shield red LED | On the shield, active low |
| D11 | T3 **IO4** (T3 TX) | SoftwareSerial RX, direct wire |
| D12 | Divider → T3 **IO34** (T3 RX) | SoftwareSerial TX, 5 V → 3.3 V divider below |
| GND | T3 GND | Common ground is required |
| D1 (on the shield) | MIDI OUT socket → synth MIDI IN | Sound in `SOUND_MIDI` mode; no wiring, it's on the shield |
| D5 | NeoPixel strip DIN, through ~330 Ω (optional) | Set `PIXEL_COUNT` to the strip's length |
| A2 | Piezo + (optional, `SOUND_PIEZO`, active piezo) | Set `BUZZER_PIN A2`; use a transistor if it draws more than ~20 mA |
| 5V / GND | Strip power (optional) | Keep `PIXEL_MAX_BRIGHTNESS` low: the Uno's 5 V pin can't feed a long strip at full white |

Button and LED pins come from SparkFun's own MIDI Shield example
(`sparkfun/MIDI_Shield`, `Firmware/buttons-N-pots/buttons-N-pots.ino`). Pins chosen to avoid:
D0/D1 (MIDI and USB), D8/D9 (the shield can be jumpered to run MIDI on them), A0/A1 (pots).

The link pins are in the sketch's config block if you need to move them.

## Uno TX (5 V) → T3 IO34 (3.3 V): resistor divider

The ESP32 on the T3 is 3.3 V only. Never wire D12 straight to IO34.

```
RedBoard D12 ──[ 1 kΩ ]──┬──► T3 IO34
                         │
                      [ 2 kΩ ]
                         │
GND ─────────────────────┴──── T3 GND
```

5 V × 2/(1+2) = 3.33 V. Other pairs with the same 1:2 ratio work (10 kΩ + 20 kΩ). If you only
have 2.2 kΩ for the bottom leg you get 3.44 V, still within the ESP32's limit. 4.7 kΩ + 10 kΩ gives 3.40 V.
Measure the IO34 side with a multimeter while D12 idles high (UART idle is high) before
connecting the T3.

T3 IO4 → D11 needs no parts: the T3's 3.3 V high is above the ATmega328P's 3.0 V input
threshold at 5 V. That margin is thin. If received text comes through garbled, add a level shifter.

## Pin check on the T3

- IO4 and IO34 are not used by Meshtastic or by LilyGO for this board. Sources checked
  2026-12-28: `meshtastic/firmware` `variants/esp32/tlora_v2_1_16/variant.h` (battery 35,
  I2C 21/22, LED 25, LoRa 23/26/32/33) and LilyGO's `LilyGo-LoRa-Series`
  `examples/Factory/utilities.h`, block `T3_V1_6_SX1276` (LoRa SPI 5/19/27/18, SD 15/2/14/13).
- IO34 is input-only on the ESP32, which suits RX. Meshtastic accepts `serial.rxd` 1–39 and
  `serial.txd` 1–33 (meshtastic.org Serial module docs).
- **Unverified:** where IO4 and IO34 sit on the T3's headers. Read the silkscreen on your
  board before wiring.

## Power

- RedBoard: USB from the laptop (debug log) or a 5 V wall adapter.
- T3: its own USB-C. Its antenna must be on before it is powered.
- Grounds joined as in the table.

## MIDI shield: sound, switch and debug log

From the shield's schematic (`sparkfun/MIDI_Shield` `Hardware/SparkFun_MIDI_Shield.sch`):
MIDI OUT is buffered straight from the hardware TX pin D1, with the default jumper traces
(SJ2). The RUN/PROG switch sits only on the MIDI IN → D0 path.

- Set the switch to **PROG**. The box never reads MIDI IN. In RUN, MIDI IN drives D0 and fights
  USB, so uploads fail, and so does the simulator over USB.
- In `SOUND_MIDI` mode the hardware serial port runs at 31250 baud for MIDI, so **there is no
  debug log** (debug text would reach the synth as junk). For a debug session build with
  `SOUND_NONE`. The simulator's USB mode (`LINK_OVER_USB 1`) also needs `SOUND_NONE`. The
  sketch refuses to compile `SOUND_MIDI` together with `LINK_OVER_USB 1`.
- MIDI can move to D9 without touching USB, but only by cutting SJ2's trace and soldering it
  across. Not needed for the prototype.
- Synth: MIDI channel 1 by default (`MIDI_CHANNEL` in the sketch). The box sends All Notes Off
  at power-up, so a stuck note clears on reset.

## T3 Meshtastic setup

Commands checked against the meshtastic.org docs source (`meshtastic/meshtastic` repo:
`configuration/module/serial.mdx`, `radio/power.mdx`, `radio/bluetooth.mdx`,
`module/telemetry.mdx`, `radio/channels.mdx`, `software/python-cli/index.mdx`), 2026-12-28.
They have not been run on a device yet. Replace `/dev/cu.usbserial-XXXX` with the T3's port
(`meshtastic --port ... --info` confirms you have the right one). The device reboots after
config changes; wait for it before the next command.

1. Serial module: TEXTMSG at 9600 baud, RX on IO34, TX on IO4.

   ```bash
   meshtastic --port /dev/cu.usbserial-XXXX --set serial.enabled true --set serial.mode TEXTMSG --set serial.baud BAUD_9600 --set serial.rxd 34 --set serial.txd 4
   ```

2. Stay awake (power saving turns the serial link off), Bluetooth off, battery telemetry on.

   ```bash
   meshtastic --port /dev/cu.usbserial-XXXX --set power.is_power_saving false --set bluetooth.enabled false --set telemetry.device_telemetry_enabled true --set telemetry.device_update_interval 900
   ```

3. Private primary channel. TEXTMSG always broadcasts on channel 0, so channel 0 must be the
   community's private channel, never the default public one. Every node needs the same
   channel. Copy it from the gateway T3 instead of generating a new key per box:

   ```bash
   meshtastic --port /dev/cu.usbserial-GATEWAY --info
   ```

   Copy the "Primary channel URL" from that output, then on the Help Box T3:

   ```bash
   meshtastic --port /dev/cu.usbserial-XXXX --seturl 'https://meshtastic.org/e/#...'
   ```

   `--seturl` replaces the LoRa config and all channels. Only if no private channel exists yet,
   create one on the gateway first:

   ```bash
   meshtastic --port /dev/cu.usbserial-GATEWAY --ch-set name Community --ch-set psk random --ch-index 0
   ```

4. Check it took:

   ```bash
   meshtastic --port /dev/cu.usbserial-XXXX --get serial --get power.is_power_saving
   ```

## Flashing the sketch

Use the Arduino IDE (board "Arduino Uno"), or its bundled CLI:

```bash
"/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli" compile --fqbn arduino:avr:uno help_box
```

```bash
"/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli" upload --fqbn arduino:avr:uno -p /dev/cu.usbserial-REDBOARD help_box
```

Debug log at 115200 baud (only in `SOUND_NONE` or `SOUND_PIEZO` builds):

```bash
"/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli" monitor -p /dev/cu.usbserial-REDBOARD -c baudrate=115200
```

## Testing without a radio (simulator)

Two ways to connect the laptop simulator (`sim_gateway.py`) in place of the T3:

- **RedBoard USB, no extra parts:** set `LINK_OVER_USB 1` and `SOUND_MODE SOUND_NONE`, upload, then run the
  simulator on the RedBoard's port. The box's debug lines show in the simulator, prefixed `#`.
- **USB-serial adapter, same wiring as the T3:** keep `LINK_OVER_USB 0`, and wire adapter TX →
  D11, adapter RX ← D12, GND ↔ GND. A 5 V adapter needs no divider; a 3.3 V one needs the same
  divider on D12. Sounds play on the synth (`SOUND_MIDI`), or build `SOUND_NONE` to get the
  debug log on the RedBoard's own USB.

```bash
cd help-box && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python sim_gateway.py --list
```

```bash
.venv/bin/python sim_gateway.py --port /dev/cu.usbserial-XXXX --baud 9600
```

Use `--baud 9600` in both modes; the sketch runs the link at 9600 either way.
