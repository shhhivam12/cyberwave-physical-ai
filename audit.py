"""Find who a building locks out, and the cheapest set of changes that lets them in.

The same floor plan is mapped once per body. Anything lower than the body's
step-over height is floor; everything else is an obstacle, grown by the body's
radius. The difference between two bodies' reachable areas is the exclusion.
"""
import copy
import heapq
import itertools
import json
import math
import pathlib
from collections import deque

import numpy as np

CELL = 0.05
RAMP_SLOPE = 12  # metres of run per metre of rise


def load(path=pathlib.Path(__file__).with_name("site.json")):
    return json.loads(pathlib.Path(path).read_text())


def boxes(site):
    """Every solid as (id, x0, y0, x1, y1, height), with doorways cut out of walls."""
    t = site["wall_thickness"] / 2
    out = []
    for w in site["walls"]:
        (x0, y0), (x1, y1) = w["from"], w["to"]
        horizontal = y0 == y1
        start, end = (x0, x1) if horizontal else (y0, y1)
        doors = sorted((d for d in site["doors"] if d["wall"] == w["id"]), key=lambda d: d["at"])
        cursor = start
        for d in doors:
            lo, hi = d["at"] - d["width"] / 2, d["at"] + d["width"] / 2
            out.append((w["id"], *_span(horizontal, cursor, lo, x0, y0, t), site["wall_height"]))
            if d["sill"] > 0 and not d.get("ramped") and not d.get("levelled"):
                out.append((d["id"], *_span(horizontal, lo, hi, x0, y0, t), d["sill"]))
            cursor = hi
        out.append((w["id"], *_span(horizontal, cursor, end, x0, y0, t), site["wall_height"]))
    for f in site["furniture"]:
        (cx, cy), (sx, sy) = f["center"], f["size"]
        out.append((f["id"], cx - sx / 2, cy - sy / 2, cx + sx / 2, cy + sy / 2, f["height"]))
    return out


def _span(horizontal, lo, hi, x0, y0, t):
    return (lo, y0 - t, hi, y0 + t) if horizontal else (x0 - t, lo, x0 + t, hi)


def ramp_sides(site, step_over):
    """The part of each ramp too high to cross sideways: you can only enter it from the end."""
    walls = {w["id"]: w for w in site["walls"]}
    out = []
    for d in site["doors"]:
        if not d.get("ramped") or d["sill"] <= step_over:
            continue
        w = walls[d["wall"]]
        horizontal = w["from"][1] == w["to"][1]
        line = w["from"][1] if horizontal else w["from"][0]
        reach = site["wall_thickness"] / 2 + (d["sill"] - step_over) * RAMP_SLOPE
        for side in (-1, 1):
            edge = d["at"] + side * d["width"] / 2
            box = (edge, line - reach, edge, line + reach)
            out.append((d["id"], *(box if horizontal else (box[1], box[0], box[3], box[2])), d["sill"]))
    return out


def cell(p):
    return int(p[0] / CELL), int(p[1] / CELL)


def clearance(site, body):
    """Distance from each cell centre to the nearest thing this body cannot step over."""
    w, h = site["size"]
    xs = (np.arange(round(w / CELL)) + 0.5) * CELL
    ys = (np.arange(round(h / CELL)) + 0.5) * CELL
    gx, gy = np.meshgrid(xs, ys, indexing="ij")
    dist = np.full(gx.shape, np.inf)
    for _, x0, y0, x1, y1, height in boxes(site) + ramp_sides(site, body["step_over"]):
        if height > body["step_over"]:
            dx = np.maximum(np.maximum(x0 - gx, gx - x1), 0)
            dy = np.maximum(np.maximum(y0 - gy, gy - y1), 0)
            dist = np.minimum(dist, np.hypot(dx, dy))
    return dist


def reachable(site, body):
    return flood(clearance(site, body) >= body["radius"], cell(site["entrance"]))


def flood(free, start):
    """Every free cell connected to the start."""
    seen = np.zeros_like(free)
    if not free[start]:
        return seen
    seen[start] = True
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < free.shape[0] and 0 <= ny < free.shape[1] and free[nx, ny] and not seen[nx, ny]:
                seen[nx, ny] = True
                queue.append((nx, ny))
    return seen


def locked_out_area(site):
    """Floor only the walking visitor gets to, ignoring the strip a wider body loses along every wall."""
    walk, chair = site["bodies"]["walking"], site["bodies"]["wheelchair"]
    near = reachable(site, chair)
    for _ in range(math.ceil((chair["radius"] - walk["radius"]) / CELL) + 1):
        grown = near.copy()
        grown[1:] |= near[:-1]
        grown[:-1] |= near[1:]
        grown[:, 1:] |= near[:, :-1]
        grown[:, :-1] |= near[:, 1:]
        near = grown
    return reachable(site, walk) & ~near


def access(site, body):
    seen = reachable(site, body)
    return {name for name, p in site["destinations"].items() if seen[cell(p)]}


def route(site, body, goal):
    """Shortest path that also prefers the middle of gaps. None if there is no way through."""
    clear = clearance(site, body)
    start, end = cell(site["entrance"]), cell(goal)
    best, came, heap = {start: 0.0}, {}, [(0.0, start)]
    while heap:
        _, cur = heapq.heappop(heap)
        if cur == end:
            path = [cur]
            while cur in came:
                cur = came[cur]
                path.append(cur)
            return [((x + 0.5) * CELL, (y + 0.5) * CELL) for x, y in reversed(path)]
        for dx, dy in itertools.product((-1, 0, 1), repeat=2):
            nxt = (cur[0] + dx, cur[1] + dy)
            if nxt == cur or not (0 <= nxt[0] < clear.shape[0] and 0 <= nxt[1] < clear.shape[1]):
                continue
            if clear[nxt] < body["radius"]:
                continue
            crowding = 1 + 3 * max(0.0, 0.8 - clear[nxt])
            cost = best[cur] + math.hypot(dx, dy) * crowding
            if cost < best.get(nxt, math.inf):
                best[nxt], came[nxt] = cost, cur
                heapq.heappush(heap, (cost + math.dist(nxt, end), nxt))
    return None


def candidate_fixes(site, body):
    cost = site["fixes"]["cost"]
    found = []
    for d in site["doors"]:
        if d["width"] < 2 * body["radius"] + 2 * CELL:
            found.append(("widen_door", d["id"], cost["widen_door"]))
        if d["sill"] > body["step_over"]:
            found.append(("ramp_sill", d["id"], cost["ramp_sill"]))
            found.append(("remove_sill", d["id"], cost["remove_sill"]))
    for f in site["furniture"]:
        if f["movable"]:
            found.append(("move_furniture", f["id"], cost["move_furniture"]))
    return found


def apply(site, fixes):
    site = copy.deepcopy(site)
    doors = {d["id"]: d for d in site["doors"]}
    furniture = {f["id"]: f for f in site["furniture"]}
    for kind, target, _ in fixes:
        if kind == "widen_door":
            doors[target]["width"] = site["fixes"]["door_width"]
        elif kind == "ramp_sill":
            doors[target]["ramped"] = True
        elif kind == "remove_sill":
            doors[target]["levelled"] = True
        elif kind == "move_furniture":
            f = furniture[target]
            f["center"], f["size"] = f["move_to"], f.get("move_size", f["size"])
    return site


def plans(site, body):
    """Cheapest set of fixes for each number of places reached, cheapest first."""
    options = candidate_fixes(site, body)
    best = {}
    for n in range(len(options) + 1):
        for combo in itertools.combinations(options, n):
            reached = access(apply(site, combo), body)
            price = sum(c for *_, c in combo)
            key = len(reached)
            if key not in best or (price, n) < best[key][:2]:
                best[key] = (price, n, combo, reached)
    ladder, last = [], -1
    for price, _, combo, reached in sorted(best.values(), key=lambda b: (b[0], -len(b[3]))):
        if len(reached) > last:
            ladder.append({"cost": price, "fixes": combo, "reached": reached})
            last = len(reached)
    return ladder


def report(site):
    walking, chair = site["bodies"]["walking"], site["bodies"]["wheelchair"]
    ladder = plans(site, chair)
    return {
        "walking_reaches": access(site, walking),
        "wheelchair_reaches": access(site, chair),
        "locked_out": access(site, walking) - access(site, chair),
        "area_walking_m2": reachable(site, walking).sum() * CELL**2,
        "area_locked_out_m2": locked_out_area(site).sum() * CELL**2,
        "ladder": ladder,
    }


if __name__ == "__main__":
    r = report(load())
    total = len(load()["destinations"])
    print(f"Walking visitor reaches    {len(r['walking_reaches'])}/{total} places")
    print(f"Wheelchair visitor reaches {len(r['wheelchair_reaches'])}/{total} places")
    share = r["area_locked_out_m2"] / r["area_walking_m2"]
    print(f"Locked out of: {', '.join(sorted(r['locked_out']))} ({share:.0%} of the floor)")
    print("\nCheapest route to full access:")
    for step in r["ladder"]:
        names = ", ".join(f"{k} {t}" for k, t, _ in step["fixes"]) or "no change"
        print(f"  {step['cost']:>5}  {len(step['reached'])}/{total}  {names}")
