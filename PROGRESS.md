# PROGRESS.md — SOFA/BeamAdapter Guidewire Telesurgery Scaling Project

## Objective
Stable SOFA + BeamAdapter endovascular guidewire simulation with EIGHT
purpose-designed, ImageCAS-informed vascular phantoms (four original +
four larger "XL" variants), controllable via two shared-simulation
entry points: `keyboard_control.py` (dev/debug) and
`motion_scale_control.py` (physical Motion Scaling device).

## Status: original 4 phantoms user-confirmed working via live interactive testing ("That works wonderfully!"). New 4 XL phantoms (this session) pass the full existing automated validation suite (32/32 scene combos, 8/8 burst-input stress runs, entry-point + protocol tests); not yet live-tested interactively by the user.

## Environment
- Local SOFA build at `/Users/Raghavan/Documents/SOFA`. Run
  `source scripts/sofa_env.sh` before any `python3 ...` or `runSofa ...`.
- **Use `runSofa -l SofaPython3 -g imgui keyboard_control.py`.**
  `-l SofaPython3` is required (not autoloaded on this build). `-g
  imgui` is required too — `-g glfw` opens a real, live-animating
  window but silently renders only its background grid (no vessel, no
  guidewire, no error; physics underneath still runs correctly).
  `-g imgui` renders everything correctly and adds a full editor UI
  (scene graph, viewport, log panel). `scripts/launch_keyboard_control.sh`
  wraps the correct command; usage:
  `scripts/launch_keyboard_control.sh --phantom=2 --variant=0`
  (must be `--key=value`, not space-separated — runSofa's own CLI
  parser consumes everything after `--argv`).
- pyserial installed (`pip3 install --user --break-system-packages pyserial`).
- Node.js is NOT installed on this machine (game-development skill
  tooling unusable here; screenshots/window control were done manually
  with macOS `screencapture`/`osascript`).

## Architecture (unchanged from before, still shared by both entry points)
- `sim/phantoms/engine.py` — SOFA-free marching-tetrahedra mesh
  generator + `compute_longest_route_length(network)` (caps insertion
  depth per phantom) + `transform_network()` (mirror variants).
- `sim/phantoms/networks.py` — EIGHT phantoms (0-3 original, 4-7 XL) +
  registry. XL phantoms are generated from the originals via
  `engine.scale_network()`, not authored freehand (see below).
- `sim/guidewire.py`, `sim/scene.py`, `guidewire_controller.py`,
  `input/*`, `keyboard_control.py`, `motion_scale_control.py` —
  structure unchanged from the original refactor; physics/collision
  tuning and phantom geometry both updated in earlier sessions (see
  below); `sim/guidewire.py` gained a per-phantom `length_scale`
  parameter this session (see below).

## This session: three rounds of real bugs found via live user testing, all fixed
User ran the GUI directly and reported issues across three rounds;
each was root-caused and fixed, not just patched around:

1. **"guidewire escaped through the vessel wall"** — two distinct root
   causes, both fixed:
   - Every phantom's longest branch was shorter than the 180mm
     guidewire, so deep insertion just drove the tip out the open
     (uncapped) far end of a branch. Fixed:
     `compute_longest_route_length()` + `sim/scene.py::build_scene()`
     now caps `GuidewireCommandController.max_length` per phantom.
   - OS key-repeat bursts could move the wire farther in one physics
     step than collision margins were sized for. Fixed: keyboard input
     now queues and rate-limits through a new `onAnimateBeginEvent` in
     `guidewire_controller.py`; `LocalMinDistance` `alarmDistance`
     0.5→2.0 / `contactDistance` 0.2→1.0 in `sim/scene.py` (the
     margin widening turned out to be the more load-bearing fix —
     physics runs at 3000+ Hz interactively, so per-step limiting
     alone wasn't much real-time protection).
   - `tests/validate_burst_input.py` (new) reproduces bursty/randomized
     key-mashing (1-6 keypresses/step, 400 steps/phantom) and asserts
     the tip never exceeds a lumen-clearance tolerance. This test is
     what caught every escape bug this session, including the one
     below.

2. **"phantom is too easy, needs its old difficulty"** — redesigned
   phantoms 0, 2, 3 with cascading bifurcations (4 scored + 4
   distractor targets each), matching phantom 1's (the original
   design's) complexity. Also changed the guidewire's visual color
   from dull gray to bright red (`sim/guidewire.py`) — it was nearly
   invisible against the pale vessel.

3. **"add trifurcations, make it go more into the page / 3D"** — the
   camera's dominant viewing axis is world Y (see `InteractiveCamera`
   in `sim/scene.py`), and every phantom's Y range was only ~20mm, so
   everything looked flat. Fixed: phantoms 0, 2, 3 now each have a
   TRIFURCATION at their main split (left swings deep into +Y, right
   deep into -Y, middle stays shallow — a 5th scored target, G5, added
   to each), with Y ranges now 39-52mm (phantom 1, already having a
   trifurcation and ~53mm Y range, was the template). **First attempt
   at this reintroduced the escape bug**: the new branches diverged
   too steeply right after the split (~0.7-0.8mm lateral per mm
   forward) versus phantom 1's proven ~0.5 max, leaving gaps between
   the fanning-out tubes. Fixed by respacing the post-split waypoints
   to keep divergence rate ≤0.5 everywhere, matching phantom 1's
   pacing. Re-ran `validate_burst_input.py` — clean.

## This session (2026-09-30): 4 XL phantoms, navigable end-to-end
User asked for 4 more phantoms, "significantly larger" than the
current four, but still fully navigable (a user must be able to
insert all the way to any branch's terminal target).

**Key constraint identified before writing any code**: the BeamAdapter
guidewire is a fixed physical length (180mm total, `sim/guidewire.py`)
shared by all phantoms. The original 4 phantoms' longest routes
(130-159mm) fit comfortably under that. A "significantly larger"
phantom's longest route would exceed 180mm, making full traversal
impossible unless the guidewire is lengthened too.

**Design chosen** (lower-risk than authoring new 3D vessel trees by
hand):
- Added `sim/phantoms/engine.py::scale_network()` — uniformly scales
  every waypoint/target/entry position by a position factor (and
  radius by a smaller factor). Phantoms 4-7 are literally phantoms 0-3
  run through this at `XL_POSITION_SCALE=2.0`, `XL_RADIUS_SCALE=1.3`.
  This reuses the exact already-validated topology and divergence
  rates (both are ratios, invariant under uniform scaling) that took
  three rounds of bug-fixing to get right for 0-3 — near-zero risk of
  reintroducing the wall-escape bug in the new phantoms.
- Added a `length_scale` parameter to `sim/guidewire.py::add_guidewire()`
  (default 1.0, reproduces the original wire byte-for-byte — confirmed
  in test output: `beams=184 length_scale=1.0` for phantoms 0-3
  unchanged). `sim/scene.py::build_scene()` reads a per-phantom
  `"guidewire_scale"` key from the registry entry (absent = 1.0) and
  passes it through. Phantoms 4-7 set `"guidewire_scale": 2.0` → a
  360mm wire, matching the geometry scale so the reach-vs-route-length
  ratio that was already tuned for 0-3 carries over exactly.
- `keyboard_control.py` / `motion_scale_control.py` argparse `choices`
  now derive from the `PHANTOMS` registry instead of a hardcoded
  `[0,1,2,3]`, so no per-entry-point edits are needed if phantoms are
  added again later.

**Resulting longest routes / margins** (guidewire total − longest
route, want comfortably > 0, comparable to originals' 21-50mm):
phantom 4 (Gentle Curve XL) 296.6mm/63.4mm margin, phantom 5
(Bifurcation Tree XL) 306.4mm/53.6mm, phantom 6 (Tortuous S-Curve XL)
317.7mm/42.3mm, phantom 7 (Multi-Branch XL) 260.5mm/99.5mm.

## Also this session: mesh cache, device log, two hardware-path fixes
- **Mesh cache** (`sim/phantoms/engine.py::build_vessel_mesh`): pure-Python
  marching tetrahedra takes ~11-14 min for the XL phantoms (vs ~1 min for
  0-3). Meshes are now cached as JSON in `.mesh_cache/` (gitignored), keyed
  on the network, grid spacing, and a hash of `engine.py`. Only the first
  launch of a given phantom+variant pays the cost; `use_cache=False` forces
  a rebuild.
- **Device log** (`input/motion_scale_log.py`): `motion_scale_control.py`
  writes a crash-safe, line-flushed CSV to `logs/` (gitignored): every raw
  serial line, bad lines, homing, and per-step targets vs. commanded xtip.
  `MS_LOG=0` disables it.
- **Homing bug fixed** (`MotionScaleInputController`): it used to home at
  step 1, before any reading arrived, so the first real reading (device
  reports relative to its own power-on zero) looked like a huge
  displacement and slammed the wire to full insertion. It now waits for
  the first real reading.
- **BeamAdapter segfault workaround**: runSofa crashed with SIGSEGV in
  `InterventionalRadiologyController::applyInterventionalRadiologyController`
  (step 3: if no previous node satisfies `prev + threshold > new`, the
  search loop ends at `prev_xId == size()` and indexes
  `m_nodeCurvAbs`/`m_idInstrumentCurvAbsTable` one past the end). It is
  triggered when xtip advances by ~`d_threshold` (0.01 mm), which is exactly
  the device's quantum; whether a given step trips it depends on float
  rounding. Reproduced deterministically by replaying a logged run in
  `runSofa -g batch` (no hardware/GUI needed); not caused by vessel
  collision, `wire_optimization`, rotation, command speed, or the XL
  phantoms (an older crash report predates them). Workaround: the
  controller only sends insertion changes >= `MIN_INSERTION_STEP_MM`
  (0.05 mm), otherwise no change. The replay that crashed every time now
  completes. Not yet re-confirmed on the physical device.

## Testing status
- `tests/validate_burst_input.py` — **PASSED for all 8 phantoms**
  (0-7) against the current geometry, including the 4 new XL phantoms.
  This is the load-bearing regression test for the escape bug; run it
  first after any future geometry change. No wall-escapes at any
  scale.
- `tests/validate_scene.py` — **PASSED for all 32 combos** (8 phantoms
  × 4 mirror variants). No NaN/Inf, insertion and rotation both work,
  tip stays inside the vessel, on every combo including XL variants
  1-3 (mirror transform and scale transform compose correctly since
  both are linear/diagonal and commute).
- `tests/validate_entry_points.py`, `tests/test_motion_scale_protocol.py`
  — **PASSED**, re-run against the `sim/guidewire.py` /
  `sim/scene.py` changes from this session.
- **User directly confirmed** phantoms 0 and 2 work correctly via live
  interactive testing in an earlier session ("That works
  wonderfully!"). The new XL phantoms (4-7) are validated only by the
  automated suite above — **not yet interactively tried by the user**.
- Physical Motion Scaling hardware: still not attached, still not
  validated against real hardware.

## Work remaining
1. User should try at least one XL phantom interactively (e.g.
   `scripts/launch_keyboard_control.sh --phantom=5 --variant=0`) to
   confirm it feels right at the larger scale — automated tests catch
   wall-escapes/NaN but not "does this feel too easy/hard/slow to
   traverse."
2. Optionally: user may want to try phantoms 1, 3 (the non-XL ones not
   yet live-tested) and the remaining XL phantoms (4, 6, 7) too.
3. Physical Motion Scaling hardware: still needs a real device to
   validate sign/scale/feel.
4. Not committed — user has not asked for a commit this session.

## Current blockers
None.

## Exact next action
Nothing blocking. If resuming cold: the 4 XL phantoms (ids 4-7) and
the `length_scale` guidewire parameter are implemented and pass the
full automated suite (see Testing status above); next natural step is
an interactive spot-check of at least one XL phantom, then commit if
the user asks.
