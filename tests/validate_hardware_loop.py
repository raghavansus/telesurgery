"""
Hardware-in-the-loop test without the hardware: a stand-in Motion Scaling device
on a pseudo-serial port speaks the real protocol (boot banner, then
"distance_mm,rotation_deg" lines) to the REAL motion_scale_control.createScene
through the REAL pyserial layer.

    source scripts/sofa_env.sh && python3 tests/validate_hardware_loop.py
"""

import csv
import glob
import math
import os
import pty
import sys
import tempfile
import threading
import time
import tty

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

LOG_DIR = tempfile.mkdtemp(prefix="ms_hw_loop_")
os.environ["MS_LOG_DIR"] = LOG_DIR
os.environ["FF_PORT"] = "59996"          # nobody listens; sends are fire-and-forget
os.environ["RK_DISABLE"] = "1"

import Sofa
import Sofa.Simulation

import motion_scale_control


class FakeDevice:
    """Writes the device's serial output to a pty at `hz` lines per second."""

    def __init__(self, hz=40.0, distance=240.0, rotation=-758.0):
        self.master, slave = pty.openpty()
        tty.setraw(slave)
        self.path = os.ttyname(slave)
        self._slave = slave                   # keep open so the line stays valid
        self.distance, self.rotation = distance, rotation   # power-on-relative, not zero
        self.hz = hz
        self._stop = False
        os.write(self.master, b"Basic Variables initialized\nSetup Complete\n")
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop:
            try:
                os.write(self.master, f"{self.distance:.2f},{self.rotation:.2f}\n".encode())
            except OSError:
                return
            time.sleep(1.0 / self.hz)

    def stop(self):
        self._stop = True
        for fd in (self.master, self._slave):
            try:
                os.close(fd)
            except OSError:
                pass


def build(device, phantom, translation_scale, rotation_scale):
    os.environ["MS_PORT"] = device.path
    sys.argv = [
        "motion_scale_control.py", f"--phantom={phantom}", "--variant=0",
        f"--translation-scale={translation_scale}", f"--rotation-scale={rotation_scale}",
    ]
    root = Sofa.Core.Node("root")
    motion_scale_control.createScene(root)
    Sofa.Simulation.init(root)
    return root


def run_until(root, condition, timeout=60.0):
    start = time.time()
    while time.time() - start < timeout:
        for _ in range(5):
            Sofa.Simulation.animate(root, root.dt.value)
        if condition():
            return True
    return False


def settle(root, seconds=1.0):
    run_until(root, lambda: False, timeout=seconds)


def test_homing_mapping_scaling_and_forces():
    device = FakeDevice()
    root = build(device, phantom=3, translation_scale=0.5, rotation_scale=1.0)
    cc = root.guidewire_command_controller
    ctrl = root.motion_scale_input_controller
    base = cc.get_insertion_depth()
    try:
        settle(root, 1.5)
        assert root.motion_scale_device.connected, "device did not connect through pyserial"
        # Opening a port flushes pending input and boards print their banner after the
        # open (it resets many of them), so send the banner now, mid-stream.
        os.write(device.master, b"Setup Complete\nBasic Variables initialized\n")
        settle(root, 0.3)
        assert abs(cc.get_insertion_depth() - base) < 1e-9, \
            "wire moved at startup: it must home on the device's first real reading"
        assert ctrl._zero_distance_mm == 240.0, ctrl._zero_distance_mm
        print("OK homes on the device's first real reading (no jump from its power-on offset)")

        # Sensor-noise sized wobble (0.01 mm quantum) must not reach BeamAdapter.
        device.distance = 240.01
        settle(root, 0.5)
        assert abs(cc.get_insertion_depth() - base) < 1e-9
        print("OK 0.01 mm device quantum is ignored (BeamAdapter out-of-bounds workaround)")

        # Move the device 30 mm in 1 mm increments, as a hand would; 0.5 scale -> 15 mm.
        for _ in range(30):
            device.distance += 1.0
            time.sleep(0.05)
        assert run_until(root, lambda: abs(cc.get_insertion_depth() - (base + 15.0)) < 0.06), cc.get_insertion_depth()
        print(f"OK translation_scale=0.5: 30 mm of device travel -> {cc.get_insertion_depth() - base:.2f} mm of wire")

        device.rotation += 40.0
        assert run_until(root, lambda: abs(cc.get_rotation_degrees() - 40.0) < 0.5), cc.get_rotation_degrees()
        print(f"OK rotation_scale=1.0: +40 deg of device rotation -> {cc.get_rotation_degrees():.1f} deg of wire")

        sample = root.force_feedback.sample
        assert sample is not None and all(math.isfinite(getattr(sample, f)) for f in sample.FIELDS)
        print(f"OK force feedback is live on the hardware path (wall {sample.wall_contact_mN:.3f} mN, "
              f"insertion {sample.insertion_mN:+.2f} mN)")
    finally:
        device.stop()

    # Unplugged mid-run: a vanished USB port raises an OS error on the next read.
    port_device = root.motion_scale_device
    held = cc.get_insertion_depth()
    port_device._serial.close()
    settle(root, 0.6)
    assert port_device.connected is False
    assert abs(cc.get_insertion_depth() - held) < 1e-9
    print("OK a lost serial port is survived (wire holds position, no exception)")

    logs = glob.glob(os.path.join(LOG_DIR, "motion_scale_*.csv"))
    assert logs, "no hardware log was written"
    events = {}
    for row in csv.DictReader(open(logs[0])):
        events[row["event"]] = events.get(row["event"], 0) + 1
    assert events.get("reading", 0) > 20 and events.get("step", 0) > 5, events
    assert events.get("bad_line", 0) >= 1, "boot banner lines should be logged as bad lines"
    print(f"OK hardware log written: {events}")


def test_plug_in_after_launch_unplug_and_replug():
    link = os.path.join(LOG_DIR, "fake_usbserial")
    os.environ["MS_RECONNECT_S"] = "0.3"
    first, second = None, None
    try:
        # 1. Launch with NO device present (dangling path).
        os.environ["MS_PORT"] = link
        sys.argv = ["motion_scale_control.py", "--phantom=3", "--variant=0"]
        root = Sofa.Core.Node("root")
        motion_scale_control.createScene(root)
        Sofa.Simulation.init(root)
        cc = root.guidewire_command_controller
        dev = root.motion_scale_device
        base = cc.get_insertion_depth()
        settle(root, 1.0)
        assert dev.connected is False and abs(cc.get_insertion_depth() - base) < 1e-9
        print("OK launches cleanly with no device attached")

        # 2. Plug it in later; it is found, and the wire must not jump.
        first = FakeDevice(distance=240.0)
        os.symlink(first.path, link)
        assert run_until(root, lambda: dev.connected, timeout=10), "device was not picked up after being plugged in"
        settle(root, 0.6)
        assert abs(cc.get_insertion_depth() - base) < 1e-9
        first.distance += 10.0
        assert run_until(root, lambda: abs(cc.get_insertion_depth() - (base + 10.0)) < 0.06)
        print("OK a device plugged in after launch is picked up and homed with no jump")

        # 3. Unplug, then replug a device that restarted with a different zero (3.0, not 240.0).
        dev._serial.close()
        first.stop()
        settle(root, 0.6)
        assert dev.connected is False
        held = cc.get_insertion_depth()
        second = FakeDevice(distance=3.0, rotation=5.0)
        os.remove(link)
        os.symlink(second.path, link)
        assert run_until(root, lambda: dev.connected and dev.generation == 2, timeout=10)
        settle(root, 0.8)
        assert abs(cc.get_insertion_depth() - held) < 1e-9, \
            f"wire jumped on reconnect: {held} -> {cc.get_insertion_depth()}"
        second.distance += 5.0
        assert run_until(root, lambda: abs(cc.get_insertion_depth() - (held + 5.0)) < 0.06)
        print("OK unplug + replug onto a device with a new zero re-homes without a jump, then tracks it")
    finally:
        for d in (first, second):
            if d is not None:
                d.stop()
        del os.environ["MS_RECONNECT_S"]


def test_auto_port_resolution():
    import input.motion_scale_device as module

    device = module.MotionScaleDevice(port="auto")
    real_glob = module.glob.glob
    try:
        module.glob.glob = lambda pattern: {
            "/dev/tty.usbserial*": ["/dev/tty.usbserial-2210", "/dev/tty.usbserial-110"],
            "/dev/tty.usbmodem*": ["/dev/tty.usbmodem14101"],
        }.get(pattern, [])
        assert device.resolve_port() == "/dev/tty.usbserial-110"   # usbserial before usbmodem; sorted within
        module.glob.glob = lambda pattern: []
        try:
            device.resolve_port()
            raise AssertionError("expected a clear error when no device is present")
        except OSError as exc:
            assert "no USB serial device found" in str(exc)
        explicit = module.MotionScaleDevice(port="/dev/tty.usbserial-9")
        assert explicit.resolve_port() == "/dev/tty.usbserial-9"
    finally:
        module.glob.glob = real_glob
    print("OK port='auto' finds the USB serial device; explicit ports are used as given")


def test_full_scale_is_one_to_one():
    device = FakeDevice()
    root = build(device, phantom=3, translation_scale=1.0, rotation_scale=1.0)
    cc = root.guidewire_command_controller
    base = cc.get_insertion_depth()
    try:
        settle(root, 1.0)
        for _ in range(10):
            device.distance += 1.0
            time.sleep(0.05)
        assert run_until(root, lambda: abs(cc.get_insertion_depth() - (base + 10.0)) < 0.06)
        print("OK translation_scale=1.0 maps 10 mm of device travel to 10 mm of wire")
    finally:
        device.stop()


if __name__ == "__main__":
    test_homing_mapping_scaling_and_forces()
    test_plug_in_after_launch_unplug_and_replug()
    test_auto_port_resolution()
    test_full_scale_is_one_to_one()
    print("ALL HARDWARE LOOP VALIDATIONS PASSED")
