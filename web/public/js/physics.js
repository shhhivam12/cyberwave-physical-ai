// Real physics in the page: the official MuJoCo build, with the same chair as the Python trials.
import loadMujoco from '../vendor/mujoco.js'
import { WHEEL_R, CASTER_R, TRACK, AXLE, FRONT } from './chair.js'

const STEP = 0.005, PUSH = 24, RIDER = 75
export const PACE = 0.7, SPIN = 1.2
const NUDGE = 0.25
let mujoco

export async function startEngine(progress) {
  if (mujoco) return
  const reply = await fetch('vendor/mujoco.wasm'), parts = []
  if (!reply.ok) throw new Error('The physics engine did not load')
  let got = 0
  for (const reader = reply.body.getReader(); ;) {
    const { done, value } = await reader.read()
    if (done) break
    parts.push(value)
    progress(got += value.length)
  }
  mujoco = await loadMujoco({ wasmBinary: new Uint8Array(await new Blob(parts).arrayBuffer()) })
}

const box = (pos, size, quat) => `<geom type="box" pos="${pos.join(' ')}" size="${size.join(' ')}" quat="${quat.join(' ')}"/>`
export const fromSheets = list => list.map(([x, y, z, a, b, c, t]) => box([x, y, z], [a, b, c], [Math.cos(t / 2), 0, 0, Math.sin(t / 2)])).join('')
export const fromPieces = list => list.map(p => box(p.pos, p.size, p.quat)).join('')

function chair() {
  const side = (name, y) => `<body name="${name}" pos="${AXLE} ${y} 0"><joint name="${name}" type="hinge" axis="0 1 0" damping="0.5"/>
    <geom type="cylinder" size="${WHEEL_R} 0.02" quat="0.7071068 0.7071068 0 0" mass="3" friction="1.1 0.01 0.001"/></body>`
  const caster = y => `<geom type="sphere" pos="0.28 ${y} ${CASTER_R - WHEEL_R}" size="${CASTER_R}" mass="1" friction="0.02 0.001 0.0001" priority="1"/>`
  return `<body name="chair" pos="0 0 ${WHEEL_R}"><freejoint/>
    <geom type="box" pos="0 0 0.18" size="0.22 0.22 0.03" mass="${RIDER}"/>
    <geom type="box" pos="-0.21 0 0.42" size="0.02 0.22 0.22" mass="4"/>
    <geom type="box" pos="0.24 0 0" size="0.13 0.20 0.04" mass="10"/>
    <geom type="box" pos="-0.05 0 0.02" size="0.24 0.24 0.05" mass="7"/>
    <geom type="box" pos="${FRONT - 0.18} 0 -0.13" size="0.18 0.18 0.06" mass="0.6" friction="0.2 0.005 0.0001"/>
    <geom type="box" pos="${AXLE} 0 0.12" size="0.24 0.33 0.03" mass="0.4" friction="0.2 0.005 0.0001"/>
    ${caster(0.2)}${caster(-0.2)}${side('left', TRACK / 2)}${side('right', -TRACK / 2)}</body>`
}

export class World {
  constructor(solids) {
    const motor = n => `<velocity name="${n}" joint="${n}" kv="60" forcerange="${-PUSH} ${PUSH}"/>`
    this.model = mujoco.MjModel.from_xml_string(`<mujoco><option timestep="${STEP}" integrator="implicitfast" cone="elliptic"/>
      <default><geom friction="1 0.005 0.0001"/></default>
      <worldbody><geom type="plane" size="200 200 1"/>${solids}${chair()}</worldbody><actuator>${motor('left')}${motor('right')}</actuator></mujoco>`)
    this.data = new mujoco.MjData(this.model)
    this.body = this.data.body('chair')
    this.debt = 0
  }

  // Put the axle at (x, y), facing `yaw`.
  place(x, y, yaw) {
    mujoco.mj_resetData(this.model, this.data)
    this.data.qpos.set([x - AXLE * Math.cos(yaw), y - AXLE * Math.sin(yaw), WHEEL_R, Math.cos(yaw / 2), 0, 0, Math.sin(yaw / 2)])
    mujoco.mj_forward(this.model, this.data)
    this.debt = 0
  }

  // Forward speed in m/s, turning in rad/s.
  run(seconds, speed, turn) {
    this.data.ctrl.set([(speed - turn * TRACK / 2) / WHEEL_R, (speed + turn * TRACK / 2) / WHEEL_R])
    for (this.debt += seconds; this.debt >= STEP; this.debt -= STEP) mujoco.mj_step(this.model, this.data)
  }

  get pose() {
    const [x, y, z] = this.body.xpos, [w, a, b, c] = this.body.xquat, q = this.data.qpos
    const yaw = Math.atan2(2 * (w * c + a * b), 1 - 2 * (b * b + c * c))
    return { x, y, z, quat: [a, c, -b, w], yaw, axle: [x + AXLE * Math.cos(yaw), y + AXLE * Math.sin(yaw)], left: q[7], right: q[8] }
  }

  free() { this.body.delete(); this.data.delete(); this.model.delete() }
}

const clip = (v, limit) => Math.max(-limit, Math.min(limit, v))
export const wrap = a => Math.atan2(Math.sin(a), Math.cos(a))

// Follow a planned route leg by leg: face the right way, then roll along the line. The same rule as trips.py.
export class Follower {
  constructor(route, pace = PACE) { Object.assign(this, { route, pace, leg: 1, best: 1e9, still: 0, bumps: 0, back: 0 }) }

  steer({ axle: [x, y], yaw }, dt) {
    if (this.leg >= this.route.length) return { speed: 0, turn: 0, done: true }
    const [gx, gy, face, way] = this.route[this.leg], off = wrap(face - yaw)
    const ahead = (gx - x) * Math.cos(face) + (gy - y) * Math.sin(face), aside = (gy - y) * Math.cos(face) - (gx - x) * Math.sin(face)
    const left = Math.hypot(gx - x, gy - y) + Math.abs(off)
    if (left < this.best - 0.02) { this.best = left; this.still = 0 } else this.still += dt
    if (this.back > 0) { this.back -= dt; return { speed: 0.4 * (way || 1) * (-1) ** this.bumps, turn: 0 } }
    if (this.still > 2.5) { this.bumps++; this.back = 1; this.still = 0; this.best = 1e9 }
    if (way === 0 || ahead * way < 0.03) {
      if (way !== 0 || Math.abs(off) < 0.03) { this.leg++; this.best = 1e9; this.still = 0 }
      return { speed: 0, turn: Math.sign(off) * clip(4 * Math.abs(off) + NUDGE, SPIN) }
    }
    const aim = off + clip(2 * aside * way, 0.5)
    return { speed: way * Math.min(this.pace, 0.12 + 1.2 * Math.abs(ahead)) * Math.max(0, 1 - 6 * Math.abs(aim)), turn: clip(4 * aim, SPIN) }
  }
}
