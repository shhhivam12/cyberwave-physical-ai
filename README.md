# Threshold

**Which rooms of a building can everyone really reach?**

![One lift stops, and a wheelchair user can reach 117 of 202 rooms. The upper floor turns orange.](docs/hero.jpg)

A 25 mm step is nothing if you walk. In a wheelchair it can be a wall. Threshold takes the 3D model of a building, works out which rooms each kind of visitor can get to, and then sends a simulated wheelchair to check, with real physics.

The example is a real two-storey clinic. In a wheelchair you can reach 201 of its 202 rooms. Then its one lift stops, and 84 rooms are gone, including all 10 dental treatment rooms. On foot, nothing changes.

**[Watch the video and try it in your browser](https://shhhivam12.github.io/cyberwave-physical-ai/)**

Or download the [full video](video/threshold-demo.mp4?raw=true) (110 seconds, 30 MB) or the [short cut](video/threshold-short.mp4?raw=true) (42 seconds, 9 MB). The voice is computer-generated, and both have subtitle files beside them.

## Who it is for

Anyone who decides where doors, steps and lifts go: architects, clinic managers, people planning a refit. It also helps people who run delivery robots, because a robot on wheels needs almost exactly what a wheelchair needs. In this clinic both reach the same number of rooms.

## Try it

[Open the app](https://shhhivam12.github.io/cyberwave-physical-ai/web/public/). It needs no account, robot or install, and runs MuJoCo in the browser. To run your own copy:

```bash
python3 -m http.server 8123 --directory web/public
```

Then open http://localhost:8123. In the app you can:

- turn off the lift, or click a door to block it
- send a wheelchair to every room at once
- drive the chair yourself, with the arrow keys, from the front door to the dentist
- raise the step at the pharmacy door until the chair can no longer get in, then add a ramp

## How it works

1. **Read the building.** `bim.py` turns a standard building file (IFC) into walls, doors, stairs, lifts and rooms.
2. **Map every visitor.** Each one is a rectangle of their real size. It is tried every 5 cm, facing 24 ways. If a chain of free spots joins the front door to a room, that room can be reached.
3. **Test the map with physics.** A chair with a rider drives there in MuJoCo. The rider's weight, the floor's grip and the strength of the push change on every trip.
4. **Say what to fix.** For the small practice it lists what is in the way, what each fix might cost, and which fixes open the most rooms.

![Routes to 198 rooms spread from the front door. 998 of 1,000 trips arrived.](docs/trips.jpg)

## What Cyberwave does

The small practice lives in Cyberwave as a scene of walls, furniture and waypoints. `live.py`:

- takes the scene from Cyberwave, using its own export for MuJoCo
- drives the chair through it on this computer and sends every pose back, so the wheelchair twin moves on screen as it happens
- raises a Cyberwave alert when a room cannot be entered, with the reason and a rough price
- applies the fixes to a copy of the scene, never the original, and drives it again

As built, the chair reaches 2 of 5 rooms. In the fixed copy it reaches all 5. Cyberwave also makes its own navigation map for a given step height, and for a wheelchair that map closes the pharmacy door. It does not know how wide the visitor is. `workspace.py` adds that check to Cyberwave's map, and gets the same 2 of 5 rooms, then 5 of 5.

![The wheelchair stopped by a bench in Cyberwave, with three alerts](docs/cyberwave.jpg)

`dog.py` walks Cyberwave's robot dog through the same scene. Before any repair it can get into all 5 rooms, while a person in a wheelchair gets into 2.

![The robot dog steps over the pharmacy step while the wheelchair user waits outside](docs/robot-dog.jpg)

The dog's route comes from the same planner, with its own size and step height. Its feet are placed on the floor and the step, and its leg angles are worked out from that. It is a drawn walk, not a physics test: nothing checks its balance or motor power.

## What the tests found

| Question | Result |
|---|---|
| Do the trips the map promises work? | 998 of 1,000 arrived (95% range 99.3 to 99.9%), 36 km in all |
| Were all 201 rooms driven? | 198. For three tight rooms the route planner found no way in, so count those as unproven |
| Do map and physics agree on the small practice? | 216 of 220 checks, over 44 versions of it. All four differences are one 50 mm ramp, where the map is stricter |
| Which doors matter? | 88 of 250 can be blocked and nothing is lost. The worst one costs 7 rooms |

## What it cannot tell you yet

- Whether a door is too heavy to open or a handle is out of reach. Doors here stand open.
- Whether every chair and person will manage. This is one common size of manual chair.
- What loose furniture does. The clinic model only has fixed fittings.
- What a fix really costs. The prices are placeholders in `site.json`, not quotes.
- Whether a building meets the law. It is a way to spot problems early. It does not replace an access audit or asking disabled people.

The physics runs on your computer or in the browser, not in Cyberwave's own simulator.

## Run the rest

```bash
python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest                  # 27 tests, about fifteen seconds
.venv/bin/python study.py visitors          # every visitor, with and without the lift
.venv/bin/python trips.py routes            # plan the routes, then:
.venv/bin/python trips.py drive 5           # drive every route five times
.venv/bin/python audit.py                   # the small practice: who is shut out, and the cheapest fixes
```

To use Cyberwave, put this in a file called `.env`. Git ignores it.

```
CYBERWAVE_API_KEY=a key for one workspace
CYBERWAVE_ENVIRONMENT_ID=the scene to test
```

```bash
.venv/bin/python workspace.py --make-copy   # compare maps, and create the fixed copy
.venv/bin/python live.py                    # drive both scenes; open them in Live mode to watch
.venv/bin/python dog.py --room Lab          # walk the robot dog to a room
```

To try another building: `python bim.py building.ifc --name mybuilding`.

| Files | Purpose |
|---|---|
| `bim.py`, `reach.py`, `study.py` | Read a building, map every visitor, block doors |
| `chair.py`, `plan.py`, `trips.py`, `practice.py` | The wheelchair, its routes and the physics trials |
| `audit.py`, `site.json` | The small practice, its fixes and their prices |
| `workspace.py`, `live.py`, `dog.py` | The link to Cyberwave, the wheelchair and the robot dog |
| `index.html` | The front page, with the video |
| `web/public/`, `export_web.py` | The browser app and the data it shows |
| `video/` | Films the app, speaks the words in `narration.json` and cuts the video |

## Credits

- Building: "Medical-Dental Test Files," buildingSMART International, 2020, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), from the [Community Sample Test Files](https://github.com/buildingsmart-community/Community-Sample-Test-Files). Converted to a simpler format, with details removed.
- People and furniture: [Kenney](https://kenney.nl), CC0.
- Physics: [MuJoCo](https://mujoco.org), Apache 2.0. 3D: [three.js](https://threejs.org), MIT.
- Lettering: Atkinson Hyperlegible Next, Braille Institute, SIL Open Font License.
- Voice in the video: [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), an open speech model, Apache 2.0, run with [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx), MIT.
- Platform: [Cyberwave](https://cyberwave.com).
