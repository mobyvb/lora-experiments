#!/usr/bin/env python3
"""Plot packets.csv on a Leaflet map: colour by SNR, direct vs via relay.

Usage: python plot_map.py packets.csv [--out map.html]
Needs internet only to load map tiles when you open the HTML.
"""
import argparse
import csv
import json

TEMPLATE = """<!doctype html><meta charset=utf-8><title>Range test</title>
<link rel=stylesheet href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>html,body,#m{height:100%;margin:0}.l{position:absolute;z-index:999;right:10px;top:10px;
background:#fff;padding:8px;font:12px sans-serif}</style>
<div id=m></div><div class=l>Fill = SNR (red low, green high)<br>Solid ring = direct, dashed = via relay (hops&gt;0)</div>
<script>
const pts=__PTS__;
const m=L.map('m');L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19}).addTo(m);
const col=s=>s>=5?'#1a9850':s>=0?'#a6d96a':s>=-7?'#fdae61':s>=-12?'#f46d43':'#d73027';
const b=[];
pts.forEach(p=>{b.push([p.lat,p.lon]);
 L.circleMarker([p.lat,p.lon],{radius:6,color:'#000',weight:p.hops>0?1:2,dashArray:p.hops>0?'3':null,
  fillColor:col(p.snr),fillOpacity:.85}).bindPopup(`${p.t}<br>${p.from} ${p.port}<br>SNR ${p.snr} RSSI ${p.rssi}<br>hops ${p.hops}`).addTo(m);});
b.length?m.fitBounds(b):m.setView([0,0],2);
</script>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--out", default="map.html")
    args = ap.parse_args()
    pts = []
    with open(args.csv) as f:
        for r in csv.DictReader(f):
            if not (r["lat"] and r["lon"] and r["snr"]):
                continue
            pts.append({
                "lat": float(r["lat"]), "lon": float(r["lon"]), "snr": float(r["snr"]),
                "rssi": r["rssi"], "hops": int(r["hops_taken"] or 0),
                "from": r["from"], "port": r["portnum"], "t": r["time_utc"],
            })
    with open(args.out, "w") as f:
        f.write(TEMPLATE.replace("__PTS__", json.dumps(pts)))
    print(f"{len(pts)} points -> {args.out}")


if __name__ == "__main__":
    main()
