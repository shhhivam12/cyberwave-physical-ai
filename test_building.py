"""The clinic, the physics and the Cyberwave link. Nothing here needs a network."""
import io
import json
import pathlib
import re
import types
import zipfile

import numpy as np
import pytest

import audit
import live
import practice
import reach
import study
import trips

WEB = pathlib.Path(__file__).parent / "web" / "public" / "data"


@pytest.fixture(scope="module")
def clinic():
    building, visitors = reach.load()
    return building, reach.prepare(building), visitors


def reached(clinic, name, lift):
    _, levels, visitors = clinic
    poses = reach.explore(levels, visitors[name], study.ENTRANCE, lift)
    return {room for room, r in reach.rooms_reached(levels, poses).items() if r["in"]}


def test_losing_the_lift_costs_a_wheelchair_user_84_rooms(clinic):
    on_foot = reached(clinic, "walking", True)
    assert len(on_foot) == 202
    assert len(reached(clinic, "wheelchair", True) & on_foot) == 201
    assert len(reached(clinic, "wheelchair", False) & on_foot) == 117


def test_a_stretcher_does_not_fit_in_the_lift(clinic):
    _, levels, visitors = clinic
    assert reach.fits_lift(levels, visitors["wheelchair"])
    assert not reach.fits_lift(levels, visitors["stretcher"])


def test_poses_facing_just_past_the_last_heading_join_the_first():
    free = np.zeros((4, 1, 1), bool)
    free[[0, 3]] = True
    labels = reach.components(free)
    assert labels[0, 0, 0] == labels[3, 0, 0] != 0


@pytest.mark.parametrize("ramped", [False, True])
def test_a_25_mm_step_stops_the_chair_until_it_has_a_ramp(ramped):
    setting = (25, ramped, False, False)
    _, routes = practice.study(setting)
    assert bool(routes["Pharmacy"]) == ramped
    way = routes["Pharmacy"] or practice.study((0, False, False, False))[1]["Pharmacy"]
    assert practice.attempt((setting, "Pharmacy", way, 0)) == ramped


def test_success_range_matches_a_known_value():
    low, high = trips.wilson(998, 1000)
    assert low == pytest.approx(0.9927, abs=1e-4) and high == pytest.approx(0.9995, abs=1e-4)


def test_the_app_shows_the_measured_numbers():
    shown = json.loads((WEB / "clinic.json").read_text())["proof"]
    ways = json.loads((WEB / "routes.json").read_text())
    assert (shown["trips"]["arrived"], shown["trips"]["trips"]) == (998, 1000)
    assert sum(room != "LIFT" for level in ways for room in level) == shown["trips"]["rooms"]


def test_alerts_name_the_barrier_and_the_price():
    site = audit.load()
    assert live.reason(site, "Toilet") == "The door is 62 cm wide. Widening it costs about $400."
    assert live.reason(site, "Lab") == "The waiting bench is in the way. Moving it is free."


def test_poses_are_sent_at_a_steady_rate():
    sent = []
    mqtt = types.SimpleNamespace(update_twin_position=lambda _, p: sent.append(p), update_twin_rotation=lambda *_: None)
    tell = live.Broadcast(types.SimpleNamespace(mqtt=mqtt), types.SimpleNamespace(uuid="chair"), floor=0.02)
    tell.began -= 10  # as if running late, so the test does not wait
    for k in range(200):
        tell(k * 0.005, (1, 2, 0.30), (1, 0, 0, 0))
    assert len(sent) == pytest.approx(live.RATE, abs=1)
    assert sent[0] == {"x": 1.0, "y": 2.0, "z": pytest.approx(0.02)}


def test_the_scene_keeps_walls_and_drops_robots_and_the_floor():
    scene = """<mujoco><worldbody>
      <body name="procedural__floor" pos="6 4 0.01"><geom type="box" size="6 4 0.01"/></body>
      <body name="procedural__wall" pos="6 5 0.62"><freejoint/><geom name="w" type="box" size="1 0.06 0.6"/></body>
      <body name="robot_dog" pos="1 1 0.3"><geom type="box" size="0.3 0.1 0.1"/></body>
    </worldbody></mujoco>"""
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("mujoco_scene.xml", scene)
    cw = types.SimpleNamespace(environments=types.SimpleNamespace(export_mujoco_scene=lambda _: packed.getvalue()))
    solids, floor = live.scenery(cw, "scene")
    assert floor == pytest.approx(0.02)
    assert "wall" in solids and "robot_dog" not in solids and "procedural__floor" not in solids and "freejoint" not in solids


def test_the_uploaded_chair_is_reused_and_other_peoples_are_not():
    here = types.SimpleNamespace(uuid="scene", workspace_uuid="mine")
    assets = {k: types.SimpleNamespace(uuid=k, name=live.ASSET, workspace_uuid=w, glb_file="chair.glb") for k, w in (("theirs", "other"), ("ours", "mine"))}
    hits = [types.SimpleNamespace(uuid=k, name=live.ASSET, workspace_uuid=None) for k in assets]
    placed = []
    cw = types.SimpleNamespace(
        environments=types.SimpleNamespace(get_twins=lambda _: []),
        assets=types.SimpleNamespace(search=lambda _: hits, get=assets.__getitem__, create=lambda *_, **__: pytest.fail("made a duplicate")),
        twins=types.SimpleNamespace(create=lambda asset, *_, **__: placed.append(asset) or types.SimpleNamespace(uuid="twin")),
        twin=lambda twin_id: twin_id)
    assert live.wheelchair(cw, here) == "twin" and placed == ["ours"]


def test_every_model_the_app_names_is_packed():
    packed = json.loads((WEB / "models.json").read_text())
    code = "".join(f.read_text() for f in (WEB.parent / "js").glob("*.js"))
    words = set(re.findall(r"'([\w-]+)'", code))
    assert packed and set(packed) == {f.stem for f in (WEB.parent / "models").glob("*.glb")} & words
