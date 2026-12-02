"""SOFA-free unit tests for sim/force_model.py. Run: python3 tests/test_force_model.py"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from sim.force_model import (
    DEFAULT_INTRODUCER_FRICTION_MN,
    FORCE_UNIT_TO_MN,
    ForceModel,
    summarize_contacts,
)

DT = 0.01


def settle(model, lam, xtip_start, speed_mm_s, steps=400):
    sample = None
    xtip = xtip_start
    for _ in range(steps):
        xtip += speed_mm_s * DT
        sample = model.update(lam, xtip, DT)
    return sample


def test_summarize_contacts():
    lam = [
        0.020, 0.0005, 0.0003,   # active
        0.0, 0.0, 0.0,           # inactive
        0.050, 0.0, 0.0012,      # active, larger
    ]
    n, total, biggest, tangential = summarize_contacts(lam)
    assert n == 2
    assert math.isclose(total, 0.070)
    assert math.isclose(biggest, 0.050)
    assert math.isclose(tangential, math.hypot(0.0005, 0.0003) + 0.0012)
    print("OK test_summarize_contacts")


def test_no_contacts_is_zero():
    assert summarize_contacts([]) == (0, 0.0, 0.0, 0.0)
    assert summarize_contacts([0.0] * 30) == (0, 0.0, 0.0, 0.0)
    assert summarize_contacts([1.0, 2.0]) == (0, 0.0, 0.0, 0.0)  # incomplete triple ignored
    print("OK test_no_contacts_is_zero")


def test_unit_conversion_solver_value_is_force_over_dt():
    sample = ForceModel().update([2.0, 0.0, 0.0], 50.0, DT)
    assert math.isclose(sample.wall_contact_raw_mN, 2.0 * DT * FORCE_UNIT_TO_MN)
    assert math.isclose(sample.wall_contact_raw_mN, 20.0)
    assert math.isclose(sample.max_contact_mN, 20.0)

    # Same solver value at half the time step is half the force.
    half = ForceModel().update([2.0, 0.0, 0.0], 50.0, DT / 2)
    assert math.isclose(half.wall_contact_raw_mN, 10.0)
    print("OK test_unit_conversion_solver_value_is_force_over_dt")


def test_insertion_resistance_sign_follows_motion():
    lam = [2.0, 0.10, 0.0, 1.0, 0.04, 0.0]
    pushing = settle(ForceModel(), lam, 50.0, +30.0)
    pulling = settle(ForceModel(), lam, 50.0, -30.0)
    still = settle(ForceModel(), lam, 50.0, 0.0)

    wall_friction = (0.10 + 0.04) * FORCE_UNIT_TO_MN * DT
    assert math.isclose(pushing.wall_friction_mN, wall_friction)
    assert math.isclose(
        pushing.insertion_mN, wall_friction + DEFAULT_INTRODUCER_FRICTION_MN,
        rel_tol=1e-3,
    ), pushing.insertion_mN
    assert math.isclose(pulling.insertion_mN, -pushing.insertion_mN, rel_tol=1e-3)
    assert abs(still.insertion_mN) < 1e-9
    print("OK test_insertion_resistance_sign_follows_motion")


def test_baseline_resistance_without_wall_contact():
    pushing = settle(ForceModel(), [], 50.0, +30.0)
    assert pushing.wall_contact_mN == 0.0
    assert math.isclose(
        pushing.insertion_mN, DEFAULT_INTRODUCER_FRICTION_MN, rel_tol=1e-3
    )
    print("OK test_baseline_resistance_without_wall_contact")


def test_smoothing_converges_and_damps_spikes():
    model = ForceModel()
    lam = [4.0, 0.0, 0.0]
    first = model.update(lam, 50.0, DT)
    assert first.wall_contact_mN < first.wall_contact_raw_mN * 0.5   # not instantaneous
    settled = settle(model, lam, 50.0, 0.0)
    assert math.isclose(settled.wall_contact_mN, 40.0, rel_tol=1e-3)
    print("OK test_smoothing_converges_and_damps_spikes")


def test_reported_friction_coefficient_retarget():
    lam = [2.0, 0.10, 0.0]
    base = settle(ForceModel(solver_mu=0.05), lam, 50.0, +30.0)
    triple = settle(ForceModel(solver_mu=0.05, reported_mu=0.15), lam, 50.0, +30.0)
    assert math.isclose(triple.wall_friction_mN, 3.0 * base.wall_friction_mN)
    assert math.isclose(triple.wall_contact_mN, base.wall_contact_mN)   # normals untouched
    print("OK test_reported_friction_coefficient_retarget")


if __name__ == "__main__":
    test_summarize_contacts()
    test_no_contacts_is_zero()
    test_unit_conversion_solver_value_is_force_over_dt()
    test_insertion_resistance_sign_follows_motion()
    test_baseline_resistance_without_wall_contact()
    test_smoothing_converges_and_damps_spikes()
    test_reported_friction_coefficient_retarget()
    print("ALL 7 FORCE MODEL TESTS PASSED")
