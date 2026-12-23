"""Send a wheelchair-sized robot through the building in physics, before and after the fixes.

The map only predicts. Here a 105 kg chair with small front casters and a
limited push has to make the trip, so a wrong prediction shows up as a failure.
"""
import argparse
import json
import math

import imageio.v2 as imageio
import mujoco
import numpy as np

import audit

WHEEL_R, CASTER_R, TRACK = 0.30, 0.076, 0.56
COLOURS = {
    "wall": "0.80 0.82 0.85 1",
    "sill": "0.90 0.45 0.20 1",
    "ramp": "0.25 0.70 0.45 1",
    "furniture": "0.55 0.42 0.32 1",
}
ROOM_COLOUR = "0.20 0.45 0.85 0.55"


def build(site):
    w, h = site["size"]
    geoms = []
    doors = {d["id"]: d for d in site["doors"]}
    furniture = {f["id"] for f in site["furniture"]}
    for i, (name, x0, y0, x1, y1, height) in enumerate(audit.boxes(site)):
        if x1 - x0 <= 0 or y1 - y0 <= 0:
            continue
        kind = "furniture" if name in furniture else "wall"
        if name in doors and height == doors[name]["sill"]:
            kind = "sill"
        geoms.append(
            f'<geom name="{name}#{i}" type="box" pos="{(x0+x1)/2} {(y0+y1)/2} {height/2}" '
            f'size="{(x1-x0)/2} {(y1-y0)/2} {height/2}" rgba="{COLOURS[kind]}"/>'
        )
    for d in site["doors"]:
        if d.get("ramped"):
            geoms += ramp(site, d)
    for name, (x, y) in site["destinations"].items():
        geoms.append(
            f'<geom name="goal_{name}" type="cylinder" pos="{x} {y} 0.005" size="0.3 0.005" '
            f'rgba="{ROOM_COLOUR}" contype="0" conaffinity="0"/>'
        )
    ex, ey = site["entrance"]
    wheels = "".join(
        f'<body name="{side}" pos="-0.18 {y} 0"><joint name="{side}" type="hinge" axis="0 1 0" damping="0.5"/>'
        f'<geom type="cylinder" size="{WHEEL_R} 0.02" euler="90 0 0" mass="3" friction="1.1 0.01 0.001" '
        f'rgba="0.1 0.1 0.12 1"/></body>'
        for side, y in (("left", TRACK / 2), ("right", -TRACK / 2))
    )
    casters = "".join(
        f'<geom type="sphere" pos="0.28 {y} {CASTER_R-WHEEL_R}" size="{CASTER_R}" mass="1" '
        f'friction="0.02 0.001 0.0001" priority="1" rgba="0.1 0.1 0.12 1"/>'
        for y in (0.2, -0.2)
    )
    return mujoco.MjModel.from_xml_string(f"""
<mujoco model="threshold">
  <compiler angle="degree"/>
  <option timestep="0.004" integrator="implicitfast" cone="elliptic"/>
  <visual><global offwidth="1280" offheight="720"/><quality shadowsize="4096"/>
    <headlight ambient="0.45 0.45 0.45" diffuse="0.30 0.30 0.30" specular="0 0 0"/></visual>
  <asset>
    <texture name="sky" type="skybox" builtin="gradient" rgb1="0.93 0.95 0.98" rgb2="0.75 0.80 0.88" width="256" height="256"/>
    <texture name="tile" type="2d" builtin="checker" rgb1="0.93 0.93 0.91" rgb2="0.88 0.88 0.86" width="256" height="256"/>
    <material name="floor" texture="tile" texrepeat="12 8"/>
  </asset>
  <worldbody>
    <light pos="{w/2} {h/2} 9" dir="0 0 -1" directional="true" diffuse="0.28 0.28 0.28" specular="0 0 0"/>
    <geom name="floor" type="plane" pos="{w/2} {h/2} 0" size="{w/2} {h/2} 0.1" material="floor"/>
    {''.join(geoms)}
    <camera name="overview" pos="{w/2} -3.6 10.2" xyaxes="1 0 0 0 0.80 0.60" fovy="46"/>
    <body name="chair" pos="{ex} {ey} {WHEEL_R}">
      <freejoint/>
      <geom name="seat" type="box" pos="0 0 0.18" size="0.22 0.22 0.03" mass="75" rgba="0.15 0.45 0.80 1"/>
      <geom name="back" type="box" pos="-0.21 0 0.42" size="0.02 0.22 0.22" mass="4" rgba="0.15 0.45 0.80 1"/>
      <geom name="legs" type="box" pos="0.24 0 0.0" size="0.13 0.20 0.04" mass="10" rgba="0.20 0.25 0.35 1"/>
      <geom name="frame" type="box" pos="-0.05 0 0.02" size="0.24 0.31 0.05" mass="8" rgba="0.35 0.38 0.42 1"/>
      {casters}{wheels}
    </body>
  </worldbody>
  <actuator>
    <velocity name="left" joint="left" kv="60" forcerange="-24 24"/>
    <velocity name="right" joint="right" kv="60" forcerange="-24 24"/>
  </actuator>
</mujoco>""")


def ramp(site, door):
    """Two slopes with a flat top, replacing a raised sill."""
    wall = next(w for w in site["walls"] if w["id"] == door["wall"])
    along_x = wall["from"][1] == wall["to"][1]
    rise, t = door["sill"], site["wall_thickness"] / 2
    run, thick = rise * audit.RAMP_SLOPE, 0.02
    angle = math.degrees(math.atan2(rise, run))
    length = math.hypot(run, rise) / 2
    half = door["width"] / 2
    line = wall["from"][1] if along_x else wall["from"][0]
    out = []
    for side in (-1, 1):
        offset = line + side * (t + run / 2)
        z = rise / 2 - thick
        if along_x:
            pos, size, euler = (door["at"], offset, z), (half, length, thick), (-side * angle, 0, 0)
        else:
            pos, size, euler = (offset, door["at"], z), (length, half, thick), (0, side * angle, 0)
        out.append(_box(pos, size, euler))
    top = (door["at"], line, rise / 2) if along_x else (line, door["at"], rise / 2)
    flat = (half, t, rise / 2) if along_x else (t, half, rise / 2)
    out.append(_box(top, flat, (0, 0, 0)))
    return out


def _box(pos, size, euler):
    j = lambda v: " ".join(f"{x:.4f}" for x in v)
    return f'<geom type="box" pos="{j(pos)}" size="{j(size)}" euler="{j(euler)}" rgba="{COLOURS["ramp"]}"/>'


def drive(site, path, record=None, limit=60.0, patience=5.0):
    model = build(site)
    data = mujoco.MjData(model)
    chair = model.body("chair").id
    start_yaw = math.atan2(path[8][1] - path[0][1], path[8][0] - path[0][0]) if len(path) > 8 else 0
    data.qpos[3:7] = [math.cos(start_yaw / 2), 0, 0, math.sin(start_yaw / 2)]
    renderer = mujoco.Renderer(model, 720, 1280) if record is not None else None
    goal, ahead, progress, progress_at = path[-1], 0, 0, 0.0
    result = {"arrived": False, "stuck_at": None, "blocked_by": None}
    while data.time < limit:
        x, y = data.xpos[chair][:2]
        m = data.xmat[chair].reshape(3, 3)
        yaw = math.atan2(m[1, 0], m[0, 0])
        if math.dist((x, y), goal) < 0.2:
            result["arrived"] = True
            break
        near = min(range(ahead, min(ahead + 30, len(path))), key=lambda i: math.dist(path[i], (x, y)))
        ahead = near
        if near > progress:
            progress, progress_at = near, data.time
        elif data.time - progress_at > patience:
            result["stuck_at"] = (round(float(x), 2), round(float(y), 2))
            break
        tx, ty = path[min(near + 7, len(path) - 1)]
        err = (math.atan2(ty - y, tx - x) - yaw + math.pi) % (2 * math.pi) - math.pi
        speed = 0.7 * max(0.0, math.cos(err)) ** 3
        turn = max(-1.6, min(1.6, 2.6 * err))
        data.ctrl[:] = [(speed - turn * TRACK / 2) / WHEEL_R, (speed + turn * TRACK / 2) / WHEEL_R]
        mujoco.mj_step(model, data)
        if renderer is not None and len(record) < data.time * 30:
            renderer.update_scene(data, camera="overview")
            record.append(renderer.render())
    if not result["arrived"]:
        result["blocked_by"] = nearest_barrier(site, data.xpos[chair][:2])
    result["seconds"] = round(float(data.time), 1)
    if renderer is not None:
        renderer.close()
    return result


def nearest_barrier(site, p):
    def gap(box):
        _, x0, y0, x1, y1, _ = box
        return math.hypot(max(x0 - p[0], 0, p[0] - x1), max(y0 - p[1], 0, p[1] - y1))

    door_spots = []
    walls = {w["id"]: w for w in site["walls"]}
    for d in site["doors"]:
        w = walls[d["wall"]]
        x, y = (d["at"], w["from"][1]) if w["from"][1] == w["to"][1] else (w["from"][0], d["at"])
        door_spots.append((d["id"], x, y, x, y, 0))
    loose = {f["id"] for f in site["furniture"] if f["movable"]}
    return min(door_spots + [b for b in audit.boxes(site) if b[0] in loose], key=gap)[0]


def verify(site, record=False):
    """Drive to every destination. Where the map says no, follow the walking route to see what stops the chair."""
    chair, walking = site["bodies"]["wheelchair"], site["bodies"]["walking"]
    out = {}
    for name, goal in site["destinations"].items():
        path = audit.route(site, chair, goal)
        predicted = path is not None
        frames = [] if record else None
        out[name] = drive(site, path or audit.route(site, walking, goal), frames)
        out[name]["predicted"] = predicted
        out[name]["frames"] = frames
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", action="store_true")
    args = parser.parse_args()
    site = audit.load()
    best = audit.plans(site, site["bodies"]["wheelchair"])[-1]
    cheapest = {}
    for kind, target, cost in sorted(audit.candidate_fixes(site, site["bodies"]["wheelchair"]), key=lambda f: f[2]):
        cheapest.setdefault(target, (kind, target, cost))
    stages = (
        ("before", site),
        ("obvious", audit.apply(site, cheapest.values())),
        ("after", audit.apply(site, best["fixes"])),
    )
    summary = {}
    for label, version in stages:
        runs = verify(version, args.video)
        for name, r in runs.items():
            frames = r.pop("frames")
            if frames:
                imageio.mimwrite(f"out/{label}_{name.lower()}.mp4", frames, fps=30, quality=7, macro_block_size=8)
            agree = "agrees" if r["predicted"] == r["arrived"] else "DISAGREES"
            detail = f"in {r['seconds']} s" if r["arrived"] else f"stopped by {r['blocked_by']} at {r['stuck_at']}"
            print(f"{label:7} {name:13} {'arrived' if r['arrived'] else 'STUCK  '} {detail}  (map {agree})")
        summary[label] = runs
    with open("out/results.json", "w") as f:
        json.dump(summary, f, indent=2)
