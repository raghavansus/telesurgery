"""
Integration test: the real scene publishes sane forces, mirrors them to SOFA
Data fields, and sends them over UDP to the display.

    source scripts/sofa_env.sh && python3 tests/validate_force_feedback.py
"""

import json
import math
import os
import socket
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

# Pick a free UDP port and have the scene send to it.
receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
receiver.bind(("127.0.0.1", 0))
receiver.settimeout(2.0)
os.environ["FF_PORT"] = str(receiver.getsockname()[1])
os.environ["FF_SEND_HZ"] = "100000"   # no wall-clock throttling in the test

import Sofa
import Sofa.Simulation

from sim.force_model import ForceSample
from sim.scene import build_scene


def build(phantom_id=3):
    root = Sofa.Core.Node("root")
    build_scene(root, phantom_id=phantom_id, variant=0)
    Sofa.Simulation.init(root)
    return root


def drive(root, steps, depth_per_step=0.5, rotation=True):
    c = root.guidewire_command_controller
    samples = []
    for k in range(steps):
        c.set_insertion_depth(min(c.max_length, c.get_insertion_depth() + depth_per_step))
        if rotation:
            c.set_rotation_degrees(25.0 * math.sin(k / 40.0))
        Sofa.Simulation.animate(root, root.dt.value)
        samples.append(root.force_feedback.sample)
    return samples


def test_forces_are_sane_and_published():
    root = build()
    ff = root.force_feedback
    assert isinstance(drive(root, 1)[0], ForceSample)

    samples = drive(root, 220)
    mu = float(root.LCPConstraintSolver.mu.value)

    for s in samples:
        for name in ForceSample.FIELDS:
            assert math.isfinite(getattr(s, name)), (name, s.as_dict())
        assert s.wall_contact_raw_mN >= 0.0 and s.max_contact_mN >= 0.0
        assert s.max_contact_mN <= s.wall_contact_raw_mN + 1e-9
        # Per-contact Coulomb cone summed over contacts.
        assert s.wall_friction_mN <= mu * s.wall_contact_raw_mN * 1.05 + 1e-6, s.as_dict()

    assert max(s.wall_contact_raw_mN for s in samples) > 0.0, "wire never touched the wall"
    pushing = [s for s in samples if s.velocity_mm_s > 10.0]
    assert pushing and all(s.insertion_mN >= -1e-9 for s in pushing[5:]), "resistance must oppose insertion"

    last = samples[-1]
    assert math.isclose(ff.wallContactForce_mN.value, last.wall_contact_mN, rel_tol=1e-5)
    assert math.isclose(ff.insertionForce_mN.value, last.insertion_mN, rel_tol=1e-5)
    print(
        f"OK forces sane over {len(samples)} steps | peak wall contact "
        f"{max(s.wall_contact_raw_mN for s in samples):.2f} mN | Data fields mirror the sample"
    )


def test_retraction_reverses_sign():
    root = build()
    drive(root, 80)
    out = drive(root, 60, depth_per_step=-0.5)
    pulling = [s for s in out if s.velocity_mm_s < -10.0]
    assert pulling and all(s.insertion_mN <= 1e-9 for s in pulling[5:]), "retraction must give negative resistance"
    print("OK retraction gives negative insertion resistance")


def test_udp_datagram_reaches_display():
    root = build()
    receiver.settimeout(0.1)
    try:
        while True:
            receiver.recv(4096)
    except socket.timeout:
        pass
    receiver.settimeout(2.0)

    drive(root, 5)
    payload = json.loads(receiver.recv(4096))
    for name in ForceSample.FIELDS + ("t",):
        assert name in payload, name
    print("OK UDP datagram carries every field:", sorted(payload)[:3], "...")


def test_disabled_by_env():
    os.environ["FF_DISABLE"] = "1"
    try:
        root = build()
        assert root.getObject("ForceFeedbackController") is None
        for _ in range(3):
            Sofa.Simulation.animate(root, root.dt.value)
    finally:
        del os.environ["FF_DISABLE"]
    print("OK FF_DISABLE=1 removes the controller and the scene still runs")


if __name__ == "__main__":
    test_forces_are_sane_and_published()
    test_retraction_reverses_sign()
    test_udp_datagram_reaches_display()
    test_disabled_by_env()
    print("ALL FORCE FEEDBACK VALIDATIONS PASSED")
