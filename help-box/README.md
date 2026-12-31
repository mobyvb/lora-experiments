# Help Box prototype

A household box with three buttons (OK, HELP, INJURED), a light and a buzzer: an Arduino Uno
wired to a T3 running official Meshtastic. Tested end to end over the mesh on a breadboard.

| Path | What it is |
|---|---|
| [help_box/](help_box/) | Arduino sketch and `protocol.h` |
| [WIRING.md](WIRING.md) | Wiring, T3 config, flashing, testing by hand |
| [sim_gateway.py](sim_gateway.py) | Laptop stand-in for the T3 and gateway |
| [host_test/](host_test/) | The real sketch built for macOS, run against the simulator |

Protocol: [docs/protocol.md](../docs/protocol.md). Design:
[accessibility/](../accessibility/README.md).

## Build order

1. Configure the T3 ([WIRING.md](WIRING.md#t3-meshtastic-setup)).
2. Wire the Uno: switches, buzzer, then the T3 link with its divider and pull-up
   ([WIRING.md](WIRING.md#pins)).
3. Flash the sketch ([WIRING.md](WIRING.md#flashing-the-sketch)) and test by hand over the mesh
   ([WIRING.md](WIRING.md#testing-by-hand-over-the-mesh)).
4. Add the T3's node ID to the [gateway roster](../gateway/README.md#8-end-to-end-demo) with role
   `household`, device `box`.

## Tests (from this folder)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/python -m pytest -q test_sim_gateway.py
host_test/run.sh    # needs a C++ compiler and the .venv above; real clock, about 85 s
```

## Behaviour

| Item | Behaviour |
|---|---|
| Light | The Uno's built-in LED. Hold: blinks faster as it fills. Sending: fast blink. Gave up: three flashes, repeating. Acknowledged: solid for 10 s. Roll-call: 1 s blink. Drill: double blink. Still looking: slow even blink. Help coming: mostly on. Low battery: short pulse. Idle: brief blip every 4 s |
| Sound | Active buzzer: a beep at power-up, a long beep on acknowledgement, three beeps on giving up. Roll-call: a short then a long beep, repeating every 30 s until a press. Drill: one short beep |
| NeoPixel strip | Supported, off until `PIXEL_COUNT` is set; needs the Adafruit NeoPixel library |
| Display priority | hold > failed > sending > acked > roll-call > drill > still-looking > coming > low battery > idle |
| Gateway filter | `GATEWAY_NAME ""` accepts any sender |
| Low battery | Needs a power sense input the prototype does not have by default |

## Tested on hardware

Uno and T3 on a breadboard, against the gateway or another node standing in for it:

- Switches; OK tap; HELP and INJURED hold.
- Box → T3 → mesh: `BOOT`, `OK`, `HELP` and `HURT` arrive as clean text.
- Mesh → T3 → box: `ACK <code> <n>` stops resends; other text is ignored.
- Resend with the same number 30 s after an unanswered press.
- Buzzer beeps, and the light pattern for each state.
- Against the gateway: a press reaches it and the bridge's `ACK` stops the resends.

## Not tested

- The give-up path and later resends on hardware; covered by the host test only.
- Roll call, drill and the status messages on hardware; covered by the host test only.
- The NeoPixel strip, a red LED, `POWER_SENSE_PIN`, an XIAO RP2040 build.

NeoPixel updates block interrupts on AVR and can corrupt an incoming serial byte;
mitigated, not eliminated.
