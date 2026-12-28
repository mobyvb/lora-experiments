#!/usr/bin/env python3
"""Drives the simulator over a pty pair, with the test playing the box."""

import os
import select
import threading
import time
import unittest

import sim_gateway

ACK_DELAY = 0.05
QUIET_S = 0.6


class SimOverPty(unittest.TestCase):
    def start(self, **kwargs):
        self.box, device = os.openpty()
        self.port = sim_gateway.open_port(os.ttyname(device), 9600)
        os.close(device)
        self.logs = []
        self.sim = sim_gateway.Sim(
            self.port,
            ack_delay=ACK_DELAY,
            log=lambda message, dim=False: self.logs.append(message),
            **kwargs,
        )
        self.thread = threading.Thread(target=self.sim.run, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)

    def stop(self):
        self.sim.keys.put("q")
        self.thread.join(timeout=2)
        alive = self.thread.is_alive()
        self.port.close()
        os.close(self.box)
        self.assertFalse(alive, "sim did not quit")

    def write(self, data):
        os.write(self.box, data)

    def read(self, lines=1, timeout=2.0):
        """Read until that many lines arrive or the timeout passes."""
        data = b""
        end = time.monotonic() + timeout
        while data.count(b"\n") < lines and time.monotonic() < end:
            if select.select([self.box], [], [], 0.02)[0]:
                data += os.read(self.box, 1024)
        return data

    def assert_quiet(self):
        self.assertEqual(self.read(timeout=QUIET_S), b"")

    def wait_log(self, fragment):
        end = time.monotonic() + 2
        while time.monotonic() < end:
            if any(fragment in line for line in self.logs):
                return
            time.sleep(0.01)
        self.fail(f"{fragment!r} not logged: {self.logs}")

    def test_unterminated_frame_is_acked_after_idle_flush(self):
        self.start()
        sent = time.monotonic()
        self.write(b"OK 3")
        self.assertEqual(self.read(), b"GW1: ACK OK 3\n")
        self.assertGreaterEqual(time.monotonic() - sent, sim_gateway.IDLE_FLUSH_S + ACK_DELAY)

    def test_resend_is_flagged_and_acked_again(self):
        self.start()
        self.write(b"HELP 4\nHELP 4\n")
        self.assertEqual(self.read(lines=2), b"GW1: ACK HELP 4\n" * 2)
        presses = [line for line in self.logs if line.startswith("<- HELP 4")]
        self.assertEqual(presses[0], "<- HELP 4")
        self.assertTrue(presses[1].startswith("<- HELP 4 (resend, dedup) RATE LIMIT BROKEN"))

    def test_debug_and_unknown_lines_are_not_acked(self):
        self.start()
        self.write(b"# HELP 4\r\n# debug\nhello\nHELP 123\n")
        self.assert_quiet()
        self.assertIn("   debug | HELP 4", self.logs)
        self.wait_log("unknown: 'HELP 123'")

    def test_no_ack_then_manual_and_toggle(self):
        self.start(auto_ack=False)
        self.write(b"HURT 7\n")
        self.assert_quiet()
        self.sim.keys.put("k")
        self.assertEqual(self.read(), b"GW1: ACK HURT 7\n")
        self.sim.keys.put("a")
        self.wait_log("auto-ack on")
        self.write(b"BOOT 8\n")
        self.assertEqual(self.read(), b"GW1: ACK BOOT 8\n")

    def test_drop_next_ack_only(self):
        self.start()
        self.sim.keys.put("z")
        self.wait_log("will drop")
        self.write(b"OK 1\n")
        self.assert_quiet()
        self.write(b"OK 1\n")
        self.assertEqual(self.read(), b"GW1: ACK OK 1\n")

    def test_keys_send_gateway_messages(self):
        self.start()
        self.sim.keys.put("e")
        self.wait_log("no roll-call")
        for key in "rdecsfx":
            self.sim.keys.put(key)
        self.assertEqual(
            self.read(lines=7).splitlines(),
            [
                b"GW1: \x07RC 1",
                b"GW1: RCD 2",
                b"GW1: RC END 2",
                b"GW1: COMING",
                b"GW1: STILL LOOKING",
                b"GW1: DONE",
                b"Bob: hello there",
            ],
        )


class Arguments(unittest.TestCase):
    def test_no_ack_flag(self):
        args = sim_gateway.parse_args(["--port", "loop://", "--no-ack"])
        self.assertTrue(args.no_ack)
        self.assertEqual((args.baud, args.name, args.ack_delay), (9600, "GW1", 1.5))


if __name__ == "__main__":
    unittest.main(verbosity=2)
