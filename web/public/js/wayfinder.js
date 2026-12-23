// Directions inside the page: from any spot to a room, keeping to the middle of doorways and corridors.
const CELL = 0.1, NEVER = 255, SHY = 0.45, TIGHT = 0.22

export function inside([x, y], ring) {
  let is = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [ax, ay] = ring[i], [bx, by] = ring[j]
    if ((ay > y) !== (by > y) && x < (bx - ax) * (y - ay) / (by - ay) + ax) is = !is
  }
  return is
}

export class Wayfinder {
  constructor({ far, w, h }, [x0, y0]) {
    Object.assign(this, { w, h, x0, y0 })
    const c = this.room = new Float32Array(w * h).fill(1e3)
    for (let k = 0; k < c.length; k++) if (far[k] === NEVER) c[k] = 0
    const D = CELL * Math.SQRT2
    const pass = (k, ...near) => { for (const [n, d] of near) if (c[n] + d < c[k]) c[k] = c[n] + d }
    for (let j = 1; j < h; j++) for (let i = 1; i < w - 1; i++) pass(j * w + i, [j * w + i - 1, CELL], [(j - 1) * w + i, CELL], [(j - 1) * w + i - 1, D], [(j - 1) * w + i + 1, D])
    for (let j = h - 2; j >= 0; j--) for (let i = w - 2; i > 0; i--) pass(j * w + i, [j * w + i + 1, CELL], [(j + 1) * w + i, CELL], [(j + 1) * w + i - 1, D], [(j + 1) * w + i + 1, D])
  }

  at(x, y) { return Math.round((y - this.y0) / CELL) * this.w + Math.round((x - this.x0) / CELL) }
  spot(k) { return [this.x0 + (k % this.w) * CELL, this.y0 + Math.floor(k / this.w) * CELL] }

  // The roomiest reachable spot inside a room, or null.
  middle(ring) {
    let best = null, most = TIGHT
    const xs = ring.map(p => p[0]), ys = ring.map(p => p[1])
    for (let y = Math.min(...ys); y < Math.max(...ys); y += CELL) for (let x = Math.min(...xs); x < Math.max(...xs); x += CELL) {
      const k = this.at(x, y)
      if (this.room[k] > most && this.room[k] < 1e3 && inside([x, y], ring)) { most = this.room[k]; best = k }
    }
    return best
  }

  // Cost to the goal from everywhere.
  aim(goal) {
    const { w, room } = this, cost = this.cost = new Float64Array(room.length).fill(Infinity), heap = [[0, goal]]
    cost[goal] = 0
    const up = i => { while (i && heap[(i - 1) >> 1][0] > heap[i][0]) { [heap[(i - 1) >> 1], heap[i]] = [heap[i], heap[(i - 1) >> 1]]; i = (i - 1) >> 1 } }
    const down = i => { for (;;) { let m = i; for (const c of [2 * i + 1, 2 * i + 2]) if (c < heap.length && heap[c][0] < heap[m][0]) m = c; if (m === i) return; [heap[m], heap[i]] = [heap[i], heap[m]]; i = m } }
    while (heap.length) {
      const [d, k] = heap[0], last = heap.pop()
      if (heap.length) { heap[0] = last; down(0) }
      if (d > cost[k]) continue
      for (const [n, step] of this.around(k)) {
        if (room[n] < TIGHT) continue
        const e = d + step * (1 + 14 * Math.max(0, SHY - room[n]))
        if (e < cost[n]) { cost[n] = e; heap.push([e, n]); up(heap.length - 1) }
      }
    }
  }

  around(k) { const { w } = this; return [[k + 1, 1], [k - 1, 1], [k + w, 1], [k - w, 1], [k + w + 1, Math.SQRT2], [k + w - 1, Math.SQRT2], [k - w + 1, Math.SQRT2], [k - w - 1, Math.SQRT2]] }

  // The way on from here, as points about 10 cm apart.
  path(x, y) {
    let k = this.at(x, y)
    if (this.cost[k] === Infinity) {
      let best = Infinity
      for (let r = 1; r < 9 && best === Infinity; r++) for (let j = -r; j <= r; j++) for (let i = -r; i <= r; i++) { const n = this.at(x, y) + j * this.w + i; if (this.cost[n] < best) { best = this.cost[n]; k = n } }
      if (best === Infinity) return []
    }
    const out = [this.spot(k)]
    while (this.cost[k] > 0 && out.length < 4000) {
      let next = k
      for (const [n] of this.around(k)) if (this.cost[n] < this.cost[next]) next = n
      if (next === k) break
      out.push(this.spot(k = next))
    }
    return out
  }
}
