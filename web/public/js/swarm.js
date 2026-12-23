// Every route the chair was tested on, set off from the front door at the same moment.
import * as THREE from 'three'
import { flat } from './stage.js'

const WIDTH = 0.3, LIFT = 0.12, HEAD = 0.75, PACE = 11 // metres, metres, metres, metres per second

export class Swarm {
  constructor(routes, gap) {
    const toLift = along(routes[0].LIFT).at(-1)[2]
    this.paths = routes.flatMap((level, n) => Object.entries(level).filter(([id]) => id !== 'LIFT').map(([, r]) => ({ n, up: n * gap + LIFT, from: n ? toLift : 0, line: along(r) })))
    this.now = { value: 0 }
    this.group = new THREE.Group()
    this.group.add(this.trails(), this.heads())
    this.group.visible = false
    this.longest = Math.max(...this.paths.map(p => p.from + p.line.at(-1)[2]))
  }

  get size() { return this.paths.length }
  get done() { return this.now.value >= this.longest }

  trails() {
    const at = [], dist = [], index = []
    for (const { up, from, line } of this.paths) {
      line.forEach(([x, y, d], k) => {
        const [ax, ay] = line[Math.max(0, k - 1)], [bx, by] = line[Math.min(line.length - 1, k + 1)], len = Math.hypot(bx - ax, by - ay) || 1
        const [sx, sy] = [-(by - ay) / len * WIDTH / 2, (bx - ax) / len * WIDTH / 2], base = at.length / 3
        for (const s of [1, -1]) { at.push(...flat(x + sx * s, y + sy * s, up).toArray()); dist.push(from + d) }
        if (k) index.push(base - 2, base - 1, base, base, base - 1, base + 1)
      })
    }
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.Float32BufferAttribute(at, 3))
    g.setAttribute('dist', new THREE.Float32BufferAttribute(dist, 1))
    g.setIndex(index)
    return new THREE.Mesh(g, new THREE.ShaderMaterial({
      uniforms: { now: this.now }, transparent: true, depthWrite: false, side: THREE.DoubleSide,
      vertexShader: 'attribute float dist; varying float d; void main() { d = dist; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: 'uniform float now; varying float d; void main() { if (d > now) discard; gl_FragColor = vec4(1.0, 1.0, 1.0, mix(0.3, 0.95, smoothstep(12.0, 0.0, now - d))); }',
    }))
  }

  heads() {
    const disc = new THREE.CylinderGeometry(HEAD, HEAD, 0.5, 20)
    this.dots = new THREE.InstancedMesh(disc, new THREE.MeshLambertMaterial({ color: 0xffffff, emissive: 0x8899bb }), this.paths.length)
    this.dots.frustumCulled = false
    return this.dots
  }

  start() { this.now.value = 0; this.group.visible = true; this.place() }
  stop() { this.group.visible = false }
  tick(dt) { if (this.group.visible && !this.done) { this.now.value += dt * PACE; this.place() } }

  place() {
    const m = new THREE.Matrix4()
    this.paths.forEach(({ up, from, line }, k) => {
      const gone = this.now.value - from, next = line.findIndex(p => p[2] >= gone)
      const b = line[next < 0 ? line.length - 1 : next], a = line[Math.max(0, next - 1)], t = next < 1 ? 1 : (gone - a[2]) / (b[2] - a[2] || 1)
      const p = flat(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, up + 0.2)
      this.dots.setMatrixAt(k, m.makeTranslation(next < 0 ? flat(b[0], b[1], up + 0.2) : p).scale(gone < 0 ? new THREE.Vector3(0, 0, 0) : new THREE.Vector3(1, 1, 1)))
    })
    this.dots.instanceMatrix.needsUpdate = true
  }
}

// Points with the distance travelled so far.
function along(route) {
  let d = 0
  return route.map(([x, y], k) => { if (k) d += Math.hypot(x - route[k - 1][0], y - route[k - 1][1]); return [x, y, d] })
}
