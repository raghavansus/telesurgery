"""
The device path must never move the wire farther per physics step than is safe: a single-step
forward jump of ~40 mm makes the BeamAdapter wire explode, and a stalled simulation delivers
exactly such jumps. Run: source scripts/sofa_env.sh && python3 tests/validate_motion_limits.py
"""

import os
import random
import sys
import tempfile

os.environ["FF_DISABLE"] = "1"
os.environ["FF_PORT"] = "59994"
os.environ["SCENE_FILE"] = os.path.join(tempfile.mkdtemp(prefix="motion_limits_"), "scene.json")
os.environ["MS_LOG"] = "0"

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import Sofa
import Sofa.Simulation

from input.motion_scale_controller import (
    MAX_INSERTION_STEP_MM,
    MAX_ROTATION_STEP_DEG,
    MotionScaleInputController,
)
from sim.phantoms.engine import point_segment_distance_t
from sim.scene import build_scene


class ScriptedDevice:
    """Holds whatever (distance, rotation) the test sets; every poll reports it as a new reading."""

    connected = True
    generation = 0
    reading_count = 0

    def __init__(self):
        self.latest_distance_mm = 240.0
        self.latest_rotation_deg = -758.0

    def poll(self):
        return True


def build(**limits):
    root = Sofa.Core.Node("root")
    build_scene(root, phantom_id=3, variant=0)
    device = ScriptedDevice()
    controller = MotionScaleInputController(
        name="MS", command_controller=root.guidewire_command_controller, device=device,
        translation_scale=1.0, rotation_scale=1.0, debug_print_interval=10**9, **limits,
    )
    root.addObject(controller)
    Sofa.Simulation.init(root)
    return root, device


ENTRANCE_NODES = 8      # BeamAdapter bunches the first few nodes at the fixed entrance when the wire is
                        # retracted and re-inserted (one 3 mm gap, harmless); a real explosion is 10-10000 mm


def max_spacing(root):
    irc, dofs = root.Guidewire.DeployController, root.Guidewire.DOFs
    pos = dofs.position.value[int(irc.indexFirstNode.value):, :3]
    gaps = [(((pos[i + 1] - pos[i]) ** 2).sum()) ** 0.5 for i in range(len(pos) - 1)]
    return max(gaps[ENTRANCE_NODES:], default=0.0)


def tip_clearance(root):
    """How far the tip sits outside the vessel wall (<= 0 means inside)."""
    scene = root.scene_stream.scene
    tip = root.Guidewire.DOFs.position.value[-1, :3].tolist()
    best = float("inf")
    for path in scene["paths"]:
        for a, b in zip(path, path[1:]):
            d, t = point_segment_distance_t(tip, a[:3], b[:3])
            best = min(best, d - (a[3] + (b[3] - a[3]) * t))
    return best


def test_a_huge_jump_is_ramped_not_applied_at_once():
    root, device = build()
    cc = root.guidewire_command_controller
    for _ in range(3):
        Sofa.Simulation.animate(root, root.dt.value)       # homes on the first reading
    start = cc.get_insertion_depth()
    device.latest_distance_mm += 60.0                      # a stalled simulation's worth of motion, in one step
    previous, worst_step, worst_spacing = start, 0.0, 0.0
    for _ in range(200):
        Sofa.Simulation.animate(root, root.dt.value)
        depth = cc.get_insertion_depth()
        worst_step = max(worst_step, abs(depth - previous)); previous = depth
        worst_spacing = max(worst_spacing, max_spacing(root))
    assert worst_step <= MAX_INSERTION_STEP_MM + 1e-9, worst_step
    assert worst_spacing < 3.0, f"wire destabilised (node spacing {worst_spacing:.1f} mm)"
    assert abs(cc.get_insertion_depth() - (start + 60.0)) < 0.06, "the wire must still arrive at the device's position"
    print(f"OK a 60 mm single-reading jump becomes a <= {worst_step:.2f} mm/step ramp, wire stays intact, and it still arrives")


def test_rotation_jumps_are_limited_too():
    root, device = build()
    cc = root.guidewire_command_controller
    for _ in range(3):
        Sofa.Simulation.animate(root, root.dt.value)
    device.latest_rotation_deg += 120.0
    previous, worst = cc.get_rotation_degrees(), 0.0
    for _ in range(60):
        Sofa.Simulation.animate(root, root.dt.value)
        r = cc.get_rotation_degrees(); worst = max(worst, abs(r - previous)); previous = r
    assert worst <= MAX_ROTATION_STEP_DEG + 1e-9, worst
    assert abs(cc.get_rotation_degrees() - 120.0) < 0.5
    print(f"OK a 120 deg jump becomes a <= {worst:.1f} deg/step ramp")


def test_wild_random_input_keeps_the_wire_intact_and_inside():
    root, device = build()
    rng = random.Random(3)
    worst_spacing, worst_clearance = 0.0, -99.0
    for step in range(900):
        if step % 15 == 0:                                  # every 15 steps the "hand" lands somewhere else
            device.latest_distance_mm = 240.0 + rng.uniform(0, 100)
            device.latest_rotation_deg = -758.0 + rng.uniform(-120, 120)
        Sofa.Simulation.animate(root, root.dt.value)
        worst_spacing = max(worst_spacing, max_spacing(root))
        worst_clearance = max(worst_clearance, tip_clearance(root))
    assert worst_spacing < 3.0, f"wire destabilised under wild input (spacing {worst_spacing:.1f} mm)"
    assert worst_clearance < 1.5, f"tip left the vessel by {worst_clearance:.2f} mm"
    print(f"OK 900 steps of wild random jumps: wire intact (max spacing {worst_spacing:.2f} mm), tip never left the vessel (worst clearance {worst_clearance:+.2f} mm)")


def test_limits_can_be_disabled_explicitly():
    root, device = build(max_step_mm=None, max_step_deg=None)
    cc = root.guidewire_command_controller
    for _ in range(3):
        Sofa.Simulation.animate(root, root.dt.value)
    start = cc.get_insertion_depth()
    device.latest_distance_mm += 15.0
    Sofa.Simulation.animate(root, root.dt.value)
    assert abs(cc.get_insertion_depth() - (start + 15.0)) < 1e-9
    print("OK max_step_mm=None restores the old apply-immediately behaviour (used by the mapping tests)")


if __name__ == "__main__":
    test_a_huge_jump_is_ramped_not_applied_at_once()
    test_rotation_jumps_are_limited_too()
    test_wild_random_input_keeps_the_wire_intact_and_inside()
    test_limits_can_be_disabled_explicitly()
    print("ALL MOTION LIMIT VALIDATIONS PASSED")
