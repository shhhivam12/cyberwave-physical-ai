// Films the app frame by frame for the demo video. Runs in the page opened with ?film;
// receive.py saves the frames and edit.py turns them into the video.
const SIDE = 0.15 // how far the building sits right of centre, to leave room for words
const FPS = 30, W = 1920, H = 1080, TO = 'http://localhost:8124'
const { views, camera, renderer, scene, driver, building, sun } = window.film
const THREE = await import('three')
const { flat } = await import(new URL('js/stage.js', location.origin))
const $ = id => document.getElementById(id)
const sheet = new OffscreenCanvas(W, H), pen = sheet.getContext('2d')
pen.imageSmoothingQuality = 'high'

const ease = t => { t = Math.min(1, Math.max(0, t)); return t * t * (3 - 2 * t) }
const glide = (a, b, t) => a.clone().lerp(b, ease(t))
const save = async (name, body) => { const r = await fetch(`${TO}/${name}`, { method: 'POST', body }); if (!r.ok) throw new Error(`${name}: ${r.status}`) }
const aim = (eye, look, fov, side = 0) => { Object.assign(camera, { fov, near: 0.1, aspect: W / H }); camera.setViewOffset(W, H, -side * W, 0, W, H); camera.updateProjectionMatrix(); camera.position.copy(eye); camera.lookAt(look) }

async function snap(name) {
  renderer.render(scene, camera)
  pen.drawImage(renderer.domElement, 0, 0, W, H)
  await save(name, await sheet.convertToBlob({ type: 'image/jpeg', quality: 0.93 }))
}

async function shoot(name, seconds, each) {
  const frames = Math.round(seconds * FPS), log = []
  for (let i = 0; i < frames; i++) {
    log.push(await each(i / FPS, i) ?? null)
    await snap(`${name}/${String(i).padStart(4, '0')}.jpg`)
    window.shot = `${name} ${i + 1}/${frames}`
  }
  await save(`${name}/log.json`, JSON.stringify(log))
}

async function open(name) {
  location.hash = name
  const v = views[name]
  while (document.body.dataset.view !== name || (name !== 'building' && !v.world)) await new Promise(r => setTimeout(r, 100))
  await new Promise(r => setTimeout(r, 500))
  return v
}

// The chair without the app's own camera behind it, unless the shot wants that.
const free = on => { if (on) driver.follow = () => {}; else delete driver.follow }
const sunny = (x, y) => { sun.position.copy(flat(x, y)).add(new THREE.Vector3(-9, 20, 7)); sun.target.position.copy(flat(x, y)) }
const run = (v, until, dt = 1 / 60) => { for (let k = 0; k < 60 * 120 && !until(driver.pose); k++) v.tick(dt) }

async function practice({ step = 25, ramp = false, door = false, bench = false, room = 'Pharmacy' }) {
  const v = await open('step')
  free(true)
  Object.assign($('ramp'), { checked: ramp }); Object.assign($('door'), { checked: door }); Object.assign($('bench'), { checked: bench })
  $('room').value = room
  v.step = step
  await v.rebuild()
  v.pilot(true)
  return v
}

const shots = {
  async stuck(seconds = 8) {
    const v = await practice({})
    run(v, p => p.y > 3.95 && Math.abs(p.x - 10.2) < 0.4)
    sunny(10, 4)
    const eye = [flat(11.75, 4.35, 0.42), flat(11.8, 3.35, 1.35)], look = [flat(10.25, 4.75, 0.2), flat(10.35, 4.7, 0.55)]
    await shoot('stuck', seconds, t => { v.tick(1 / FPS); aim(glide(...eye, t / seconds), glide(...look, t / seconds), 40 + 12 * ease(t / seconds)); return +v.finished })
  },
  async ramped(seconds = 7) {
    const v = await practice({ ramp: true })
    run(v, p => p.y > 3.7 && Math.abs(p.x - 10.2) < 0.4)
    sunny(10, 5)
    const eye = [flat(12.6, 2.6, 2.5), flat(12.9, 3.4, 2.9)], look = [flat(10.1, 4.9, 0.4), flat(9.9, 5.7, 0.4)]
    await shoot('ramped', seconds, t => { v.tick(1 / FPS); aim(glide(...eye, t / seconds), glide(...look, t / seconds), 42); return +v.finished })
  },
  async building() {
    const v = await open('building')
    v.orbit.enabled = false
    v.orbit.update = () => {}
    const seconds = 21
    await v.choose('wheelchair', true)
    await shoot('building', seconds, async (t, i) => {
      if (i === Math.round(8.5 * FPS)) await v.choose('wheelchair', false)
      if (i === Math.round(16 * FPS)) await v.choose('walking', false)
      v.tick(1 / FPS)
      const turn = 0.62 + 0.30 * t / seconds, far = 128 - 10 * ease(t / seconds)
      aim(new THREE.Vector3(Math.sin(turn) * far, 96, Math.cos(turn) * far), new THREE.Vector3(0, 9, 0), 26, SIDE)
      return tags(v)
    })
  },
  async swarm(seconds = 11) {
    const v = await open('building')
    v.orbit.enabled = false
    v.orbit.update = () => {}
    await v.send()
    await shoot('swarm', seconds, t => {
      v.tick(1 / FPS)
      const turn = 0.45 + 0.35 * t / seconds
      aim(new THREE.Vector3(Math.sin(turn) * 112, 104, Math.cos(turn) * 112), new THREE.Vector3(0, 9, 0), 26, SIDE)
      return { ...tags(v), arrived: v.swarm.paths.filter(p => p.from + p.line.at(-1)[2] <= v.swarm.now.value).length }
    })
    v.swarm.stop()
  },
  async door(seconds = 7) {
    const v = await open('building')
    v.orbit.enabled = false
    v.orbit.update = () => {}
    await v.choose('wheelchair', true)
    building.wave.now.value = 1.2
    const doors = v.data.levels.flatMap(l => l.doors.map(d => ({ ...d, level: l.n ?? v.data.levels.indexOf(l) }))), worst = doors.reduce((a, b) => b.lost.length > a.lost.length ? b : a)
    const at = flat(...worst.at, worst.level * 27).add(v.offset)
    v.data.levels.forEach((l, n) => { building.levels[n].group.visible = n === worst.level })
    ;[v.column, ...v.stairs, v.cab].forEach(m => { m.visible = false })
    await shoot('door', seconds, async (t, i) => {
      if (i === Math.round(2.2 * FPS)) await v.choose('wheelchair', true, worst)
      v.tick(1 / FPS)
      aim(glide(at.clone().add(new THREE.Vector3(26, 46, 44)), at.clone().add(new THREE.Vector3(14, 26, 26)), t / 5), at.clone().add(new THREE.Vector3(0, 0, -2)), 30)
      return null
    })
    ;[v.column, ...v.stairs, v.cab].forEach(m => { m.visible = true })
    building.levels.forEach(l => { l.group.visible = true })
  },
  async ground(seconds = 6) {
    const v = await open('drive')
    free(false)
    $('goal').value = v.data.levels[1].rooms.find(r => r.name === 'GEN. DENT. DTR #4').id
    v.restart()
    v.pilot(true)
    for (let k = 0; k < 150; k++) v.tick(1 / 60)
    await shoot('ground', seconds, () => { v.tick(1 / FPS) })
  },
  async upstairs(seconds = 10) {
    const v = await open('drive')
    free(false)
    v.pilot(false)
    v.go(1, -16.58, 26.66, Math.PI / 2)
    v.pilot(true)
    const route = v.routes[1][v.goal.id], end = route.at(-1)
    run(v, p => Math.hypot(p.x - end[0], p.y - end[1]) < 5.5)
    await shoot('upstairs', seconds, () => { v.tick(1 / FPS); return +v.finished })
  },
  async seat(seconds = 5) {
    const v = await open('drive')
    free(false)
    v.pilot(false)
    v.go(1, -16.58, 26.66, Math.PI / 2)
    v.pilot(true)
    v.sit(true)
    for (let k = 0; k < 60 * 9; k++) v.tick(1 / 60)
    await shoot('seat', seconds, () => { v.tick(1 / FPS) })
    v.sit(false)
  },
}

// Where the lift, front door and dentists are on screen, for the labels.
function tags(v) {
  camera.updateMatrixWorld()
  const out = { rooms: v.got.size, who: v.who, lift: v.lift }
  for (const [k, p] of Object.entries(v.spots)) {
    const s = p.clone().add(v.offset).project(camera)
    out[`${k}_at`] = [Math.round((s.x + 1) / 2 * W), Math.round((1 - s.y) / 2 * H)]
  }
  return out
}

window.shots = shots
window.take = async (...names) => {
  window.shot = 'starting'
  try { for (const n of names) await shots[n](); window.shot = 'done' } catch (e) { window.shot = `failed: ${e.stack}` }
}
