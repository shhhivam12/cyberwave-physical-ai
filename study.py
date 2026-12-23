"""Audit the real clinic and write the numbers the app and the README use.

  study.py visitors   every visitor, with the lift working and without it
  study.py doors      block each door in turn: how many rooms does a wheelchair user lose?
  study.py checks     does the headline survive a wider chair and a finer grid?
"""
import json
import multiprocessing
import pathlib
import sys

import numpy as np

import reach

ENTRANCE = (-1.5, 31.7)  # just inside the glass doors to central waiting
OUT = pathlib.Path(__file__).parent / "results"


def save(name, data):
    OUT.mkdir(exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(data, indent=1))


def audit(levels, body):
    labels = [reach.components(level.free(body)) for level in levels]
    return [reach.rooms_reached(levels, reach.explore(levels, body, ENTRANCE, lift, labels=labels)) for lift in (True, False)]


def visitors():
    building, people = reach.load()
    levels, out = reach.prepare(building), {}
    for name, body in people.items():
        working, broken = audit(levels, body)
        out[name] = {
            "total": len(working), "fits_lift": reach.fits_lift(levels, body),
            "lift": sorted(k for k, r in working.items() if r["in"]),
            "no_lift": sorted(k for k, r in broken.items() if r["in"]),
            "no_turn": sorted(k for k, r in working.items() if r["in"] and not r["turn"]),
        }
        print(f"{body['label']:<22} {len(out[name]['lift']):>3} of {len(working)} rooms, "
              f"{len(out[name]['no_lift']):>3} without the lift, {len(out[name]['no_turn']):>2} with no space to turn")
    save("visitors", out)


def _start(level_number):
    global levels, body, labels, frees
    building, people = reach.load()
    levels, body = reach.prepare(building), people["wheelchair"]
    frees = [level.free(body) for level in levels]
    labels = [reach.components(f) for f in frees]


def _block(job):
    n, i = job
    level, door = levels[n], levels[n].data["doors"][i]
    near = body["length"] / 2 + door["leaf"]
    (a, b), (c, d) = level.index([v - near for v in door["at"]]), level.index([v + near for v in door["at"]])
    a, b = max(a, 0), max(b, 0)
    x = np.arange(a, c + 1) * reach.FINE * reach.STEP + level.x0 - door["at"][0]
    y = np.arange(b, d + 1) * reach.FINE * reach.STEP + level.y0 - door["at"][1]
    gx, gy = np.meshgrid(x, y, indexing="ij")
    free = frees[n].copy()
    spots = np.linspace(-door["leaf"] / 2, door["leaf"] / 2, 9)
    for h in range(reach.HEADINGS):
        t = np.pi * h / reach.HEADINGS
        hit = np.zeros(gx.shape, bool)
        for s in spots:
            u, v = (gx - s, gy) if door["along"] == "x" else (gx, gy - s)
            hit |= (abs(u * np.cos(t) + v * np.sin(t)) <= body["length"] / 2) & (abs(-u * np.sin(t) + v * np.cos(t)) <= body["width"] / 2)
        window = free[h, a:c + 1, b:d + 1]
        window &= ~hit[:window.shape[0], :window.shape[1]]
    changed = [reach.components(free) if m == n else labels[m] for m in range(len(levels))]
    rooms = reach.rooms_reached(levels, reach.explore(levels, body, ENTRANCE, True, labels=changed))
    return n, i, sorted(k for k, r in rooms.items() if not r["in"])


def doors():
    building, _ = reach.load()
    jobs = [(n, i) for n, level in enumerate(building["levels"]) for i in range(len(level["doors"]))]
    never = set(json.loads((OUT / "visitors.json").read_text())["wheelchair"]["lift"])
    with multiprocessing.Pool(max(1, multiprocessing.cpu_count() - 3), _start, (0,)) as pool:
        found = pool.map(_block, jobs, chunksize=4)
    out = [{"level": n, "door": building["levels"][n]["doors"][i]["id"], "at": building["levels"][n]["doors"][i]["at"],
            "lost": [k for k in lost if k in never]} for n, i, lost in found]
    out.sort(key=lambda d: -len(d["lost"]))
    save("doors", out)
    names = {r["id"]: r["name"] for level in building["levels"] for r in level["rooms"]}
    for d in out[:8]:
        print(len(d["lost"]), "rooms:", d["level"], d["at"], ", ".join(names[k] for k in d["lost"][:7]))
    print(sum(not d["lost"] for d in out), "of", len(out), "doors can be blocked without losing a room")


def checks():
    building, people = reach.load()
    out = []
    for fine, width in ((0.025, 0.60), (0.025, 0.66), (0.025, 0.72), (0.025, 0.76), (0.0125, 0.66)):
        reach.FINE, reach.STEP = fine, round(0.05 / fine)
        levels = reach.prepare(building)
        working, broken = audit(levels, people["wheelchair"] | {"width": width})
        row = {"grid_mm": fine * 1000, "width": width, "lift": sum(r["in"] for r in working.values()), "no_lift": sum(r["in"] for r in broken.values())}
        out.append(row)
        print(row)
    save("checks", out)


if __name__ == "__main__":
    {"visitors": visitors, "doors": doors, "checks": checks}[sys.argv[1]]()
