"""Where can a body of a given shape get to in a whole building?

Every visitor is a rectangle with a heading. A pose is a spot plus a heading,
and it is free when the rectangle touches nothing. A chair that steers with two
wheels can follow any connected chain of free poses, by shuffling if it must,
so the poses joined to the entrance are exactly the ones it can reach, up to
the size of the grid. Floors are joined by lifts and, for some, by stairs.
"""
import functools
import json
import math
import pathlib

import numpy as np
from PIL import Image, ImageDraw
from scipy import fft, ndimage

FINE = 0.025  # metres per cell when drawing walls
STEP = 2  # poses sit on every second cell
HEADINGS = 24  # over half a turn: a rectangle looks the same from behind
DOOR_LOSS = 0.06  # an open leaf and its stop take this much of the doorway
MARGIN = 1.0
INDOORS = 0.45  # walls and doorways are at most this far from a room
NOT_ROOMS = ("CORRIDOR", "OPEN TO BELOW", "ROOF", "ELEVATOR", "STAIR", "YARD")
LIFT = "M_Elevator-Hydraulic"


class Level:
    def __init__(self, data, shaft=None):
        self.data = data
        points = np.array([p for ring in data["walls"] for p in ring])
        self.x0, self.y0 = points.min(0) - MARGIN
        self.w, self.h = (np.ceil((points.max(0) + MARGIN - (self.x0, self.y0)) / (FINE * STEP)) * STEP).astype(int)
        rooms = self.paint(((r["outline"], i + 1) for i, r in enumerate(data["rooms"])), "I")
        self.rooms = rooms[::STEP, ::STEP]
        cab = self.paint([(shaft, 1)] if shaft else []) > 0
        self.lift = cab[::STEP, ::STEP]
        # Routes stay indoors: a gap in the outside wall upstairs is not a way round.
        self.outside = ndimage.distance_transform_edt((rooms == 0) & ~cab) * FINE > INDOORS

    def paint(self, shapes, mode="L"):
        image = Image.new(mode, (int(self.h), int(self.w)), 0)
        pen = ImageDraw.Draw(image)
        for outline, value in shapes:
            for i, ring in enumerate(outline):
                dots = [((y - self.y0) / FINE, (x - self.x0) / FINE) for x, y in ring]
                pen.polygon(dots, fill=value, outline=value if mode == "L" else None)
        return np.array(image)

    @functools.lru_cache(maxsize=16)
    def solid(self, step_over, height):
        """Everything this body would hit. Wall rings are outlines, so a hollow core does not matter."""
        shapes = [([ring], 255) for ring in self.data["walls"]]
        walls = self.outlines(shapes)
        loose = self.paint((
            ([ring], 255) for item in self.data["loose"] if item["top"] > step_over and item["base"] < height
            and item["name"] != LIFT for ring in item["outline"][:1]))
        jambs = []
        for d in self.data["doors"]:
            for side in (-1, 1):
                edge, inner = side * d["leaf"] / 2, side * (d["leaf"] - DOOR_LOSS) / 2
                (x, y), deep = d["at"], 0.08
                box = (x + inner, y - deep, x + edge, y + deep) if d["along"] == "x" else (x - deep, y + inner, x + deep, y + edge)
                a, b, c, e = box
                jambs.append(([[[a, b], [c, b], [c, e], [a, e]]], 255))
        return ((walls | loose | self.paint(jambs)) > 0) | self.outside

    def outlines(self, shapes):
        image = Image.new("L", (int(self.h), int(self.w)), 0)
        pen = ImageDraw.Draw(image)
        for outline, value in shapes:
            for ring in outline:
                dots = [((y - self.y0) / FINE, (x - self.x0) / FINE) for x, y in ring]
                pen.line(dots + dots[:1], fill=value, width=1)
        return np.array(image)

    def free(self, body, faces=HEADINGS, turn=math.pi, span=None, width=None):
        """free[heading, x, y] on the pose grid. `span` puts the pivot somewhere other than the middle."""
        back, front = span or (-body["length"] / 2, body["length"] / 2)
        half = (width or body["width"]) / 2
        solid = self.solid(body["step_over"], body["height"])
        size = [fft.next_fast_len(int(n) + 200, real=True) for n in solid.shape]
        spectrum = fft.rfft2(solid.astype(np.float32), size, workers=-1)
        reach = int(math.hypot(half, max(-back, front)) / FINE) + 2
        u, v = np.mgrid[-reach:reach + 1, -reach:reach + 1] * FINE
        out = np.empty((faces, *solid[::STEP, ::STEP].shape), bool)
        for i in range(faces):
            a = turn * i / faces
            ahead, aside = u * math.cos(a) + v * math.sin(a), -u * math.sin(a) + v * math.cos(a)
            shape = ((ahead >= back) & (ahead <= front) & (np.abs(aside) <= half))[::-1, ::-1]
            hits = fft.irfft2(spectrum * fft.rfft2(shape.astype(np.float32), size, workers=-1), size, workers=-1)
            hits = hits[reach:reach + solid.shape[0], reach:reach + solid.shape[1]]
            out[i] = hits[::STEP, ::STEP] < 0.5
        return out

    def index(self, p):
        return int((p[0] - self.x0) / FINE / STEP), int((p[1] - self.y0) / FINE / STEP)

    def zone(self, name):
        """Cells of every room with this name."""
        ids = [i + 1 for i, r in enumerate(self.data["rooms"]) if r["name"] == name]
        return np.isin(self.rooms, ids)


def components(free):
    """Label connected poses, joining the last heading back to the first."""
    labels, count = ndimage.label(free)
    parent = np.arange(count + 1)

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    both = free[0] & free[-1]
    for a, b in set(zip(labels[0][both].tolist(), labels[-1][both].tolist())):
        parent[root(a)] = root(b)
    return np.array([root(i) for i in range(count + 1)])[labels]


def prepare(building):
    """Both floors, each knowing where the one lift shaft passes through it."""
    shaft = next(r["outline"] for l in building["levels"] for r in l["rooms"] if r["name"] == "ELEVATOR")
    return [Level(l, shaft) for l in building["levels"]]


def fits_lift(levels, body):
    """Could the body stand in the lift cab at any angle? The cab's outside size is used, which is generous."""
    cab = next(i for l in levels for i in l.data["loose"] if i["name"] == LIFT)
    wide, deep = np.ptp(np.array(cab["outline"][0]), axis=0)
    a = np.linspace(0, math.pi, 181)
    across = body["length"] * abs(np.cos(a)) + body["width"] * abs(np.sin(a))
    along = body["length"] * abs(np.sin(a)) + body["width"] * abs(np.cos(a))
    return bool(((across <= wide) & (along <= deep)).any())


def explore(levels, body, entrance, lift=True, frees=None, labels=None):
    """Reachable poses on every level, starting at the entrance on the first."""
    frees = frees or ([level.free(body) for level in levels] if labels is None else None)
    labels = labels or [components(f) for f in frees]
    reached = [set() for _ in levels]
    i, j = levels[0].index(entrance)
    reached[0] = {int(v) for v in np.unique(labels[0][:, i - 6:i + 7, j - 6:j + 7]) if v}
    def seen(n):
        table = np.zeros(int(labels[n].max()) + 1, bool)
        table[list(reached[n])] = True
        return table[labels[n]]

    links = ([lambda level: level.lift] if lift and fits_lift(levels, body) else []) + ([lambda level: level.zone("STAIR")] if body["stairs"] else [])
    changed = True
    while changed:
        changed = False
        for a, b in ((0, 1), (1, 0)):
            here = seen(a).any(0)
            for link in links:
                if (here & link(levels[a])).any():
                    new = {int(v) for v in np.unique(labels[b][:, link(levels[b])]) if v} - reached[b]
                    if new:
                        reached[b] |= new
                        changed = True
    return [seen(n) for n in range(len(levels))]


def rooms_reached(levels, poses):
    out = {}
    for n, (level, seen) in enumerate(zip(levels, poses)):
        here, spin = seen.any(0), seen.all(0)
        got = np.bincount(level.rooms[here], minlength=len(level.data["rooms"]) + 1)
        turn = np.bincount(level.rooms[spin], minlength=len(level.data["rooms"]) + 1)
        for i, r in enumerate(level.data["rooms"]):
            if not any(word in r["name"] for word in NOT_ROOMS):
                out[r["id"]] = {"name": r["name"], "level": n, "in": bool(got[i + 1]), "turn": bool(turn[i + 1])}
    return out


def load(path="buildings/clinic.json"):
    """The building and its visitors."""
    here = pathlib.Path(__file__).parent
    return json.loads((here / path).read_text()), json.loads((here / "visitors.json").read_text())
