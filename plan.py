"""Find drivable routes for a chair that can only roll forwards, roll backwards and turn on the spot.

Where reach.py asks "is there a way?", this finds one, so physics can try it.
A state is where the axle is and which of 24 ways the chair faces. Rolling is
allowed in the eight directions that line up with the grid.
"""
import math

import numba
import numpy as np

import chair
import reach

FACES = 24
GAP = 0.02  # planned clearance on every side
COMFORT = (0.07, 0.25)  # prefer this much room to spare, and this much more when there is plenty
CELL = reach.FINE * reach.STEP
TURN, ROLL, ROLL_ACROSS, BACKWARDS = 4, 2, 3, 3  # relative costs
COSTS = np.array([0, 2, 9])  # extra per step: plenty of room, some, hardly any
CHAIR = (chair.BACK - chair.AXLE, chair.FRONT - chair.AXLE)  # how far the chair reaches behind and ahead of its axle
RING = ROLL_ACROSS * BACKWARDS + int(COSTS.max()) + 1


def free_poses(level, body, margin, span=CHAIR):
    return level.free(body, faces=FACES, turn=2 * math.pi, span=(span[0] - margin, span[1] + margin), width=body["width"] + 2 * margin)


@numba.njit(cache=True)
def spread(free, tight, starts):
    """Cheapest way from the start states to every state. Costs are whole numbers; parents rebuild the route."""
    n, w, h = free.shape
    dx, dy = np.array([1, 1, 0, -1, -1, -1, 0, 1]), np.array([0, 1, 1, 1, 0, -1, -1, -1])
    cost = np.full(n * w * h, 2**30, np.int32)
    parent = np.full(n * w * h, -1, np.int32)
    # Ring of buckets, one per cost, holding linked lists in a shared pool: the cheapest is always next.
    ring = np.full(RING, -1, np.int32)
    state, after = np.empty(len(starts) + 1024, np.int32), np.empty(len(starts) + 1024, np.int32)
    used, spare, waiting, c = 0, -1, 0, 0
    for s in starts:
        cost[s] = 0
        state[used], after[used], ring[0] = s, ring[0], used
        used, waiting = used + 1, waiting + 1
    while waiting:
        e = ring[c % RING]
        if e < 0:
            c += 1
            continue
        s, ring[c % RING], after[e] = state[e], after[e], spare
        spare, waiting = e, waiting - 1
        if cost[s] != c:
            continue
        f, i, j = s // (w * h), (s // h) % w, s % h
        for move in range(4):
            g, a, b, extra = f, i, j, 0
            if move < 2:
                g, extra = (f + (1 if move else n - 1)) % n, TURN
            elif f % 3:
                continue
            else:
                k, sign = f // 3, 1 if move == 2 else -1
                a, b = i + sign * dx[k], j + sign * dy[k]
                extra = (ROLL_ACROSS if k % 2 else ROLL) * (1 if sign > 0 else BACKWARDS)
            if a < 0 or b < 0 or a >= w or b >= h or not free[g, a, b]:
                continue
            t = (g * w + a) * h + b
            d = c + extra + int(COSTS[tight[g, a, b]])
            if d < cost[t]:
                cost[t], parent[t] = d, s
                if spare >= 0:
                    e, spare = spare, after[spare]
                else:
                    if used == len(state):
                        state, after = np.append(state, np.empty_like(state)), np.append(after, np.empty_like(after))
                    e, used = used, used + 1
                state[e], after[e], ring[d % RING] = t, ring[d % RING], e
                waiting += 1
    return cost, parent


class Planner:
    def __init__(self, level, body, span=CHAIR):
        self.level, self.span, self.free = level, span, free_poses(level, body, GAP, span)
        self.tight = sum((~free_poses(level, body, margin, span)).astype(np.uint8) for margin in COMFORT)

    def start(self, x, y, face):
        """The free state nearest to this pose, facing the same way."""
        ok = np.argwhere(self.free[face])
        i, j = ok[np.argmin(((ok - self.level.index((x, y))) ** 2).sum(1))]
        self.origin = (face * self.free.shape[1] + i) * self.free.shape[2] + j
        self.cost, self.parent = spread(self.free, self.tight, np.array([self.origin]))
        return self

    def pose(self, s):
        _, w, h = self.free.shape
        return self.level.x0 + (s // h % w) * CELL, self.level.y0 + (s % h) * CELL, s // (w * h) * 2 * math.pi / FACES

    def goal(self, spots):
        """The reachable state whose chair is nearest the middle of a set of cells, or None."""
        spots = np.argwhere(spots)
        cells = {tuple(c) for c in spots.tolist()}
        middle = np.median(spots, 0)
        _, w, h = self.free.shape
        ahead = sum(self.span) / 2
        best = None
        for face in range(FACES):
            t = face * 2 * math.pi / FACES
            shift = np.round(np.array([math.cos(t), math.sin(t)]) * ahead / CELL).astype(int)
            axle = spots - shift
            axle = axle[(axle >= 0).all(1) & (axle < (w, h)).all(1)]
            if not len(axle):
                continue
            cost = self.cost.reshape(self.free.shape)[face, axle[:, 0], axle[:, 1]]
            axle = axle[cost < 2**30]
            if len(axle):
                far = np.hypot(*(axle + shift - middle).T)
                k = int(np.argmin(far))
                if best is None or far[k] < best[0]:
                    best = far[k], (face * w + int(axle[k][0])) * h + int(axle[k][1])
        return best and best[1]

    def route(self, s):
        """Turning points from the start to a state, as (x, y, facing, +1 forwards or -1 backwards)."""
        states = []
        while s >= 0:
            states.append(s)
            s = int(self.parent[s])
        poses = [self.pose(s) for s in reversed(states)]
        out = [(*poses[0], 1)]
        for a, b in zip(poses, poses[1:]):
            if a[2] != b[2]:
                continue
            way = 1 if (b[0] - a[0]) * math.cos(a[2]) + (b[1] - a[1]) * math.sin(a[2]) > 0 else -1
            if len(out) > 1 and out[-1][2] == b[2] and out[-1][3] == way:
                out[-1] = (*b, way)
            else:
                out.append((*b, way))
        out.append((*poses[-1], 0))
        return out
