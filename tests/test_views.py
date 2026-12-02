"""SOFA-free tests for sim/views.py. Run: python3 tests/test_views.py"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from sim.phantoms import PHANTOMS, get_phantom
from sim.views import (
    VIEW_NAMES,
    _cross,
    _dot,
    build_scene_description,
    project,
    rotation_to_quaternion,
    view_basis,
)


def close(a, b, tol=1e-9):
    return all(abs(x - y) < tol for x, y in zip(a, b))


def test_bases_are_orthonormal_and_right_handed():
    for name in VIEW_NAMES:
        b = view_basis(name)
        for v in b.values():
            assert abs(_dot(v, v) - 1.0) < 1e-9, (name, v)
        assert abs(_dot(b["right"], b["up"])) < 1e-9
        assert abs(_dot(b["right"], b["forward"])) < 1e-9
        assert abs(_dot(b["up"], b["forward"])) < 1e-9
        # right = forward x up  and  right x up = -forward (screen axes + toward-viewer)
        assert close(b["right"], _cross(b["forward"], b["up"]))
        assert close(_cross(b["right"], b["up"]), tuple(-c for c in b["forward"]))
    print("OK every view basis is orthonormal and right-handed")


def test_active_views_are_top_and_front_only():
    assert VIEW_NAMES == ("top", "front"), VIEW_NAMES
    scene = build_scene_description(get_phantom(3), 3, "x", 0, 0.445)
    assert list(scene["views"]) == ["top", "front"], list(scene["views"])
    print("OK only the top and front views are active and exported")


def test_isometric_is_kept_ready_but_off():
    iso = view_basis("isometric")
    assert abs(_dot(iso["right"], iso["up"])) < 1e-9
    assert iso["right"][2] < -0.5 and iso["up"][0] > 0.5      # +Z left, +X up, if re-enabled
    assert "isometric" not in VIEW_NAMES
    print("OK the isometric basis is still valid for when it is switched back on")


def test_fixed_axis_conventions():
    front, top = view_basis("front"), view_basis("top")
    assert close(front["right"], (0, 0, -1)) and close(front["up"], (1, 0, 0))
    assert close(front["forward"], (0, 1, 0))
    assert close(top["right"], (0, 0, -1)) and close(top["up"], (0, 1, 0))
    assert close(top["forward"], (-1, 0, 0))
    print("OK front looks along +Y (right=-Z, up=+X); top looks along -X (right=-Z, up=+Y)")


def test_insertion_axis_runs_right_to_left_in_every_view():
    for name in VIEW_NAMES:
        entrance = project(name, (0, 0, 0))[0]
        deep = project(name, (0, 0, 100))[0]
        assert deep < entrance - 50, f"{name}: +Z must point left (end points on the left)"
    print("OK +Z (deeper into the vessel) points left in the top and front views")


def test_entrance_right_and_endpoints_left_for_every_phantom_and_variant():
    checked = 0
    for entry in PHANTOMS:
        for variant in range(4):
            network = get_phantom(entry["id"], variant=variant)
            leaf_points = [path[-1][0] for path in network["paths"]]
            for name in VIEW_NAMES:
                entry_x = project(name, network["entry_position"])[0]
                for target, pos in network["targets"].items():
                    assert project(name, pos)[0] < entry_x - 10, (entry["name"], variant, name, target)
                for pos in leaf_points:
                    assert project(name, pos)[0] < entry_x, (entry["name"], variant, name, pos)
                checked += 1
    print(f"OK entrance on the right, every target and branch end on the left ({checked} phantom/variant/view combinations)")


def test_quaternion_rotates_camera_axes_onto_view_axes():
    def rotate(q, v):
        x, y, z, w = q
        # v' = q v q^-1 via the rotation matrix
        r = (
            (1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
            (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
            (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)),
        )
        return tuple(sum(r[i][j] * v[j] for j in range(3)) for i in range(3))

    for name in VIEW_NAMES:
        b = view_basis(name)
        q = rotation_to_quaternion(b["right"], b["up"], b["forward"])
        assert abs(sum(c * c for c in q) - 1.0) < 1e-9
        assert close(rotate(q, (1, 0, 0)), b["right"], 1e-9)       # camera +X -> screen right
        assert close(rotate(q, (0, 1, 0)), b["up"], 1e-9)          # camera +Y -> screen up
        assert close(rotate(q, (0, 0, -1)), b["forward"], 1e-9)    # camera looks down -Z
    print("OK camera quaternions map the camera's right/up/forward onto each view's axes")


def test_scene_description_is_complete_and_json_safe():
    import json

    network = get_phantom(3, variant=0)
    scene = build_scene_description(network, 3, "Multi-Branch Distal Tree", 0, 0.445)
    json.dumps(scene)
    assert set(scene["views"]) == set(VIEW_NAMES)
    assert len(scene["paths"]) == len(network["paths"])
    assert all(len(pt) == 4 for path in scene["paths"] for pt in path)   # x, y, z, radius
    assert set(scene["targets"]) == set(network["targets"])
    print("OK scene description carries views, centerline tubes, targets and entry")


if __name__ == "__main__":
    test_active_views_are_top_and_front_only()
    test_isometric_is_kept_ready_but_off()
    test_bases_are_orthonormal_and_right_handed()
    test_fixed_axis_conventions()
    test_insertion_axis_runs_right_to_left_in_every_view()
    test_entrance_right_and_endpoints_left_for_every_phantom_and_variant()
    test_quaternion_rotates_camera_axes_onto_view_axes()
    test_scene_description_is_complete_and_json_safe()
    print("ALL 8 VIEW TESTS PASSED")
