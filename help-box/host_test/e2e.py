"""End-to-end: the real sketch (host build, USB-link mode) against the real sim_gateway.Sim."""
import fcntl, os, select, struct, subprocess, sys, termios, threading, time, tty
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import sim_gateway

class FdPort:
    def __init__(self, fd): self.fd = fd
    @property
    def in_waiting(self):
        return struct.unpack("i", fcntl.ioctl(self.fd, termios.FIONREAD, b"\0\0\0\0"))[0]
    def read(self, n):
        if not select.select([self.fd], [], [], 0.02)[0]: return b""
        return os.read(self.fd, n)
    def write(self, data): os.write(self.fd, data)

master, slave = os.openpty()
tty.setraw(slave); tty.setraw(master)
logs = []
T0 = time.monotonic()
def log(m, dim=False):
    line = f"{time.monotonic()-T0:6.1f} {m}"; logs.append(line); print(line, flush=True)
sim = sim_gateway.Sim(FdPort(master), ack_delay=0.2, log=log)
threading.Thread(target=sim.run, daemon=True).start()
box = subprocess.Popen([os.path.join(os.path.dirname(os.path.abspath(__file__)), "build", "boxhost"), os.ttyname(slave)], stdin=subprocess.PIPE, text=True)
def cmd(s): box.stdin.write(s + "\n"); box.stdin.flush()
def tap(pin, secs=0.1): cmd(f"down {pin}"); time.sleep(secs); cmd(f"up {pin}"); time.sleep(0.3)
def key(k): sim.keys.put(k); time.sleep(0.4)
def step(t): log(f"=== {t}")

step("boot"); time.sleep(3)
step("OK tap after rate-limit gap"); time.sleep(8.5); tap(2); time.sleep(1)
step("short HELP hold cancels"); tap(3, 0.5); time.sleep(0.5)
step("acks off; HELP held 1.2 s; wait for first resend at 30 s"); key("a"); time.sleep(9); tap(3, 1.2); time.sleep(32)
step("HURT replaces pending HELP; must wait out 10 s gap"); tap(4, 1.2); time.sleep(11)
step("manual ack of HURT"); key("k"); time.sleep(1); key("a")
step("roll-call, chat ignored, OK answers"); key("r"); key("x"); time.sleep(9); tap(2); time.sleep(1.5)
step("RC END, then status"); key("e"); key("c"); key("s"); key("f")
time.sleep(0.5); box.stdin.close(); box.wait(timeout=5); sim.keys.put("q"); time.sleep(0.3)

text = "\n".join(logs)
checks = {
  "BOOT acked": "<- BOOT 0" in text and "-> GW1: ACK BOOT 0" in text,
  "OK 1 acked": "-> GW1: ACK OK 1" in text,
  "short hold cancelled, no send": "hold cancelled" in text and "<- HELP 2" in text and "HELP 1" not in text.replace("ACK HELP 1",""),
  "HELP resend at ~30 s flagged": "<- HELP 2 (resend, dedup)" in text,
  "HURT replaces with new n": "<- HURT 3" in text,
  "no rate-limit violations": "RATE LIMIT" not in text,
  "manual ack of HURT": "-> GW1: ACK HURT 3" in text,
  "roll-call asking": "act asking 1" in text and "state asking" in text,
  "chat ignored": "ignored: unknown" in text,
  "OK answers roll-call": "-> GW1: ACK OK 4" in text,
  "RC END handled": "act asking-end" in text,
  "status messages": all(s in text for s in ["act help-coming", "act still-looking", "act cleared"]),
}
print()
for k, v in checks.items(): print(("PASS " if v else "FAIL ") + k)
sys.exit(0 if all(checks.values()) else 1)
