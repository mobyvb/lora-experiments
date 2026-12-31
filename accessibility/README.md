# Accessibility design notes

Goal: a community where only one person is technical can use and rely on the
system. Households never learn LoRa, Meshtastic or Temporal. These are design
notes; what is built is in [help-box/](../help-box/README.md) and
[coordinator-board/](../coordinator-board/README.md).

## Rules for household interfaces

- One press sends one fixed code. No menus, typing or settings in the home.
- The device asks and the person answers.
- "Sent" and "heard" look different: green only when the gateway has the press.
  The colours are the design for a finished box; the Uno prototype uses its single
  built-in LED with a distinct pattern per state ([help-box/](../help-box/README.md)).
- Each button has a colour, a shape and a word.
- Dark means broken: an idle box blips its light every few seconds.

## Concepts, in build order

| Rank | Concept | Verdict |
|---|---|---|
| 1 | Three-button Help Box (T3, big buttons, light, sound) | Prototype first |
| 2 | Voice prompts on the box | Second; helps low vision and low literacy |
| 3 | E-ink status strip | Third; holds text without power |
| 4 | Cardputer with printed key caps and preset messages | Volunteers and coordinator only |
| 5 | Old phone with the Meshtastic app | Fallback; pairing and charging fail quietly |
| 6 | One-button INJURED pendant | Later |

A companion board is used because stock Meshtastic can't map several buttons to
fixed messages. The prototype is an Arduino sketch on an Uno with three switches,
the built-in LED and an active buzzer, linked to the T3's Serial module (TEXTMSG)
at 9600 baud; a XIAO RP2040 is the candidate board for a finished box.

## What the technical person needs

| Need | Design | Status |
|---|---|---|
| Provisioning | One command: flash, apply a golden config, name, add to roster, print label and card | Planned |
| Factory test | Press each button; check the gateway heard and the box went green | Planned |
| Roster | One file mapping node ID to household | Built |
| Health checks | Flag boxes silent 6 h, battery under 30%, or no check-in after reboot | Built (silent 6 h and battery under 30%; no reboot check-in alert) |
| Drills | Monthly practice roll-call that dispatches nobody | Built (started by hand; no monthly schedule) |
| Coordinator board | One tile per household on the gateway's Wi-Fi | Built |
| Printed cards | Household card, coordinator card, technical runbook | Planned |

The Temporal Web UI is for the technical person only.

Household card draft (the design for a finished box): "When it beeps, press the button that fits. Green light
means we heard you. Red light means we didn't hear you: press again, then go to
your contact neighbour." Back: "Orange blink means low battery: plug it in. Box
dark: call [technical person]."

## Reliability

- Wall power with a LiPo on the T3's charger; no power banks or solar in
  households. The prototype has neither the LiPo nor power sensing.
- Always awake (power saving disables serial); bench-measure current before
  choosing a battery.
- Self-check at power-up, then `BOOT`; green proves the path end to end.
- Antenna fixed to the case so it can't be left off.
- Lip around HELP and INJURED plus a 1 s hold against stray presses.
- Bluetooth off; provisioning reapplies the golden config.
- Workflows resend to offline boxes.

## Printed case (design brief, not built)

PETG sloped desk console, about 20 degrees: three buttons in a row (circle OK,
triangle NEED HELP, plus INJURED, with raised words), light ring above under a
1 mm diffuser, SMA antenna at the top rear, screwed battery bay, wall keyholes,
card pocket, no power switch. Print a button-hole test plate first.
