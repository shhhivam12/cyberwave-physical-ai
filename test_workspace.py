from types import SimpleNamespace

import numpy as np

import audit
import workspace


def solid(name, kind, lo, hi):
    box = {"min": dict(zip("xyz", lo)), "max": dict(zip("xyz", hi))}
    return {"id": name, "primitive_type": kind, "visible": True, "compiled": {"bbox": box}}


def scene():
    return SimpleNamespace(name="Two rooms", settings={"procedural_primitives": [
        solid("floor", "ground", (0, 0, 0), (4, 4, 0.02)),
        solid("left", "wall", (0, 1.94, 0), (1.5, 2.06, 1.2)),
        solid("right", "wall", (2.4, 1.94, 0), (4, 2.06, 1.2)),
        solid("step", "box", (1.5, 1.94, 0.02), (2.4, 2.06, 0.12)),
        solid("waiting-bench", "box", (3, 0.5, 0.02), (3.5, 1, 0.47)),
    ]})


def read():
    office = SimpleNamespace(name="Office", position=SimpleNamespace(x=2, y=3))
    return workspace.read_site(scene(), [office], audit.load())


def test_gap_between_walls_becomes_a_door_with_its_sill():
    [door] = read()["doors"]
    assert door["id"] == "office_door"
    assert np.isclose(door["width"], 0.9) and np.isclose(door["sill"], 0.1)
    assert door["sides"] == ["left", "right"] and door["sill_id"] == "step"


def test_furniture_keeps_what_the_settings_say_about_moving():
    [bench] = read()["furniture"]
    assert bench["movable"] and np.allclose(bench["center"], [3.25, 0.75])


def test_shrink_keeps_only_cells_with_room_for_the_body():
    free = np.ones((40, 40), bool)
    free[20, :] = False
    left = workspace.shrink(free, 0.36)
    assert left[10, 20] and not left[14, 20] and not left[2, 20]
