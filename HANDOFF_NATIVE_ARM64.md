# Handoff: native ARM64 hardware and participant preview

This document supplements `HANDOFF_MOTION_SCALING.md`. Use the `force_scaling_study` branch; `main` is not the experiment branch. See [PARTICIPANT_DISPLAY.md](PARTICIPANT_DISPLAY.md) for launch and Docker relay commands.

## What works

- The serial controller sends absolute `distance_mm,rotation_deg` at 115200 baud. The motion-scale controller homes on the first valid reading, maps the two axes independently, and advances toward the latest absolute target. The default caps are 0.5 mm and 5° per physics step. The 0.05 mm insertion deadband avoids very small BeamAdapter commands; do not remove that workaround casually.
- Keyboard and serial input both drive the same SOFA 26.06/BeamAdapter scene. Browser-only launch does not need an X server. `/participant` shows aligned greyscale top/front views, with entrance on the right. `/` is for the experimenter: force estimates, telemetry, and optional keyboard input. The bars are model output, not calibrated measurements. In serial mode, drive the wire with the physical controller, not with the web keyboard buttons.
- On the tested ARM64 Linux container, the native build imported SofaPython3, loaded BeamAdapter, and initialized the real collision scene. The Mac controller was connected through a host serial relay; the native live run showed valid continuous readings, successful homing, and changing simulated wire telemetry. The operator reported that the hardware preview was responsive. This was a dry run, not a formal latency or calibration trial.

## Launch

Use a SOFA build matching the host architecture and the Python ABI that SofaPython3 was built against. Activate that Python environment first. Set `SOFA_ROOT` and the library/import search paths as described in [PARTICIPANT_DISPLAY.md](PARTICIPANT_DISPLAY.md). Then, from the repo root:

```sh
# Keyboard only: focus the operator page and use D/A/E/Q.
sh scripts/launch_participant.sh --phantom=3 --variant=0

# Physical controller: replace the path with the verified device or Docker PTY.
PARTICIPANT_INPUT=serial MS_PORT=/path/to/serial \
  sh scripts/launch_participant.sh --phantom=3 --variant=0 --baud=115200 \
    --translation-scale=1.0 --rotation-scale=1.0
```

Default participant URL: `http://127.0.0.1:8765/participant`; operator URL: `http://127.0.0.1:8765/`. Keep the controller still while it homes. For a second independent run, use distinct `DISPLAY_HTTP_PORT`, `FF_PORT`, `RK_PORT`, `SCENE_FILE`, and `MS_LOG_DIR` values. `MS_PORT=auto` does not detect the usual Linux `/dev/ttyACM*` and `/dev/ttyUSB*` devices; set the actual port on Linux. If USB is on a Mac outside Docker, use the two helpers in `tools/`. Run the serial relay worker as the same Linux user that runs SOFA, and keep both host relay terminals open. A relay that creates a PTY owned by another user can look connected on the Mac while SOFA reports `Permission denied` in the container.

## Native build notes

Use SOFA `v26.06.00`, commit `7c18e95d5c5f2839079892c69e7d89a313c79603`. The tested build used CPython 3.12 and pybind11 2.12.0. Enable `SOFA_WITH_OPENGL`, `SOFA_FETCH_SOFAPYTHON3`, `PLUGIN_SOFAPYTHON3`, `SOFA_FETCH_BEAMADAPTER`, and `PLUGIN_BEAMADAPTER`. `SOFA_WITH_OPENGL=ON` is needed for `Sofa.GL.Component.Rendering3D` and scene `OglModel` objects even without a SOFA desktop window. Do not assume a successful CMake configure or `runSofa --help` means the runtime works.

When using Ninja to build selected targets instead of building everything, include `libSofaPython3.so`, `Bindings.Sofa.Core`, `Bindings.Sofa.Helper`, `Bindings.Sofa.Simulation`, `Bindings.Sofa.Types`, `Bindings.SofaTypes` (a separate target), `Bindings.SofaRuntime`, and all the plugins listed in `sim/scene.py:configure_root`. Check `import Sofa, SofaRuntime, numpy, serial`, actually load BeamAdapter and Rendering3D, and initialize the scene. Prefer a regular user-local install rather than committing a build tree. If using the uninstalled build tree, set `PYTHONPATH` to its `lib/python3/site-packages` and add `lib` to `SOFA_PLUGIN_PATH` and the operating system's dynamic library path. Neither browser mode requires SofaImGui; the existing optional SOFA desktop launcher uses `-g imgui`.

## Performance and implementation

| Phantom 3 replay | Emulated x86-64 on ARM64 | Native ARM64 |
|---|---:|---:|
| 23 mm insertion, median physics step | 201 ms | 8.0 ms |
| 80.5 mm insertion, median physics step | 688 ms | 23.4 ms |

These are offline solver measurements, not end-to-end hardware latency. The final wire tip differed by less than 0.001 mm at 80.5 mm; the exact contact count was not identical between builds. A short native live spot check near startup observed wire frames about every 42 ms. The controller itself emits readings about every 200 ms. Compare authoritative solver frames, controller sample cadence, and visual latency separately. Avoid running both simulators while timing either one on a constrained machine.

- `sim/phantoms/engine.py`: vectorized cold mesh sampling with NumPy, unchanged triangulation and scalar fallback. Phantom 3 cold build measured 61.082 s versus 1.401 s with exactly matching vertices and triangle order in the benchmark.
- `tools/force_display.py` and `tools/participant.html`: support full XL UDP frames, reject stale or mismatched scene frames, freeze the last image on dropout, and interpolate between confirmed positions without extrapolation. This improves display smoothness, not physics throughput.
- `sim/remote_keys.py`: coalesces live browser key repeats per axis before the physics step so commands do not replay in a long queue. The participant launcher defaults to collision hierarchy depth 14; geometry and collision margins are unchanged, and non-participant scene defaults are unchanged.
- The explicit/built alternative constraint solve was much slower at depth in emulation; it was not adopted. A preliminary 1.0 mm insertion-cap replay reduced catch-up time, but it showed different transient tip positions and had a replay harness diagnostic error. The live study cap stayed at 0.5 mm.

## Checks and next steps

- Passed: SOFA-free views, force model, and protocol tests; NumPy mesh parity, XL display transport, keyboard repeat coalescing, browser interpolation/hold tests, and short native headless startup/shutdown in both input modes. SOFA emulation passed remote keys, entry points, force feedback, scene streaming, and motion limits.
- Not passed in emulation: burst-input and full scene sweep timed out (the sweep completed 17 of 32 cases). The pseudo-terminal serial regression failed an unrelated-to-startup log assertion in a logging-enabled run (five `step` lines where it expected more than five). Run the long checks natively and investigate the logging assertion before study use. Do not run the whole suite with `MS_LOG=0` because the serial regression expects logs.
- Before collecting participant data: verify deliberate insertion/retraction and rotation at the intended scales; measure device-to-display latency under deep and XL contact; check disconnect/reconnect and re-homing with a pending movement; and calibrate forces if reporting absolute physical values. Current source can keep applying the last target while a serial connection is absent until it is re-homed. Treat an unplug-during-ramp case as a priority bench check, not a validated behavior.
- Use `MS_LOG_DIR`, `SCENE_FILE`, and `PHANTOM_MESH_CACHE_DIR` to keep generated files in a runtime folder. Treat the logs as study data; do not commit participant logs, local device state, credentials, or compiled SOFA binaries.
