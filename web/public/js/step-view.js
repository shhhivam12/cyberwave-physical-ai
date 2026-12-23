// A small practice you can rearrange: raise the step, widen the door, move the bench, then try the chair again.
import * as THREE from 'three'
import { COLOUR, flat, fit, person } from './stage.js'
import { World, Follower, fromPieces, wrap, PACE, SPIN } from './physics.js'
import { inside } from './wayfinder.js'

const $ = id => document.getElementById(id)
const FEEL = { 0: 'Level floor.', 10: 'About a pencil’s thickness.', 13: 'The highest edge US access rules allow, and it still has to be sloped.', 20: 'About the width of a finger.', 25: 'About the width of a thumb.', 50: 'About the height of a matchbox on its end.', 100: 'A low kerb.' }
const SEAT = 0.3
const CLOSE = { step: [[11.5, 6.75, 0.95], [10.15, 4.7, 0.3]], door: [[7.2, 6.9, 1.2], [6.2, 4.6, 0.45]], bench: [[9.5, 2.7, 1.7], [7.2, 1.7, 0.35]] }
const PAINT = { wall: COLOUR.wall, step: COLOUR.lost, ramp: COLOUR.reach }

export class StepView {
  constructor(data, camera, sun, driver, ui) {
    Object.assign(this, { data, camera, sun, driver, ui, step: 25, mixers: [], tries: 0 })
    this.root = new THREE.Group()
    const [w, h] = data.size, tile = document.createElement('canvas')
    tile.width = tile.height = 128
    const pen = tile.getContext('2d')
    pen.fillStyle = '#eaf0fc'; pen.fillRect(0, 0, 128, 128); pen.strokeStyle = '#c3d3f3'; pen.lineWidth = 3; pen.strokeRect(0, 0, 128, 128)
    const map = new THREE.CanvasTexture(tile)
    map.colorSpace = THREE.SRGBColorSpace
    map.wrapS = map.wrapT = THREE.RepeatWrapping
    map.repeat.set(w / 0.6, h / 0.6)
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(w, h).rotateX(-Math.PI / 2), new THREE.MeshLambertMaterial({ map }))
    floor.position.copy(flat(w / 2, h / 2))
    floor.receiveShadow = true
    const plate = new THREE.Mesh(new THREE.BoxGeometry(w + 0.12, 0.35, h + 0.12), new THREE.MeshLambertMaterial({ color: 0xd5e2fb }))
    plate.position.copy(flat(w / 2, h / 2, -0.18))
    this.flag = new THREE.Mesh(new THREE.CylinderGeometry(0.38, 0.38, 0.02, 40), new THREE.MeshLambertMaterial({ color: COLOUR.reach }))
    this.solid = new THREE.Group()
    this.root.add(floor, plate, this.solid, this.flag)
    $('steps').replaceChildren(...data.steps.map(mm => {
      const b = document.createElement('button')
      b.textContent = mm ? `${mm} mm` : 'None'
      b.onclick = () => { this.step = mm; this.rebuild() }
      return b
    }))
    for (const id of ['ramp', 'door', 'bench']) $(id).onchange = () => this.rebuild()
    const cost = data.costs
    $('ramp-cost').textContent = `$${cost.ramp_sill}`
    $('door-cost').textContent = `$${cost.widen_door}`
    $('bench-cost').textContent = 'free'
    $('room').replaceChildren(...Object.keys(data.destinations).filter(n => n !== 'Reception').map(n => new Option(n, n)))
    $('room').value = 'Pharmacy'
    $('room').onchange = () => { this.restart(); $('room').blur() }
    $('step-auto').onclick = () => this.pilot(!this.auto)
    $('step-again').onclick = () => this.restart()
  }

  get key() { return `${this.step}-${+(this.step > 13 && $('ramp').checked)}-${+$('door').checked}-${+$('bench').checked}` }
  get version() { return this.data.versions[this.key] }

  async furnish() {
    if (this.dressed) return
    this.dressed = true
    const add = async (...a) => this.root.add(await fit(...a))
    await Promise.all([
      add('computerScreen', 3.8, 0.45, 0.9, [0.45, 0.12, 0.36], 2), add('chairDesk', 4.2, 0.0, 0, [0.5, 0.5, 0.9]).catch(() => {}),
      add('pottedPlant', 0.4, 4.4, 0, [0.5, 0.5, 1.1]), add('plantSmall1', 4.8, 0.45, 0.9, [0.2, 0.2, 0.3]), add('plantSmall1', 0.8, 7.25, 0.75, [0.16, 0.16, 0.26]),
      add('toilet', 6.95, 7.55, 0, [0.45, 0.65, 0.8]), add('bathroomSink', 5.0, 7.8, 0.45, [0.5, 0.35, 0.5]),
      add('computerScreen', 9.4, 7.5, 1.0, [0.4, 0.12, 0.32]), add('plantSmall1', 11.1, 7.5, 1.0, [0.2, 0.2, 0.32]),
      add('kitchenCabinet', 11.62, 2.6, 0, [0.6, 0.55, 0.9], 1), add('kitchenSink', 11.62, 1.2, 0, [0.6, 0.55, 0.9], 1), add('televisionModern', 2.2, 7.9, 1.0, [0.8, 0.06, 0.5]),
    ])
    for (const [name, clip, x, y, turn, up = 0] of [['character-female-c', 'idle', 10.2, 7.86, 0, 0], ['character-male-d', 'idle', 4.2, 0.12, Math.PI, 0], ['character-female-d', 'idle', 0.35, 6.55, Math.PI / 2, 0]]) {
      const p = await person(name, clip, 1.45)
      p.object.position.copy(flat(x, y, up))
      p.object.rotation.y = turn
      this.root.add(p.object)
      this.mixers.push(p.mixer)
    }
    this.waiting = await Promise.all(['character-female-f', 'character-male-f'].map(n => person(n, 'sit', 1.45)))
    this.waiting.forEach(p => { this.root.add(p.object); this.mixers.push(p.mixer) })
  }

  async enter(scene) {
    this.ui.busy('Setting up the small practice')
    await this.furnish()
    this.root.add(this.driver.chair.group)
    scene.add(this.root)
    Object.assign(this.driver, { on: true, back: 3.3, high: 3.1, reach: 1.2 })
    this.camera.clearViewOffset()
    Object.assign(this.camera, { fov: 46, near: 0.1 })
    this.camera.updateProjectionMatrix()
    this.ui.busy()
    this.rebuild()
  }

  leave(scene) { Object.assign(this.driver, { on: false, peek: null }); scene.remove(this.root); $('note').hidden = $('sign').hidden = true }

  async rebuild() {
    const build = this.build = {}, { pieces } = this.version, parts = []
    for (const p of pieces) {
      const [w, d, h] = p.size.map(v => v * 2), [x, y, z] = p.pos, low = p.kind === 'wall' ? 1.2 : h
      if (PAINT[p.kind]) {
        const m = new THREE.Mesh(new THREE.BoxGeometry(w, low, d), [0, 1, 2, 3, 4, 5].map(f => new THREE.MeshLambertMaterial({ color: p.kind === 'wall' && f === 2 ? COLOUR.cap : PAINT[p.kind] })))
        m.position.copy(flat(x, y, z))
        m.quaternion.set(p.quat[1], p.quat[3], -p.quat[2], p.quat[0])
        m.castShadow = m.receiveShadow = true
        parts.push(m)
      } else parts.push(...await Promise.all(p.kind === 'waiting_bench' ? [-1, 1].map(s => w > d ? fit('benchCushion', x + s * w / 4, y, 0, [w / 2, d, h * 1.9], 2) : fit('benchCushion', x, y + s * d / 4, 0, [w, d / 2, h * 1.9], 3)) : [fit(p.kind === 'pharmacy_counter' ? 'kitchenBar' : 'desk', x, y, 0, [w, d, h]).catch(() => fit('desk', x, y, 0, [w, d, h]))]))
      if (p.kind === 'waiting_bench') this.waiting.forEach((q, k) => {
        const s = (k ? 0.45 : -0.45)
        q.object.position.copy(w > d ? flat(x + s, y + 0.06, SEAT) : flat(x - 0.06, y + s, SEAT))
        q.object.rotation.y = w > d ? Math.PI : -Math.PI / 2
      })
    }
    if (build !== this.build) return
    this.solid.clear()
    this.solid.add(...parts)
    this.world?.free()
    this.world = new World(fromPieces(pieces))
    ;[...$('steps').children].forEach((b, k) => b.setAttribute('aria-pressed', this.data.steps[k] === this.step))
    $('ramp').disabled = this.step <= 13
    this.restart()
  }

  restart() {
    this.name = $('room').value
    this.pilot(false)
    this.finished = false
    $('note').hidden = true
    const [x, y] = this.data.start
    this.world.place(x, y, 0)
    Object.assign(this.driver, { speed: 0, turn: 0, stuck: 0, peek: null })
    this.driver.pose = this.world.pose
    this.driver.follow(0, this.world.pose, true)
    this.flag.position.copy(flat(...this.data.destinations[this.name], 0.012))
    const routes = Object.values(this.version.routes), open = routes.filter(Boolean).length
    $('title').textContent = `${open} of ${routes.length} rooms open`
    $('sub').textContent = this.step ? `The step into the pharmacy is ${this.step} mm high. ${FEEL[this.step]}` : 'The way into the pharmacy is level.'
  }

  pilot(on) {
    if (on && this.finished) this.restart()
    this.auto = on
    // Where the map says no, take the way that would be right in the fixed clinic, and let physics decide.
    this.follower = on ? new Follower(this.version.routes[this.name] ?? this.data.versions['0-0-1-1'].routes[this.name]) : null
    if (on) { this.world.place(...this.data.start, 0); this.finished = false; $('note').hidden = true }
    $('step-auto').textContent = on ? 'Let me drive' : 'Drive for me'
  }

  tick(dt) {
    if (!this.world) return
    this.mixers.forEach(m => m.update(dt))
    const [f, t] = this.driver.wish
    if ((f || t) && this.auto) this.pilot(false)
    const order = this.finished ? { speed: 0, turn: 0 } : this.auto ? this.follower.steer(this.driver.pose ?? this.world.pose, dt) : { speed: f * PACE, turn: t * SPIN * 1.2 }
    const pose = this.driver.step(this.world, dt, order), goal = this.data.destinations[this.name]
    this.driver.follow(dt, pose)
    if (this.finished) return
    if (Math.hypot(pose.x - goal[0], pose.y - goal[1]) < 0.6 || order.done) return this.end(true)
    if (this.driver.stuck > 1.1) { const what = this.touching(pose); if (what) this.end(false, what) }
  }

  // What is the chair pressed against?
  touching({ x, y, yaw }) {
    const nose = [x + 0.4 * Math.cos(yaw), y + 0.4 * Math.sin(yaw)], near = ([px, py], r) => Math.hypot(nose[0] - px, nose[1] - py) < r
    if (near([10.2, 4.9], 0.75) && this.step > 13 && !$('ramp').checked) return ['step', `Stopped by a ${this.step} mm step`, `${FEEL[this.step]} Someone on foot might not even notice it. The chair’s small front wheels cannot climb it.`]
    if (near([6.2, 5], 0.9) && !$('door').checked) return ['door', 'Too narrow by 4 centimetres', 'The toilet door is 62 cm wide. The chair is 66.']
    if (near([7.7, 1.6], 0.9) && !$('bench').checked) return ['bench', 'The waiting bench is in the way', 'Moving it costs nothing.']
    return null
  }

  end(won, what) {
    this.finished = true
    this.pilotOff()
    const fixes = { step: ['Add a ramp', 'ramp'], door: ['Widen the door', 'door'], bench: ['Move the bench', 'bench'] }
    if (won) return this.ui.note('You made it', `You reached the ${this.name.toLowerCase()}.`, false, [])
    const [label, id] = fixes[what[0]]
    this.driver.cut(...CLOSE[what[0]].map(p => flat(...p)))
    this.ui.note(what[1], what[2], true, [[label, async () => { $(id).checked = true; await this.rebuild(); this.pilot(true) }], ['Try again', () => this.restart()]])
  }

  pilotOff() { this.auto = false; this.follower = null; $('step-auto').textContent = 'Drive for me' }
}
