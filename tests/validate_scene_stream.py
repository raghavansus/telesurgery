"""
Integration test for the participant views: the exported scene matches the real
vessel mesh, the wire stream carries the real node positions, and SOFA's own
camera shows the entrance on the right and the end points on the left.

    source scripts/sofa_env.sh && python3 tests/validate_scene_stream.py
"""

import json
import math
import os
import socket
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

SCENE_FILE = os.path.join(tempfile.mkdtemp(prefix="scene_stream_"), "scene.json")
os.environ["SCENE_FILE"] = SCENE_FILE

receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
receiver.bind(("127.0.0.1", 0))
receiver.settimeout(2.0)
os.environ["FF_PORT"] = str(receiver.getsockname()[1])
os.environ["SS_HZ"] = "100000"
os.environ["FF_DISABLE"] = "1"

import numpy as np
import Sofa
import Sofa.Simulation

from sim.phantoms.engine import point_segment_distance_t
from sim.scene import build_scene
from sim.views import VIEW_NAMES


def build(phantom_id, variant=0):
    root = Sofa.Core.Node("root")
    build_scene(root, phantom_id=phantom_id, variant=variant)
    Sofa.Simulation.init(root)
    return root


def vessel_field(point, scene):
    best = float("inf")
    for path in scene["paths"]:
        for a, b in zip(path, path[1:]):
            d, t = point_segment_distance_t(point, a[:3], b[:3])
            best = min(best, d - (a[3] + (b[3] - a[3]) * t))
    return best


def test_scene_file_matches_the_real_mesh():
    root = build(3)
    scene = json.load(open(SCENE_FILE))
    assert scene["version"] == root.scene_stream.version
    assert set(scene["views"]) == set(VIEW_NAMES)
    assert scene["phantom"]["id"] == 3 and len(scene["targets"]) == 5

    vertices = np.array(root.Vessel.VesselDOFs.position.value).reshape(-1, 3)
    sample = vertices[:: max(1, len(vertices) // 400)]
    worst = max(abs(vessel_field(v.tolist(), scene)) for v in sample)
    assert worst < 1.0, f"exported tubes disagree with the mesh by {worst:.2f} mm"
    print(f"OK exported centerline tubes reproduce the real vessel mesh (worst vertex error {worst:.2f} mm, grid 1.75 mm)")


def test_wire_stream_carries_real_node_positions():
    root = build(3)
    cc = root.guidewire_command_controller
    receiver.settimeout(0.05)
    try:
        while True:
            receiver.recv(65536)
    except socket.timeout:
        pass
    receiver.settimeout(2.0)

    for k in range(60):
        cc.set_insertion_depth(23.0 + 0.5 * k)
        Sofa.Simulation.animate(root, root.dt.value)

    messages = []
    receiver.settimeout(0.05)
    while True:
        try:
            messages.append(json.loads(receiver.recv(65536)))
        except socket.timeout:
            break
    receiver.settimeout(2.0)

    scenes = [m for m in messages if m["kind"] == "scene"]
    assert scenes, "the scene must travel on the same stream as the wire"
    assert scenes[-1]["scene"]["version"] == root.scene_stream.version
    assert scenes[-1]["scene"]["paths"] == json.load(open(SCENE_FILE))["paths"]
    message = [m for m in messages if m["kind"] == "wire"][-1]

    assert message["kind"] == "wire" and message["scene_version"] == root.scene_stream.version
    wire = np.array(message["wire"])
    assert wire.ndim == 2 and wire.shape[1] == 3 and len(wire) > 20
    assert np.allclose(wire[0], (0.0, 0.0, -8.0), atol=0.3), wire[0]          # deployment origin
    assert wire[-1][2] > wire[0][2] + 30                                         # tip is well inside
    live = np.array(root.Guidewire.DOFs.position.value)[int(root.Guidewire.DeployController.indexFirstNode.value):, :3]
    assert np.allclose(wire, live.round(2), atol=0.06), "stream differs from the simulation's node positions"
    print(f"OK the wire stream is the simulation's real node positions ({len(wire)} nodes, starts at the deployment origin) and the scene travels with it")


def test_sofa_camera_has_entrance_right_and_ends_left():
    for phantom_id in (3, 4, 5):
        root = build(phantom_id)
        cam = root.Camera
        mv = np.array(cam.modelViewMatrix.value).reshape(4, 4)

        def cam_x(p):
            return float((mv @ np.array([p[0], p[1], p[2], 1.0]))[0])

        scene = json.load(open(SCENE_FILE))
        entry_x = cam_x(scene["entry"])
        for name, pos in scene["targets"].items():
            assert cam_x(pos) < entry_x - 10, (phantom_id, name)
        # Everything must fall inside a 4:3 frustum (SOFA's default viewport).
        half = math.tan(math.radians(float(cam.fieldOfView.value)) / 2)
        for path in scene["paths"]:
            for x, y, z, r in path:
                c = mv @ np.array([x, y, z, 1.0])
                depth = -c[2]
                assert depth > 0 and abs(c[0]) / (depth * half * (4 / 3)) < 1.0 and abs(c[1]) / (depth * half) < 1.0, (phantom_id, x, y, z)
        print(f"OK SOFA camera, phantom {phantom_id}: entrance on the right, every target on the left, whole phantom in frame")


if __name__ == "__main__":
    test_scene_file_matches_the_real_mesh()
    test_wire_stream_carries_real_node_positions()
    test_sofa_camera_has_entrance_right_and_ends_left()
    print("ALL SCENE STREAM VALIDATIONS PASSED")
