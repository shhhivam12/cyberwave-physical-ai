"""Drive the wheelchair inside your Cyberwave scenes, live.

Cyberwave supplies the scene (its own export for the MuJoCo physics engine),
physics runs on this computer, and every pose goes straight back to Cyberwave,
where the wheelchair moves on screen. A room the chair cannot get into becomes
an alert that says what is in the way and what fixing it costs. When a later run
gets in, the alert is resolved.

  live.py                 drive the scene and its fixed copy
  live.py --only fixed    just one of them
"""
import argparse
import io
import pathlib
import time
import xml.etree.ElementTree as ET
import zipfile

import numpy as np

import audit
import chair
import practice
import plan
import reach
import trips
import workspace

ASSET, TWIN = "Threshold wheelchair", "Wheelchair visitor"
LOOKS = "models/wheelchair.glb"
SCENERY = "procedural__"  # how the export names walls and furniture
HERE = pathlib.Path(__file__).parent
RATE = 10  # poses sent per second
STOPPED = "out_of_reach"
FIXES = {
    "widen_door": "The door is {width:.0f} cm wide. Widening it costs about ${cost}.",
    "ramp_sill": "The step in the doorway is {sill:.0f} mm high. A small ramp costs about ${cost}.",
    "remove_sill": "The step in the doorway is {sill:.0f} mm high. Levelling it costs about ${cost}.",
    "move_furniture": "The {name} is in the way. Moving it is free.",
}


def wheelchair(cw, environment):
    """The chair's twin in this scene. Uploads the chair the first time."""
    twin = next((t for t in cw.environments.get_twins(environment.uuid) if t.name == TWIN), None)
    if not twin:
        # Search results leave out the workspace, so look each match up.
        found = [cw.assets.get(str(a.uuid)) for a in cw.assets.search(ASSET) if a.name == ASSET]
        mine = [a for a in found if a.workspace_uuid == environment.workspace_uuid and a.glb_file]
        asset = mine[0] if mine else cw.assets.create(
            ASSET, "A manual wheelchair with its user, 1.22 m long. Made for the Threshold access audit.",
            workspace_uuid=environment.workspace_uuid, visibility="private")
        if not mine:
            looks = HERE / LOOKS
            cw.assets.api.src_app_api_assets_upload_glb(str(asset.uuid), file=(looks.name, looks.read_bytes()))
        x, y = practice.START
        twin = cw.twins.create(str(asset.uuid), str(environment.uuid), name=TWIN, position_x=x, position_y=y, position_z=0.02, fixed_base=False)
    return cw.twin(twin_id=str(twin.uuid))


def scenery(cw, environment_id):
    """Walls and furniture from Cyberwave's physics export, fixed in place."""
    archive = zipfile.ZipFile(io.BytesIO(cw.environments.export_mujoco_scene(environment_id)))
    root = ET.fromstring(archive.read("mujoco_scene.xml"))
    out, floor = [], 0.0
    for body in root.find("worldbody"):
        if not body.get("name", "").startswith(SCENERY):
            continue
        for part in list(body):
            if part.tag != "geom" or part.get("contype") == "0":
                body.remove(part)
            else:
                for extra in ("class", "material", "mesh", "name"):
                    part.attrib.pop(extra, None)
        size = [float(v) for v in body.find("geom").get("size").split()]
        if size[2] < 0.02 and size[0] * size[1] > 4:  # the floor slab: its top is our ground
            floor = float(body.get("pos").split()[2]) + size[2]
            continue
        out.append(body)
    for body in out:
        x, y, z = body.get("pos").split()
        body.set("pos", f"{x} {y} {float(z) - floor}")
    return "".join(ET.tostring(b, encoding="unicode") for b in out), floor


def routes(site, body):
    planner = plan.Planner(reach.Level(practice.as_building(site, body["step_over"])), body).start(*practice.START, 0)
    out = {}
    for room, (x, y) in site["destinations"].items():
        spot = np.zeros(planner.free.shape[1:], bool)
        i, j = planner.level.index((x, y))
        spot[i - 5:i + 6, j - 5:j + 6] = True
        state = planner.goal(spot)
        out[room] = state and planner.route(state)
    return out


def reason(site, room):
    """What stands between the chair and this room, from the fixes that open it."""
    body, doors = site["bodies"]["wheelchair"], {d["id"]: d for d in site["doors"]}
    for kind, target, cost in audit.candidate_fixes(site, body):
        if room in audit.access(audit.apply(site, [(kind, target, cost)]), body):
            door = doors.get(target, {"width": 0, "sill": 0})
            return FIXES[kind].format(cost=cost, width=door["width"] * 100, sill=door["sill"] * 1000, name=target.replace("_", " "))
    return "More than one thing is in the way."


class Broadcast:
    """Sends the chair's pose to Cyberwave at a steady rate, in real time."""

    def __init__(self, cw, twin, floor):
        self.cw, self.twin, self.floor, self.sent, self.began = cw, twin, floor, -1.0, time.monotonic()

    def __call__(self, clock, at, turn):
        if clock - self.sent < 1 / RATE:
            return
        self.sent = clock
        time.sleep(max(0.0, self.began + clock - time.monotonic()))
        x, y, z = (float(v) for v in at)
        w, i, j, k = (float(v) for v in turn)
        self.cw.mqtt.update_twin_position(self.twin.uuid, {"x": x, "y": y, "z": z - chair.WHEEL_R + self.floor})
        self.cw.mqtt.update_twin_rotation(self.twin.uuid, {"w": w, "x": i, "y": j, "z": k})


def tour(cw, environment, settings, best_routes=None):
    """Try every room of one scene. Returns the rooms reached and the routes used."""
    site = workspace.read_site(environment, cw.environments.get_waypoints(environment.uuid), settings)
    solids, floor = scenery(cw, environment.uuid)
    twin, ways = wheelchair(cw, environment), routes(site, reach.load()[1]["wheelchair"])
    known = {a.metadata.get("room"): a for a in twin.alerts.list() if a.alert_type == STOPPED and a.status == "active"}
    print(f"\n{environment.name}: https://cyberwave.com/{environment.slug}")
    got = []
    for room, way in ways.items():
        # Where the map finds no way in, try the route that works once everything is fixed.
        trip = trips.follow(solids, way or best_routes[room], np.random.default_rng(0), Broadcast(cw, twin, floor), retries=1)
        if trip["arrived"]:
            got.append(room)
            if room in known:
                known[room].resolve()
            print(f"  {room:<10} reached in {trip['seconds']:.0f} s")
            continue
        why = reason(site, room)
        if room not in known:
            twin.alerts.create(f"{room}: a wheelchair cannot get in", description=why, alert_type=STOPPED, severity="error",
                               source_type="simulation", category="business", metadata={"room": room, "stopped_at": trip["at"]})
        print(f"  {room:<10} NOT reached. {why}")
    return got, ways


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", choices=("built", "fixed"))
    args = parser.parse_args()
    cw, environment_id = workspace.connect()
    environment, settings = cw.environments.get(environment_id), audit.load()
    if environment.workspace_uuid not in {w.uuid for w in cw.workspaces.list()}:
        raise SystemExit("That scene is not in your workspace.")
    fixed = cw.environments.get(workspace.fixed_copy(cw, environment).uuid)
    cw.mqtt.connect()
    site = workspace.read_site(fixed, cw.environments.get_waypoints(fixed.uuid), settings)
    best = routes(site, reach.load()[1]["wheelchair"])
    for label, scene in (("built", environment), ("fixed", fixed)):
        if args.only in (None, label):
            got, ways = tour(cw, scene, settings, best)
            print(f"  {len(got)} of {len(ways)} rooms")
    cw.disconnect()


if __name__ == "__main__":
    main()
