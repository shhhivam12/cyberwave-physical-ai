import * as THREE from 'three'
import { makeRenderer, lights, Building, COLOUR } from './stage.js'
import { BuildingView } from './building-view.js'
import { DriveView } from './drive-view.js'
import { StepView } from './step-view.js'
import { Driver } from './driver.js'
import { startEngine } from './physics.js'
import { proof } from './proof.js'

const $ = id => document.getElementById(id), VIEWS = ['building', 'drive', 'step'], ENGINE_MB = 6.1
const film = new URLSearchParams(location.search).has('film')

const ui = {
  busy(text) { if (text) { $('title').textContent = text; $('sub').textContent = '' } },
  note(title, text, lost, buttons) {
    const row = document.createElement('div'), b = document.createElement('b')
    b.textContent = title
    row.className = 'row'
    row.append(...buttons.map(([label, go]) => { const btn = document.createElement('button'); btn.textContent = label; btn.onclick = go; return btn }))
    $('note').replaceChildren(b, text, ...(buttons.length ? [row] : []))
    $('note').className = lost ? 'lost' : ''
    $('note').hidden = false
  },
}

const read = f => fetch(`data/${f}`).then(r => { if (!r.ok) throw new Error(`Could not load ${f}`); return r.json() })

async function start() {
  const [clinic, practice] = await Promise.all([read('clinic.json'), read('practice.json')])
  const canvas = $('stage'), renderer = makeRenderer(canvas), scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(26, 1, 0.1, 600)
  scene.background = new THREE.Color(COLOUR.field)
  const sun = lights(scene, 48), building = new Building(clinic), driver = new Driver(camera, sun)
  const views = { building: new BuildingView(building, camera, canvas, sun), drive: new DriveView(building, camera, sun, driver, ui), step: new StepView(practice, camera, sun, driver, ui) }
  let view = null, ready = null

  const resize = () => {
    renderer.setSize(innerWidth, innerHeight, false)
    camera.aspect = innerWidth / innerHeight
    camera.updateProjectionMatrix()
    if (view === views.building) view.resize()
  }
  addEventListener('resize', resize)
  resize()

  async function engine() {
    ready ??= (async () => {
      await startEngine(got => { $('title').textContent = `Loading the physics engine, ${(got / 1e6).toFixed(1)} of ${ENGINE_MB} MB` })
      await driver.build()
    })().catch(e => { ready = null; throw e })
    return ready
  }

  async function open() {
    const wanted = location.hash.slice(1)
    if (wanted === 'proof') { if (!view) await show('building'); return void proof(clinic) }
    $('proof').close()
    await show(VIEWS.includes(wanted) ? wanted : 'building')
  }

  async function show(name) {
    if (view === views[name]) return
    view?.leave(scene)
    view = null
    document.body.dataset.view = name
    document.querySelectorAll('nav a').forEach(a => a.toggleAttribute('aria-current', a.hash === `#${name}`))
    if (name !== 'building') await engine()
    const span = { building: 62, drive: 11, step: 9 }[name]
    Object.assign(sun.shadow.camera, { left: -span, right: span, top: span, bottom: -span })
    sun.shadow.camera.updateProjectionMatrix()
    await views[name].enter(scene)
    $('pad').hidden = name === 'building' || !matchMedia('(hover:none)').matches
    view = views[name]
    resize()
  }

  let last = performance.now()
  const frame = dt => { view?.tick(dt); renderer.render(scene, camera) }
  const loop = now => { frame(Math.min(0.1, (now - last) / 1000)); last = now; requestAnimationFrame(loop) }
  if (film) window.film = { views, frame, ui, camera, sun, renderer, scene, building, driver }
  else requestAnimationFrame(loop)
  // On a phone the controls fold away so the road ahead stays visible.
  const fold = shut => { document.body.classList.toggle('folded', shut); $('fold').textContent = shut ? 'Options' : 'Hide'; $('fold').setAttribute('aria-expanded', !shut) }
  $('fold').onclick = () => fold(!document.body.classList.contains('folded'))
  for (const id of ['auto', 'step-auto', 'again', 'step-again']) $(id).addEventListener('click', () => fold(true))
  addEventListener('hashchange', () => open().catch(fail))
  $('proof').addEventListener('close', () => { if (location.hash === '#proof') location.hash = document.body.dataset.view })
  await open()
  window.ready = true
}

function fail(e) {
  console.error(e)
  $('title').textContent = 'This did not load'
  $('sub').textContent = `${e.message}. Reload the page to try again.`
}
start().catch(fail)
