"""
Integration test for sim/remote_keys.py: d/a/e/q sent over UDP move the real wire.

    source scripts/sofa_env.sh && python3 tests/validate_remote_keys.py
"""

import json
import os
import socket
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

PORT = None
os.environ["FF_DISABLE"] = "1"


def use_free_port():
    """Each test scene gets its own port; a finished test's scene may still hold the last one."""
    global PORT
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    probe.bind(("127.0.0.1", 0))
    PORT = probe.getsockname()[1]
    probe.close()
    os.environ["RK_PORT"] = str(PORT)

import Sofa
import Sofa.Simulation

from sim.remote_keys import MAX_BACKLOG_STEPS, maybe_attach
from sim.scene import build_scene

sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)


def send(key):
    sender.sendto(json.dumps({"key": key}).encode(), ("127.0.0.1", PORT))


def build():
    use_free_port()
    root = Sofa.Core.Node("root")
    build_scene(root, phantom_id=3, variant=0)
    controller = maybe_attach(root)
    assert controller is not None
    Sofa.Simulation.init(root)
    return root, controller


def step(root, n):
    for _ in range(n):
        Sofa.Simulation.animate(root, root.dt.value)


def test_keys_move_wire():
    root, controller = build()
    cc = root.guidewire_command_controller
    step(root, 3)
    x0, r0 = cc.get_insertion_depth(), cc.get_rotation_degrees()

    for _ in range(8):
        send("d")
    step(root, 30)
    assert abs(cc.get_insertion_depth() - (x0 + 4.0)) < 1e-9, cc.get_insertion_depth()

    for _ in range(2):
        send("a")
    step(root, 10)
    assert abs(cc.get_insertion_depth() - (x0 + 3.0)) < 1e-9

    for _ in range(5):
        send("e")
    step(root, 20)
    assert abs(cc.get_rotation_degrees() - (r0 + 10.0)) < 1e-6, cc.get_rotation_degrees()
    print("OK d/a/e sent over UDP insert, retract and rotate the real wire")


def test_junk_is_ignored():
    root, controller = build()
    cc = root.guidewire_command_controller
    x0 = cc.get_insertion_depth()
    sender.sendto(b"not json", ("127.0.0.1", PORT))
    send("x")
    send("dd")
    send("")
    step(root, 10)
    assert cc.get_insertion_depth() == x0 and controller.presses == 0
    print("OK unknown keys and malformed packets are ignored")


def test_scene_reload_keeps_working():
    """SOFA can rebuild the scene in the same process; the new controller must still get the port."""
    use_free_port()

    def load_scene():
        root = Sofa.Core.Node("root")
        build_scene(root, phantom_id=3, variant=0)
        controller = maybe_attach(root)
        assert controller is not None, "controller could not attach after a reload"
        Sofa.Simulation.init(root)
        step(root, 3)
        return root, controller

    first_root, _ = load_scene()
    second_root, second = load_scene()           # old scene is still alive, as in a GUI reload
    cc = second_root.guidewire_command_controller
    x0 = cc.get_insertion_depth()
    send("d")
    step(second_root, 8)
    assert abs(cc.get_insertion_depth() - (x0 + 0.5)) < 1e-9 and second.presses == 1
    print("OK a rebuilt scene still receives remote keys (port is reused, not lost)")


def test_backlog_is_capped():
    root, controller = build()
    for _ in range(100):
        send("d")
    step(root, 1)
    assert controller.presses == MAX_BACKLOG_STEPS, controller.presses
    assert controller.dropped == 100 - MAX_BACKLOG_STEPS
    print(f"OK a burst of 100 presses accepts {controller.presses}, drops {controller.dropped}")


if __name__ == "__main__":
    test_keys_move_wire()
    test_junk_is_ignored()
    test_scene_reload_keeps_working()
    test_backlog_is_capped()
    print("ALL REMOTE KEY VALIDATIONS PASSED")
