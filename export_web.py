"""Write everything the browser app needs: the building, each visitor's reach and the physics pieces."""
import base64
import json
import multiprocessing
import pathlib
import pickle

import numba
import numpy as np
from PIL import Image
from scipy import ndimage
from shapely.geometry import Polygon
from shapely.ops import unary_union

import reach
import trips
from study import ENTRANCE, OUT

HERE = pathlib.Path(__file__).parent
WEB = HERE / "web" / "public" / "data"
HALF = 2  # picture cells per pose cell
NEVER = 255
VOID = ("OPEN TO BELOW", "ROOF")  # no floor to stand on
PAINT = 0.30  # colour the floor this far around the body's centre line


@numba.njit(cache=True)
def walk(open_, far, queue):
    """Distance in cells from the queued cells, across open floor."""
    w, h = open_.shape
    head, tail = 0, len(queue)
    line = np.empty((w * h + tail, 2), np.int32)
    line[:tail] = queue
    while head < tail:
        i, j = line[head]
        head += 1
        for k in range(4):
            a, b = i + (1, -1, 0, 0)[k], j + (0, 0, 1, -1)[k]
            if 0 <= a < w and 0 <= b < h and open_[a, b] and far[a, b] < 0:
                far[a, b] = far[i, j] + 1
                line[tail] = (a, b)
                tail += 1
    return far


def distance(level, seen, starts, head_start):
    far = np.full(seen.shape, -1.0, np.float32)
    starts = np.argwhere(starts & seen).astype(np.int32)
    for i, j in starts:
        far[i, j] = head_start
    return walk(seen, far, starts)


def picture(level, body, seen, far):
    """Colour the whole width the body sweeps, not only its centre line, without leaking through walls."""
    solid = level.solid(body["step_over"], body["height"])[::reach.STEP, ::reach.STEP]
    where = ndimage.distance_transform_edt(~seen, return_indices=True)
    near = (where[0] * reach.FINE * reach.STEP <= PAINT) & ~solid
    return np.where(near, far[tuple(where[1])], -1)[::HALF, ::HALF]


def reach_maps(name):
    building, people = reach.load()
    levels, body = reach.prepare(building), people[name]
    labels = [reach.components(level.free(body)) for level in levels]
    out = {}
    for lift in (True, False):
        poses = reach.explore(levels, body, ENTRANCE, lift, labels=labels)
        seen = [p.any(0) for p in poses]
        i, j = levels[0].index(ENTRANCE)
        door = np.zeros_like(seen[0])
        door[i - 3:i + 4, j - 3:j + 4] = True
        ground = distance(levels[0], seen[0], door, 0)
        links = [level.lift for level in levels] if lift and reach.fits_lift(levels, body) else [level.zone("STAIR") for level in levels]
        climb = ground[links[0] & (ground >= 0)]
        upper = distance(levels[1], seen[1], links[1], float(climb.min()) + 60 if len(climb) else 0)
        out[lift] = [picture(level, body, s, f) for level, s, f in zip(levels, seen, (ground, upper))]
    longest = max(f.max() for maps in out.values() for f in maps)
    for lift, maps in out.items():
        for n, far in enumerate(maps):
            shade = np.where(far < 0, NEVER, np.round(far / longest * (NEVER - 1))).astype(np.uint8)
            Image.fromarray(shade.T[::-1]).save(WEB / f"reach-{name}-{'lift' if lift else 'nolift'}-{n + 1}.png", optimize=True)
    return name, float(longest * reach.FINE * reach.STEP)


def outline(level, plate):
    """Wall shapes, without the yard posts that stand away from the building."""
    walls = Polygon()
    for ring in level["walls"]:
        walls = walls.symmetric_difference(Polygon(ring).buffer(0))
    keep = [p for p in getattr(walls, "geoms", [walls]) if p.intersects(plate)]
    return rings_of(unary_union(keep).simplify(0.01))


def slab(rooms):
    """The floor plate: every room with a floor, grown to meet the middle of the walls."""
    return unary_union([Polygon(r["outline"][0]).buffer(0.3, join_style=2) for r in rooms if r["outline"] and r["name"] not in VOID]).simplify(0.05)


def rings_of(shape):
    tidy = lambda ring: [[round(x, 2), round(y, 2)] for x, y in ring.coords[:-1]]
    return [[tidy(p.exterior), *(tidy(r) for r in p.interiors)] for p in getattr(shape, "geoms", [shape]) if p.area > 0.002]


def proof():
    """The headline results the page quotes, straight from the result files."""
    read = lambda name: json.loads((OUT / f"{name}.json").read_text())
    drives, doors = read("trips"), read("doors")
    return {"trips": {k: drives[k] for k in ("trips", "arrived", "rooms", "km", "range")}, "practice": read("practice"),
            "doors": len(doors), "spare_doors": sum(not d["lost"] for d in doors)}


def pack_models():
    """The models the app names, in one JSON file. Some hosts do not serve .glb files to visitors."""
    code = "".join(f.read_text() for f in (WEB.parent / "js").glob("*.js"))
    used = [f for f in sorted((WEB.parent / "models").glob("*.glb")) if f"'{f.stem}'" in code]
    (WEB / "models.json").write_text(json.dumps({f.stem: base64.b64encode(f.read_bytes()).decode() for f in used}, indent=0))


def main():
    WEB.mkdir(parents=True, exist_ok=True)
    building, people = reach.load()
    levels = reach.prepare(building)
    lost = {d["door"]: d["lost"] for d in json.loads((OUT / "doors.json").read_text())}
    found = json.loads((OUT / "visitors.json").read_text())
    with multiprocessing.Pool(3) as pool:
        metres = dict(pool.map(reach_maps, people, chunksize=1))
    data = {
        "proof": proof(), "name": building["name"], "source": building["source"], "entrance": ENTRANCE,
        "visitors": {k: people[k] | found[k] | {"metres": round(metres[k], 1)} for k in people},
        "levels": [{
            "name": raw["name"], "z": raw["z"], "origin": [round(float(level.x0), 3), round(float(level.y0), 3)],
            "size": [round(int(level.w) * reach.FINE, 3), round(int(level.h) * reach.FINE, 3)],
            "lift": [round(float(v), 2) for v in np.argwhere(level.lift).mean(0) * reach.FINE * reach.STEP + (level.x0, level.y0)],
            "walls": outline(raw, slab(raw["rooms"])), "slab": rings_of(slab(raw["rooms"])),
            "rooms": [{"id": r["id"], "name": r["name"], "counts": not any(word in r["name"] for word in reach.NOT_ROOMS),
                       "shape": [[round(x, 2), round(y, 2)] for x, y in r["outline"][0]]} for r in raw["rooms"] if r["outline"] and r["name"] not in VOID],
            "doors": [{k: d[k] for k in ("id", "leaf", "at", "along", "outside")} | {"lost": lost.get(d["id"], [])} for d in raw["doors"]],
            "loose": [{"name": i["name"], "base": i["base"], "top": i["top"], "shape": [[round(x, 2), round(y, 2)] for x, y in i["outline"][0]]} for i in raw["loose"]],
        } for raw, level in zip(building["levels"], levels)],
    }
    (WEB / "clinic.json").write_text(json.dumps(data, separators=(",", ":")))
    plans = pickle.loads((trips.CACHE / "routes.pkl").read_bytes())
    short = lambda route: [[round(float(x), 2), round(float(y), 2), round(float(face), 4), way] for x, y, face, way in route]
    (WEB / "routes.json").write_text(json.dumps([{k: short(r) for k, r in p["routes"].items() if r} for p in plans], separators=(",", ":")))
    for n, raw in enumerate(building["levels"]):
        (WEB / f"physics-{n + 1}.json").write_text(json.dumps(trips.pieces(raw), separators=(",", ":")))
    pack_models()
    for f in sorted(WEB.iterdir()):
        print(f.name, f"{f.stat().st_size / 1000:.0f} kB")


if __name__ == "__main__":
    main()
