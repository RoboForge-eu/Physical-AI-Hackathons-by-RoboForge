# Notes for coding agents (Claude Code, Codex, Cursor ...)

You are working in the **team folder** of a team at the *Physical AI Hackathon Karlsruhe* (28 Nov 2026) with the
**Physical AI Harness by RoboForge**. Keep answers short and simple. The code base uses German names for skills,
functions and result keys (e.g. `greifer` = gripper, `sitzung` = session, `haelt_etwas` = is holding something);
`skills.liste` describes every skill.

## The hackathon task

An SO-101 robot arm places three parts into the right slots and checks the result with a camera. If the mounting
plate is tilted or a slot is occupied, the flow should detect the error, fix it if possible, or stop with a reason.
Three building blocks, one flow:

| Building block | What | Where |
|---|---|---|
| **VLA** (imitation learning) | learned movements, e.g. "grasp a part" | section *3 · Training*; recording plans in `plaene/` |
| **Code skills** (agentic robotics) | Python functions that call harness skills, measure, check | `skills/` |
| **Vision** | check the camera image (slot occupied? plate tilted?) | `skills/` (OpenCV, small models) |
| **Orchestrator** | connects everything into one flow | `orchestrator.py` |

## Where you build – and where not (important)

The platform is finished and made for beginners. **Do not rebuild it.** Only extend the team building blocks:

| Extend (your part) | File in the team folder | shows up in the app |
|---|---|---|
| Flow / orchestrator | `orchestrator.py` | 4 · Orchestrator |
| Code skills, vision | `skills/*.py` | 4 · Orchestrator (via `orchestrator.py`) |
| Your own BabyROS nodes | `knoten/*.py` (example `knoten/beispiel_knoten.py`) | start with `../../roboter lauf knoten/<file>.py` |
| Your own interface | `ui/index.html` (+ your own .js/.css next to it) | 5 · Interface |
| Training plan (recording plan for a VLA) | `plaene/<id>.json` (guide: `plaene/README.md`, example `../../plaene/elektrodose.json`) | 2 · Data (control mode) and 3 · Training |
| Presentation | `vorstellung.md` | 7 · Demo |

**Do not change** (core, shared by all teams, files are marked `KERN-DATEI` = core file): `plattform/` (web page and
server), `ros.py` and `webstation.py` (harness, safety), `ki/` (recording, training), `cameras.py`, `oak.py`,
`calibration/`, `config.json`, `rf_babyros.py` and `roboter.py` (BabyROS bridge and robot tool). If a harness function is missing, use the existing skills (`skills.liste`) or build
a code skill in `skills/`. If you really need a core change: give a short reason and ask the organizers.

## What you may do here

- Work **only in this folder** (`teams/<team>/`). Only this folder is shared (the team branch on GitHub); changes
  outside are ignored when uploading.
- `orchestrator.py`: the flow. Start it in section *4 · Orchestrator* (button "Start orchestrator.py").
- `skills/*.py`: your own code skills (functions that use `ros.call(...)`).
- `plaene/<id>.json`: your own **recording plans** (training plans for VLAs). Guide: `plaene/README.md`.
  The app picks them up automatically; they then appear in control mode for recording.
- `ui/index.html`: the team interface, shown in section *5 · Interface*.
- `vorstellung.md`: text for the final presentation.

## Use the robot directly (you, the coding agent)

You control the robot yourself from your terminal - no MCP, no extra server. The tool `roboter` lives in the program
folder (two levels up). Output is JSON.

```bash
../../roboter zustand                                   # arms, work session, cameras (Windows: ../../roboter.cmd ...)
../../roboter skills greifer                            # skills with description and parameters (filter optional)
../../roboter call arme.liste
../../roboter call greifer.pruefen arm=follower         # name=value, or one JSON object
../../roboter bild follower turm                        # saves a JPEG and prints the path -> open/read the image
../../roboter bild --platz 2                            # free camera slot, e.g. the OAK-D Lite
../../roboter gelenke follower                          # joints j1..j6 (servo steps, centre 2047)
../../roboter themen                                    # all BabyROS topics and services right now
../../roboter hoeren roboforge/arm/follower/gelenke     # print messages of a topic
../../roboter lauf orchestrator.py                      # run your own program or node
../../roboter stop follower                             # put the arm down (always allowed)
```

**Look before you move:** take a picture (`roboter bild ...`) and look at it, read the joints, then move.
Moving skills fail until a person on site has approved a work session: call `sitzung.anfragen` (shows the dialog in
the app), tell the person to approve it, then poll `sitzung.status` until `bereit` is true.

## Architecture: BabyROS (Zenoh)

The harness is a BabyROS node on this computer (Zenoh, `tcp/127.0.0.1:7447`, not visible in the Wi-Fi):

| Kind | Name | Content |
|---|---|---|
| service | `roboforge/skill` | `{"name": "<skill>", "args": {...}}` -> `{"ok": true, "result": ...}` or `{"ok": false, "error": "..."}` |
| service | `roboforge/dienst/<skill with / instead of .>` | one service per skill, e.g. `roboforge/dienst/arm/ablegen`, request = the args |
| topic | `roboforge/zustand` | arms, status, work session, camera slots (1 Hz) |
| topic | `roboforge/arm/<arm>/gelenke` | `{"stellung": [j1..j6], "zeit"}` (10 Hz) |
| topic | `roboforge/arm/<arm>/kamera/<kamera>` | `{"jpeg": uint8 array, "zeit"}` (5 Hz), cameras e.g. `arm`, `turm` |
| topic | `roboforge/platz/<nr>/kamera` | free cameras, e.g. the OAK-D Lite (5 Hz) |

In Python (orchestrator, skills, nodes):

```python
from rf_babyros import RosClient, RosError    # program folder is on PYTHONPATH (app and `roboter lauf`)
ros = RosClient("team")
ros.call("skills.liste")                      # all skills with description and parameters
ros.call("arme.liste")
jpg = ros.bild("follower", "turm")            # newest JPEG bytes from the topic
ros.gelenke("follower")                       # [j1..j6]
ros.abonnieren("roboforge/zustand", print)    # callback in its own thread
```

**Your own nodes** (detectors, checkers, planners) go to `knoten/`. Example: `knoten/beispiel_knoten.py` finds a
coloured object and offers it as topic and service. Call `rf_babyros.konfigurieren()` first (local only), then use
`babyros.node.Publisher / Subscriber / Server / Client`. Keep your names under `team/<your-team>/...`. Nodes may be
started and stopped any time; the harness keeps running.

Important skills: `sitzung.anfragen` (request work session), `sitzung.status`, `sitzung.beenden` (end session),
`modell.vorladen` (preload model), `modell.ausfuehren` (run model), `pose.anfahren` (move to saved pose),
`greifer.setzen` (set gripper), `greifer.pruefen` (check gripper), `vision.messen` (measure), `arm.ablegen` (put
down), `notablage` (emergency put-down). Cameras: `kamera.plaetze`, `kamera.platz_bild`, `kamera.tiefe` (OAK-D Lite:
distance in mm at an image position).

Commands of the app (`station.*`, `steuer.*`, `spiegel.*`, `web.*`, `sitzung.freigeben`) are for the person on site and
are blocked over BabyROS. Never try to get around this.

In your interface (browser, `ui/index.html`) the same skills via:

```js
fetch("/api/skill", {method: "POST", headers: {"Content-Type": "application/json", "X-RF": "1"},
                     body: JSON.stringify({name: "arme.liste", args: {}})})
```

## Safety (binding)

- **No arm movement without a person on site and their consent.** Moving skills only work in a work session that
  a person approves in the app (`sitzung.anfragen` shows the dialog on site). Never try to bypass this approval.
- When in doubt: `arm.ablegen` (always allowed) or `notablage`.
- Never write or print secrets (tokens, passwords).
- Never 12 V to the arms. Do not change the servo EEPROM.
- Test movements slowly (small `grad_pro_s`), hand on the stop button.

## Tips

- Read first (`arme.liste`, `kamera.bild`), then move.
- Only learn what needs vision. Everything with a fixed location is programmed (set up poses in control mode with
  `pose.merken` and use them with `pose.anfahren`).
- Check success without a camera: `greifer.pruefen` (if the gripper closes completely, nothing is inside).
