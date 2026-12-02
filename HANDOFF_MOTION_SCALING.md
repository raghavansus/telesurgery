# Handoff: Motion Scaling Study (SOFA guidewire telesurgery simulator)

Written 2 Dec 2026. Audience: an autonomous coding agent (Hermes) on a brand-new computer, picking up this project cold. Read sections 0–3 first; the rest is reference.

---

## 0. READ FIRST: what is and is not in git

- Repo: `/Users/Raghavan/Documents/Telesurgery_Scaling` on the old machine. Remote `origin` = `https://github.com/raghavansus/telesurgery.git`. The working branch is **`force_scaling_study`** (branched from `main`).
- Last commit on the branch: `2a74c68` ("Add four XL phantoms, mesh cache, device log; fix hardware-path crashes").
- **Everything since that commit is UNCOMMITTED on the old machine**: force feedback, the participant fluoroscopy view, the per-step motion limiter, the launchers, the keyboard fallbacks, most tests, `tools/`, and `PROGRESS.md` updates. If this file arrived without those files, the operator must first commit/push or copy the working tree from the old machine. The git working tree there showed these as modified/untracked:
  - modified: `.gitignore PROGRESS.md input/motion_scale_controller.py input/motion_scale_device.py keyboard_control.py motion_scale_control.py scripts/launch_keyboard_control.sh sim/scene.py tests/validate_entry_points.py`
  - untracked: `scripts/launch_force_display.sh scripts/launch_motion_scale.sh sim/force_feedback.py sim/force_model.py sim/key_debug.py sim/remote_keys.py sim/scene_stream.py sim/terminal_keys.py sim/views.py tests/test_force_model.py tests/test_views.py tests/validate_force_feedback.py tests/validate_hardware_loop.py tests/validate_motion_limits.py tests/validate_remote_keys.py tests/validate_scene_stream.py tools/ HANDOFF_MOTION_SCALING.md`
- Not in git and must be installed separately: the **SOFA build** (see §2), pyserial, and the physical device.
- The owner's git identity is `raghavar-cmu`, email `raghavansus@gmail.com`. Do not commit or push unless the owner asks. Earlier they asked for pushes to `https://github.com/katahar/telesurgery_cerlab` on a branch named `force_scaling_study`; confirm the target remote before pushing.

## 1. What the project is

A SOFA + BeamAdapter simulation of an endovascular **guidewire** moving through branching vessel phantoms. A human participant drives it with a **physical serial input device** (the "Motion Scaling ID" device, an ESP32/SimpleFOC rig whose firmware is `MS_ID_Final/MS_ID_Final.ino`). The study is about **motion scaling**: the ratio between how far the participant moves the device and how far the simulated wire moves. Participants see the wire on a fluoroscopy-style display, with force feedback shown for now as on-screen bar graphs (no haptic hardware yet).

The experimenter's independent variables are:
- `--translation-scale` (device mm → wire mm; 1.0 = 1:1, 0.5 = wire moves half as far)
- `--rotation-scale` (device degrees → wire degrees)
- phantom (`--phantom 0..7`) and mirror variant (`--variant 0..3`)

## 2. Environment (must be recreated on the new machine)

The original machine is macOS (Darwin 25, Apple Silicon, Homebrew Python 3.12.5), zsh. A different OS needs the paths in `scripts/sofa_env.sh` adapted.

1. **SOFA 26.06** built from source (the old machine's was at `/Users/Raghavan/Documents/SOFA`, git rev `7c18e95d5c5f2839079892c69e7d89a313c79603`, `runSofa-26.06.00`). Required plugins: **SofaPython3**, **BeamAdapter**, **SofaImGui** (the GUI). `SofaGLFW` exists but see the GUI warning below.
2. `scripts/sofa_env.sh` sets `SOFA_ROOT` (default `/Users/Raghavan/Documents/SOFA`; override with the `SOFA_ROOT` env var), `PYTHONPATH` (SofaPython3 site-packages), `DYLD_LIBRARY_PATH` and `PATH`. Source it before anything that does `import Sofa` or runs `runSofa`. On Linux, change `DYLD_LIBRARY_PATH` to `LD_LIBRARY_PATH`.
3. Python packages: `pyserial` (3.5 on the old machine) plus whatever SOFA's bundled Python needs. SofaPython3 needs numpy (check it imports under the same Python). `tools/force_display.py` is standard library only.
4. **Python must be the same major.minor SofaPython3 was built against** (3.12 on the old machine). A mismatch gives import errors.
5. Browser for the displays (any modern one; the pages use canvas and `ctx.filter`).

### GUI warning (important, learned the hard way)
- Always run SOFA with `-l SofaPython3 -g imgui`. `-l SofaPython3` is not autoloaded on this build. `-g glfw` opens an animating window but **renders only the background grid** (no vessel, no wire, no error). `-g imgui` renders correctly. `-g batch` is headless (used by tests).

### macOS quirks
- `com.apple.provenance` blocks directly executing scripts created from the Claude app; run them as `sh scripts/xxx.sh`.
- zsh does not word-split unquoted variables; use shell functions or arrays.
- `runSofa --argv` takes **one value per occurrence**. `--argv --phantom=3 --translation-scale=0.5` silently drops the second option. Repeat `--argv` per option. Both launchers already do this. Write options as `--key=value`.
- Screen Recording permission is needed to screenshot SOFA's own window; it was not granted, so the SOFA window was only verified through its camera matrices, never by eye.
- `sleep N && ...` leading commands can be blocked by the agent harness; use background tasks.

## 3. How to run (the one-command path)

```bash
cd <repo>
sh scripts/launch_motion_scale.sh --phantom=3 --variant=0 --translation-scale=1.0 --rotation-scale=1.0
```

This starts, in order:
1. `tools/force_display.py --open` (if nothing already answers on `http://localhost:8765`): opens the **experimenter page** (force bar graphs and a Wire control).
2. `runSofa -l SofaPython3 -g imgui -a motion_scale_control.py` with the options passed as separate `--argv`s.
3. The participant view is at **`http://localhost:8765/participant`** (open it fullscreen on the participant's monitor).

Environment knobs for the launcher: `MS_PORT=/dev/tty.usbserial-XXXX` (default `auto`), `NO_DISPLAY=1`, `SOFA_GUI=imgui|glfw|batch`, `SOFA_EXTRA="-n 200"` (e.g. step count with batch).

Other entry points:
- `keyboard_control.py` / `scripts/launch_keyboard_control.sh`: same simulation driven by keyboard, for testing without hardware. The keyboard path was unreliable (SOFA windows delivered no key events on this macOS), so three fallbacks exist: SOFA key events, a browser keypad via the display (`POST /command`, header `X-Requested-With: fetch`, UDP 5558 to `sim/remote_keys.py`), and a terminal reader (`sim/terminal_keys.py`).
- `scripts/launch_force_display.sh [--demo] [--open]`: the display alone, `--demo` for synthetic forces.
- Standalone without runSofa: `python3 motion_scale_control.py --port ... --phantom 0` (after `source scripts/sofa_env.sh`).

Phantoms: ids 0–3 original (Gentle Curve, Bifurcation Tree, Tortuous S-Curve, Multi-Branch Distal Tree); ids 4–7 are 2× scaled "XL" versions of those with a 2× longer guidewire (`guidewire_scale: 2.0`). Each has 5 scored targets G1–G5 and distractor branches. Mirror variants 0–3 are pure transforms.

## 4. Architecture (Motion Scaling path)

```
physical device ──serial 115200── input/motion_scale_device.py (MotionScaleDevice)
                                        │  "distance_mm,rotation_deg\n" ~every 200 ms
                                        ▼
        input/motion_scale_controller.py (MotionScaleInputController, SOFA Controller)
           homing, scaling, deadband, per-step limiter, rotation
                                        ▼
        guidewire_controller.py GuidewireCommandController  ──►  BeamAdapter
                                        ▲
        sim/scene.py build_scene()  (shared with keyboard_control.py)
           phantom mesh (sim/phantoms/*, cached in .mesh_cache/), guidewire (sim/guidewire.py),
           LCPConstraintSolver(computeConstraintForces=True), camera framing
              ├─ sim/force_feedback.py ForceFeedbackController ──UDP 5557 kind=force──┐
              └─ sim/scene_stream.py SceneStreamController ──UDP 5557 kind=wire/scene─┤
                                                                                      ▼
                                              tools/force_display.py (separate process, stdlib only)
                                              HTTP :8765   /  (experimenter), /participant,
                                              /wire, /geometry, /state, POST /command ──UDP 5558──► sim/remote_keys.py
```

Key files (all paths relative to the repo):
| File | Role |
|---|---|
| `motion_scale_control.py` | SOFA `createScene` + standalone `main()` for the study; reads `MS_PORT`, `MS_MAX_STEP_MM`, `MS_MAX_STEP_DEG`, `MS_RECONNECT_S`, `MS_LOG` |
| `input/motion_scale_protocol.py` | SOFA-free parsing of the serial line; authoritative protocol notes (derived from the `.ino`) |
| `input/motion_scale_device.py` | pyserial reader: auto port, reconnect every 2 s, buffer clear, `generation` counter |
| `input/motion_scale_controller.py` | scaling, homing, deadband, limiter (see §5) |
| `input/motion_scale_log.py` | crash-safe line-flushed CSV in `logs/motion_scale_*.csv` (events: note/reading/bad_line/step) |
| `sim/scene.py` | builds the whole scene; `frame_camera` (front view default; `SOFA_VIEW=top`) |
| `sim/guidewire.py`, `sim/phantoms/{engine,networks}.py` | guidewire + 8 phantoms, marching-tetrahedra mesh, mesh cache |
| `sim/views.py` | the participant views: single source of truth (pure Python) |
| `sim/force_model.py`, `sim/force_feedback.py` | contact forces → mN values |
| `sim/scene_stream.py` | streams wire node positions + scene to the display |
| `tools/force_display.py`, `tools/participant.html` | experimenter page, participant fluoroscopy page |
| `MS_ID_Final/MS_ID_Final.ino` | device firmware (authoritative for units/direction) |
| `PROGRESS.md` | long running log (401 lines); detail behind everything here |
| `legacy/` | old standalone scripts, ignore |

## 5. Device protocol and input semantics

- 115200 baud, newline-terminated ASCII: `distance_mm,rotation_deg`, about every 200 ms, **both relative to the device's own power-on zero** (not deltas). Distance is continuous/unbounded on the host side (the firmware re-anchors its internal offset on wrap; the mechanism has about ±72 mm of travel per throw, 8.98 mm per radian). Sign is used as the device reports it: positive = deeper insertion.
- **Homing**: the controller waits for the first real reading and sets the offset so the wire stays where it is. On each (re)connect (`device.generation` changes) it re-homes, because a replugged device has a new zero. No device on launch is fine: the scene loads and the wire stays put until a device appears (auto-detected within ~2 s).
- **Auto port**: first match of `/dev/tty.usbserial*`, `usbmodem*`, `wchusbserial*`, `SLAB_USBtoUART*` (that priority). Set `MS_PORT` to override.
- **Scaling**: target insertion = scaled device distance; target rotation = scaled device rotation.
- **Deadband**: `MIN_INSERTION_STEP_MM = 0.05`. BeamAdapter reads out of bounds if `xtip` changes by ~0.01 mm in one step.
- **Per-step limiter** (new, important): `MAX_INSERTION_STEP_MM = 0.5`, `MAX_ROTATION_STEP_DEG = 5.0`. The wire still follows the device's absolute position but ramps toward it. Reasons: a single-step forward jump of ~40 mm, or pushing the tip into a branch end at 1 mm/step, makes BeamAdapter numerically explode (node spacing 10²–10⁴ mm). A stalled simulation delivers seconds of device motion in one step, which is exactly that jump. Consequence: on slow scenes (XL phantoms, ~18 steps/s ≈ 9 mm/s max wire speed) a fast hand is followed with lag. Tune with `MS_MAX_STEP_MM` / `MS_MAX_STEP_DEG` (`0` or `off` disables, not recommended). **This lag is a likely study-validity issue at high scale ratios; decide deliberately** (see §8).

## 6. Forces (display only for now)

No haptic device exists yet. `LCPConstraintSolver computeConstraintForces=True` gives `constraintForces`, which is **force/dt**, so `ForceModel.update` multiplies by dt. Units assumed: `youngModulus=45000` read as MPa → one force unit = N (`FORCE_UNIT_TO_MN = 1000`). Two quantities, smoothed with a 50 ms time constant:
- **Wall contact force** = sum of normal components over active contacts (also max single contact and contact count).
- **Insertion resistance** = wall friction (tangential contact forces) + a modelled introducer/valve friction of 10 mN (`FF_VALVE_MN`), signed by insertion velocity.

Measured magnitudes: free navigation is tiny (phantom 3: median 0.001 mN, max 0.75 mN; phantom 5 XL: median 0.35 mN, max 6.8 mN); a jammed wire at a branch end shows 26–100 mN. The display's two bar graphs default to a **100 mN** full scale (`--wall-max-mN`, `--insertion-max-mN`, page selector). These are not calibrated clinical values: the unit reading, introducer term, and friction coefficient (`FF_MU` retargets only the reported value) are assumptions. A future haptic driver can read `rootNode.force_feedback.sample`. Env: `FF_HOST`, `FF_PORT`, `FF_SEND_HZ` (30), `FF_DISABLE=1`, `FF_PRINT=1`.

## 7. Participant view

- Defined once in `sim/views.py`. Active views: **top and front only** (isometric basis exists but is switched off; to re-enable add it to `VIEW_NAMES` and add a panel to `tools/participant.html`).
- Convention (the user's explicit requirement): the participant moves the device left-to-right, so the **entrance is on the RIGHT and branch end points on the LEFT**; world +Z (insertion axis) points left in every view. Front looks along +Y (right=−Z, up=+X); top looks along −X (right=−Z, up=+Y). `tests/test_views.py` proves this for all 8 phantoms × 4 variants × both views.
- `tools/participant.html` is styled as a **fluoroscopy image, strictly greyscale** (the user's most recent explicit request): grey field with mottling and animated noise, dark contrast-filled vessels with scatter halo, a very dark radiopaque wire with a short temporal trail and tip, vignette to black, white monospace overlays (view name, ENTRANCE arrow, scale bar, ring markers for targets G1–G5), header "GUIDEWIRE NAVIGATION" with phantom name and live "INSERTION x MM". Top above front on one shared scale, 30 fps, polls `/wire` every 33 ms. No colour anywhere.
- The geometry comes over UDP with the wire (`kind: scene`, resent every 2 s) so the page always draws the exact simulation it shows. `run/scene.json` is only a fallback (gitignored).
- The SOFA window follows the same convention (camera framed on the front view). The SOFA window itself has never been viewed by a human-readable screenshot in this project's recent sessions, only via camera matrices.

## 8. State of validation and what is NOT verified

Verified (automated, last full run all passing):
`tests/test_views.py` (8), `tests/test_force_model.py` (7), `tests/test_motion_scale_protocol.py` (5), `tests/validate_motion_limits.py`, `tests/validate_scene_stream.py`, `tests/validate_force_feedback.py`, `tests/validate_remote_keys.py`, `tests/validate_entry_points.py` (sets `MS_LOG=0`), `tests/validate_hardware_loop.py` (real protocol + real pyserial over a pseudo-terminal), `tests/validate_scene.py` (8 phantoms × 4 variants = 32 combos), `tests/validate_burst_input.py` (wall-escape regression; run first after any geometry change).
Run SOFA-dependent ones after `source scripts/sofa_env.sh`, e.g. `python3 tests/validate_scene.py`. SOFA-free ones run with plain `python3`.

Live check on 2 Dec with a stand-in device (scripted trial) on phantom 3, 1:1: after the limiter fix, a 150 s run reached 123 mm insertion (past the 105 mm push that had blown up the previous demo) with worst node spacing 1.05 mm: **HEALTHY**.

**NOT verified (no real hardware was attached in these sessions):**
1. Sign/scale/feel of the real device, deadband and homing on the physical device, unplug behaviour on a real USB port (a pty can't raise the OS error; it was emulated by closing the port).
2. XL phantoms (ids 4–7) have never been tried interactively by the user; only automated tests.
3. Whether the 0.5 mm/step limiter lag is acceptable to participants, especially at high translation scales.
4. The force magnitudes and units are model assumptions, not measurements.
5. The SOFA window rendering has never been viewed (only the browser participant page and the camera matrices).

## 9. Suggested next actions (in priority order)

1. **Recreate the environment** (§2) and run `python3 tests/test_views.py` and `python3 tests/test_force_model.py` (no SOFA), then the SOFA-dependent validations. Fix `SOFA_ROOT` first if SOFA lives elsewhere.
2. **Get the uncommitted work under version control** if it isn't already (ask the owner before committing/pushing).
3. **Plug in the real device** and run `sh scripts/launch_motion_scale.sh --phantom=0`. Check `logs/motion_scale_*.csv` for readings. Watch for: direction of insertion, rotation direction, whether the wire reacts at all (the deadband/homing paths), 200 ms update granularity, and stability when moving fast. If motion is inverted, do **not** reinterpret in the protocol layer (that module deliberately uses the device's sign as-is); flip with a negative scale or a controller option, and tell the owner.
4. **Decide the limiter policy** with the owner: lag-free is impossible without the BeamAdapter explosion; options are interpolating device readings, raising `MS_MAX_STEP_MM` per phantom, or speeding up the simulation (XL runs ~18 steps/s).
5. **Likely further owner requirements** (they said this was "the first of several points" for making the sim reliable for participants): forces and trial controls on the participant page; trial start/stop/logging of targets reached and times; per-view scale settings (on wide screens the vessel fills only about half the width because both views share one scale); possibly the isometric view back; a real haptic driver for the force output.
6. Try each XL phantom interactively with the owner.

## 10. Conventions to respect

- Treat the owner's decisions as settled: top + front only, entrance on the right, black-and-white fluoroscopy look, forces as bar graphs (bar fully coloured at the configured maximum force), 8 phantoms (0–7).
- Never claim hardware validation without an attached device. Report failing tests plainly.
- Don't commit or push unless asked; don't change git identity.
- Use `sh` to run scripts, repeated `--argv` for runSofa options, and `-g imgui`.
- Logs go to `logs/`, mesh cache in `.mesh_cache/`, scene file in `run/` (all gitignored).
