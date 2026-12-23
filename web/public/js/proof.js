// "How we know": the claims, how each was tested, and what this cannot tell you.
const $ = id => document.getElementById(id)
const n = v => v.toLocaleString('en')

export function proof({ proof: p, visitors, source }) {
  const { trips: t, practice: s } = p, got = visitors.wheelchair.lift.length
  $('proof').innerHTML = `
    <form method="dialog"><button aria-label="Close">Close</button></form>
    <h2 id="proof-title">A map made the claim. Then physics tried to prove it wrong.</h2>
    <div class="facts">
      <p><b>${n(t.arrived)} of ${n(t.trips)}</b> simulated trips arrived</p>
      <p><b>${t.km} km</b> driven by a chair with a rider</p>
      <p><b>${s.agree} of ${s.checks}</b> small-practice checks where map and physics agree</p>
    </div>
    <div class="cols">
      <section><h3>The building is real</h3><p>It is a real two-storey clinic. Its 3D model was made public for testing, with the details that identify it removed. The program reads the walls, ${p.doors} doors, stairs and lift, and works with other buildings saved in the same format (IFC).</p></section>
      <section><h3>The map</h3><p>Each visitor is a rectangle of their real size. It is tried at every spot, every 5 cm, facing 24 ways. If a chain of free spots joins the front door to a room, that room can be reached.</p></section>
      <section><h3>The physics</h3><p>A chair with a rider then drives to ${t.rooms} of the ${got} rooms the map allows, five times each. Every trip changes the rider’s weight, the floor’s grip and the strength of the push. For the other ${got - t.rooms}, tight rooms upstairs, the route planner found no way in, so count those as unproven.</p></section>
    </div>
    <h3>The same test, live in Cyberwave</h3>
    <p>The small practice also lives on Cyberwave, a platform for running robots. The program takes the scene from there, drives the chair through it with physics, and sends every move back, so the chair moves on screen as it happens. When it cannot get into a room, Cyberwave shows an alert with the reason and a rough cost to fix it. The fixes then go into a copy of the scene, and the chair tries again.</p>
    <div class="pair">
      <figure><img src="img/cyberwave-live.jpg" alt="Cyberwave shows the wheelchair stopped by a bench, with three alerts: the lab, the pharmacy and the toilet cannot be entered" width="1300" height="717" loading="lazy"><figcaption>As built: 2 of 5 rooms. Alerts enlarged.</figcaption></figure>
      <figure><img src="img/cyberwave-fixed.jpg" alt="The same clinic after the fixes, with the wheelchair inside the lab" width="1300" height="717" loading="lazy"><figcaption>After the fixes: 5 of 5 rooms.</figcaption></figure>
    </div>
    <p>Cyberwave can also make its own navigation map for a given step height. For a wheelchair, that map closes the pharmacy door. It does not know how wide the visitor is, so Threshold adds that check, and then the toilet and the lab close too.</p>
    <h3>What this cannot tell you</h3>
    <ul>
      <li>Whether a door is too heavy to open, or a handle out of reach. Doors here stand open.</li>
      <li>Whether every chair and person will manage. People and chairs differ, and this is one common size.</li>
      <li>What loose furniture does. The building model only has fixed fittings.</li>
      <li>Whether a building meets the law. This finds problems to look at. It does not replace an access audit or asking disabled people.</li>
    </ul>
    <h3>Made with</h3>
    <p class="credits"></p>`
  $('proof').querySelector('.credits').textContent = `Building: ${source}, converted and simplified. Physics: MuJoCo. 3D: three.js. People and furniture: Kenney (CC0). Lettering: Atkinson Hyperlegible, by the Braille Institute. Robot platform: Cyberwave.`
  $('proof').showModal()
}
