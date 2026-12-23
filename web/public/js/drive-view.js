// Drive the real clinic: any room, any route, one lift.
import * as THREE from 'three'
import { COLOUR, flat, farMap } from './stage.js'
import { World, Follower, fromSheets, wrap, PACE, SPIN } from './physics.js'
import { Wayfinder, inside } from './wayfinder.js'
import { plain } from './names.js'

const $ = id => document.getElementById(id)
const FAST = 1.3, AUTO = 1, DOTS = 60, SIGN_UP = 1.45, SIGN_NEAR = 2.2

export class DriveView {
  constructor(building, camera, sun, driver, ui) {
    Object.assign(this, { building, camera, sun, driver, ui, data: building.data, lift: true, worlds: [], seated: false })
    this.root = new THREE.Group()
    const all = this.data.levels.flatMap(l => l.rooms.filter(r => r.counts))
    this.base = new Set(this.data.visitors.walking.lift)
    this.reach = new Set(this.data.visitors.wheelchair.lift)
    this.shaft = this.data.levels[0].rooms.find(r => r.name === 'ELEVATOR').shape
    const names = all.map(r => plain(r.name)), pick = $('goal')
    this.data.levels.forEach((l, n) => {
      const g = document.createElement('optgroup')
      g.label = n ? 'Upstairs' : 'Ground floor'
      l.rooms.filter(r => r.counts && this.base.has(r.id)).map(r => [plain(r.name), r]).sort((a, b) => a[0].localeCompare(b[0], 'en', { numeric: true })).forEach(([name, r]) => {
        const o = document.createElement('option')
        o.value = r.id
        o.textContent = names.filter(x => x === name).length > 1 ? `${name} (${r.id})` : name
        g.append(o)
      })
      pick.append(g)
    })
    pick.value = this.data.levels[1].rooms.find(r => r.name === 'GEN. DENT. DTR #4').id
    pick.onchange = () => { this.restart(); pick.blur() }
    $('again').onclick = () => this.restart()
    $('auto').onclick = () => this.pilot(!this.auto)
    $('eyes').onclick = () => this.sit(!this.seated)
    $('ride-on').onclick = () => this.fix(true)
    $('ride-off').onclick = () => this.fix(false)
    const dot = new THREE.CircleGeometry(0.11, 20).rotateX(-Math.PI / 2)
    this.dots = new THREE.InstancedMesh(dot, new THREE.MeshBasicMaterial({ color: COLOUR.field }), DOTS)
    this.dots.frustumCulled = false
    this.flag = new THREE.Mesh(new THREE.CylinderGeometry(0.5, 0.5, 0.03, 40), new THREE.MeshBasicMaterial({ color: COLOUR.reach }))
    this.gate = new THREE.Mesh(new THREE.BoxGeometry(1.0, 1.1, 0.08), new THREE.MeshLambertMaterial({ color: COLOUR.lost }))
    this.root.add(this.dots, this.flag, this.gate)
    this.gate.position.copy(flat(-16.6, 27.66, 0.55))
  }

  async enter(scene) {
    this.scene = scene
    this.ui.busy('Starting the physics engine')
    this.ways ??= await Promise.all([0, 1].map(async n => new Wayfinder(await farMap('wheelchair', true, n), this.data.levels[n].origin)))
    this.boxes ??= await Promise.all([1, 2].map(n => fetch(`data/physics-${n}.json`).then(r => r.json())))
    this.routes ??= await fetch('data/routes.json').then(r => r.json())
    this.building.levels.forEach(l => { l.group.position.set(0, 0, 0); this.signs(l) })
    await this.building.show('wheelchair', true)
    this.building.wave.now.value = 1.2
    this.building.wave.bad.value = 1
    this.building.wave.tint.value = 0
    this.building.mark(r => r.counts && this.base.has(r.id) && !this.reach.has(r.id) ? 1 : r.counts ? 4 : 0)
    this.root.add(this.building.group, this.driver.chair.group)
    scene.add(this.root)
    Object.assign(this.driver, { on: true, back: 3.5, high: 2.9, reach: 1.9 })
    this.camera.clearViewOffset()
    Object.assign(this.camera, { fov: 52, near: 0.1 })
    this.camera.updateProjectionMatrix()
    this.ui.busy()
    this.restart()
  }

  leave(scene) { this.trip = null; this.driver.on = false; this.sit(false); this.building.levels.forEach(l => { l.plates.visible = false }); scene.remove(this.root); $('sign').hidden = $('note').hidden = true }

  // Name plates over the doors, like a real hospital.
  signs(level) {
    if (level.plates) return void (level.plates.visible = true)
    const W = 256, H = 48, COLS = 8, list = []
    for (const d of level.data.doors) {
      const step = side => d.along === 'x' ? [d.at[0], d.at[1] + side * 0.7] : [d.at[0] + side * 0.7, d.at[1]]
      const sides = [-1, 1].map(s => level.data.rooms.find(r => inside(step(s), r.shape)))
      const room = sides.find(r => r?.counts) ?? sides.find(Boolean)
      if (room) list.push([d, plain(room.name)])
    }
    const c = document.createElement('canvas'), rows = Math.ceil(list.length / COLS)
    ;[c.width, c.height] = [W * COLS, H * rows]
    const pen = c.getContext('2d'), at = [], uv = [], index = []
    Object.assign(pen, { textAlign: 'center', textBaseline: 'middle' })
    list.forEach(([d, name], k) => {
      const col = k % COLS, row = Math.floor(k / COLS)
      pen.fillStyle = '#0a47b3'
      pen.fillRect(col * W, row * H, W, H)
      pen.fillStyle = '#fff'
      pen.font = '700 25px Hyperlegible, sans-serif'
      pen.fillText(name, (col + 0.5) * W, (row + 0.54) * H, W - 16)
      const half = 0.62, tall = 0.23, [x, y] = d.at
      const corner = (s, up) => d.along === 'x' ? flat(x + s * half, y, SIGN_UP + up) : flat(x, y + s * half, SIGN_UP + up)
      for (const face of [1, -1]) {
        const base = at.length / 3, flip = d.along === 'x' ? face : -face, front = [base, base + 1, base + 2, base, base + 2, base + 3]
        for (const [s, up] of [[-1, 0], [1, 0], [1, tall], [-1, tall]]) {
          const p = corner(s * flip, up)
          p[d.along === 'x' ? 'z' : 'x'] += face * 0.05
          at.push(p.x, p.y, p.z)
          uv.push((col + (s + 1) / 2) / COLS, 1 - (row + (up ? 0 : 1)) / rows)
        }
        index.push(...front)
      }
    })
    const g = new THREE.BufferGeometry(), map = new THREE.CanvasTexture(c)
    map.colorSpace = THREE.SRGBColorSpace
    map.anisotropy = 8
    g.setAttribute('position', new THREE.Float32BufferAttribute(at, 3))
    g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2))
    g.setIndex(index)
    const paint = new THREE.MeshBasicMaterial({ map, side: THREE.FrontSide })
    // A plate right in front of the camera would only block the view.
    paint.onBeforeCompile = shader => {
      shader.fragmentShader = shader.fragmentShader.replace('#include <map_fragment>', `if (1.0 / gl_FragCoord.w < ${SIGN_NEAR.toFixed(1)}) discard;\n#include <map_fragment>`)
    }
    level.plates = new THREE.Mesh(g, paint)
    level.group.add(level.plates)
  }

  restart() {
    const id = $('goal').value
    this.goalLevel = this.data.levels.findIndex(l => l.rooms.some(r => r.id === id))
    this.goal = this.data.levels[this.goalLevel].rooms.find(r => r.id === id)
    this.pilot(false)
    this.finished = this.riding = false
    $('note').hidden = true
    const [x, y] = this.data.entrance
    this.go(0, x - 0.5, y, Math.PI)
    this.words()
  }

  go(level, x, y, yaw) {
    this.level = level
    this.building.levels.forEach(l => { l.group.visible = l.n === level })
    this.world = this.worlds[level] ??= new World(fromSheets(this.boxes[level]))
    this.world.place(x, y, yaw)
    Object.assign(this.driver, { speed: 0, turn: 0, stuck: 0 })
    this.driver.pose = this.world.pose
    this.driver.follow(0, this.world.pose, true)
    this.steerTo()
    if (this.auto) this.pilot(true)
  }

  steerTo() {
    const way = this.way = this.ways[this.level], here = this.level === this.goalLevel
    const spot = here ? way.middle(this.goal.shape) : way.middle(this.shaft)
    this.open = spot !== null
    if (this.open) way.aim(spot)
    this.target = this.open ? way.spot(spot) : null
    this.flag.visible = this.open && here
    if (this.target) this.flag.position.copy(flat(...this.target, 0.03))
    this.trail = 0
  }

  pilot(on) {
    if (on && this.finished) this.restart()
    this.auto = on
    if (on) { // the planned route starts at the front door, or in the lift upstairs
      const route = this.routes[this.level][this.level === this.goalLevel ? this.goal.id : 'LIFT']
      this.follower = route && new Follower(route, AUTO)
      if (!route) return this.pilot(false)
      const [x, y, face] = route[0], { axle, yaw } = this.world.pose
      if (Math.hypot(axle[0] - x, axle[1] - y) > 0.3 || Math.abs(wrap(face - yaw)) > 0.2) { this.world.place(x, y, face); this.driver.pose = this.world.pose; this.driver.follow(0, this.world.pose, true) }
    }
    $('auto').textContent = on ? 'Let me drive' : 'Drive for me'
  }

  sit(on) {
    this.seated = on
    this.driver.sit(on)
    this.building.levels.forEach(l => { l.walls.scale.y = on ? 2 : 1; if (l.plates) l.plates.position.y = on ? 0.55 : 0 })
    this.camera.near = on ? 0.05 : 0.1
    this.camera.updateProjectionMatrix()
    $('eyes').textContent = on ? 'Look from behind' : 'Sit in the chair'
  }

  fix(works) {
    this.lift = works
    $('ride-on').setAttribute('aria-pressed', works)
    $('ride-off').setAttribute('aria-pressed', !works)
    this.finished = false
    $('note').hidden = true
    this.words()
  }

  words() {
    const name = plain(this.goal.name), up = this.goalLevel === 1
    $('title').textContent = up && !this.lift ? 'Your room is upstairs. The lift is out of order.' : 'Find your room'
    $('sub').textContent = up ? `${name} is on the upper floor. Follow the blue dots.` : `${name} is on this floor. Follow the blue dots.`
    this.gate.visible = !this.lift && this.level === 0
  }

  tick(dt) {
    if (!this.world || this.riding) return
    const { axle } = this.driver.pose, path = this.open ? this.way.path(...axle) : []
    const [f, t] = this.driver.wish
    if ((f || t) && this.auto) this.pilot(false)
    const order = this.finished ? { speed: 0, turn: 0 } : this.auto ? this.follower.steer(this.driver.pose, dt) : { speed: f * (f > 0 ? FAST : PACE), turn: t * SPIN * 1.25 }
    const pose = this.driver.step(this.world, dt, order)
    this.driver.follow(dt, pose)
    this.gate.visible = !this.lift && this.level === 0
    this.points(path, dt)
    this.point(path, pose)
    if (this.finished) return
    if (this.level === this.goalLevel) {
      if (inside([pose.x, pose.y], this.goal.shape) && inside(pose.axle, this.goal.shape)) this.arrive()
    } else if (!this.lift && Math.hypot(pose.x + 16.6, pose.y - 28.6) < 1.3) this.shut()
    else if (this.lift && inside(pose.axle, this.shaft) && inside([pose.x, pose.y], this.shaft)) this.ride()
  }

  points(path, dt) {
    this.trail = (this.trail + dt * 0.9) % 0.6
    const m = new THREE.Matrix4()
    for (let k = 0; k < DOTS; k++) {
      const p = path[Math.round((k * 0.6 + 0.9 + this.trail) * 10 / 1.1)]
      m.makeTranslation(...(p ? flat(...p, 0.03) : new THREE.Vector3(0, -9, 0)).toArray())
      this.dots.setMatrixAt(k, m)
    }
    this.dots.instanceMatrix.needsUpdate = true
  }

  point(path, pose) {
    $('sign').hidden = !!this.finished
    if (!path.length) return
    const [x, y] = path[Math.min(path.length - 1, 22)], turn = wrap(Math.atan2(y - pose.y, x - pose.x) - pose.yaw), metres = Math.round(path.length * 0.11)
    $('arrow').style.rotate = `${-turn * 180 / Math.PI}deg`
    $('sign-to').textContent = this.level === this.goalLevel ? plain(this.goal.name) : 'Lift'
    $('sign-far').textContent = this.level === this.goalLevel ? `${metres} m` : `${metres} m, then ${plain(this.goal.name)}`
  }

  async ride() {
    const trip = this.trip = {}
    this.riding = true
    $('fade').classList.add('on')
    await new Promise(r => setTimeout(r, 700))
    $('fade').classList.remove('on')
    this.riding = false
    if (this.trip !== trip) return
    this.go(1 - this.level, -16.58, 26.66, Math.PI / 2)
    this.words()
  }

  arrive() {
    this.finished = true
    this.pilot(false)
    this.ui.note('You made it', `You are in ${lower(plain(this.goal.name))}. Now try it with the lift out of order.`, false, [['Try without the lift', () => { this.fix(false); this.restart() }]])
  }

  shut() {
    this.finished = true
    this.pilot(false)
    this.ui.note('This is as far as you can go', 'The lift is out of order, and the only other way up is stairs. There are 84 rooms above you, including all 10 dental treatment rooms.', true, [['Fix the lift', () => { this.fix(true); this.pilot(true) }]])
  }
}
const lower = s => s[0].toLowerCase() + s.slice(1)
