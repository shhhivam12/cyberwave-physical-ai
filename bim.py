"""Turn an architect's IFC file into the flat, light building format the audit uses.

Walls are cut at knee height so doorways stay open and windows stay closed.
Furniture keeps its footprint and its top, so a low visitor and a tall one can
be treated differently. Run once per building; the result is plain JSON.
"""
import argparse
import json
import multiprocessing
import pathlib

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.element as element
import numpy as np
from shapely import set_precision
from shapely.geometry import LineString, MultiPolygon, Polygon, mapping
from shapely.ops import polygonize, unary_union

CUT = 0.5  # metres above the floor: below window sills, above skirting
REACH = (0.05, 1.4)  # the band a body can bump into
SOLID = ("IfcWallStandardCase", "IfcWall", "IfcPlate", "IfcMember", "IfcColumn")
LOOSE = ("IfcFurnishingElement", "IfcFlowTerminal", "IfcRailing", "IfcStairFlight")
OTHER = ("IfcSpace", "IfcDoor")
STANDING_GAP = 0.3  # a storey owns everything whose foot is this close to its floor
GRID = 0.001


def shapes(model):
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    wanted = [e for kind in SOLID + LOOSE + OTHER for e in model.by_type(kind, include_subtypes=False)]
    walker = ifcopenshell.geom.iterator(settings, model, multiprocessing.cpu_count(), include=wanted)
    more = walker.initialize()
    while more:
        shape = walker.get()
        points = np.array(shape.geometry.verts).reshape(-1, 3)
        yield model.by_id(shape.id), points[np.array(shape.geometry.faces).reshape(-1, 3)]
        more = walker.next()


def section(triangles, z):
    """The solid outline where a level plane cuts the mesh."""
    lines = []
    for tri in triangles:
        above = tri[:, 2] > z
        if above.all() or not above.any():
            continue
        ends = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            if above[a] != above[b]:
                t = (z - tri[a, 2]) / (tri[b, 2] - tri[a, 2])
                ends.append(tuple(np.round(tri[a, :2] + t * (tri[b, :2] - tri[a, :2]), 4)))
        if ends[0] != ends[1]:
            lines.append(LineString(ends))
    return unary_union(list(polygonize(unary_union(lines)))) if lines else Polygon()


def shadow(triangles, low, high):
    """The footprint of whatever lies between two heights."""
    parts = []
    for tri in triangles:
        if tri[:, 2].max() < low or tri[:, 2].min() > high:
            continue
        flat = Polygon(tri[:, :2])
        if flat.area > 1e-6:
            parts.append(flat)
    return unary_union(parts) if parts else Polygon()


def rings(shape):
    shape = set_precision(shape, GRID)
    polygons = shape.geoms if isinstance(shape, MultiPolygon) else [shape]
    return [[[round(x, 3), round(y, 3)] for x, y in ring] for p in polygons if p.area > 1e-4
            for ring in mapping(p)["coordinates"]]


def convert(path, name, source):
    model = ifcopenshell.open(path)
    storeys = sorted(
        (s for s in model.by_type("IfcBuildingStorey")), key=lambda s: s.Elevation)
    rooms_by_storey = {}
    items = list(shapes(model))
    for e, tri in items:
        if e.is_a("IfcSpace"):
            storey = element.get_aggregate(e)
            rooms_by_storey.setdefault(storey.id(), []).append((e, tri))
    levels = []
    for storey in storeys:
        rooms = rooms_by_storey.get(storey.id(), [])
        inside = [(e, t) for e, t in rooms if "ROOF" not in e.LongName]
        if len(inside) < 5:
            continue
        z = float(np.median([t[:, :, 2].min() for _, t in inside]))
        solids, loose, doors = [], [], []
        for e, tri in items:
            low, high = tri[:, :, 2].min() - z, tri[:, :, 2].max() - z
            if e.is_a() in SOLID and low < CUT < high:
                solids += [section(tri, z + CUT)]
            elif e.is_a() in LOOSE and low < REACH[1] and high > REACH[0] and high < 6:
                foot = shadow(tri, z + REACH[0], z + REACH[1])
                if foot.area > 1e-3:
                    loose.append({"kind": e.is_a()[3:], "name": e.Name.split(":")[0], "outline": rings(foot),
                                  "base": round(max(low, 0), 3), "top": round(high, 3)})
            elif e.is_a("IfcDoor") and abs(low) < STANDING_GAP:
                a, b = tri.reshape(-1, 3).min(0), tri.reshape(-1, 3).max(0)
                along = "x" if b[0] - a[0] > b[1] - a[1] else "y"
                doors.append({"id": e.GlobalId, "name": e.Name.rsplit(":", 1)[0], "leaf": round(e.OverallWidth, 3),
                              "at": [round(float(v), 3) for v in (a + b)[:2] / 2], "along": along,
                              "outside": "Exterior" in e.Name or "Curtain" in e.Name})
        levels.append({
            "name": storey.Name, "z": round(z, 3), "walls": rings(unary_union(solids)), "loose": loose, "doors": doors,
            "rooms": [{"id": e.Name, "name": e.LongName, "outline": rings(shadow(t, z - 0.1, z + 0.1))}
                      for e, t in inside],
        })
    return {"name": name, "source": source, "levels": levels}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ifc", type=pathlib.Path)
    parser.add_argument("--name", required=True)
    parser.add_argument("--source", default="")
    args = parser.parse_args()
    building = convert(str(args.ifc), args.name, args.source)
    out = args.ifc.with_suffix(".json")
    out.write_text(json.dumps(building, separators=(",", ":")))
    for level in building["levels"]:
        print(f"{level['name']}: {len(level['rooms'])} rooms, {len(level['doors'])} doors, {len(level['loose'])} fittings")
    print(f"{out} ({out.stat().st_size / 1000:.0f} kB)")
