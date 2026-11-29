# Physical AI Hackathon Karlsruhe · 28 Nov 2026

**Software: Physical AI Harness by RoboForge (powered by BabyROS & LeRobot).**  
One app guides you through the whole day: **connect & verify → pre-built skills & VLA → agentic orchestrator → build your own nodes/UI → share → present**.  

> **Note:** Pre-calibration, workspace collision guards, and base VLA policies are already pre-configured so you can jump straight into **Agentic Robotics** without low-level setup.  
> The app is in English (switch to German in the profile menu, top right).

---

## The Task
An **SO-101** robot arm places three parts into the right slots and verifies the result with a camera. If the mounting plate is tilted or a slot is occupied, your agentic workflow should detect the error, recover automatically if possible, or stop safely with a clear reason.

---

## Installation
**Requirement:** Python 3.12 from [python.org](https://python.org) *(macOS: use the "universal2 installer", then double-click `Install Certificates.command` in the Python folder once)*.

| System | Start *(first launch installs BabyROS, LeRobot & pre-trained weights, ~10–15 min)* |
| :--- | :--- |
| **Windows** | Double-click `Start Windows.cmd` |
| **macOS** | Double-click `Start macOS.command` *(first time: right-click → Open)* |
| **Linux** | Run `./start_linux.sh` |

The dashboard opens automatically at `http://127.0.0.1:8780`. Sign in with the team code from your table note.  
*(Windows tip: `icons/plattform_verknuepfung.ps1` creates a desktop/taskbar shortcut.)*

---

## Architecture & Agentic Workflow
Under the hood, the harness runs a modular **BabyROS (Zenoh)** bus that separates hardware safety from your agent logic:

1. **Hardware & Safety Layer (Pre-configured):** Handles SO-101 calibration offsets, camera streams, and workspace bounding-box collision checks.
2. **Pre-Built Skills & VLAs:** Ready-to-call BabyROS services (e.g., `pick_part`, `place_in_slot`, `inspect_plate`, plus pre-trained ACT/SmolVLA checkpoints) exposed both as Python functions and **MCP tools** for LLM agents.
3. **Custom Training (Optional):** Want to train your own VLA policy from scratch? Use the built-in recorder and train with **ACT** (fast on Windows, Mac, and Linux; accelerated with NVIDIA GPUs). Additional architectures can be enabled in `plattform/server.py` (`ERLAUBTE_METHODEN`) — see *"Other models?"* in section 3 of the app.

---

## Your Team Folder
Everything you build lives in `teams/<your-team>/` (copied from `teams/_vorlage/`):
* **Extend freely:** Add custom BabyROS nodes, vision detectors, LLM agent loops, or custom UI panels inside your team folder.
* **AI Coding Ready:** Read `AGENTS.md` inside your folder (or point Claude Code / Cursor / your coding agent to it) for full API & BabyROS topic specs.
* **Stay in bounds:** The entire platform is readable plain Python source code, but **please only modify files inside your team folder** so your code merges cleanly.

---

## Sharing & Submission
* **Code:** Click **Upload team folder** in the app. This pushes to the branch `team/<your-team>`, and a guard workflow automatically syncs your folder to `main` every 5 minutes.
* **Models & Datasets (optional):** Click **Publish model** to upload custom weights or datasets to Hugging Face under `RoboForge` with your team name and description.

---

## Safety Rules
* **Human-in-the-loop:** No arm movement without a person at the table and active consent (arm enable/approval is gated in the app, and workspace limits are enforced by the Safety Node).
* **Power warning:** **Never connect 12 V** to the SO-101 arms (use the provided 5 V / 7.4 V power supplies only).
* **Emergency Stop:** When in doubt, hit **STOP** at the top right of the app, press **`F12`**, or unplug the arm's power barrel.
