#!/usr/bin/env python3
"""Log every packet received by a Meshtastic radio to CSV.

Precursor to the radio bridge: the same receive callback later turns packets
into Temporal signals. Usage:
    python packet_logger.py [--port /dev/cu.usbserial-XXXX] [--out packets.csv]
"""
import argparse
import csv
import sys
import time
from datetime import datetime, timezone

import meshtastic.serial_interface
from pubsub import pub

FIELDS = [
    "time_utc", "packet_id", "from", "to", "portnum", "channel",
    "rssi", "snr", "hop_start", "hop_limit", "hops_taken", "relay_node", "via_mqtt",
    "lat", "lon", "text",
]

# Last position seen per sender, from position packets in this session.
last_pos = {}


def sender_position(iface, node_id, node_num):
    if node_num in last_pos:
        return last_pos[node_num]
    pos = (iface.nodesByNum.get(node_num) or {}).get("position") or {}
    if "latitude" in pos and "longitude" in pos:
        return pos["latitude"], pos["longitude"]
    return None, None


def make_handler(writer, fh, iface):
    def on_receive(packet, interface=None):
        decoded = packet.get("decoded", {})
        port = decoded.get("portnum", "ENCRYPTED" if "encrypted" in packet else "?")
        num = packet.get("from")

        if port == "POSITION_APP":
            p = decoded.get("position", {})
            if "latitude" in p and "longitude" in p:
                last_pos[num] = (p["latitude"], p["longitude"])

        text = decoded.get("text")
        if text is None and port == "RANGE_TEST_APP":
            text = decoded.get("payload", b"").decode("utf-8", "replace")

        hop_start, hop_limit = packet.get("hopStart"), packet.get("hopLimit")
        hops = hop_start - hop_limit if hop_start is not None and hop_limit is not None else ""
        lat, lon = sender_position(iface, packet.get("fromId"), num)

        writer.writerow({
            "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "packet_id": packet.get("id"),
            "from": packet.get("fromId") or num,
            "to": packet.get("toId") or packet.get("to"),
            "portnum": port,
            "channel": packet.get("channel", 0),
            "rssi": packet.get("rxRssi"),
            "snr": packet.get("rxSnr"),
            "hop_start": hop_start if hop_start is not None else "",
            "hop_limit": hop_limit if hop_limit is not None else "",
            "hops_taken": hops,
            "relay_node": packet.get("relayNode", ""),
            "via_mqtt": packet.get("viaMqtt", False),
            "lat": lat if lat is not None else "",
            "lon": lon if lon is not None else "",
            "text": (text or "").replace("\n", " "),
        })
        fh.flush()
        print(f"{port:<16} from={packet.get('fromId')} snr={packet.get('rxSnr')} "
              f"rssi={packet.get('rxRssi')} hops={hops}", flush=True)

    return on_receive


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", help="serial port (default: auto-detect)")
    ap.add_argument("--out", default="packets.csv")
    args = ap.parse_args()

    iface = meshtastic.serial_interface.SerialInterface(devPath=args.port)
    new_file = not _exists(args.out)
    fh = open(args.out, "a", newline="")
    writer = csv.DictWriter(fh, fieldnames=FIELDS)
    if new_file:
        writer.writeheader()

    # pubsub keeps only a weak reference, so the handler must stay referenced here.
    handler = make_handler(writer, fh, iface)
    pub.subscribe(handler, "meshtastic.receive")
    print(f"Logging to {args.out}. Ctrl-C to stop.", file=sys.stderr)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        iface.close()
        fh.close()


def _exists(path):
    try:
        open(path).close()
        return True
    except FileNotFoundError:
        return False


if __name__ == "__main__":
    main()
