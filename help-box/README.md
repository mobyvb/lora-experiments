# Help Box prototype

A household box with three buttons (OK, HELP, INJURED), two LEDs and sound, wired
to a T3 running official Meshtastic. **Built and tested against a simulator only:
nothing has been flashed or configured on any device.**

| Path | What it is |
|---|---|
| [help_box/](help_box/) | Arduino sketch and `protocol.h` |
| [WIRING.md](WIRING.md) | Wiring, T3 config, flashing |
| [sim_gateway.py](sim_gateway.py) | Laptop stand-in for the T3 and gateway |
| [host_test/](host_test/) | The real sketch built for macOS, run against the simulator |

Protocol: [docs/protocol.md](../docs/protocol.md). Design:
[accessibility/](../accessibility/README.md).

## Build order

1. Test on the RedBoard with the simulator ([WIRING.md](WIRING.md#testing-without-a-radio-simulator)).
2. Configure the T3 ([WIRING.md](WIRING.md#t3-meshtastic-setup)).
3. Wire the RedBoard to the T3, divider included ([WIRING.md](WIRING.md#pins)).
4. Flash the default build ([WIRING.md](WIRING.md#flashing-the-sketch)).

## Tests (from this folder)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/python -m pytest -q test_sim_gateway.py
host_test/run.sh    # needs a C++ compiler and the .venv above; real clock, about 85 s
```

## Behaviour

| Item | Behaviour |
|---|---|
| Sound | MIDI notes to a synth by default (no buzzer on the shield). In this mode there is no debug log |
| NeoPixel strip | Supported, off until `PIXEL_COUNT` is set; needs the Adafruit NeoPixel library |
| Display priority | hold > failed > sending > acked > roll-call > drill > still-looking > coming > low battery > idle |
| Gateway filter | `GATEWAY_NAME ""` accepts any sender |
| Low battery | Needs a power sense input the prototype does not have by default |

## Not tested

- Anything on hardware: buttons, LEDs, MIDI notes, SoftwareSerial timing, the
  divider.
- T3 TEXTMSG behaviour: does it print a newline after `Name: text`, and does it
  strip a trailing newline?
- The full red (give-up) path against the simulator in real time (fake clock only).
- NeoPixel strip, piezo, `POWER_SENSE_PIN`, XIAO RP2040 build.
- The Meshtastic CLI commands in WIRING.md: syntax checked against docs, never run.

NeoPixel updates block interrupts on AVR and can corrupt an incoming serial byte;
mitigated, not eliminated.

Previously compiled for `arduino:avr:uno` with `arduino-cli`: default (MIDI) build
9292 B flash, 482 B RAM.
