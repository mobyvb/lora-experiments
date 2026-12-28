# Mini PC OS: recommendation (Moby decides)

Recommendation: **Ubuntu 24.04 LTS, Server install** (the Ubuntu 24 ISO already
on Ventoy works too, with the extra desktop packages and sleep targets in the
runbook). Headless, no desktop, no snaps needed.

| Option | Verdict | Why |
|---|---|---|
| Ubuntu 24.04 LTS | Pick | Supported to 2029, in-kernel cp210x/ch34x drivers, plain systemd + udev + apt, same OS as the personal Ubuntu laptop so one runbook serves both gateways. |
| Kubuntu 25 | No | Interim release: about nine months of updates, and a KDE desktop nobody needs on an always-on box. |
| Fedora Kinoite | No | Immutable KDE desktop. Rollback is nice, but custom units under /opt and a serial device hit SELinux labelling and rpm-ostree layering for no gain on a single-purpose box. |
| Bazzite | No | Gaming-oriented immutable image (Steam, handheld tweaks). Wrong target. |
| Proxmox | No | Adds a hypervisor to maintain and forces USB passthrough of the T3 into a VM (a serial reconnect then has to survive two layers). Snapshots are the only benefit, and one SQLite file can be backed up with a copy. Revisit only if the box should host many unrelated VMs. |

Caveats that apply to any choice:
- The Beelink needs its BIOS set to power on after AC loss (see runbook).
- Everything is installed while online; the box then runs with no internet.
- Ubuntu ships `brltty`, which grabs CP210x serial chips and removes
  /dev/ttyUSB0. The runbook removes it.
- Ubuntu 26.04 LTS may exist by now; 24.04 is chosen only because the ISO is
  on the Ventoy stick and is mature. Either works with the same runbook.
