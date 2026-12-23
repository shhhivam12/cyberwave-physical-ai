import math

import mujoco
import numpy as np
import pytest

import audit
import dog
import plan
import practice
import reach

LEG = """<mujoco><worldbody><body name="base">
<body pos="{x} {y} 0"><joint name="hip" axis="1 0 0"/><geom size=".01"/>
<body pos="0 {side} 0"><joint name="thigh" axis="0 1 0"/><geom size=".01"/>
<body pos="0 0 -{bone}"><joint name="calf" axis="0 1 0"/><geom size=".01"/>
<body name="foot" pos="0 0 -{bone}"><geom size=".01"/></body></body></body></body></body></worldbody></mujoco>"""
LIMITS = {"hip": (-1.0472, 1.0472), "thigh": (-0.5236, 3.4907), "calf": (-2.7227, -0.83776)}


@pytest.fixture(scope="module")
def walked():
    site = audit.load()
    way = dog.route(site, reach.load()[1]["robot_dog"], "Pharmacy")
    return site, way, list(dog.walk(site, way))


def test_the_dog_gets_into_the_room_the_wheelchair_cannot(walked):
    site, way, _ = walked
    assert way and "Pharmacy" not in audit.access(site, site["bodies"]["wheelchair"])


def test_leg_angles_put_the_foot_where_it_should_be(walked):
    models = {}
    for name, (front, side, _) in dog.LEGS.items():
        models[name] = mujoco.MjModel.from_xml_string(LEG.format(x=front * dog.HIP_X, y=side * dog.HIP_Y, side=side * dog.SIDE, bone=dog.BONE))
    for _, at, turn, joints, feet in walked[2][::7]:
        spin = np.zeros(9)
        mujoco.mju_quat2Mat(spin, np.array(turn))
        for (name, model), foot in zip(models.items(), feet):
            data = mujoco.MjData(model)
            data.qpos[:] = [joints[f"{name}_{p}_joint"] for p in ("hip", "thigh", "calf")]
            mujoco.mj_kinematics(model, data)
            assert np.allclose(at + spin.reshape(3, 3) @ data.body("foot").xpos, foot, atol=0.002)


def test_joints_stay_within_the_robots_limits(walked):
    for part, (low, high) in LIMITS.items():
        values = [q for frame in walked[2] for name, q in frame[3].items() if part in name]
        assert low <= min(values) and max(values) <= high


def test_planted_feet_do_not_slide_and_moving_feet_clear_the_step(walked):
    site, _, frames = walked
    height, _ = dog.ground(site)
    feet = np.array([f[4] for f in frames])
    for k in range(len(frames)):
        for n, (_, _, phase) in enumerate(dog.LEGS.values()):
            assert feet[k, n, 2] >= height(*feet[k, n, :2]) - 1e-6
            share = (frames[k][0] / dog.PERIOD + phase) % 1
            later = (frames[min(k + 1, len(frames) - 1)][0] / dog.PERIOD + phase) % 1
            if 0 < share < later <= dog.PLANTED:
                assert np.allclose(feet[k, n], feet[k + 1, n])


def test_rounded_corners_still_miss_the_walls(walked):
    site, _, frames = walked
    body = reach.load()[1]["robot_dog"]
    level, half = reach.Level(practice.as_building(site, body["step_over"])), body["length"] / 2
    free = plan.free_poses(level, body, 0, (-half, half))
    for _, (x, y, _), (w, _, _, z), _, _ in frames:
        face = round(2 * math.atan2(z, w) / (2 * math.pi) * plan.FACES) % plan.FACES
        i, j = level.index((x, y))
        assert free[face, i, j]
