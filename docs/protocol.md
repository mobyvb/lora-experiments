# Message protocol

**Status: proposal, not decided.** The Help Box sketch implements it
([protocol.h](../help-box/help_box/protocol.h) holds the codes and timing) and the
[simulator](../help-box/sim_gateway.py) speaks it. The workflows and router do not
yet; see [the gap](#what-the-workflows-do-today). No real bridge exists.

## Box to gateway: `<code> <n>`

| Message | Meaning | Gateway action (proposed) |
|---|---|---|
| `OK <n>` | Everyone here is fine | Answer the roll-call; outside one, record last-OK time |
| `HELP <n>` | Need help, no detail | Answer the roll-call; start dispatch |
| `HURT <n>` | Someone is injured (button: INJURED) | As HELP, top priority |
| `BOOT <n>` | Box powered up | Record health |

`<n>` is a per-box press counter, 0-99, kept in EEPROM and reused on resends.

## Gateway to box

| Message | Meaning | Box shows |
|---|---|---|
| `ACK <code> <n>` | Press recorded in Temporal | Green for 10 s |
| `RC <id>` (with bell character) | Roll-call is asking | Asking; sound repeats every 30 s until a press |
| `RCD <id>` | Drill roll-call | Drill pattern, one soft beep |
| `RC END <id>` | Roll-call closed | Back to idle |
| `COMING` | A volunteer is coming | Help coming |
| `STILL LOOKING` | No volunteer yet | Still looking |
| `DONE` | Request closed | Clears COMING and STILL LOOKING |

Format rules:

- Words separated by single spaces; extra words make the line chat, which is
  ignored.
- `<id>` is alphanumeric, 8 characters max.
- Lines over 63 characters are ignored by boxes.
- The box sees gateway text as `ShortName: text`.

## Timing

| Item | Value |
|---|---|
| Minimum gap between sends | 10 s |
| Sends without ACK | At 0, 30, 90 and 210 s |
| Give up (red) | 240 s |
| Late ACK after red | Still turns green |
| Later press with a different code | Replaces the pending one, new `<n>` |
| Same code while pending | Resends now, same `<n>` |

## What the bridge must do

1. Trim and drop control characters. The box writes bare text with no newline
   (TEXTMSG frames by 250 ms of idle).
2. ACK only after the signal or signal-with-start call returns. If it fails, a
   resend must retry it, so record the dedupe entry only after success.
3. Re-ACK every resend. Dedupe the signal, never the ACK.
4. Dedupe on (node, code, n) over about 10 minutes, because `n` wraps at 100.
5. ACK `BOOT` too.
6. Identify the box by sender node ID, and take names from the roster, never from
   Meshtastic device names.

## What the workflows should do

- A drill is a `RollCallWorkflow` input: record answers, never dispatch.
- HELP/HURT outside a roll-call start `DispatchRequestWorkflow`, which must accept
  an unspecified need (a volunteer visits).
- Later press wins: OK then HURT upgrades the state and starts dispatch.
- Resend `RC` with the same id until answered or timed out (a repeat makes the box
  ask again).
- Send requester feedback in order: `STILL LOOKING` shows over `COMING`, so send
  `COMING` again after it once a volunteer is assigned. Either clears red; `DONE`
  does not clear red.
- Health sweep: `BOOT` plus T3 device telemetry; flag silent over 6 h or battery
  under 30%. The box itself sends nothing about power.

## Radio constraints

From reading `meshtastic/firmware` and its docs.

| Constraint | Consequence |
|---|---|
| Serial TEXTMSG always broadcasts on channel 0 | Channel 0 must be the private community channel |
| TEXTMSG output does not say DM or broadcast | Set the gateway ShortName (`GW1`) in the box's `GATEWAY_NAME`, or any chat "DONE" clears its status |
| `want_ack` gives up after about 3 tries; a T3 cannot be a Store & Forward server | Workflows resend to offline nodes themselves |
| Power saving disables serial | The Help Box T3 stays awake |
| Each companion reset makes the T3 send one empty text | The gateway ignores any text that isn't a valid code |

## Handhelds

Cardputers and the current router use free text:

| Message | From | Routed to |
|---|---|---|
| `OK`, `HELP <need>`, `HURT` | Household | `rollcall-active` |
| `NEED <what>` | Anyone | New `req-<code>` |
| `Y <code>`, `N <code>` | Volunteer | `req-<code>` |
| `DONE <code>` | Volunteer | `req-<code>` |

The research notes also propose that Cardputers send the box codes as preset
messages, so the bridge parses one vocabulary. Open.

## What the workflows do today

| Area | Today | Proposal needs |
|---|---|---|
| Argument after HELP | Read as the need | It is the press counter |
| HELP/HURT outside a roll-call | `no_workflow` | Start dispatch |
| Roll-call ping | `Roll call: reply OK, HELP <need> or HURT` | `RC <id>` |
| Roll-call id | `rc-<unix time>`, 13 characters (workflows demo) | Base36 of the Unix time, 6 lowercase alphanumerics (box limit 8); coordinator board done |
| Pings | 2, then escalate | Resend until answered or deadline |
| Second reply from a household | Ignored | Later press wins |
| ACK, `RC END`, drill, `BOOT` | None | Required |
| Requester feedback | Free-text sentences | `COMING`, `STILL LOOKING`, `DONE` |
