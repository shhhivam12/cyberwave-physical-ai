// The whole clinic, both floors pulled apart, with one visitor's reach spreading from the front door.
import * as THREE from 'three'
import { OrbitControls } from '../vendor/OrbitControls.js'
import { COLOUR, flat, model } from './stage.js'
import { inside } from './wayfinder.js'
import { plain } from './names.js'
import { Swarm } from './swarm.js'

const GAP = 27, SECONDS = 4.2
const $ = id => document.getElementById(id)
const still = matchMedia('(prefers-reduced-motion:reduce)').matches

export class BuildingView {
  constructor(building, camera, canvas, sun) {
    Object.assign(this, { building, camera, sun, data: building.data, who: 'wheelchair', lift: true, blocked: null, clock: 0 })
    this.base = new Set(this.data.visitors.walking.lift)
    this.root = new THREE.Group()
    const [mx, my] = building.middle
    this.offset = flat(-mx, -my)
    this.root.position.copy(this.offset)
    this.column = this.shaft('ELEVATOR', 1)
    this.stairs = this.data.levels[0].rooms.filter(r => r.name === 'STAIR').map(r => this.shaft(r, 0.45))
    this.cab = new THREE.Mesh(new THREE.BoxGeometry(1.9, 2.2, 1.6), new THREE.MeshLambertMaterial({ color: 0xffffff }))
    this.cab.position.copy(this.column.position)
    this.barrier = new THREE.Mesh(new THREE.BoxGeometry(1.5, 2.4, 0.5), new THREE.MeshLambertMaterial({ color: COLOUR.lost }))
    this.barrier.visible = false
    this.root.add(this.cab, this.barrier)
    this.orbit = new OrbitControls(camera, canvas)
    Object.assign(this.orbit, { enableDamping: true, maxPolarAngle: 1.35, minDistance: 25, maxDistance: 420, autoRotate: !still, autoRotateSpeed: 0.35 })
    this.orbit.addEventListener('start', () => { this.orbit.autoRotate = false })
    this.ray = new THREE.Raycaster()
    this.listen(canvas)
    this.buttons()
    this.labels()
  }

  shaft(room, opacity) {
    const r = typeof room === 'string' ? this.data.levels[0].rooms.find(q => q.name === room) : room
    const xs = r.shape.map(p => p[0]), ys = r.shape.map(p => p[1]), w = Math.max(...xs) - Math.min(...xs), d = Math.max(...ys) - Math.min(...ys)
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, GAP - 0.4, d), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.3 * opacity, depthWrite: false }))
    mesh.position.copy(flat(Math.min(...xs) + w / 2, Math.min(...ys) + d / 2, GAP / 2))
    this.root.add(mesh)
    return mesh
  }

  enter(scene) {
    const { levels, group } = this.building
    this.root.add(group)
    levels.forEach(l => { l.group.visible = true; l.group.position.set(0, l.n * GAP, 0); l.walls.scale.y = 1 })
    scene.add(this.root)
    this.orbit.enabled = true
    Object.assign(this.camera, { fov: 26, near: 12 })
    this.frame()
    this.sun.position.set(-60, 130, 70)
    this.sun.target.position.set(0, 10, 0)
    this.building.wave.tint.value = 1
    this.choose(this.who)
  }

  leave(scene) { scene.remove(this.root); this.orbit.enabled = false; this.camera.clearViewOffset() }

  frame() {
    const wide = innerWidth > 820
    this.orbit.target.set(0, wide ? 10 : 12, 0)
    this.camera.position.set(80, wide ? 88 : 120, 96).multiplyScalar(wide ? Math.max(0.98, 1.5 / this.camera.aspect) : 2.2)
    this.resize()
  }

  resize() {
    const wide = innerWidth > 820
    this.camera.setViewOffset(innerWidth, innerHeight, wide ? -innerWidth * 0.13 : 0, wide ? innerHeight * 0.03 : -innerHeight * 0.12, innerWidth, innerHeight)
  }

  async choose(who = this.who, lift = this.lift, blocked = null) {
    Object.assign(this, { who, lift, blocked })
    this.swarm?.stop()
    const visitor = this.data.visitors[who], got = new Set(visitor[lift ? 'lift' : 'no_lift'].filter(k => this.base.has(k)))
    if (blocked) blocked.lost.forEach(k => got.delete(k))
    this.got = got
    await this.building.show(who, lift)
    this.repaint()
    const { wave } = this.building
    wave.now.value = still || blocked ? 1.2 : 0
    wave.bad.value = still || blocked ? 1 : 0
    this.column.material.color.set(lift ? 0xffffff : COLOUR.lost)
    this.column.material.opacity = lift ? 0.3 : 0.75
    this.barrier.visible = !!blocked
    if (blocked) {
      this.barrier.position.copy(flat(...blocked.at, blocked.level * GAP + 1.2))
      this.barrier.rotation.y = blocked.along === 'x' ? 0 : Math.PI / 2
    }
    this.words()
  }

  repaint() {
    this.building.mark((r, n) => r === this.over ? 2 : !r.counts ? 0 : !this.base.has(r.id) ? 3 : this.got.has(r.id) ? 0 : 1)
  }

  words() {
    const n = this.got.size, all = this.base.size, v = this.data.visitors[this.who], walks = this.who === 'walking' || this.who === 'robot_dog'
    const lost = v.lift.filter(k => this.base.has(k)).length - n
    const teeth = this.data.levels[1].rooms.filter(r => /DTR #/.test(r.name))
    let title, sub
    if (this.blocked) {
      const names = this.data.levels.flatMap(l => l.rooms).filter(r => this.blocked.lost.includes(r.id)).map(r => plain(r.name))
      title = lost ? `Block this door and ${lost} ${lost === 1 ? 'room is' : 'rooms are'} lost` : 'Block this door and nothing is lost'
      sub = lost ? `Out of reach in a wheelchair: ${list(names)}.` : `There is another way round. ${this.data.proof.spare_doors} of the ${this.data.proof.doors} doors here are like this.`
    } else if (this.who === 'stretcher') {
      title = `A stretcher reaches ${n} of ${all} rooms`
      sub = 'At two metres long it does not fit in the lift, so nobody upstairs can be carried down lying flat that way.'
    } else if (walks) {
      title = `${this.who === 'walking' ? 'On foot' : 'On four legs'}, you can reach all ${all} rooms`
      sub = this.lift ? 'Now choose the wheelchair and turn the lift off.' : 'With the lift out of order, nothing changes. There are three staircases.'
    } else if (this.lift) {
      title = { wheelchair: `In a wheelchair, you can reach ${n} of ${all} rooms`, pushchair: `With a pushchair, you can reach ${n} of ${all} rooms`, robot: `A delivery robot can reach ${n} of ${all} rooms` }[this.who]
      sub = { wheelchair: 'This is a real clinic, read from its 3D building model. With the lift running, almost everything is open. Now turn it off.', pushchair: 'Almost the same as a wheelchair. Buildings that work for one work for the other.', robot: 'It rolls, so it needs what a wheelchair needs. A building ready for one is ready for the other.' }[this.who]
    } else {
      title = `One lift stops and ${lost} rooms are gone`
      sub = `All ${teeth.length} dental treatment rooms are upstairs. People who can climb stairs lose nothing.`
    }
    $('title').textContent = title
    $('sub').textContent = sub
    $('lift-on').setAttribute('aria-pressed', this.lift)
    $('lift-off').setAttribute('aria-pressed', !this.lift)
    const tap = matchMedia('(hover:none)').matches ? 'Tap' : 'Click'
    $('door-hint').textContent = this.blocked ? `${tap} it again to open it.` : this.who === 'wheelchair' && this.lift ? `${tap} any door to block it.` : ''
    for (const b of $('visitors').children) {
      b.setAttribute('aria-pressed', b.dataset.who === this.who)
      b.querySelector('span').textContent = `${this.data.visitors[b.dataset.who][this.lift ? 'lift' : 'no_lift'].filter(k => this.base.has(k)).length} of ${all} rooms`
    }
    this.tags.lift.textContent = this.lift ? 'The only lift' : 'Lift out of order'
    this.tags.lift.className = this.lift ? '' : 'lost'
    this.tags.teeth.className = teeth.some(r => this.got.has(r.id)) ? '' : 'lost'
  }

  buttons() {
    $('visitors').replaceChildren(...Object.entries(this.data.visitors).map(([who, v]) => {
      const b = document.createElement('button')
      b.dataset.who = who
      b.innerHTML = `<svg viewBox="0 0 48 48" aria-hidden="true"><use href="#i-${who}"/></svg><b></b><span></span>`
      b.querySelector('b').textContent = v.label
      b.onclick = () => this.choose(who)
      return b
    }))
    $('lift-on').onclick = () => this.choose(this.who, true)
    $('lift-off').onclick = () => this.choose(this.who, false)
    $('send').onclick = () => this.send().catch(() => { $('sub').textContent = 'The routes did not load. Try again.' })
  }

  // All the tested routes at once.
  async send() {
    if (!this.swarm) {
      const r = await fetch('data/routes.json')
      if (!r.ok) throw new Error('routes')
      this.swarm = new Swarm(await r.json(), GAP)
      this.root.add(this.swarm.group)
    }
    await this.choose('wheelchair', true)
    this.building.wave.now.value = 1.2
    this.swarm.start()
    const { trips } = this.data.proof
    $('title').textContent = `${this.swarm.size} trips, all from the front door`
    $('sub').textContent = `These are the routes a simulated wheelchair drove, sped up. It made ${trips.trips.toLocaleString('en')} trips with real physics, and ${trips.arrived} arrived.`
  }

  labels() {
    const [ground, upper] = this.data.levels, middle = rooms => { const p = rooms.flatMap(r => r.shape); return [p.reduce((a, q) => a + q[0], 0) / p.length, p.reduce((a, q) => a + q[1], 0) / p.length] }
    const at = { lift: this.column.position.clone(), door: flat(this.data.entrance[0] + 1.5, this.data.entrance[1], 2), teeth: flat(...middle(upper.rooms.filter(r => /GEN\. DENT\. DTR/.test(r.name))), GAP + 3) }
    this.tags = Object.fromEntries(['lift', 'door', 'teeth', 'tip'].map(k => { const d = document.createElement('div'); $('labels').append(d); return [k, d] }))
    this.tags.door.textContent = 'Front door'
    this.tags.teeth.textContent = 'Dentists'
    this.tags.tip.className = 'tip'
    this.tags.tip.hidden = true
    this.spots = at
  }

  pick(e) {
    const p = new THREE.Vector2(e.clientX / innerWidth * 2 - 1, 1 - e.clientY / innerHeight * 2)
    this.ray.setFromCamera(p, this.camera)
    const hit = this.ray.intersectObjects(this.building.levels.map(l => l.paint))[0]
    if (!hit) return null
    const local = this.root.worldToLocal(hit.point.clone()), level = Math.round(local.y / GAP)
    return { level, x: local.x, y: -local.z }
  }

  listen(canvas) {
    let from = null
    canvas.addEventListener('pointerdown', e => { from = [e.clientX, e.clientY] })
    canvas.addEventListener('pointermove', e => {
      if (!this.orbit.enabled || e.buttons || e.pointerType === 'touch') return
      const spot = this.pick(e), room = spot && this.data.levels[spot.level].rooms.find(r => inside([spot.x, spot.y], r.shape))
      this.tags.tip.hidden = !room
      if (room) {
        this.tags.tip.textContent = plain(room.name) + (!room.counts || this.got.has(room.id) ? '' : this.base.has(room.id) ? ', out of reach' : ', opens only from outside')
        this.tags.tip.style.transform = `translate(${e.clientX + 16}px,${e.clientY + 14}px)`
      }
      if (room !== this.over) { this.over = room; this.repaint() }
      const door = spot && this.doorNear(spot)
      canvas.style.cursor = door ? 'pointer' : 'grab'
    })
    canvas.addEventListener('click', e => {
      if (!this.orbit.enabled || !from || Math.hypot(e.clientX - from[0], e.clientY - from[1]) > 5) return
      const spot = this.pick(e), door = spot && this.doorNear(spot)
      if (door) this.choose(this.who, this.lift, this.blocked?.id === door.id ? null : { ...door, level: spot.level })
    })
  }

  doorNear({ level, x, y }) {
    if (this.who !== 'wheelchair' || !this.lift) return null
    const near = this.data.levels[level].doors.map(d => [Math.hypot(d.at[0] - x, d.at[1] - y), d]).sort((a, b) => a[0] - b[0])[0]
    return near[0] < 1.3 ? near[1] : null
  }

  tick(dt) {
    this.clock += dt
    this.swarm?.tick(dt)
    const { wave } = this.building
    wave.now.value = Math.min(1.2, wave.now.value + dt / SECONDS)
    if (wave.now.value > 0.55) wave.bad.value = Math.min(1, wave.bad.value + dt / 0.7)
    const base = 1.1
    if (this.lift) this.cab.position.y = base + (GAP - 0.2) * (0.5 - 0.5 * Math.cos(Math.min(1, Math.max(0, (this.clock % 12) / 4 - (this.clock % 12 > 6 ? 1.5 : 0))) * Math.PI)) * (this.clock % 12 > 6 ? -1 : 1) + (this.clock % 12 > 6 ? GAP - 0.2 : 0)
    else this.cab.position.y += (base - this.cab.position.y) * Math.min(1, dt * 2)
    this.orbit.update(dt)
    for (const [k, p] of Object.entries(this.spots)) {
      const s = p.clone().add(this.offset).project(this.camera)
      this.tags[k].style.transform = `translate(${(s.x + 1) / 2 * innerWidth}px,${(1 - s.y) / 2 * innerHeight}px) translate(-50%,-50%)`
    }
  }
}

const list = names => { const u = [...new Set(names)]; return u.length < 2 ? u.join('') : `${u.slice(0, -1).join(', ')} and ${u.at(-1)}` }
