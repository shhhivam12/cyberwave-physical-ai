"""Drive the chair to every room of the real clinic in physics.

The map says which rooms can be reached. Here a simulated chair with a rider,
rolling friction and limited push has to get there, several times over, with a
different rider weight, floor grip, arm strength and starting pose each time.

  trips.py routes          plan one route per room and floor (kept in cache/)
  trips.py drive [tries]   drive them all, write results/trips.json
"""
import json
import math
import multiprocessing
import pathlib
import pickle
import sys
import time

import mujoco
import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

import chair
import plan
import reach
from study import ENTRANCE, OUT, save

WEST, NORTH = plan.FACES // 2, plan.FACES // 4
HERE = pathlib.Path(__file__).parent
CACHE = HERE / "cache"
WALL_TOP = 1.2
SKIN = 0.02  # walls are drawn as thin upright sheets along their outline
SIMPLIFY = 0.004
BOXY = 0.95
CRUISE, SPIN = 0.7, 1.2  # metres per second (a gentle indoor pace), radians per second
PATIENCE = 2.5  # seconds without progress before backing up
RETRIES, BACK_OFF = 6, 1.0  # times to back up, and for how many seconds
ARRIVED = 0.25
NUDGE = 0.25  # a little extra turning effort, to overcome rolling drag


def sheets(shape, low, top):
    """Thin upright boxes along the outline of a shape."""
    for poly in getattr(shape, "geoms", [shape]):
        for ring in (poly.exterior, *poly.interiors):
            c = list(ring.coords)
            for (x0, y0), (x1, y1) in zip(c, c[1:]):
                yield ((x0 + x1) / 2, (y0 + y1) / 2, (low + top) / 2, math.dist((x0, y0), (x1, y1)) / 2, SKIN / 2, (top - low) / 2,
                       math.atan2(y1 - y0, x1 - x0))


def pieces(level):
    """The level as boxes: (x, y, z, half sizes, angle). Shared with the browser app."""
    walls = Polygon()
    for ring in level["walls"]:
        walls = walls.symmetric_difference(Polygon(ring).buffer(0))
    out = list(sheets(walls.simplify(SIMPLIFY), 0, WALL_TOP))
    for item in level["loose"]:
        if item["name"] == reach.LIFT or item["base"] >= WALL_TOP:
            continue
        low, top = item["base"], min(item["top"], WALL_TOP)
        for ring in item["outline"][:1]:
            shape = Polygon(ring).buffer(0)
            box = shape.minimum_rotated_rectangle
            if shape.area < BOXY * box.area:  # a curved railing is not its bounding box
                out += sheets(shape.simplify(SIMPLIFY), low, top)
                continue
            c = list(box.exterior.coords)
            u, v = math.dist(c[0], c[1]), math.dist(c[1], c[2])
            out.append((*box.centroid.coords[0], (low + top) / 2, u / 2, v / 2, (top - low) / 2, math.atan2(c[1][1] - c[0][1], c[1][0] - c[0][0])))
    for d in level["doors"]:
        for side in (-1, 1):
            mid = side * (d["leaf"] - reach.DOOR_LOSS / 2) / 2
            x, y = (d["at"][0] + mid, d["at"][1]) if d["along"] == "x" else (d["at"][0], d["at"][1] + mid)
            out.append((x, y, WALL_TOP / 2, *((reach.DOOR_LOSS / 4, 0.08) if d["along"] == "x" else (0.08, reach.DOOR_LOSS / 4)), WALL_TOP / 2, 0.0))
    return [tuple(round(float(v), 4) for v in p) for p in out if min(p[3:6]) > 1e-3]


def geoms(boxes):
    return "".join(
        f'<geom type="box" pos="{x} {y} {z}" size="{a} {b} {c}" quat="{math.cos(t / 2):.6f} 0 0 {math.sin(t / 2):.6f}"/>'
        for x, y, z, a, b, c, t in boxes)


def scene(solids, body_xml, motors, grip=1.0):
    return f"""<mujoco model="threshold">
  <option timestep="0.005" integrator="implicitfast" cone="elliptic"/>
  <default><geom friction="{grip} 0.005 0.0001"/></default>
  <worldbody><geom name="floor" type="plane" size="200 200 1"/>{solids}{body_xml}</worldbody>{motors}</mujoco>"""


def starts(levels):
    """Trips on the ground floor begin at the entrance, trips upstairs inside the lift, facing its doors."""
    gx, gy = np.argwhere(levels[1].lift).mean(0) * plan.CELL
    return [(ENTRANCE[0] - 0.5, ENTRANCE[1], WEST), (levels[1].x0 + gx, levels[1].y0 + gy, NORTH)]


def plan_level(n):
    building, people = reach.load()
    levels = reach.prepare(building)
    level = levels[n]
    planner = plan.Planner(level, people["wheelchair"]).start(*starts(levels)[n])
    routes = {}
    for i, room in enumerate(level.data["rooms"]):
        if not any(word in room["name"] for word in reach.NOT_ROOMS):
            s = planner.goal(level.rooms == i + 1)
            routes[room["id"]] = s and planner.route(s)
    s = planner.goal(level.lift)
    routes["LIFT"] = s and planner.route(s)
    return {"boxes": pieces(level.data), "routes": routes}


def routes():
    with multiprocessing.Pool(2) as pool:
        plans = pool.map(plan_level, range(2))
    CACHE.mkdir(exist_ok=True)
    (CACHE / "routes.pkl").write_bytes(pickle.dumps(plans))
    for n, p in enumerate(plans):
        lost = [k for k, r in p["routes"].items() if not r]
        print(f"floor {n + 1}: {len(p['boxes'])} boxes, {len(p['routes']) - len(lost)} routes, no route to {lost or 'none'}")


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def clip(v, limit):
    return max(-limit, min(limit, v))


def pose_of(data, body):
    m = data.xmat[body]
    yaw = math.atan2(m[3], m[0])
    return data.xpos[body][0] + chair.AXLE * math.cos(yaw), data.xpos[body][1] + chair.AXLE * math.sin(yaw), yaw


def steer(pose, leg):
    """What to ask of the wheels to follow one straight leg: face the right way, then roll along the line."""
    (x, y, yaw), (gx, gy, face, way) = pose, leg
    ahead = (gx - x) * math.cos(face) + (gy - y) * math.sin(face)
    aside = (gy - y) * math.cos(face) - (gx - x) * math.sin(face)
    off = wrap(face - yaw)
    if way == 0 or ahead * way < 0.03:
        return 0.0, math.copysign(clip(4 * abs(off) + NUDGE, SPIN), off), abs(off) < 0.03 or way != 0
    aim = off + clip(2 * aside * way, 0.5)
    speed = way * min(CRUISE, 0.12 + 1.2 * abs(ahead)) * max(0.0, 1 - 6 * abs(aim))
    return speed, clip(4 * aim, SPIN), False


def _world(plans):
    global PLANS
    PLANS = plans


def trip(job):
    n, room, seed = job
    route = PLANS[n]["routes"][room]
    xs, ys = [p[0] for p in route], [p[1] for p in route]
    near = [b for b in PLANS[n]["boxes"] if min(xs) - 2.5 - b[3] < b[0] < max(xs) + 2.5 + b[3] and min(ys) - 2.5 - b[3] < b[1] < max(ys) + 2.5 + b[3]]
    rng = np.random.default_rng([n, seed, int.from_bytes(room.encode(), "little") % 2**32])
    return {"level": n, "room": room, "try": seed, **follow(geoms(near), route, rng)}


def follow(solids, route, rng, watch=None, retries=RETRIES):
    """One trip along a route, by a chair and rider drawn at random. `watch` is told where the chair is as it goes."""
    luck = {"rider": rng.uniform(50, 110), "grip": rng.uniform(0.6, 1.1), "push": rng.uniform(14, 24)}
    x, y, face, _ = route[0]
    x, y, yaw = x + rng.uniform(-0.03, 0.03), y + rng.uniform(-0.03, 0.03), face + rng.uniform(-0.09, 0.09)
    bx, by = x - chair.AXLE * math.cos(yaw), y - chair.AXLE * math.sin(yaw)
    model = mujoco.MjModel.from_xml_string(scene(
        solids, chair.body(bx, by, (math.cos(yaw / 2), 0, 0, math.sin(yaw / 2)), luck["rider"], luck["grip"]), chair.motors(luck["push"]), luck["grip"]))
    data = mujoco.MjData(model)
    body = model.body("chair").id
    mujoco.mj_forward(model, data)
    leg, best, best_at, length, last, bumps, back_until = 1, 1e9, 0.0, 0.0, (x, y), 0, 0.0
    while leg < len(route):
        pose = pose_of(data, body)
        speed, turn, done = steer(pose, route[leg])
        left = math.dist(pose[:2], route[leg][:2]) + abs(wrap(route[leg][2] - pose[2]))
        if done:
            leg, best, best_at = leg + 1, 1e9, data.time
        elif left < best - 0.02:
            best, best_at = left, data.time
        elif data.time - best_at > PATIENCE:
            if bumps == retries:
                break
            bumps, back_until, best, best_at = bumps + 1, data.time + BACK_OFF, 1e9, data.time + BACK_OFF
        if data.time < back_until:  # caught on something: do what a person does, back up and line up again
            speed, turn = 0.4 * (route[leg][3] or 1) * (-1) ** bumps, 0.0
        data.ctrl[:] = chair.wheel_speeds(speed, turn)
        for _ in range(4):
            mujoco.mj_step(model, data)
        if watch:
            watch(data.time, data.xpos[body], data.xquat[body])
        length, last = length + math.dist(pose[:2], last), pose[:2]
    x, y, _ = pose_of(data, body)
    return {"arrived": leg == len(route) and math.dist((x, y), route[-1][:2]) < ARRIVED,
            "metres": round(length, 1), "seconds": round(data.time, 1), "at": [round(float(x), 2), round(float(y), 2)], "bumps": bumps, "leg": leg, **{k: round(v, 2) for k, v in luck.items()}}


def wilson(won, tries, z=1.96):
    """95% confidence range for a success rate."""
    p, d = won / tries, 1 + z * z / tries
    mid, half = (p + z * z / (2 * tries)) / d, z * math.sqrt(p * (1 - p) / tries + z * z / (4 * tries * tries)) / d
    return mid - half, min(1.0, mid + half)


def drive(tries=1):
    plans = pickle.loads((CACHE / "routes.pkl").read_bytes())
    jobs = [(n, room, k) for k in range(tries) for n, p in enumerate(plans) for room, r in p["routes"].items() if r]
    began = time.time()
    with multiprocessing.Pool(max(1, multiprocessing.cpu_count() - 2), _world, (plans,)) as pool:
        runs = pool.map(trip, jobs, chunksize=2)
    won = sum(r["arrived"] for r in runs)
    low, high = wilson(won, len(runs))
    save("trips", {"tries": tries, "trips": len(runs), "arrived": won, "range": [round(low, 4), round(high, 4)],
                   "rooms": len({r["room"] for r in runs if r["arrived"]} - {"LIFT"}),
                   "km": round(sum(r["metres"] for r in runs) / 1000, 2), "hours": round(sum(r["seconds"] for r in runs) / 3600, 2), "runs": runs})
    print(f"{won} of {len(runs)} trips arrived (95% range {low:.1%} to {high:.1%}), "
          f"{sum(r['metres'] for r in runs) / 1000:.1f} km in {time.time() - began:.0f} s")
    for r in [r for r in runs if not r["arrived"]][:12]:
        print("stuck", r)


if __name__ == "__main__":
    routes() if sys.argv[1] == "routes" else drive(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
