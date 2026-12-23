"""Check the map's two assumptions against physics: how high a sill, how narrow a door?"""
import json

import audit
import drive

BASE = {
    "size": [6.0, 4.0], "wall_height": 1.2, "wall_thickness": 0.12, "entrance": [1.0, 2.0],
    "destinations": {"Room": [5.0, 2.0]},
    "walls": [{"id": "wall", "from": [3.0, 0.0], "to": [3.0, 4.0]}], "furniture": [],
}


def passes(width, sill, offset):
    site = {**BASE, "doors": [{"id": "door", "wall": "wall", "at": 2.0, "width": width, "sill": sill}]}
    path = [(1.0 + 0.05 * i, 2.0 + offset) for i in range(81)]
    return drive.drive({**site, "entrance": [1.0, 2.0 + offset]}, path)["arrived"]


def rate(width, sill):
    offsets = [-0.04, -0.02, 0.0, 0.02, 0.04]
    return sum(passes(width, sill, o) for o in offsets), len(offsets)


if __name__ == "__main__":
    out = {"sill_mm": {}, "door_mm": {}}
    for sill in (0, 5, 10, 13, 20, 25, 30, 40, 50, 75, 100):
        out["sill_mm"][sill] = rate(0.95, sill / 1000)
    for width in (580, 600, 620, 640, 660, 680, 700, 720, 750, 800):
        out["door_mm"][width] = rate(width / 1000, 0.0)
    for name, row in out.items():
        print(name, "  ".join(f"{k}: {a}/{n}" for k, (a, n) in row.items()))
    with open("out/sweep.json", "w") as f:
        json.dump(out, f, indent=2)
