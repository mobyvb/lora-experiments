# Demo flows

One section per demo scenario. Message codes are in [protocol.md](protocol.md).

## Processes and task queues

The gateway runs four services ([gateway/README.md](../gateway/README.md)). Only the bridge touches the radio.

```mermaid
flowchart LR
  radios[Field radios] <-->|LoRa| t3[Gateway T3]
  subgraph gw[Gateway machine]
    bridge["mesh-radio-bridge<br/>send_text worker + router"]
    server[("temporal-dev<br/>SQLite dev.db")]
    worker["mesh-workflow-worker<br/>workflows + roster activities"]
    board[mesh-coordinator-board]
  end
  t3 <-->|USB serial| bridge
  bridge <-->|"polls radio-gw1"| server
  bridge -->|"signal, signal-with-start,<br/>list_workflows"| server
  worker <-->|"polls mesh-workflows"| server
  board <-->|"start, query, list,<br/>terminate (Cancel, Reset)"| server
```

In the diagrams below, an arrow from a workflow to a radio is a `send_text` activity on `radio-gw1`, sent by the bridge as a direct message through the gateway T3.

## 1. Roll-call

The board starts `RollCallWorkflow`, which runs one child per household and texts the coordinator when all of them finish.

```mermaid
sequenceDiagram
  participant Board as Coordinator board
  participant RC as RollCallWorkflow<br/>rollcall-active
  participant HC as HouseholdCheckWorkflow<br/>one per household
  participant B as Bridge (radio-gw1)
  participant H as Household radio
  participant C as Coordinator radio

  Board->>RC: start (roll_call_id)
  RC->>HC: start child (roll_call_id-household)
  loop up to 2 pings, while no reply
    HC->>B: send_text activity
    Note over B,H: Cardputer: "Roll call: reply OK, HELP #lt;need#gt; or HURT"<br/>Help Box: "RC #lt;id#gt;"
    B->>H: text over LoRa (want_ack)
    H-->>B: radio ack
    opt household replies
      H->>B: OK, HELP water or HURT
      B->>RC: route_inbound, signal reply
      RC->>HC: signal reply
    end
    Note over HC: wait up to 30 s for the reply<br/>(a reply stops the wait and further retries; a send already on air still finishes)
  end
  opt silent (ESCALATED), HELP or HURT
    HC->>HC: start child DispatchRequestWorkflow<br/>req-#lt;code#gt;, signal requested
  end
  HC-->>RC: HouseholdResult
  RC->>C: "Roll call done: 1 ESCALATED, 3 OK"
```

- The request outlives the roll-call (parent close policy `ABANDON`) and continues as in [scenario 2](#2-help-request-with-bare-replies). A silent household is sent no request updates.
- A HELP or HURT from a household that already answered OK also starts a request while the roll-call is running.
- The board reads the `households`, `details` and `drill` queries. **Reset board** terminates the running roll-call (and with it the household checks) and every running `DispatchRequestWorkflow`, and hides earlier runs. It leaves `box-health` running.
- **Cancel roll-call** terminates the roll-call and its household checks. No summary is texted, and help requests it started keep running. **Cancel request** terminates one request.

## 2. Help request with bare replies

Outside a roll-call, `HELP` or `NEED` starts a request that offers itself to one volunteer at a time, nearest first (roster order when the requester's position is unknown).

```mermaid
sequenceDiagram
  participant R as Requester Cardputer
  participant B as Bridge + router
  participant D as DispatchRequestWorkflow<br/>req-#lt;code#gt;
  participant V1 as Volunteer 1
  participant V2 as Volunteer 2

  R->>B: HELP water (or NEED water)
  B->>D: signal-with-start, signal requested
  D->>R: "Request #lt;code#gt; received, finding help"
  D->>V1: "Request #lt;code#gt;: HELP water. Reply Y or N"
  Note over D: MeshOfferNode = volunteer 1
  alt replies N, or no reply in 30 s
    D->>V2: same offer
    Note over D: MeshOfferNode = volunteer 2
  end
  V2->>B: Y
  B->>D: find by MeshOfferNode, signal volunteer_reply
  Note over D: ASSIGNED, MeshVolunteerNode = volunteer 2
  D->>V2: "Request #lt;code#gt; is yours. Reply DONE when finished"
  D->>R: "Request #lt;code#gt;: #lt;name#gt; is on the way"
  V2->>B: DONE
  B->>D: find by MeshVolunteerNode, signal done
  D->>R: "Request #lt;code#gt; closed"
  Note over D: COMPLETED (STALE if no DONE within 1 h)
```

For a `NEED` message the offer reads `Request <code>: water`.

### Which request a reply goes to

```mermaid
flowchart TD
  in["Y, N or DONE"] --> code{"code given?<br/>e.g. Y 1a2b"}
  code -->|yes| sig["signal req-&lt;code&gt;"]
  code -->|no| q{"running requests matching<br/>MeshOfferNode (Y, N) or<br/>MeshVolunteerNode (DONE)"}
  q -->|one| sig
  q -->|none| ign[ignored]
  q -->|several| notice["NoticeWorkflow texts the sender:<br/>Several open requests. Reply Y &lt;code&gt;: 1a2b, 3c4d"]
```

### No volunteer accepts

```mermaid
sequenceDiagram
  participant R as Requester
  participant D as DispatchRequestWorkflow
  participant C as Coordinator radio

  Note over D: every volunteer said N or timed out
  D->>R: "Request #lt;code#gt;: no volunteer available"
  D->>C: "Request #lt;code#gt; unassigned: HELP water"
  Note over D: UNASSIGNED
```

## 3. Drill

**Start drill** runs the same workflows with `drill: true`: nobody is paged and no requests are started.

```mermaid
sequenceDiagram
  participant Board as Coordinator board
  participant RC as RollCallWorkflow<br/>drill
  participant HC as HouseholdCheckWorkflow
  participant H as Household radio
  participant BH as BoxHealthWorkflow
  participant C as Coordinator radio

  Board->>RC: start (drill: true)
  RC->>HC: start children
  HC->>H: "RCD #lt;id#gt;" (box) or<br/>"Drill roll call: reply OK, HELP #lt;need#gt; or HURT"
  alt replies OK, HELP or HURT
    H->>BH: signal pressed (from the router)
    H->>RC: signal reply (from the router)
    RC->>HC: signal reply
    Note over RC: tally and details record the reply.<br/>No DispatchRequestWorkflow.
  else silent after 2 pings
    Note over HC: NO_ANSWER
  end
  HC-->>RC: HouseholdResult
  RC->>C: "Drill done: 1 HELP, 1 NO_ANSWER, 2 OK"
```

A `NEED` sent during a drill, or a `HELP` sent after the drill finishes, is a real request.

## 4. Help Box press

The Uno writes `<code> <n>` to its T3, which broadcasts it on channel 0. The bridge ACKs each press after the signal succeeds, and the box clears its pending press.

```mermaid
sequenceDiagram
  participant U as Arduino Uno
  participant T as Help Box T3
  participant B as Gateway T3 + bridge
  participant BH as BoxHealthWorkflow<br/>box-health
  participant RC as RollCallWorkflow
  participant D as DispatchRequestWorkflow

  U->>T: "BOOT 27" (serial, TEXTMSG, 9600)
  T->>B: LoRa, channel 0
  B->>BH: signal heard (boot)
  Note over U: button press
  U->>T: "HELP 28"
  T->>B: LoRa, channel 0
  B->>BH: signal pressed (HELP)
  alt roll-call running
    B->>RC: signal reply (HELP)
  else no roll-call
    B->>D: signal-with-start req-#lt;code#gt;
    D->>T: "Request #lt;code#gt; received, finding help"<br/>(box ignores it)
  end
  B->>T: "ACK HELP 28" (DM, after the signal succeeded)
  T->>U: ACK HELP 28
  Note over U: light solid for 10 s
```

If the ACK is lost, the box resends at 30, 90 and 210 s with the same `<n>`; the bridge ACKs every copy and signals only the first.

- `BOOT` is ACKed the same way.
- The bridge dedupes the signal on (node, code, `<n>`) for 10 minutes, recorded only after the signal succeeds; a failed signal is not ACKed, so the next resend retries it.
- The workflows receive the code without `<n>`.
- `RC END`, `COMING`, `STILL LOOKING` and `DONE` to the box are not built. See [protocol.md](protocol.md#what-the-workflows-do-today).

## 5. Durability: unplugged radio and power cut

A pending `send_text` is state on the Temporal server, so it survives the bridge exiting and the machine restarting.

```mermaid
sequenceDiagram
  participant SD as systemd
  participant S as temporal-dev<br/>/var/lib/temporal/dev.db
  participant W as Workflow worker
  participant B as Bridge
  participant H as Household radio

  Note over S,B: roll-call running
  Note over B: gateway T3 unplugged
  B->>B: watchdog: /dev/t3-gw1 gone, exit 1
  SD->>B: restart every 5 s (fails: no port)
  W->>S: schedule send_text on radio-gw1
  Note over S: no worker on radio-gw1: the task waits.<br/>No schedule-to-start timeout.
  Note over SD,B: power cut, then boot with the T3 plugged in
  SD->>S: start, load dev.db
  SD->>W: start
  SD->>B: start
  W->>S: poll mesh-workflows, replay history as needed
  B->>S: poll radio-gw1
  S->>B: pending send_text
  B->>H: ping
  H-->>B: radio ack
  B->>S: activity completed, roll-call continues
```

| `send_text` setting | Value |
|---|---|
| Start-to-close timeout (per attempt) | 30 s |
| Bridge wait for the radio ack | 25 s (`ACK_TIMEOUT`) |
| Attempts | 5 |
| Backoff | 2 s, doubling, 30 s maximum |

An attempt in flight when the radio or power goes counts as one of the five and is retried. When all five fail, the workflow logs it and moves on.

## 6. Box health

`BoxHealthWorkflow` (`box-health`) is signal-with-started by the first packet the bridge handles, and sweeps once a day.

```mermaid
sequenceDiagram
  participant N as Mesh node
  participant B as Bridge + router
  participant BH as BoxHealthWorkflow
  participant Board as Coordinator board
  participant T as Technical contact radio

  N->>B: any packet (incl. T3 telemetry)
  B->>BH: signal-with-start heard<br/>(once per 10 min, or with a battery level)
  N->>B: OK, HELP or HURT
  B->>BH: signal-with-start pressed
  Board->>BH: query boxes
  loop every 24 h from the workflow's first start
    BH->>BH: load_roster, check device=box households
    opt technical contact set and problems found
      BH->>T: "Box check: #lt;name#gt; silent 7h"
    end
    BH->>BH: continue-as-new (boxes, next_sweep_at)
  end
```

- The sweep reports boxes never heard, silent over 6 h, or with battery under 30%.
- The [demo roster](../gateway/config/demo-roster.csv) has no `technical` role, so the sweep texts nobody.
- The board applies its own silent and low-battery flags to every household, whatever the device.
- Continue-as-new also happens early if Temporal suggests it for history size.
