# Gateway runbook: Beelink Mini S, Ubuntu 24.04 LTS

Status: runs on the author's Beelink: `setup.sh`, the four services, LAN access
to the Temporal UI and coordinator board, the clean-reboot test (A), the
no-internet test (C), the power-pull test (B), and the T3 on `/dev/t3-gw1` via
`--by-serial`, including the replug/reboot check (D).

Files used: `config/`, `scripts/` in this folder. OS choice:
[os-decision.md](os-decision.md).

`setup.sh` installs the real radio bridge (`meshbridge`), workflow worker
(`meshflows`) and coordinator board into `/opt/mesh/venv`.

## 0. Prepare (this Mac)
- Download Ubuntu Server 24.04 LTS ISO onto the Ventoy stick (or use the
  Ubuntu 24 ISO already there).
- Plan to clone the repo on the mini PC after first boot (it needs internet
  then): `git clone https://github.com/mobyvb/lora-experiments`. `setup.sh`
  installs from the checkout, so run it from `gateway/` inside the clone.

Radios are flashed one at a time (limited USB ports); only the gateway T3
needs to be plugged into the mini PC/laptop after flashing.

## 1. BIOS (mini PC, press Del/F7 at boot)
- Find the AC power loss setting and set it to power on. On the Beelink's AMI
  BIOS (vendor ADLNV105) it is **State After G3**: set it to **S0 State**. The
  factory value leaves the box off after a power cut. (If you can't find it,
  look under Chipset, then PCH-IO Configuration.)
- Boot order: internal SSD first after install.

## 2. Install
- Boot the Ventoy stick, pick Ubuntu. Wipe the internal disk, default
  ext4 layout, no LVM encryption (unattended boot must not need a passphrase).
- Create your admin user; hostname `gateway1`; enable **OpenSSH server**.
- Connect Ethernet (online for the install). After first boot:
  ```bash
  sudo apt update && sudo apt full-upgrade -y && sudo reboot
  ```
- Automated updates (while online): Ubuntu enables `unattended-upgrades`
  for security updates by default. Confirm with
  `systemctl status unattended-upgrades` and keep
  `Unattended-Upgrade::Automatic-Reboot "false"` (default) so a reboot never
  interrupts a test; reboot manually after updates. Offline, it simply does
  nothing.
- Give it a stable address: DHCP reservation on the router, or a static
  netplan config. Note the IP: `ip -br a`.
- Avoid boot stalls after an unclean shutdown:
  ```bash
  echo 'GRUB_RECORDFAIL_TIMEOUT=5' | sudo tee -a /etc/default/grub && sudo update-grub
  ```
- If you installed the desktop ISO, also stop it sleeping:
  ```bash
  sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
  ```

## 3. Packages, user, Temporal CLI, services
From this folder on the mini PC:
```bash
sudo ./scripts/setup.sh
```
It installs packages, removes brltty, disables ModemManager, creates the
`mesh` user (in `dialout`), installs the pinned Temporal CLI, creates
`/opt/mesh/venv` from wheels built into `/opt/mesh/wheelhouse` (`meshflows`,
`meshbridge` and `coordinator-board` from this checkout), installs the three
launchers into `/opt/mesh/bin`, drops the service files, and enables and
restarts all four services. Re-run it after `git pull` to pick up new code
(an existing `/etc/mesh/mesh.env` is kept; diff it against `config/mesh.env`
for new variables). Check:
```bash
./scripts/verify.sh
```
(`/dev/t3-gw1 missing` and a restarting `mesh-radio-bridge` are expected
until step 4; with no radio, treat the other checks as the pass criteria.)

## 4. T3 stable device name
1. Plug the T3 into the **port you will always use** (rear port if the box
   sits in a shelf). Find the device:
   ```bash
   dmesg | tail -5          # cp210x or ch341/cdc_acm; names the tty
   ls -l /dev/ttyUSB* /dev/ttyACM*
   ```
2. Create the rule pinned to that physical port:
   ```bash
   sudo ./scripts/make-udev-rule.sh /dev/ttyUSB0 t3-gw1   # or /dev/ttyACM0
   ```
   It prints vendor:product and serial. The gateway T3 is a CH9102
   (`1a86:55d4`, serial `58DD013553` as read on the Mac), so on Linux expect
   `/dev/ttyACM0`. Its serial looks unique, so add `--by-serial` to keep the
   name when the T3 changes port (other boards: check their serials differ). Report these
   back: if serial is unique per board it can be used instead of the port.
3. Confirm: `ls -l /dev/t3-gw1` points at the tty and group is dialout.
4. Unplug and replug, then reboot, and confirm the link returns. Moving the
   T3 to another port intentionally breaks the name (re-run the script).
5. Restart the bridge: `sudo systemctl restart mesh-radio-bridge` and watch
   `journalctl -u mesh-radio-bridge -f`.

## 5. Web UI from a laptop on the LAN
The dev server binds 0.0.0.0 with no auth, so restrict it to the LAN:
```bash
sudo ufw allow from <LAN CIDR, e.g. 192.168.1.0/24> to any port 22,7233,8080,8233 proto tcp
sudo ufw enable
```
Coordinator board (built in [`coordinator-board/`](../coordinator-board/README.md)):
service `mesh-coordinator-board`, port 8080 (`COORDINATOR_PORT` in mesh.env), at
`http://<mini-pc-ip>:8080`. It listens on 0.0.0.0 and is started by
`/opt/mesh/bin/coordinator-board`.
From the laptop: `http://<mini-pc-ip>:8233` or `http://gateway1.local:8233`
(mDNS via avahi; works with no internet). A CLI/worker on another machine:
`TEMPORAL_ADDRESS=<mini-pc-ip>:7233`.

## 6. Services and code updates
| Unit | Program | Needs |
|---|---|---|
| `mesh-radio-bridge` | `/opt/mesh/bin/radio-bridge` (`meshbridge`: serial owner, `send_text` worker on `RADIO_TASK_QUEUE`) | `/dev/t3-gw1`; without a T3 the unit waits and restarts, which is expected in the no-radio tests |
| `mesh-workflow-worker` | `/opt/mesh/bin/workflow-worker` (`meshflows`, queue `WORKFLOW_TASK_QUEUE`) | the dev server |
| `mesh-coordinator-board` | `/opt/mesh/bin/coordinator-board` | the dev server |

`./scripts/logs.sh` follows the bridge, worker and board logs.
`./scripts/restart.sh` restarts the three mesh services and shows their state
(`--all` restarts the dev server first, then the rest).

The dev server registers the search attributes `MeshOfferNode` and
`MeshVolunteerNode` (`--search-attribute` in `temporal-dev.service`); the
workflows need them. Check with `temporal operator search-attribute list`.

Settings live in `/etc/mesh/mesh.env` (`RADIO_PORT`, `TEMPORAL_ADDRESS`,
`TEMPORAL_NAMESPACE`, `WORKFLOW_TASK_QUEUE`, `RADIO_TASK_QUEUE`,
`ACK_TIMEOUT`, `ACCEPT_IMPLICIT_ACK`, `COORDINATOR_PORT`). After a
`git pull`, re-run `setup.sh`. Logs: `journalctl -u <unit> -f`.

## 7. Acceptance tests (the "done" criteria)
Needs no radios: A, B and C. Only D needs the T3.

A. **Clean reboot.** Start a workflow with no worker running for its queue,
   reboot, confirm it is still Running:
   ```bash
   temporal workflow start --type Demo --task-queue nobody --workflow-id persist-1
   sudo reboot
   # after boot:
   ./scripts/verify.sh && temporal workflow describe -w persist-1
   ```
B. **Power pull.** Start `persist-2` the same way, wait a few seconds, pull
   the power cord (no shutdown), restore power. Expect: box boots on its own,
   services active, `temporal workflow describe -w persist-2` shows Running
   and the Web UI lists it. Repeat a few times, including one pull while a
   workflow is actively being started in a loop.
C. **No internet.** Disconnect the router's WAN (or `sudo ip route del
   default`), run `sudo systemctl restart temporal-dev`, confirm UI, a
   workflow start, and reboot all still work.
D. **Radio unplug.** Pull the T3 USB, bridge unit should show failing
   pre-check and retry; replug, it recovers without manual action.

## 8. End-to-end with two Cardputers
`setup.sh` installs a demo roster: Han Solo is CP-1 (`!02e96640`), Leia Organa
is CP-2 (`!857853d0`), Luke Skywalker is CP-3 (`!857627cc`), and Chewbacca is
the Help Box T3 (`!06d842b4`). Han and Leia are volunteers and CP-2 is the
coordinator. The workflows and the board share one roster,
`/opt/mesh/roster.csv` (columns in `workflows/meshflows/roster.py`).

To change the crew, edit `gateway/config/demo-roster.csv`, `git pull` on the
mini PC, and run `./gateway/scripts/install-roster.sh`. It replaces the roster
(old copy kept as `roster.csv.bak`) and restarts the services. `setup.sh` keeps
an existing current-format roster and moves an old-format one to
`roster.csv.bak`. An existing `/etc/mesh/mesh.env` needs this line, then a
`git pull` and `sudo ./scripts/setup.sh`:
```
ROSTER_PATH=/opt/mesh/roster.csv
```
1. Both Cardputers on, on the `mesh-lab` channel, within range of the gateway T3.
2. Open the board at `http://<mini-pc-ip>:8080` and press **Start drill**, then
   **Start roll-call**.
3. Each Cardputer receives a DM; reply `OK` (or `HELP water`) on the keyboard.
4. Watch the tiles change, and the workflow under `http://<mini-pc-ip>:8233`.
   Leave one Cardputer silent to see the re-ping and the escalation text.

Radio and workflow logs: `journalctl -u mesh-radio-bridge -u mesh-workflow-worker -f`.

## Roles in tests
| Machine | Role |
|---|---|
| Beelink (Ubuntu) + T3 #1 | Primary gateway: dev server, workflow worker, bridge on `radio-gw1`. |
| Personal Ubuntu laptop | Second gateway: **not implemented.** Would run the bridge with `RADIO_TASK_QUEUE=radio-gw2` and `TEMPORAL_ADDRESS` pointing at the Beelink, but no workflow code retries through `radio-gw2`. Needs a spare T3 (two more are planned) plus workflow support. The server is not redundant: the SQLite dev server is single-host. |
| Work Mac | Development only (simulated radio, own throwaway dev server). Sleeps and roams, so not a gateway. |
| Relay T3 (T3 #2) | Fixed relay. Flash it once on a computer, then it only needs 5 V over USB-C: power bank (check it does not auto-shut off at low draw) or charger. No phone/Android interfacing; handhelds talk to the mesh via the Cardputers directly. |

## No internet
All services talk only to localhost or the LAN. Install and `pip`/CLI
downloads happen once online. Run with a plain router or switch with no WAN.
Truly no network gear: connect the laptop directly with an Ethernet cable
(link-local addressing + avahi) or enable a Wi-Fi hotspot on the Beelink.
Clock: the PC keeps time from its RTC battery; Temporal timers use that clock.
Back up state by stopping the service and copying `/var/lib/temporal/dev.db`.

## Open and unverified

| Item | Note |
|---|---|
| T3 USB id | Gateway T3-1 is a CH9102 (`1a86:55d4`, serial `58DD013553`); same IDs on macOS and Linux. Other T3s may be CP210x; serial uniqueness across boards unchecked, so the default rule pins the physical port. |
| `synchronous=FULL` | Whether it is needed over the default: the power-pull test decides. |
| Second-gateway failover | Not implemented. `meshflows` does not read `RADIO_TASK_QUEUE` or `WORKFLOW_TASK_QUEUE`; queue names are fixed in `workflows/meshflows/models.py`. |

macOS only: if the `temporal` CLI returns an oauth error against a local server
(a config profile causes it), prefix the command with
`TEMPORAL_CONFIG_FILE=/dev/null`.

Constraints on the author's setup: few USB ports, so flash radios one at a time.
