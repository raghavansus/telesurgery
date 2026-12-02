"""
motion_scale_control.py — Motion Scaling device-controlled guidewire
simulation.

Run interactively through SOFA's own GUI (recommended). See
keyboard_control.py's docstring for why both `-l SofaPython3` and
`-g imgui` (not `-g glfw`) are required on this project's local SOFA
build -- the same requirements and the same standalone-launch
rendering caveat both apply here too:

    source scripts/sofa_env.sh
    MS_PORT=/dev/tty.usbserial-XXXX runSofa -l SofaPython3 -g imgui motion_scale_control.py
    (several options: repeat --argv for each, e.g. --argv --phantom=2 --argv --translation-scale=0.5)

or standalone:

    source scripts/sofa_env.sh
    python3 motion_scale_control.py --port /dev/tty.usbserial-XXXX \\
        --phantom 0 --translation-scale 1.0 --rotation-scale 1.0

Drives the guidewire from the physical Motion Scaling ID device's
serial stream (protocol derived from MS_ID_Final/MS_ID_Final.ino —
authoritative for units/direction/behavior; see
input/motion_scale_protocol.py for the exact parsing contract):
CSV lines "distance_mm,rotation_deg" at 115200 baud, both relative to
the device's own power-on zero.

This entry point builds the IDENTICAL shared simulation
keyboard_control.py does, via sim.scene.build_scene() — same
phantoms, same BeamAdapter guidewire, same physics, same
GuidewireCommandController. Only the input source differs: here it is
input.motion_scale_controller.MotionScaleInputController reading
input.motion_scale_device.MotionScaleDevice instead of SOFA key
events.

If no physical device is connected, the scene still loads; a warning
is printed and the guidewire simply will not move from device input
(hardware validation is then outstanding, per project policy of never
claiming hardware validation without the actual device attached).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sim.scene import build_scene, describe_phantoms, select_phantom
from sim.phantoms import PHANTOMS
from input.motion_scale_device import MotionScaleDevice, DEFAULT_BAUDRATE
from input.motion_scale_controller import (
    MAX_INSERTION_STEP_MM,
    MAX_ROTATION_STEP_DEG,
    MotionScaleInputController,
)
from input.motion_scale_log import MotionScaleLog

DEFAULT_PORT = os.environ.get("MS_PORT", "auto")


def _optional_float(name, default):
    """Env override; "0" or "off" disables the limit (not recommended)."""
    value = os.environ.get(name)
    if value is None:
        return default
    return None if value.strip().lower() in ("0", "off", "none") else float(value)


def _scale_from_env_or_argv(name, env_var, default, argv):
    value = float(os.environ.get(env_var, default))
    prefix = f"--{name}="
    for arg in argv:
        if arg.startswith(prefix):
            value = float(arg.split("=", 1)[1])
    return value


def _attach_motion_scale_input(rootNode, port, baudrate, translation_scale, rotation_scale):

    device = MotionScaleDevice(
        port=port,
        baudrate=baudrate,
        reconnect_interval_s=float(os.environ.get("MS_RECONNECT_S", 2.0)),
    )

    log = None
    if os.environ.get("MS_LOG", "1") != "0":
        log = MotionScaleLog()
        device.log = log
        log.note(
            f"phantom={rootNode.phantom_id} variant={rootNode.phantom_variant} "
            f"study_track={getattr(rootNode, 'study_track', None) or '-'} "
            f"port={port} baud={baudrate} "
            f"translation_scale={translation_scale} rotation_scale={rotation_scale} "
            f"max_insertable={rootNode.guidewire_command_controller.max_length:.1f}"
        )
        print(f"MOTION SCALE LOG | writing {log.path}")

    try:
        device.connect()
    except Exception as exc:
        if log:
            log.note(f"connect failed on {port}: {exc}")
        print(
            "MOTION SCALE DEVICE | WARNING: could not connect on "
            f"{port} ({exc}). The scene will load and keep retrying every "
            f"{device.reconnect_interval_s:.0f} s: plug the device in at any time and the "
            "wire starts following it (re-homed on its first reading)."
        )

    input_controller = MotionScaleInputController(
        name="MotionScaleInputController",
        command_controller=rootNode.guidewire_command_controller,
        device=device,
        translation_scale=translation_scale,
        rotation_scale=rotation_scale,
        log=log,
        max_step_mm=_optional_float("MS_MAX_STEP_MM", MAX_INSERTION_STEP_MM),
        max_step_deg=_optional_float("MS_MAX_STEP_DEG", MAX_ROTATION_STEP_DEG),
    )

    rootNode.addObject(input_controller)

    rootNode.motion_scale_device = device
    rootNode.motion_scale_input_controller = input_controller

    return device, input_controller


def createScene(rootNode):
    """Entry point used by `runSofa motion_scale_control.py`."""

    phantom_id, variant = select_phantom(sys.argv[1:])

    build_scene(rootNode, phantom_id=phantom_id, variant=variant,
                study_track=os.environ.get("STUDY_TRACK") or None)

    port = os.environ.get("MS_PORT", DEFAULT_PORT)
    baudrate = int(os.environ.get("MS_BAUD", DEFAULT_BAUDRATE))
    translation_scale = _scale_from_env_or_argv(
        "translation-scale", "MS_TRANSLATION_SCALE", 1.0, sys.argv[1:]
    )
    rotation_scale = _scale_from_env_or_argv(
        "rotation-scale", "MS_ROTATION_SCALE", 1.0, sys.argv[1:]
    )

    _attach_motion_scale_input(
        rootNode, port, baudrate, translation_scale, rotation_scale
    )

    print(
        "MOTION SCALE CONTROL | "
        f"port={port} baud={baudrate} | "
        f"translation_scale={translation_scale} rotation_scale={rotation_scale}"
    )
    print("Available phantoms:")
    print(describe_phantoms())

    return rootNode


def main():
    import argparse
    import time

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--phantom", type=int, default=0,
        choices=[entry["id"] for entry in PHANTOMS],
    )
    parser.add_argument("--variant", type=int, default=0, choices=[0, 1, 2, 3])
    parser.add_argument("--port", type=str, default=DEFAULT_PORT)
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUDRATE)
    parser.add_argument("--translation-scale", type=float, default=1.0)
    parser.add_argument("--rotation-scale", type=float, default=1.0)
    parser.add_argument("--headless", action="store_true",
                        help="run the serial simulation without a SOFA window")
    parser.add_argument("--steps", type=int, help="stop after this many headless steps")
    args = parser.parse_args()
    if args.steps is not None and (not args.headless or args.steps < 1):
        parser.error("--steps requires --headless and a positive count")

    os.environ["PHANTOM_ID"] = str(args.phantom)
    os.environ["PHANTOM_VARIANT"] = str(args.variant)
    os.environ["MS_PORT"] = args.port
    os.environ["MS_BAUD"] = str(args.baud)
    os.environ["MS_TRANSLATION_SCALE"] = str(args.translation_scale)
    os.environ["MS_ROTATION_SCALE"] = str(args.rotation_scale)

    import Sofa
    import Sofa.Simulation

    root = Sofa.Core.Node("root")
    if args.headless:
        createScene(root)
        Sofa.Simulation.init(root)
        print("HARDWARE SIMULATION READY", flush=True)
        steps = 0
        try:
            while args.steps is None or steps < args.steps:
                started = time.monotonic()
                dt = float(root.dt.value)
                Sofa.Simulation.animate(root, dt)
                steps += 1
                time.sleep(max(0, dt - (time.monotonic() - started)))
        except KeyboardInterrupt:
            pass
        finally:
            Sofa.Simulation.unload(root)
        print(f"HARDWARE SIMULATION STOPPED | steps={steps}", flush=True)
        return

    import Sofa.Gui

    # See keyboard_control.py's main() for a known limitation of this
    # standalone launch path on this local SOFA build: prefer
    # `runSofa -l SofaPython3 motion_scale_control.py` if this window
    # shows only a blank background grid.
    root.addObject("RequiredPlugin", pluginName=["SofaGLFW"])

    createScene(root)

    Sofa.Simulation.init(root)

    Sofa.Gui.GUIManager.Init("motion_scale_control", "glfw")
    Sofa.Gui.GUIManager.createGUI(root, __file__)
    Sofa.Gui.GUIManager.SetDimension(1080, 1080)
    print("SOFA GUI WINDOW READY", flush=True)
    Sofa.Gui.GUIManager.MainLoop(root)
    Sofa.Gui.GUIManager.closeGUI()


if __name__ == "__main__":
    main()
