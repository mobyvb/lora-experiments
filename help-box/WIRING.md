# Help Box prototype: wiring and T3 setup

Prototype hardware: an Arduino Uno with three push switches, its built-in LED and an active
buzzer, wired to a LILYGO T3 v1.6.1 running official Meshtastic. Everything sits on a
solderless breadboard. A NeoPixel strip is an optional add-on, off by default
(`PIXEL_COUNT 0`).

A genuine Uno shows up on macOS as `/dev/cu.usbmodem*`; clones usually as
`/dev/cu.usbserial-*`. `ls /dev/cu.*` lists both.

## Pins

| Uno pin | Goes to | Notes |
|---|---|---|
| D2 | **OK** switch, other leg to GND | Tap. Internal pull-up, no resistor |
| D3 | **HELP** switch, other leg to GND | Hold 1 s |
| D4 | **INJURED** switch, other leg to GND | Hold 1 s. Sends `HURT` |
| D13 | Built-in **L** LED | The only light. Not PWM, so idle is a short blip instead of breathing |
| D7 | Red LED (optional) | Through ~330 Ω to GND; set `LED_RED_PIN 7`. Without it, red states (hold, failed) show on L |
| D8 | Active buzzer red lead, through **100 Ω** | Black lead to GND. The buzzer draws over 20 mA on its own; the resistor keeps the pin safe |
| D11 | T3 **IO4** (T3 TX) | SoftwareSerial RX, direct wire |
| D12 | Divider → T3 **IO34** (T3 RX) | SoftwareSerial TX, 5 V → 3.3 V divider below |
| GND | T3 GND | Common ground is required |
| D5 | NeoPixel DIN through ~330 Ω (optional) | Set `PIXEL_COUNT`; up to ~8 pixels can run from the Uno's 5V pin |

All pins are in the sketch's config block.

## Uno D12 (5 V) → T3 IO34 (3.3 V)

The ESP32 on the T3 is 3.3 V only. Never wire D12 straight to IO34.

```
Uno D12 ──[ 1 kΩ ]──┬───────────► T3 IO34
                    │                │
                 [ 2 kΩ ]        [ 10 kΩ ]
                    │                │
Uno GND ────────────┴── T3 GND    T3 3.3V
```

- The 1 kΩ / 2 kΩ divider gives 5 V × 2/3 = 3.33 V. Measure the junction with the Uno running
  (D12 idles high) before connecting IO34: expect 3.2–3.4 V.
- The 10 kΩ pull-up to the T3's 3.3V holds IO34 high when the Uno is off. IO34 has no internal
  pull-up, and a serial line reads any low as the start of a byte.
- Every connection to IO34 must be firm: a header socket or a Dupont jumper, not a wire wrapped
  round the pin. A contact that flickers reads as bytes, and the T3 sends each burst as a text.

T3 IO4 → D11 needs no parts: the T3's 3.3 V high clears the Uno's 3.0 V input threshold.

On the T3 v1.6.1 header, IO34 sits between RST and IO35, and 3.3V sits between two GND pins.
IO4 and IO34 are unused by Meshtastic and LilyGO on this board (`meshtastic/firmware`
`variants/esp32/tlora_v2_1_16/variant.h`; LilyGO `LilyGo-LoRa-Series` `T3_V1_6_SX1276`).

## Power

- Uno: USB from the laptop (debug log) or a 5 V supply.
- T3: its own USB-C. Its antenna must be on before it is powered.
- Power the Uno first, or both together. Each time the Uno starts or resets, its pins float
  for a moment and the T3 sends one text holding a single zero byte, which is not a valid code.

## T3 Meshtastic setup

Replace `/dev/cu.usbserial-XXXX` with the T3's port. The device reboots after config changes;
wait for it before the next command.

1. Serial module: TEXTMSG at 9600 baud, RX on IO34, TX on IO4.

   ```bash
   meshtastic --port /dev/cu.usbserial-XXXX --set serial.enabled true --set serial.mode TEXTMSG --set serial.baud BAUD_9600 --set serial.rxd 34 --set serial.txd 4
   ```

2. Stay awake (power saving turns the serial link off), Bluetooth off, battery telemetry on.

   ```bash
   meshtastic --port /dev/cu.usbserial-XXXX --set power.is_power_saving false --set bluetooth.enabled false --set telemetry.device_telemetry_enabled true --set telemetry.device_update_interval 900
   ```

3. Private primary channel. TEXTMSG always broadcasts on channel 0, so channel 0 must be the
   community's private channel, never the default public one. Set it up as
   [radios/README.md](../radios/README.md) describes (section 3, "Private channel"), the one place
   channels are created; the Help Box T3 joins it like every other node.

4. Check it took: `serial` should show the values above, and channel index 0 the private channel.

   ```bash
   meshtastic --port /dev/cu.usbserial-XXXX --info
   ```

With Bluetooth off, the phone app can't reach this radio; use the CLI over USB.

## Flashing the sketch

Use the Arduino IDE (board "Arduino Uno"), or its bundled CLI. From this folder:

```bash
"/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli" compile --upload -v --fqbn arduino:avr:uno -p /dev/cu.usbmodemXXXX help_box
```

A good upload ends with `avrdude done`. If it stalls at `not in sync`, close anything holding
the port (a serial monitor), unplug and replug the Uno, and retry.

Debug log at 115200 baud:

```bash
"/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli" monitor -p /dev/cu.usbmodemXXXX -c baudrate=115200
```

It prints presses (`press HELP`), sends (`tx HELP 28 resend 0`), received lines
(`rx GW1: ACK HELP 28`), actions (`act acked`) and light states (`state sending`).

## Testing by hand over the mesh

With the box and T3 wired, any other node on the channel can play the gateway while
`GATEWAY_NAME` is `""`. Reply to `HELP 28` with `ACK HELP 28` (code and number both). To watch
the raw packets, plug another node into the laptop and run:

```bash
meshtastic --port /dev/cu.XXXX --listen
```

## Testing without a radio (simulator)

Set `LINK_OVER_USB 1` in the sketch, upload, then run the simulator on the Uno's port. The
box's debug lines show in the simulator, prefixed `#`.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python sim_gateway.py --list
```

```bash
.venv/bin/python sim_gateway.py --port /dev/cu.usbmodemXXXX --baud 9600
```
