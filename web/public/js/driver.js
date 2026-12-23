// Hands on the wheels: keys, touch pad or autopilot, the camera behind the chair, and the moment it gets stuck.
import * as THREE from 'three'
import { makeChair, WHEEL_R } from './chair.js'
import { flat } from './stage.js'

const KEYS = { ArrowUp: [1, 0], KeyW: [1, 0], ArrowDown: [-1, 0], KeyS: [-1, 0], ArrowLeft: [0, 1], KeyA: [0, 1], ArrowRight: [0, -1], KeyD: [0, -1] }
const $ = id => document.getElementById(id)

export class Driver {
  constructor(camera, sun) {
    Object.assign(this, { camera, sun, held: new Set(), pad: [0, 0], seated: false, look: new THREE.Vector3(), stuck: 0, quiet: 0 })
    addEventListener('keydown', e => { if (KEYS[e.code] && this.on && !/SELECT|INPUT/.test(e.target.tagName)) { e.preventDefault(); this.held.add(e.code) } })
    addEventListener('keyup', e => this.held.delete(e.code))
    addEventListener('blur', () => this.held.clear())
    const pad = $('pad'), knob = pad.firstElementChild
    const move = e => {
      const b = pad.getBoundingClientRect(), x = (e.clientX - b.left) / b.width * 2 - 1, y = (e.clientY - b.top) / b.height * 2 - 1, r = Math.max(1, Math.hypot(x, y))
      this.pad = [-y / r, -x / r]
      knob.style.translate = `${x / r * 40}px ${y / r * 40}px`
    }
    const drop = () => { this.pad = [0, 0]; knob.style.translate = '' }
    pad.addEventListener('pointerdown', e => { pad.setPointerCapture(e.pointerId); move(e) })
    pad.addEventListener('pointermove', e => { if (pad.hasPointerCapture(e.pointerId)) move(e) })
    for (const k of ['pointerup', 'pointercancel']) pad.addEventListener(k, drop)
  }

  async build() { this.chair = await makeChair() }

  get wish() {
    const sum = [...this.held].reduce(([a, b], k) => [a + KEYS[k][0], b + KEYS[k][1]], [...this.pad])
    return sum.map(v => Math.max(-1, Math.min(1, v)))
  }

  // Move the world on and put the chair where physics says it is.
  step(world, dt, { speed, turn }) {
    this.speed = (this.speed ?? 0) + (speed - (this.speed ?? 0)) * Math.min(1, dt * 7)
    this.turn = (this.turn ?? 0) + (turn - (this.turn ?? 0)) * Math.min(1, dt * 9)
    const was = world.pose
    world.run(Math.min(dt, 0.05), this.speed, this.turn)
    const now = this.pose = world.pose, went = Math.hypot(now.x - was.x, now.y - was.y) / Math.max(dt, 1e-3)
    // Pushing for a while without getting anywhere, even if the wheels rock back and forth.
    if (Math.abs(speed) < 0.2 || !this.anchor || Math.hypot(now.x - this.anchor[0], now.y - this.anchor[1]) > 0.1) { this.anchor = [now.x, now.y]; this.stuck = 0 } else this.stuck += dt
    this.draw(now)
    const { mixer, actions } = this.chair, moving = went > 0.12
    if (moving !== this.moving) {
      const [a, b] = moving ? ['wheelchair-move-forward', 'wheelchair-sit'] : ['wheelchair-sit', 'wheelchair-move-forward']
      actions[a].reset().fadeIn(0.25).play()
      actions[b].fadeOut(0.25)
      this.moving = moving
    }
    mixer.update(dt * (moving ? Math.max(0.6, went) : 1))
    return now
  }

  draw({ x, y, z, quat, left, right }) {
    const { group, wheels } = this.chair
    group.position.copy(flat(x, y, z))
    group.quaternion.set(...quat)
    wheels.left.rotation.z = -left
    wheels.right.rotation.z = -right
  }

  follow(dt, { x, y, yaw }, hard = false) {
    const ahead = flat(Math.cos(yaw), Math.sin(yaw)), here = flat(x, y), k = hard ? 1 : 1 - Math.exp(-dt * 4.5)
    const eye = this.seated ? here.clone().addScaledVector(ahead, 0.02).setY(1.22) : here.clone().addScaledVector(ahead, -this.back).setY(this.high)
    const look = this.seated ? here.clone().addScaledVector(ahead, 3).setY(0.95) : here.clone().addScaledVector(ahead, this.reach).setY(0.45)
    if (this.peek) this.camera.position.lerp(this.peek, 1 - Math.exp(-dt * 1.6))
    else this.camera.position.lerp(eye, this.seated ? Math.min(1, k * 4) : k)
    if (!this.peek) this.look.lerp(look, this.seated ? Math.min(1, k * 3) : Math.min(1, k * 1.5))
    this.camera.lookAt(this.look)
    this.sun.position.copy(here).add(new THREE.Vector3(-9, 20, 7))
    this.sun.target.position.copy(here)
  }

  // A closer look at what stopped the chair: cut to it, then ease in.
  cut(eye, look) {
    this.peek = eye
    this.look.copy(look)
    this.camera.position.lerpVectors(look, eye, 1.4)
  }

  sit(on) { this.seated = on; this.chair.rider.visible = !on }
}
