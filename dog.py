"""Walk Cyberwave's robot dog to a room, live, next to the wheelchair that cannot get in.

The route comes from the same planner as the wheelchair's, with the dog's own
size and step height. Feet are set down on the real floor, including the step in
a doorway, and the leg angles are worked out so every planted foot stays put.
This is a drawn walk, not a physics test: nothing checks balance or motor power.

  dog.py                    walk to the pharmacy in the clinic as built
  dog.py --room Lab         another room
"""
import argparse
import math
import time

import numpy as np

import audit
import plan
import practice
import reach
import workspace

TWIN = "Unitree Go2"
RATE = 12  # poses sent per second
SPEED, SPIN = 0.45, 1.0  # metres and radians per second
PERIOD, PLANTED = 0.8, 0.6  # seconds per stride, share of it a foot is on the ground
STAND, LIFT = 0.29, 0.07  # body height, and how far a foot clears the ground
SMOOTH = 0.3  # seconds over which corners and height changes are blended
EDGE = 0.045  # keep feet this far from the edge of a step
HIP_X, HIP_Y, SIDE, BONE = 0.1934, 0.0465, 0.0955, 0.213  # Unitree Go2, metres
LEGS = {"FL": (1, 1, 0.0), "RR": (-1, -1, 0.0), "FR": (1, -1, 0.5), "RL": (-1, 1, 0.5)}  # front/rear, left/right, phase


def leg_angles(x, y, z, side):
    """Hip, thigh and calf angles that put the foot at (x, y, z) from the hip."""
    d = side * SIDE
    down = math.sqrt(max(y * y + z * z - d * d, 1e-9))
    bend = -math.acos(np.clip((x * x + down * down) / (2 * BONE * BONE) - 1, -1, 1))
    return math.atan2(y * down + z * d, y * d - z * down), math.atan2(-x, down) - bend / 2, bend


def route(site, body, room):
    half = body["length"] / 2
    planner = plan.Planner(reach.Level(practice.as_building(site, body["step_over"])), body, (-half, half)).start(*practice.START, 0)
    spot = np.zeros(planner.free.shape[1:], bool)
    i, j = planner.level.index(site["destinations"][room])
    spot[i - 5:i + 6, j - 5:j + 6] = True
    state = planner.goal(spot)
    return state and planner.route(state)


def blend(values, dt):
    """Average over a short window, so corners are rounded and nothing jumps."""
    n = max(1, round(SMOOTH / dt)) | 1
    padded = np.pad(values, ((n // 2, n // 2), (0, 0)), mode="edge")
    return np.stack([np.convolve(c, np.ones(n) / n, "valid") for c in padded.T], 1)


def glide(way, dt):
    """Body position and heading at every moment along the route."""
    out, (x, y, face, _) = [way[0][:3]], way[0]
    for a, b, turn, _ in way[1:]:
        swing = (turn - face + math.pi) % (2 * math.pi) - math.pi
        for end, steps in (((x, y, face + swing), abs(swing) / SPIN / dt), ((a, b, face + swing), math.dist((x, y), (a, b)) / SPEED / dt)):
            if steps:
                out += list(np.linspace(out[-1], end, max(2, math.ceil(steps) + 1))[1:])
        x, y, face = a, b, face + swing
    return blend(np.array(out), dt)


def ground(site):
    """Height of the floor under a point, and where to put a foot that would land on an edge."""
    slabs = [b[1:] for b in audit.boxes(site) if b[0] in {d["id"] for d in site["doors"]}]

    def height(x, y):
        return max((top for x0, y0, x1, y1, top in slabs if x0 <= x <= x1 and y0 <= y <= y1), default=0.0)

    def settle(x, y):
        for x0, y0, x1, y1, _ in slabs:
            if x0 - EDGE < x < x1 + EDGE and y0 - EDGE < y < y1 + EDGE:
                y = min((y0 - EDGE, (y0 + y1) / 2, y1 + EDGE), key=lambda v: abs(v - y))
        return x, y

    return height, settle


def walk(site, way, dt=1 / RATE):
    """Yield (time, body position, quaternion, joint angles, feet) for the whole walk."""
    path = glide(way, dt)
    height, settle = ground(site)
    last = len(path) - 1

    def neutral(t, front, side):
        x, y, a = path[int(np.clip(round(t / dt), 0, last))]
        u, v = front * HIP_X, side * (HIP_Y + SIDE)
        x, y = settle(x + u * math.cos(a) - v * math.sin(a), y + u * math.sin(a) + v * math.cos(a))
        return np.array([x, y, height(x, y)])

    feet = np.empty((len(path), len(LEGS), 3))
    for k in range(len(path)):
        for n, (front, side, phase) in enumerate(LEGS.values()):
            stride, part = divmod(k * dt / PERIOD + phase, 1)
            middle = (stride - phase + PLANTED / 2) * PERIOD
            here = neutral(middle, front, side)
            if part > PLANTED:
                there, s = neutral(middle + PERIOD, front, side), (part - PLANTED) / (1 - PLANTED)
                over = max(here[2], there[2], *(height(*(here + (there - here) * f)[:2]) for f in np.linspace(0, 1, 9))) + LIFT
                flat = here + (there - here) * (s * s * (3 - 2 * s))
                rise = (1 - s) * here[2] + s * there[2]
                here = np.array([*flat[:2], rise + (over - rise) * math.sin(math.pi * s) ** 0.6 if 0 < s < 1 else rise])
            feet[k, n] = here
    fronts = np.array([leg[0] for leg in LEGS.values()])
    floor = np.stack([np.array([[height(*f[:2]) for f in row] for row in feet])[:, fronts == s].mean(1) for s in (1, -1)], 1)
    floor = blend(blend(floor, dt), dt)
    for k, (x, y, a) in enumerate(path):
        pitch = -math.atan2(floor[k, 0] - floor[k, 1], 2 * HIP_X)
        at = np.array([x, y, floor[k].mean() + STAND])
        turn = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]]) @ np.array(
            [[math.cos(pitch), 0, math.sin(pitch)], [0, 1, 0], [-math.sin(pitch), 0, math.cos(pitch)]])
        joints = {}
        for (name, (front, side, _)), foot in zip(LEGS.items(), feet[k]):
            local = turn.T @ (foot - at) - (front * HIP_X, side * HIP_Y, 0)
            joints |= {f"{name}_{part}_joint": q for part, q in zip(("hip", "thigh", "calf"), leg_angles(*local, side))}
        ca, sa, cp, sp = math.cos(a / 2), math.sin(a / 2), math.cos(pitch / 2), math.sin(pitch / 2)
        yield k * dt, at, (ca * cp, -sa * sp, ca * sp, sa * cp), joints, feet[k]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--room", default="Pharmacy")
    args = parser.parse_args()
    cw, environment_id = workspace.connect()
    environment = cw.environments.get(environment_id)
    twin = next(t for t in cw.environments.get_twins(environment_id) if t.name == TWIN)
    site = workspace.read_site(environment, cw.environments.get_waypoints(environment_id), audit.load())
    way = route(site, reach.load()[1]["robot_dog"], args.room)
    if not way:
        raise SystemExit(f"The robot dog cannot get into {args.room} either.")
    cw.mqtt.connect()
    while not cw.mqtt.connected:
        time.sleep(0.1)
    began = time.monotonic()
    for clock, at, turn, joints, _ in walk(site, way):
        time.sleep(max(0.0, began + clock - time.monotonic()))
        cw.mqtt.update_twin_position(twin.uuid, dict(zip("xyz", map(float, at))))
        cw.mqtt.update_twin_rotation(twin.uuid, dict(zip("wxyz", map(float, turn))))
        cw.mqtt.update_joints_state(twin.uuid, {k: float(v) for k, v in joints.items()})
    print(f"The robot dog walked to {args.room} in {clock:.0f} s.")
    cw.disconnect()


if __name__ == "__main__":
    main()
