// The wheelchair you see, built to the same measurements as the one in the physics.
import * as THREE from 'three'
import { person } from './stage.js'

export const WHEEL_R = 0.30, CASTER_R = 0.076, TRACK = 0.56, AXLE = -0.18, FRONT = 0.74, WIDTH = 0.66, REAR = AXLE - WHEEL_R

const tyre = new THREE.MeshLambertMaterial({ color: 0x1b2230 }), steel = new THREE.MeshLambertMaterial({ color: 0xc7d2e6 })
const cloth = new THREE.MeshLambertMaterial({ color: 0x0b4fc4 }), accent = new THREE.MeshLambertMaterial({ color: 0xff6a13 })

const put = (parent, geometry, material, x, y, z, turn) => {
  const m = new THREE.Mesh(geometry, material)
  m.position.set(x, y, z)
  if (turn) m.rotation.set(...turn)
  m.castShadow = true
  parent.add(m)
  return m
}
const rod = (parent, a, b, r = 0.012, material = steel) => {
  const from = new THREE.Vector3(...a), to = new THREE.Vector3(...b), m = put(parent, new THREE.CylinderGeometry(r, r, from.distanceTo(to), 8), material, 0, 0, 0)
  m.position.copy(from).add(to).multiplyScalar(0.5)
  m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), to.sub(from).normalize())
}

// Local axes: x forwards, y up, z to the right. The origin is at axle height, like the physics body.
export async function makeChair(rider = 'character-male-a') {
  const chair = new THREE.Group(), wheels = {}
  for (const [name, z] of [['left', -TRACK / 2], ['right', TRACK / 2]]) {
    const wheel = new THREE.Group(), out = Math.sign(z)
    put(wheel, new THREE.TorusGeometry(WHEEL_R - 0.016, 0.016, 10, 48), tyre, 0, 0, 0)
    put(wheel, new THREE.TorusGeometry(WHEEL_R - 0.05, 0.008, 8, 40), steel, 0, 0, out * 0.04)
    put(wheel, new THREE.CylinderGeometry(0.03, 0.03, 0.07, 16), accent, 0, 0, 0, [Math.PI / 2, 0, 0])
    for (let k = 0; k < 10; k++) {
      const a = k * Math.PI / 5
      rod(wheel, [0, 0, 0], [Math.cos(a) * (WHEEL_R - 0.03), Math.sin(a) * (WHEEL_R - 0.03), 0], 0.003)
    }
    wheel.position.set(AXLE, 0, z)
    chair.add(wheel)
    wheels[name] = wheel
  }
  for (const z of [-0.2, 0.2]) {
    put(chair, new THREE.CylinderGeometry(CASTER_R, CASTER_R, 0.03, 20), tyre, 0.28, CASTER_R - WHEEL_R, z, [Math.PI / 2, 0, 0])
    rod(chair, [0.28, CASTER_R - WHEEL_R, z], [0.24, 0.1, z], 0.012)
    rod(chair, [0.24, 0.1, z], [0.62, -0.13, z * 0.75], 0.012)
    put(chair, new THREE.BoxGeometry(0.2, 0.015, 0.14), tyre, FRONT - 0.1, -0.15, z * 0.5, [0, 0, 0.12])
    rod(chair, [-0.22, 0.1, z], [-0.25, 0.62, z], 0.013)
    rod(chair, [-0.25, 0.62, z], [-0.36, 0.63, z], 0.016, tyre)
    rod(chair, [-0.22, 0.1, z], [0.26, 0.1, z], 0.013)
    put(chair, new THREE.BoxGeometry(0.3, 0.03, 0.05), tyre, 0.0, 0.33, z * 1.18)
    rod(chair, [0.13, 0.1, z * 1.15], [0.13, 0.33, z * 1.15], 0.01)
  }
  put(chair, new THREE.BoxGeometry(0.44, 0.05, 0.42), cloth, 0.01, 0.16, 0)
  put(chair, new THREE.BoxGeometry(0.04, 0.42, 0.4), cloth, -0.23, 0.4, 0, [0, 0, 0.06])
  const { object, mixer, actions } = await person(rider, 'wheelchair-sit', 1.1)
  object.rotation.y = Math.PI / 2
  object.position.set(0.06, -0.02, 0)
  object.scale.x *= 0.72 // toy arms stick out; keep the elbows inside the chair's real width
  chair.add(object)
  const outline = new THREE.Mesh(new THREE.PlaneGeometry(FRONT - REAR, WIDTH), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.0, depthWrite: false }))
  outline.rotation.x = -Math.PI / 2
  outline.position.set((FRONT + REAR) / 2, -WHEEL_R + 0.03, 0)
  chair.add(outline)
  return { group: chair, wheels, rider: object, mixer, actions, outline }
}
