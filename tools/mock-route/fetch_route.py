"""Regenerate route.json: a walking loop that follows real streets.

Run once (needs internet); the result is committed, so the demo and the tests never
depend on a routing service. Standard library only.

    python tools/mock-route/fetch_route.py

The four waypoints are street intersections taken from OpenStreetMap routing steps:
Barcelona St x P. Parada St, P. Parada St x J. Asinas St, J. Asinas St x V. Cruz St,
V. Cruz St x Barcelona St. The router snaps them to the walkable network and returns
the path between them, so the polyline follows streets instead of cutting across blocks.
"""
import json
import urllib.request
from pathlib import Path

# (lat, lon, label)
WAYPOINTS = [
    (14.597814, 121.033723, "Barcelona St x P. Parada St"),
    (14.598016, 121.034187, "P. Parada St x J. Asinas St"),
    (14.597000, 121.034780, "J. Asinas St x V. Cruz St"),
    (14.596714, 121.033983, "V. Cruz St x Barcelona St"),
]
URL = "https://routing.openstreetmap.de/routed-foot/route/v1/foot/{coords}?overview=full&geometries=geojson&steps=true"
OUT = Path(__file__).with_name("route.json")


def main():
    pts = WAYPOINTS + [WAYPOINTS[0]]  # close the loop
    coords = ";".join(f"{lon},{lat}" for lat, lon, _ in pts)
    req = urllib.request.Request(URL.format(coords=coords),
                                 headers={"User-Agent": "pathguide-mock-route/0.1 (school research project)"})
    data = json.load(urllib.request.urlopen(req, timeout=30))
    if data.get("code") != "Ok":
        raise SystemExit(f"routing failed: {data.get('code')}")
    route = data["routes"][0]
    snaps = [round(w["distance"], 1) for w in data["waypoints"]]
    streets = []
    for leg in route["legs"]:
        for step in leg["steps"]:
            if step["name"] and step["distance"] > 0 and (not streets or streets[-1] != step["name"]):
                streets.append(step["name"])
    out = {
        "description": "Mock walking loop used by the guardian app and alerts/fake_device.py",
        "source": "OpenStreetMap data via routing.openstreetmap.de (foot profile). Data (c) OpenStreetMap contributors, ODbL.",
        "waypoints": [{"lat": lat, "lon": lon, "label": label} for lat, lon, label in WAYPOINTS],
        "snap_distance_m": snaps,
        "distance_m": round(route["distance"]),
        "streets": streets,
        # [lat, lon] pairs, closed loop (last point equals the first)
        "points": [[round(lat, 6), round(lon, 6)] for lon, lat in route["geometry"]["coordinates"]],
    }
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT}: {out['distance_m']} m, {len(out['points'])} points, snaps {snaps} m")
    print("streets:", " > ".join(streets))


if __name__ == "__main__":
    main()
