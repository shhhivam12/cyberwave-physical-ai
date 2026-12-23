"""Audit a scene that lives in Cyberwave, and send back a copy with the fixes applied.

The scene stores plain walls and boxes, so doors are read as gaps between walls
and sills as low boxes lying in a gap. Cyberwave draws one map per body.
Threshold adds the body's width and checks which waypoints can be reached.
"""
import argparse
import io
import json
import os
import pathlib

import numpy as np
from cyberwave import Cyberwave
from cyberwave.rest import (
    EnvironmentCloneSchema,
    EnvironmentCreateSchema,
    EnvironmentOccupancyMapGenerateSchema,
    EnvironmentProceduralPrimitivePatchSchema,
)
from PIL import Image

import audit
import drive

WIDEST_DOOR = 1.5  # a longer gap between two walls is open space
TOUCHING = 0.01
HEADROOM = 1.0
FREE = 250  # grey level Cyberwave uses for open floor is 254
COPY_SUFFIX = " (after fixes)"


def connect():
    env_file = pathlib.Path(__file__).with_name(".env")
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            key, _, value = line.partition("=")
            os.environ.setdefault(key, value)
    return Cyberwave(), os.environ["CYBERWAVE_ENVIRONMENT_ID"]


def solids(environment):
    """Visible objects as (primitive, x0, y0, x1, y1, height)."""
    out = []
    for p in environment.settings["procedural_primitives"]:
        if p["visible"]:
            lo, hi = p["compiled"]["bbox"]["min"], p["compiled"]["bbox"]["max"]
            out.append((p, lo["x"], lo["y"], hi["x"], hi["y"], hi["z"] - lo["z"]))
    return out


def read_site(environment, waypoints, settings):
    """The scene in the same form as site.json, which still supplies bodies, prices and what may move."""
    objects = solids(environment)
    floor = next(o for o in objects if o[0]["primitive_type"] == "ground")
    rooms = {w.name: [w.position.x, w.position.y] for w in waypoints}
    lines, loose = {}, []
    for o in objects:
        p, x0, y0, x1, y1, _ = o
        if p["primitive_type"] == "wall":
            horizontal = x1 - x0 > y1 - y0
            line, lo, hi = ((y0 + y1) / 2, x0, x1) if horizontal else ((x0 + x1) / 2, y0, y1)
            lines.setdefault((horizontal, round(line, 2)), []).append((lo, hi, p["id"]))
        elif p["primitive_type"] != "ground":
            loose.append(o)

    walls, doors = [], []
    for (horizontal, line), parts in lines.items():
        parts.sort()
        start, end, last = parts[0]
        wall_id = last
        for lo, hi, part in parts[1:] + [(np.inf, np.inf, None)]:
            if lo - end > WIDEST_DOOR:
                ends = ([start, line], [end, line]) if horizontal else ([line, start], [line, end])
                walls.append({"id": wall_id, "from": ends[0], "to": ends[1]})
                start, wall_id = lo, part
            elif lo - end > TOUCHING:
                at = (end + lo) / 2
                spot = (at, line) if horizontal else (line, at)
                room = min(rooms, key=lambda r: np.hypot(rooms[r][0] - spot[0], rooms[r][1] - spot[1]))
                sill = next((o for o in loose if o[1] <= spot[0] <= o[3] and o[2] <= spot[1] <= o[4]), None)
                if sill:
                    loose.remove(sill)
                doors.append({
                    "id": f"{room.lower()}_door", "wall": wall_id, "at": at, "width": lo - end,
                    "sill": sill[5] if sill else 0.0,
                    "sides": [last, part], "sill_id": sill[0]["id"] if sill else None,
                })
            end, last = max(end, hi) if np.isfinite(hi) else end, part

    movable = {f["id"]: f for f in settings["furniture"] if f["movable"]}
    furniture = []
    for p, x0, y0, x1, y1, height in loose:
        name = p["id"].replace("-", "_")
        furniture.append({"movable": False} | movable.get(name, {}) | {
            "id": name, "primitive": p["id"], "height": height,
            "center": [(x0 + x1) / 2, (y0 + y1) / 2], "size": [x1 - x0, y1 - y0],
        })
    thickness = [min(o[3] - o[1], o[4] - o[2]) for o in objects if o[0]["primitive_type"] == "wall"]
    return {
        **{k: settings[k] for k in ("bodies", "fixes", "entrance")},
        "name": environment.name, "size": [floor[3], floor[4]], "destinations": rooms,
        "wall_height": max(o[5] for o in objects), "wall_thickness": max(thickness),
        "walls": walls, "doors": doors, "furniture": furniture,
    }


def platform_reach(cw, environment_id, site, name):
    """Have Cyberwave map the scene for one body, then find the waypoints that body can get to."""
    api, body = cw.environments.api, site["bodies"][name]
    made = api.src_app_api_environments_generate_environment_occupancy_map_endpoint(
        environment_id,
        EnvironmentOccupancyMapGenerateSchema(
            min_obstacle_height=body["step_over"], max_obstacle_height=HEADROOM,
            resolution=audit.CELL, map_name=f"{name.capitalize()} visitor", write_nav_settings=False,
        ),
    )
    raw = api.src_app_api_maps_get_map_occupancy_pgm_without_preload_content(made.map.uuid).read()
    free = np.array(Image.open(io.BytesIO(raw)))[::-1].T >= FREE

    def at(p):
        return int((p[0] - made.map.origin_x) / audit.CELL), int((p[1] - made.map.origin_y) / audit.CELL)

    seen = audit.flood(shrink(free, body["radius"]), at(site["entrance"]))
    return {room for room, p in site["destinations"].items() if seen[at(p)]}


def shrink(free, radius):
    """Free cells whose centre is at least one radius from every blocked cell."""
    reach = int(np.ceil(radius / audit.CELL)) + 1
    padded = np.pad(~free, reach, constant_values=True)
    near = np.zeros_like(free)
    w, h = free.shape
    for dx in range(-reach, reach + 1):
        for dy in range(-reach, reach + 1):
            if np.hypot(dx, dy) * audit.CELL - audit.CELL / 2 < radius:
                near |= padded[reach + dx:reach + dx + w, reach + dy:reach + dy + h]
    return ~near


def fixed_copy(cw, environment):
    """The copy made by an earlier run, or a new clone. The original is never edited."""
    name = environment.name + COPY_SUFFIX
    for e in cw.environments.list():
        if e.name == name and e.workspace_uuid == environment.workspace_uuid:
            return e
    api = cw.environments.api
    clone = api.src_app_api_environments_clone_environment(
        environment.uuid,
        EnvironmentCloneSchema(workspace_uuid=environment.workspace_uuid, include_workflows=False),
    )
    api.src_app_api_environments_update_environment(
        clone.uuid, EnvironmentCreateSchema(name=name, description=clone.description or ""))
    return clone


def apply_to_copy(cw, environment, site, fixes):
    api = cw.environments.api
    clone = fixed_copy(cw, environment)
    present = {o[0]["id"] for o in solids(cw.environments.get(clone.uuid))}
    fixed = audit.apply(site, fixes)
    doors = {d["id"]: d for d in fixed["doors"]}
    furniture = {f["id"]: f for f in fixed["furniture"]}
    boxes = {o[0]["id"]: o for o in solids(environment)}
    for kind, target, _ in fixes:
        if kind == "remove_sill":
            if doors[target]["sill_id"] in present:
                api.src_app_api_environments_delete_environment_procedural_primitive(
                    clone.uuid, doors[target]["sill_id"])
        elif kind == "move_furniture":
            f = furniture[target]
            (cx, cy), (sx, sy) = f["center"], f["size"]
            reshape(api, clone.uuid, boxes[f["primitive"]], (cx - sx / 2, cy - sy / 2, cx + sx / 2, cy + sy / 2))
        elif kind == "widen_door":
            d = doors[target]
            for side, primitive in zip((-1, 1), d["sides"]):
                _, x0, y0, x1, y1, _ = boxes[primitive]
                jamb = d["at"] + side * d["width"] / 2
                horizontal = x1 - x0 > y1 - y0
                if side < 0:
                    x1, y1 = (jamb, y1) if horizontal else (x1, jamb)
                else:
                    x0, y0 = (jamb, y0) if horizontal else (x0, jamb)
                reshape(api, clone.uuid, boxes[primitive], (x0, y0, x1, y1))
        else:
            raise ValueError(f"Cannot draw {kind} in Cyberwave yet")
    return clone.uuid


def reshape(api, environment_id, solid, box):
    p = solid[0]
    x0, y0, x1, y1 = box
    across, along = x1 - x0, y1 - y0
    if abs(p["rotation"]["z"]) > 0.5:  # turned a quarter: its own width runs north to south
        across, along = along, across
    api.src_app_api_environments_update_environment_procedural_primitive(
        environment_id, p["id"],
        EnvironmentProceduralPrimitivePatchSchema.from_dict({
            "name": p["name"],
            "fixed_base": p["fixed_base"],
            "template_key": p["template_key"],
            "parameters": p["parameters"] | {"width": across, "depth": along},
            "position": {"x": (x0 + x1) / 2, "y": (y0 + y1) / 2, "z": p["position"]["z"]},
        }),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--make-copy", action="store_true", help="create or update the fixed copy in Cyberwave")
    parser.add_argument("--drive", action="store_true", help="drive the chair through each scene in local physics")
    args = parser.parse_args()

    cw, environment_id = connect()
    environment = cw.environments.get(environment_id)
    if environment.workspace_uuid not in {w.uuid for w in cw.workspaces.list()}:
        raise SystemExit("That environment is not in your workspace.")
    settings = audit.load()
    site = read_site(environment, cw.environments.get_waypoints(environment_id), settings)
    total = len(site["destinations"])
    print(f"Read {len(site['walls'])} walls, {len(site['doors'])} doors, {total} rooms from Cyberwave")

    for name, body in site["bodies"].items():
        there, here = platform_reach(cw, environment_id, site, name), audit.access(site, body)
        print(f"{name:<11} Cyberwave map {len(there)}/{total}, Threshold {len(here)}/{total}, "
              f"{'same rooms' if there == here else f'DIFFERENT: {sorted(there ^ here)}'}")

    if args.drive:
        report_drive("As built", site)

    best = audit.plans(site, site["bodies"]["wheelchair"])[-1]
    print(f"Cheapest full fix: {best['cost']} ({', '.join(f'{k} {t}' for k, t, _ in best['fixes'])})")
    if args.make_copy:
        copy_id = apply_to_copy(cw, environment, site, best["fixes"])
        copy = cw.environments.get(copy_id)
        after = read_site(copy, cw.environments.get_waypoints(copy_id), settings)
        reached = platform_reach(cw, copy_id, after, "wheelchair")
        print(f"Fixed copy: wheelchair reaches {len(reached)}/{total} on Cyberwave's map")
        print(f"https://cyberwave.com/{copy.slug} ({copy.visibility})")
        if args.drive:
            report_drive("Fixed copy", after)


def report_drive(label, site):
    runs = drive.verify(site)
    arrived = sorted(room for room, run in runs.items() if run["arrived"])
    agree = sum(run["arrived"] == run["predicted"] for run in runs.values())
    print(f"{label}: chair arrived at {len(arrived)}/{len(runs)} ({', '.join(arrived)}), map right {agree}/{len(runs)}")


if __name__ == "__main__":
    main()
