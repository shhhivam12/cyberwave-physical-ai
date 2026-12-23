// The renderer, the light and the building itself: floors that fill with colour as a visitor's reach spreads.
import * as THREE from 'three'
import { GLTFLoader } from '../vendor/GLTFLoader.js'
import { clone } from '../vendor/SkeletonUtils.js'

export const COLOUR = { field: 0x0a47b3, deep: 0x07357f, floor: 0xf4f7fd, reach: 0x3d8bff, near: 0x1f6ff2, lost: 0xff6a13, apart: 0x9db8ea, room: 0xcfe0ff, wall: 0xffffff, cap: 0x0a3a8c }
export const WALL_TOP = 1.2

export const flat = (x, y, up = 0) => new THREE.Vector3(x, up, -y)

const shapeOf = ([outer, ...holes]) => {
  const s = new THREE.Shape(outer.map(p => new THREE.Vector2(...p)))
  s.holes = holes.map(h => new THREE.Path(h.map(p => new THREE.Vector2(...p))))
  return s
}
const lay = g => g.rotateX(-Math.PI / 2)

export function makeRenderer(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: new URLSearchParams(location.search).has('film') })
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = THREE.PCFShadowMap
  return renderer
}

export function lights(scene, span) {
  scene.add(new THREE.HemisphereLight(0xffffff, 0xd3e0ff, 1.9))
  const sun = new THREE.DirectionalLight(0xfff4e6, 1.5)
  sun.castShadow = true
  sun.shadow.mapSize.set(4096, 4096)
  Object.assign(sun.shadow.camera, { left: -span, right: span, top: span, bottom: -span, near: 1, far: span * 5 })
  sun.shadow.bias = -0.0004
  sun.shadow.normalBias = 0.03
  scene.add(sun, sun.target)
  return sun
}

// One material for the plate and the rooms: `far` holds how many steps each spot is from the door (255 = never).
function reachMaterial(level, wave, aRoom) {
  const blank = new THREE.DataTexture(new Uint8Array([255]), 1, 1, THREE.RedFormat)
  blank.needsUpdate = true
  const uniforms = { uFar: { value: blank }, uWave: wave.now, uBad: wave.bad, uTint: wave.tint, uStatus: { value: level.status }, uOrigin: { value: new THREE.Vector2(...level.data.origin) }, uSize: { value: new THREE.Vector2(...level.data.size) } }
  const material = new THREE.MeshLambertMaterial({ color: COLOUR.floor })
  material.onBeforeCompile = shader => {
    Object.assign(shader.uniforms, uniforms)
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nattribute float room; varying float vRoom; varying vec2 vPlan;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvRoom = room; vPlan = vec2(position.x, -position.z);')
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>
        uniform sampler2D uFar, uStatus; uniform float uWave, uBad, uTint; uniform vec2 uOrigin, uSize; varying float vRoom; varying vec2 vPlan;`)
      .replace('#include <color_fragment>', `
        float far = texture2D(uFar, (vPlan - uOrigin) / uSize).r;
        float status = vRoom < 0.0 ? 0.0 : texelFetch(uStatus, ivec2(int(vRoom + 0.5), 0), 0).r * 255.0;
        vec3 reach = mix(vec3(${rgb(COLOUR.near)}), vec3(${rgb(COLOUR.reach)}), far);
        float here = step(far, 0.997) * step(far, uWave) * uTint;
        diffuseColor.rgb = mix(diffuseColor.rgb, reach, here);
        diffuseColor.rgb = mix(diffuseColor.rgb, vec3(1.0), here * smoothstep(0.05, 0.0, uWave - far) * 0.9);
        if (status > 0.5 && status < 1.5) diffuseColor.rgb = mix(diffuseColor.rgb, vec3(${rgb(COLOUR.lost)}), uBad);
        if (status > 1.5 && status < 2.5) diffuseColor.rgb = mix(diffuseColor.rgb, vec3(1.0), 0.45);
        if (status > 3.5) diffuseColor.rgb = vec3(${rgb(COLOUR.room)});
        else if (status > 2.5) diffuseColor.rgb = vec3(${rgb(COLOUR.apart)});`)
  }
  material.userData.uniforms = uniforms
  return material
}
const rgb = hex => new THREE.Color(hex).toArray().map(v => v.toFixed(4)).join(',')

export class Building {
  constructor(data) {
    this.data = data
    this.wave = { now: { value: 0 }, bad: { value: 0 }, tint: { value: 1 } }
    this.levels = data.levels.map((level, n) => this.floor(level, n))
    this.group = new THREE.Group()
    this.levels.forEach(l => this.group.add(l.group))
    const [w, h] = data.levels[0].size, [x, y] = data.levels[0].origin
    this.middle = [x + w / 2, y + h / 2]
  }

  floor(data, n) {
    const group = new THREE.Group()
    const cells = new Uint8Array(data.rooms.length)
    const level = { data, n, group, cells, status: new THREE.DataTexture(cells, data.rooms.length, 1, THREE.RedFormat) }
    level.status.unpackAlignment = 1
    level.status.needsUpdate = true
    level.material = reachMaterial(level, this.wave)

    const plate = lay(new THREE.ExtrudeGeometry(data.slab.map(shapeOf), { depth: 0.35, bevelEnabled: false })).translate(0, -0.35, 0)
    plate.setAttribute('room', new THREE.Float32BufferAttribute(new Float32Array(plate.attributes.position.count).fill(-1), 1))
    const slab = new THREE.Mesh(plate, [level.material, new THREE.MeshLambertMaterial({ color: 0xd5e2fb })])

    const spots = [], ids = [], index = []
    data.rooms.forEach((room, i) => {
      const g = new THREE.ShapeGeometry(shapeOf([room.shape])), base = ids.length, p = g.attributes.position
      for (let k = 0; k < p.count; k++) { spots.push(p.getX(k), 0.02, -p.getY(k)); ids.push(i) }
      for (const k of g.index.array) index.push(base + k)
    })
    const rooms = new THREE.BufferGeometry()
    rooms.setAttribute('position', new THREE.Float32BufferAttribute(spots, 3))
    rooms.setAttribute('room', new THREE.Float32BufferAttribute(ids, 1))
    rooms.setIndex(index)
    rooms.computeVertexNormals()
    const paint = new THREE.Mesh(rooms, level.material)

    const sides = new THREE.MeshLambertMaterial({ color: COLOUR.wall }), cap = new THREE.MeshLambertMaterial({ color: COLOUR.cap })
    level.walls = new THREE.Mesh(lay(new THREE.ExtrudeGeometry(data.walls.map(shapeOf), { depth: WALL_TOP, bevelEnabled: false })), [cap, sides])
    level.fittings = new THREE.Group()
    const wood = new THREE.MeshLambertMaterial({ color: 0xc9d9f7 })
    for (const item of data.loose) {
      if (item.name.includes('Elevator') || item.base > WALL_TOP) continue
      const top = Math.min(item.top, WALL_TOP)
      level.fittings.add(new THREE.Mesh(lay(new THREE.ExtrudeGeometry(shapeOf([item.shape]), { depth: Math.max(0.02, top - item.base), bevelEnabled: false })).translate(0, item.base, 0), wood))
    }
    slab.receiveShadow = paint.receiveShadow = level.walls.receiveShadow = level.walls.castShadow = true
    level.fittings.children.forEach(m => { m.castShadow = m.receiveShadow = true })
    level.paint = paint
    group.add(slab, paint, level.walls, level.fittings)
    return level
  }

  async show(name, lift) {
    const maps = await Promise.all(this.levels.map((_, n) => farMap(name, lift, n)))
    this.levels.forEach((level, n) => { level.material.userData.uniforms.uFar.value = maps[n].texture; level.far = maps[n] })
  }

  // Colour rooms: 0 plain, 1 out of reach, 2 pointed at, 3 not part of the visit, 4 a room at eye level.
  mark(status) {
    for (const level of this.levels) {
      level.data.rooms.forEach((r, i) => { level.cells[i] = status(r, level.n) })
      level.status.needsUpdate = true
    }
  }
}

const maps = new Map()
export function farMap(name, lift, n) {
  const file = `data/reach-${name}-${lift ? 'lift' : 'nolift'}-${n + 1}.png`
  if (!maps.has(file)) maps.set(file, new Promise((done, fail) => {
    const image = new Image()
    image.onload = () => {
      const c = document.createElement('canvas')
      ;[c.width, c.height] = [image.width, image.height]
      const pen = c.getContext('2d', { willReadFrequently: true })
      pen.drawImage(image, 0, 0)
      const rgba = pen.getImageData(0, 0, c.width, c.height).data, far = new Uint8Array(c.width * c.height)
      for (let j = 0; j < c.height; j++) for (let i = 0; i < c.width; i++) far[(c.height - 1 - j) * c.width + i] = rgba[(j * c.width + i) * 4]
      const texture = new THREE.DataTexture(far, c.width, c.height, THREE.RedFormat)
      texture.unpackAlignment = 1
      texture.needsUpdate = true
      done({ far, w: c.width, h: c.height, texture })
    }
    image.onerror = () => fail(new Error(`Could not load ${file}`))
    image.src = file
  }))
  return maps.get(file)
}

const loader = new GLTFLoader(), models = new Map()
let pack = null
async function unpack(name) {
  pack ??= fetch('data/models.json').then(r => { if (!r.ok) throw new Error('Could not load the furniture'); return r.json() })
  return loader.parseAsync(Uint8Array.from(atob((await pack)[name]), c => c.charCodeAt(0)).buffer, 'models/')
}

export async function model(name) {
  if (!models.has(name)) models.set(name, unpack(name))
  const { scene, animations } = await models.get(name), copy = clone(scene)
  copy.traverse(o => { if (o.isMesh) o.castShadow = o.receiveShadow = true })
  return { object: copy, clips: animations }
}

// Scale a model to fill a box standing on the floor at (x, y), turned by `turn` quarter turns.
export async function fit(name, x, y, up, [w, d, h], turn = 0) {
  const { object } = await model(name), box = new THREE.Box3().setFromObject(object), size = box.getSize(new THREE.Vector3())
  const holder = new THREE.Group(), [a, b] = turn % 2 ? [d, w] : [w, d]
  object.position.sub(new THREE.Vector3((box.min.x + box.max.x) / 2, box.min.y, (box.min.z + box.max.z) / 2))
  holder.add(object)
  holder.scale.set(a / size.x, h / size.y, b / size.z)
  holder.rotation.y = turn * Math.PI / 2
  holder.position.copy(flat(x, y, up))
  return holder
}

export async function person(name, clip, height = 1.6) {
  const { object, clips } = await model(name), mixer = new THREE.AnimationMixer(object)
  const actions = Object.fromEntries(clips.map(c => [c.name, mixer.clipAction(c)]))
  object.scale.setScalar(height / 0.78)
  actions[clip].play()
  return { object, mixer, actions }
}
