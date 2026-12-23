"""The small practice clinic from site.json, in every state the browser app can put it in.

The app lets a visitor change the pharmacy step, the toilet door and the waiting
bench. Each combination is mapped for the full-size chair, then driven in
physics to check the map. Writes web/public/data/practice.json.
"""
import copy
import itertools
import json
import math
import multiprocessing

import mujoco
import numpy as np

import audit
import chair
import plan
import reach
import trips
from export_web import WEB
from study import save

STEPS = (0, 10, 13, 20, 25, 50, 100)  # millimetres
START = (1.2, 1.2)
TRIES = 3
RAMP_THICK = 0.02


def ramp(site, door):
    """Two slopes and a flat top, as pieces."""
    wall = next(w for w in site["walls"] if w["id"] == door["wall"])
    rise, half, t = door["sill"], door["width"] / 2, site["wall_thickness"] / 2
    run = rise * audit.RAMP_SLOPE
    angle, length = math.atan2(rise, run), math.hypot(rise, run) / 2
    x, y = door["at"], wall["from"][1]
    out = [piece("ramp", x, y, rise / 2, half, t, rise / 2)]
    for side in (-1, 1):
        out.append(piece("ramp", x, y + side * (t + run / 2), rise / 2 - RAMP_THICK, half, length, RAMP_THICK,
                         (math.cos(angle / 2), -side * math.sin(angle / 2), 0, 0)))
    return out


def piece(kind, x, y, z, a, b, c, quat=(1, 0, 0, 0)):
    return {"kind": kind, "pos": [round(v, 4) for v in (x, y, z)], "size": [round(v, 4) for v in (a, b, c)], "quat": [round(v, 6) for v in quat]}


def pieces(site):
    doors, furniture = {d["id"] for d in site["doors"]}, {f["id"] for f in site["furniture"]}
    out = []
    for name, x0, y0, x1, y1, top in audit.boxes(site):
        if x1 > x0 and y1 > y0:
            kind = "step" if name in doors else name if name in furniture else "wall"
            out.append(piece(kind, (x0 + x1) / 2, (y0 + y1) / 2, top / 2, (x1 - x0) / 2, (y1 - y0) / 2, top / 2))
    for d in site["doors"]:
        if d.get("ramped"):
            out += ramp(site, d)
    return out


def state(site, step, ramped, wide, moved):
    site = copy.deepcopy(site)
    doors, bench = {d["id"]: d for d in site["doors"]}, next(f for f in site["furniture"] if f["id"] == "waiting_bench")
    doors["pharmacy_door"]["sill"] = step / 1000
    doors["pharmacy_door"]["ramped"] = ramped
    if wide:
        doors["toilet_door"]["width"] = site["fixes"]["door_width"]
    if moved:
        bench["center"], bench["size"] = bench["move_to"], bench["move_size"]
    return site


def as_building(site, step_over):
    """The same clinic in the format reach.py reads."""
    ring = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]
    furniture = {f["id"] for f in site["furniture"]} | {d["id"] for d in site["doors"]}
    solids = [b for b in audit.boxes(site) if b[3] > b[1] and b[4] > b[2]]
    loose = [{"name": n, "base": 0, "top": top, "outline": [ring(*box)]} for n, *box, top in solids if n in furniture]
    loose += [{"name": n, "base": 0, "top": top, "outline": [ring(x0 - 0.01, y0, x1 + 0.01, y1)]} for n, x0, y0, x1, y1, top in audit.ramp_sides(site, step_over)]
    w, h = site["size"]
    return {"walls": [ring(*box) for n, *box, _ in solids if n not in furniture], "loose": loose, "doors": [],
            "rooms": [{"id": "floor", "name": "FLOOR", "outline": [ring(0, 0, w, h)]}]}


def study(job):
    site = state(audit.load(), *job)
    body = reach.load()[1]["wheelchair"]
    planner = plan.Planner(reach.Level(as_building(site, body["step_over"])), body).start(*START, 0)
    routes = {}
    for name, (x, y) in site["destinations"].items():
        spot = np.zeros(planner.free.shape[1:], bool)
        i, j = planner.level.index((x, y))
        spot[i - 5:i + 6, j - 5:j + 6] = True
        s = planner.goal(spot)
        routes[name] = s and planner.route(s)
    return job, routes


def attempt(job):
    """Drive one route. Where the map says no, take the route from the fully fixed clinic and see what happens."""
    setting, name, route, k = job
    site = state(audit.load(), *setting)
    rng = np.random.default_rng([k, int.from_bytes(name.encode(), "little") % 2**32])
    geoms = "".join('<geom type="box" pos="{} {} {}" size="{} {} {}" quat="{} {} {} {}"/>'.format(*p["pos"], *p["size"], *p["quat"]) for p in pieces(site))
    return trips.follow(geoms, route, rng)["arrived"]


def main():
    site = audit.load()
    settings = [(s, r, w, m) for s in STEPS for r in ((False, True) if s > 13 else (False,)) for w, m in itertools.product((False, True), repeat=2)]
    with multiprocessing.Pool(max(1, multiprocessing.cpu_count() - 3)) as pool:
        found = dict(pool.map(study, settings, chunksize=2))
        ideal = found[(0, False, True, True)]
        jobs = [(s, name, route or ideal[name], k) for s, routes in found.items() for name, route in routes.items() for k in range(TRIES)]
        arrived = pool.map(attempt, jobs, chunksize=4)
    tally = {}
    for (s, name, _, _), ok in zip(jobs, arrived):
        tally.setdefault((s, name), []).append(ok)
    right = sum(all(ok == bool(found[s][name]) for ok in runs) for (s, name), runs in tally.items())
    print(f"{len(settings)} versions of the clinic, {len(jobs)} trips: physics agrees with the map on {right} of {len(tally)} room checks")
    for (s, name), runs in tally.items():
        if not all(ok == bool(found[s][name]) for ok in runs):
            print("  differs:", s, name, "map", bool(found[s][name]), "physics", sum(runs), "of", len(runs))
    save("practice", {"versions": len(settings), "trips": len(jobs), "checks": len(tally), "agree": right})
    key = lambda s: f"{s[0]}-{int(s[1])}-{int(s[2])}-{int(s[3])}"
    WEB.joinpath("practice.json").write_text(json.dumps({
        "size": site["size"], "start": START, "destinations": site["destinations"], "costs": site["fixes"]["cost"], "steps": STEPS,
        "versions": {key(s): {"pieces": pieces(state(site, *s)), "routes": {n: r and [[round(float(v), 3) for v in p] for p in r] for n, r in found[s].items()}}
                     for s in settings}}, separators=(",", ":")))


if __name__ == "__main__":
    main()
