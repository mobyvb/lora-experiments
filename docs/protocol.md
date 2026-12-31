# Message protocol

**Status: decided.** The Help Box sketch implements it
([protocol.h](../help-box/help_box/protocol.h) holds the codes and timing) and the
[simulator](../help-box/sim_gateway.py) speaks it. The workflows and bridge implement part of
it; see [the gap](#what-the-workflows-do-today).

## Box to gateway: `<code> <n>`

| Message | Meaning | Gateway action |
|---|---|---|
| `OK <n>` | Everyone here is fine | Answer the roll-call; outside one, record last-OK time |
| `HELP <n>` | Need help, no detail | Answer the roll-call; start dispatch |
| `HURT <n>` | Someone is injured (button: INJURED) | As HELP, top priority |
| `BOOT <n>` | Box powered up | Record health |

`<n>` is a per-box press counter, 0-99, kept in EEPROM and reused on resends.

## Gateway to box

| Message | Meaning | Box shows |
|---|---|---|
| `ACK <code> <n>` | Press recorded in Temporal | Light solid for 10 s |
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
| Give up (gave-up pattern) | 240 s |
| Late ACK after giving up | Still shows the acknowledged pattern (solid) |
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
  `COMING` again after it once a volunteer is assigned. Either clears the gave-up
  pattern; `DONE` does not.
- Health sweep: `BOOT` plus T3 device telemetry; flag silent over 6 h or battery
  under 30%. The box itself sends nothing about power.

## Radio constraints

From reading `meshtastic/firmware` and its docs.

| Constraint | Consequence |
|---|---|
| Serial TEXTMSG always broadcasts on channel 0 | Channel 0 must be the private community channel |
| TEXTMSG output does not say DM or broadcast | The box accepts any sender, so a chat message such as `DONE` can clear its status |
| `want_ack` gives up after about 3 tries; a T3 cannot be a Store & Forward server | Workflows resend to offline nodes themselves |
| Power saving disables serial | The Help Box T3 stays awake |
| Each companion reset makes the T3 send one empty text | The gateway ignores any text that isn't a valid code |

## Handhelds

Cardputers send free text:

| Message | From | Routed to |
|---|---|---|
| `OK`, `HELP <need>`, `HURT` | Household | `rollcall-active`; with no roll-call running, `HELP` and `HURT` start a new `req-<code>` and `OK` is only recorded |
| `NEED <what>` | Anyone | New `req-<code>` |
| `Y`, `N` | Volunteer with an offer out | The request offering to that sender |
| `DONE` | Volunteer with an assigned request | The request assigned to that sender |

Offers read `Request <code>: <need>. Reply Y or N`; the assignment text says
`Reply DONE when finished`. The router finds the request by Temporal search
attributes (`MeshOfferNode`, `MeshVolunteerNode`). With no match the reply is
ignored. With several open requests the sender is texted the codes and must
reply `Y <code>`, `N <code>` or `DONE <code>`, which always works.

Open: Cardputers could send the box codes as preset messages.

## What the workflows do today

| Area | Today | Protocol needs |
|---|---|---|
| Roll-call ping to a box | `RC <id>` without the bell character | With the bell |
| Pings | 2, then escalate | Resend until answered or deadline |
| `HURT` priority | Same as `HELP` in workflows | Top priority |
| Second reply from a household | A HELP or HURT after OK starts a request; other repeats ignored | Later press wins |
| `RC END` | None | Required |
| Requester feedback | Free-text sentences | `COMING`, `STILL LOOKING`, `DONE` |
