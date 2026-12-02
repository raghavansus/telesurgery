# Keyboard-only participant display

With a matching SOFA 26.06 / SofaPython3 Python environment and BeamAdapter installed, run from the repository root:

    export SOFA_ROOT=/path/to/sofa
    sh scripts/launch_participant.sh --phantom=3 --variant=0

Open `http://127.0.0.1:8765/` in the operator window and focus it. Press **D** to insert, **A** to retract, **E** to rotate positively, and **Q** to rotate negatively. Open `http://127.0.0.1:8765/participant` in a separate window or on the participant monitor. No serial device or SOFA desktop window is needed. On a different machine, use a local tunnel rather than exposing the loopback control service to a network.

The participant image is a fluoroscopy-style simulation, not a calibrated radiograph. The top and front views share a scale and horizontal insertion axis. The last valid image is held if telemetry stalls, and frames are shown only against matching geometry. Force estimates stay on the operator display.

Optional environment overrides: `DISPLAY_HTTP_PORT` (8765), `FF_PORT` (5557), `RK_PORT` (5558), `SOFA_PYTHON`, `DISPLAY_PYTHON`, `PHANTOM_MESH_CACHE_DIR`, and `SCENE_FILE`. The first initialization builds the mesh; later launches reuse it. NumPy accelerates sampling when available; the pure-Python path is retained for environments without NumPy.

## Physical controller

Use a native SOFA build matching the machine's architecture and a matching Python with `pyserial` and NumPy installed. Select the verified serial path explicitly; the existing auto-detection is macOS-specific.

    PARTICIPANT_INPUT=serial MS_PORT=/dev/ttyACM0 \
      sh scripts/launch_participant.sh --phantom=3 --variant=0 --baud=115200

On macOS use the actual callout device, e.g. `/dev/cu.usbserial-10`. The first valid controller reading sets zero; keep the controller still until it homes. The `/` page shows forces and telemetry; its keyboard buttons do not drive the serial scene. The participant URL stays `/participant`. This launcher preserves the study controller's default per-step limits.

### Docker on macOS

If USB is available to the Mac but not the Linux container, run `tools/relay_usbserial.py` on the Mac with the container ID, the Mac serial path, `--target` pointing into a private writable directory inside the container, and `--container-user` set to the same Linux user/UID that runs SOFA. Leave the relay terminal open and set `MS_PORT` to that target path inside the container. Close any serial monitor using the same Mac device before opening the relay. Example from the Mac:

    python3 tools/relay_usbserial.py "$CID" /dev/cu.usbserial-10 \
      --target "$CONTAINER_SERIAL_PATH" --container-user "$SOFA_USER"
    # In a separate Mac terminal, relay the internal loopback HTTP server:
    python3 tools/view_docker_demo.py "$CID" --port 8765 --container-port 8765

Both helpers use `docker exec`; the viewer binds only to the Mac's loopback interface. Press Ctrl+C to stop either relay. Keep the Mac and container running during a session. On Linux, a serial device passed through at container creation can be used directly instead.

### Native ARM64 SOFA

The SOFA 26.06 Linux x86-64 bundle is not native on ARM64. For the tested setup, build SOFA from `v26.06.00` (`7c18e95d5c5f2839079892c69e7d89a313c79603`) with CPython 3.12, OpenGL support, SofaPython3 and BeamAdapter. `SOFA_WITH_OPENGL=ON` is required even in browser-only mode because the shared scene instantiates `OglModel`. For a source build, enable `SOFA_FETCH_SOFAPYTHON3`, `PLUGIN_SOFAPYTHON3`, `SOFA_FETCH_BEAMADAPTER`, and `PLUGIN_BEAMADAPTER`; pass the path to the matching interpreter as `Python_EXECUTABLE`. Make sure `import Sofa, SofaRuntime, serial, numpy` works and all scene plugins are built before launching. For an uninstalled build tree, expose `<build>/lib`, `<build>/lib/python3/site-packages`, and `<build>/lib` through the platform library path, `PYTHONPATH`, and `SOFA_PLUGIN_PATH`, respectively. Keep binaries, mesh caches, participant logs, and device state out of Git.

For an automated startup/shutdown check:

    sh scripts/launch_participant.sh --phantom=3 --steps=3

The native SOFA inspector is still available via `sh scripts/launch_keyboard_control.sh --phantom=3 --variant=0` on a machine with a display; it uses ImGui. Use the browser launcher for the participant session.

Focused regressions: `python3 tests/test_mesh_acceleration.py` (requires NumPy), `python3 tests/test_display_transport.py`, and `node --test tests/test_participant.js`.
