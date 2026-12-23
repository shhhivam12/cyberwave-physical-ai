"""One wheelchair, used everywhere: the Python trials, the browser app and Cyberwave.

1.22 m long and 0.66 m wide, the size of a common manual chair with its user's
feet and hands. The user can push each wheel with at most 24 Nm.
"""
WHEEL_R, CASTER_R, TRACK = 0.30, 0.076, 0.56
AXLE = -0.18  # the big wheels sit behind the middle of the body
BACK, FRONT = AXLE - WHEEL_R, 0.74  # rear of the wheels, tips of the footrests
PUSH = 24.0
RIDER = 75.0

DARK, BLUE, GREY = "0.10 0.10 0.12 1", "0.15 0.45 0.80 1", "0.35 0.38 0.42 1"


def body(x, y, turn=(1, 0, 0, 0), rider=RIDER, grip=1.1):
    wheels = "".join(
        f'<body name="{side}" pos="{AXLE} {y} 0"><joint name="{side}" type="hinge" axis="0 1 0" damping="0.5"/>'
        f'<geom type="cylinder" size="{WHEEL_R} 0.02" quat="0.7071068 0.7071068 0 0" mass="3" friction="{grip} 0.01 0.001" rgba="{DARK}"/></body>'
        for side, y in (("left", TRACK / 2), ("right", -TRACK / 2)))
    casters = "".join(
        f'<geom type="sphere" pos="0.28 {y} {CASTER_R - WHEEL_R}" size="{CASTER_R}" mass="1" '
        f'friction="0.02 0.001 0.0001" priority="1" rgba="{DARK}"/>' for y in (0.2, -0.2))
    slippery = 'friction="0.2 0.005 0.0001"'
    return f"""<body name="chair" pos="{x} {y} {WHEEL_R}" quat="{' '.join(f'{q:.6f}' for q in turn)}">
      <freejoint/>
      <geom name="seat" type="box" pos="0 0 0.18" size="0.22 0.22 0.03" mass="{rider}" rgba="{BLUE}"/>
      <geom name="back" type="box" pos="-0.21 0 0.42" size="0.02 0.22 0.22" mass="4" rgba="{BLUE}"/>
      <geom name="legs" type="box" pos="0.24 0 0" size="0.13 0.20 0.04" mass="10" rgba="{GREY}"/>
      <geom name="frame" type="box" pos="-0.05 0 0.02" size="0.24 0.24 0.05" mass="7" rgba="{GREY}"/>
      <geom name="feet" type="box" pos="{FRONT - 0.18} 0 -0.13" size="0.18 0.18 0.06" mass="0.6" {slippery} rgba="{GREY}"/>
      <geom name="hands" type="box" pos="{AXLE} 0 0.12" size="0.24 0.33 0.03" mass="0.4" {slippery} rgba="{GREY}"/>
      {casters}{wheels}
    </body>"""


def motors(push=PUSH):
    return "<actuator>" + "".join(
        f'<velocity name="{side}" joint="{side}" kv="60" forcerange="{-push} {push}"/>' for side in ("left", "right")) + "</actuator>"


def wheel_speeds(speed, turn):
    """Forward speed (m/s) and turning rate (rad/s) as left and right wheel speeds."""
    return (speed - turn * TRACK / 2) / WHEEL_R, (speed + turn * TRACK / 2) / WHEEL_R
