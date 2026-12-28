#!/usr/bin/env python3
"""Laptop stand-in for the Meshtastic T3 plus the Temporal gateway of the Help Box.

Connect over the RedBoard's USB (sketch built with LINK_OVER_USB 1) or a USB-serial
adapter wired in place of the T3 (see WIRING.md). Close any serial monitor, then:

    python sim_gateway.py --list
    python sim_gateway.py --port /dev/cu.usbserial-XXXX [--baud 9600] [--name GW1]
                          [--ack-delay 1.5] [--no-ack]

--port also accepts any pyserial URL. Press h while running for the keys.
"""

import argparse
import contextlib
import os
import queue
import re
import select
import signal
import sys
import termios
import time
import tty

import serial
from serial.tools import list_ports

IDLE_FLUSH_S = 0.25
MIN_SEND_GAP_S = 9.5  # box rate limit is 10 s; 0.5 s slack for serial timing jitter
POLL_S = 0.02
PRESS_RE = re.compile(r"(OK|HELP|HURT|BOOT) (\d{1,2})", re.ASCII)
BEL = "\x07"

FIXED_REPLIES = {"c": "COMING", "s": "STILL LOOKING", "f": "DONE"}

HELP_TEXT = """\
  r  roll-call (RC <id>, new id)       c  COMING
  d  drill (RCD <id>, new id)          s  STILL LOOKING
  e  end roll-call (RC END <id>)       f  DONE
  a  toggle auto-ack                   z  drop the next ack
  k  ack the latest press now          x  chat line from another node
  h  this help                         q  quit"""


def clean(raw):
    """Decode a frame and drop control characters and surrounding whitespace."""
    text = raw.decode("utf-8", errors="replace")
    return "".join(c for c in text if c.isprintable()).strip()


def parse_frame(text):
    """Classify a cleaned box frame as ("debug", text), ("press", code, n) or ("unknown", text)."""
    if text == "#" or text.startswith("# "):
        return ("debug", text[2:])
    match = PRESS_RE.fullmatch(text)
    if match:
        return ("press", match[1], match[2])
    return ("unknown", text)


def format_line(name, text):
    """Format text the way the T3 prints a received message."""
    return f"{name}: {text}\n".encode()


class Framer:
    """Splits the byte stream on newlines, or after the line has been idle."""

    def __init__(self, idle=IDLE_FLUSH_S):
        self.idle = idle
        self.buf = b""
        self.last_rx = 0.0

    def feed(self, data, now):
        """Add received bytes and return the complete frames."""
        self.last_rx = now
        *frames, self.buf = (self.buf + data).split(b"\n")
        return frames

    def flush(self, now):
        """Return the partial frame if it has gone idle."""
        if not self.buf or now - self.last_rx < self.idle:
            return []
        frame, self.buf = self.buf, b""
        return [frame]


class Sim:
    """Gateway state. Only the thread running run() touches the serial port."""

    def __init__(self, port, name="GW1", ack_delay=1.5, auto_ack=True, log=None):
        self.port = port
        self.name = name
        self.ack_delay = ack_delay
        self.auto_ack = auto_ack
        self.log = log or print_log
        self.framer = Framer()
        self.keys = queue.Queue()
        self.seen = set()
        self.due_acks = []  # (due time, code, n)
        self.last_press = None
        self.last_press_at = None
        self.call_id = 0
        self.drop_next = False
        self.running = True

    def send(self, text, sender=None):
        sender = sender or self.name
        self.port.write(format_line(sender, text))
        self.log(f"-> {sender}: {text.replace(BEL, '<BEL>')}")

    def on_frame(self, raw, now):
        text = clean(raw)
        if not text:
            return
        kind, *fields = parse_frame(text)
        if kind == "debug":
            self.log(f"   debug | {fields[0]}", dim=True)
        elif kind == "unknown":
            self.log(f"<- unknown: {text!r}")
        else:
            self.on_press(*fields, now)

    def on_press(self, code, n, now):
        resend = (code, n) in self.seen
        self.seen.add((code, n))
        self.last_press = (code, n)
        note = " (resend, dedup)" if resend else ""
        if self.last_press_at is not None and now - self.last_press_at < MIN_SEND_GAP_S:
            note += f" RATE LIMIT BROKEN: {now - self.last_press_at:.1f}s after the last send"
        self.last_press_at = now
        self.log(f"<- {code} {n}{note}")
        if self.auto_ack:
            self.due_acks.append((now + self.ack_delay, code, n))
        else:
            self.log("   auto-ack off, not acking")

    def send_due_acks(self, now):
        while self.due_acks and self.due_acks[0][0] <= now:
            _, code, n = self.due_acks.pop(0)
            if self.drop_next:
                self.drop_next = False
                self.log(f"   dropped ACK {code} {n}")
            else:
                self.send(f"ACK {code} {n}")

    def on_key(self, key):
        if key == "q":
            self.running = False
        elif key == "h":
            self.log("keys:\n" + HELP_TEXT)
        elif key in ("r", "d"):
            self.call_id += 1
            self.send(f"{BEL}RC {self.call_id}" if key == "r" else f"RCD {self.call_id}")
        elif key == "e":
            if self.call_id:
                self.send(f"RC END {self.call_id}")
            else:
                self.log("   no roll-call to end yet")
        elif key in FIXED_REPLIES:
            self.send(FIXED_REPLIES[key])
        elif key == "a":
            self.auto_ack = not self.auto_ack
            if not self.auto_ack:
                self.due_acks.clear()
            self.log(f"   auto-ack {'on' if self.auto_ack else 'off'}")
        elif key == "z":
            self.drop_next = True
            self.log("   will drop the next ack")
        elif key == "k":
            if self.last_press:
                self.send("ACK {} {}".format(*self.last_press))
            else:
                self.log("   no press to ack yet")
        elif key == "x":
            self.send("hello there", sender="Bob")

    def step(self, keyboard_fd=None):
        """Run one poll of the serial port, keyboard and timers."""
        data = self.port.read(max(1, self.port.in_waiting))
        now = time.monotonic()
        frames = self.framer.feed(data, now) if data else self.framer.flush(now)
        for frame in frames:
            self.on_frame(frame, now)
        if keyboard_fd is not None and select.select([keyboard_fd], [], [], 0)[0]:
            for key in os.read(keyboard_fd, 32).decode(errors="ignore"):
                self.keys.put(key)
        while not self.keys.empty():
            self.on_key(self.keys.get().lower())
        self.send_due_acks(time.monotonic())

    def run(self, keyboard_fd=None):
        while self.running:
            self.step(keyboard_fd)


def print_log(message, dim=False):
    stamp = time.strftime("%H:%M:%S")
    line = f"{stamp} {message}"
    if dim and sys.stdout.isatty():
        line = f"\x1b[2m{line}\x1b[0m"
    print(line, flush=True)


@contextlib.contextmanager
def keyboard():
    """Yield stdin's fd in cbreak mode, or None if stdin is not a terminal."""
    if not sys.stdin.isatty():
        yield None
        return
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        yield fd
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)


def open_port(url, baud):
    return serial.serial_for_url(url, baudrate=baud, timeout=POLL_S)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Help Box T3 + gateway simulator")
    parser.add_argument("--port", help="serial device or pyserial URL")
    parser.add_argument("--baud", type=int, default=9600)
    parser.add_argument("--name", default="GW1", help="gateway ShortName")
    parser.add_argument("--ack-delay", type=float, default=1.5, metavar="SECONDS")
    parser.add_argument("--no-ack", action="store_true", help="start with auto-ack off")
    parser.add_argument("--list", action="store_true", help="list serial ports and exit")
    args = parser.parse_args(argv)
    if not args.list and not args.port:
        parser.error("--port is required (see --list)")
    return args


def raise_interrupt(signum, frame):
    raise KeyboardInterrupt


def main(argv=None):
    args = parse_args(argv)
    if args.list:
        for info in sorted(list_ports.comports()):
            print(f"{info.device}  {info.description}")
        return 0
    signal.signal(signal.SIGTERM, raise_interrupt)
    signal.signal(signal.SIGHUP, raise_interrupt)
    try:
        with open_port(args.port, args.baud) as port:
            sim = Sim(port, args.name, args.ack_delay, auto_ack=not args.no_ack)
            with keyboard() as fd:
                print_log(f"{args.name} on {args.port} at {args.baud} baud")
                if fd is None:
                    print_log("stdin is not a terminal, keys disabled")
                else:
                    print(HELP_TEXT, flush=True)
                sim.run(fd)
    except (serial.SerialException, OSError, ValueError) as err:
        print(f"serial error: {err}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
