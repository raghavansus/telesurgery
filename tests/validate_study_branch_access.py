"""Check a wire-sized route to all 23 terminal arms against the native SOFA mesh.

This is a geometric and deployment-budget check, not a steering or task-time trial.
"""
from collections import Counter
from pathlib import Path
import math
import os
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import Sofa
import Sofa.Simulation
from sim.guidewire import SHAFT_RADIUS
from sim.phantoms import get_phantom
from sim.phantoms.engine import target_before_end
from sim.scene import build_scene

CHECK_SPACING_MM = 0.35
END_STANDOFF_MM = 5.0


def branch_routes(network):
    """Map each authored path end to its full ordered route from deployment."""
    paths = network['paths']
    routes = {paths[0][0][0]: ()}
    endings = []
    for i, path in enumerate(paths):
        points = tuple(p for p, _ in path)
        assert points[0] in routes, ('disconnected branch', i, points[0])
        assert points[-1] not in routes, ('ambiguous branch', i, points[-1])
        routes[points[-1]] = routes[points[0]] + points
        endings.append((i, points[-1]))
    junctions = {p[0][0] for p in paths}
    for i, end in endings:
        if end not in junctions:
            # Each junction appears twice across two adjoining paths.
            points = tuple(p for j, p in enumerate(routes[end]) if not j or p != routes[end][j-1])
            yield i, points


def squared_edge_distance(point, first, last):
    edge = last - first
    squared = (edge * edge).sum(axis=1)
    fraction = np.clip(((point-first)*edge).sum(axis=1) / np.maximum(squared, 1e-30), 0., 1.)
    delta = first + fraction[:, None] * edge - point
    return (delta * delta).sum(axis=1)


def squared_triangle_distance(point, triangles):
    a, b, c = triangles.transpose(1, 0, 2)
    normal = np.cross(b-a, c-a)
    length = (normal * normal).sum(axis=1)
    projection_height = ((point-a) * normal).sum(axis=1)
    projected = point - (projection_height / np.maximum(length, 1e-30))[:, None] * normal
    inside = (length > 1e-30)
    for first, last in ((a, b), (b, c), (c, a)):
        inside &= (np.cross(last-first, projected-first) * normal).sum(axis=1) >= 0.
    edges = np.minimum.reduce([squared_edge_distance(point, a, b), squared_edge_distance(point, b, c),
                               squared_edge_distance(point, c, a)])
    return np.where(inside, projection_height**2 / np.maximum(length, 1e-30), edges)


def inside_closed_mesh(point, triangles):
    a, b, c = triangles.transpose(1, 0, 2)
    direction = np.array([.789, .473, .391])
    ab, ac = b-a, c-a
    h = np.cross(direction, ac)
    det = (ab*h).sum(axis=1)
    inv = np.divide(1, det, out=np.zeros_like(det), where=np.abs(det)>1e-10)
    s = point-a
    u = inv*(s*h).sum(axis=1)
    q = np.cross(s, ab)
    v = inv*(q*direction).sum(axis=1)
    t = inv*(ac*q).sum(axis=1)
    return np.count_nonzero((u >= 0) & (v >= 0) & (u+v <= 1) & (t > 0)) % 2 == 1


def verify_mesh_routes(track, expected_leaves):
    root = Sofa.Core.Node('root')
    try:
        build_scene(root, study_track=track)
        Sofa.Simulation.init(root)
        topo = root.scene_info['vessel_node'].VesselTopology
        vertices = np.asarray(topo.position.value, dtype=float)
        faces = np.asarray(topo.triangles.value, dtype=int)
        triangles = vertices[faces]
        edges = Counter(tuple(sorted((int(a), int(b)))) for f in faces
                        for a, b in zip(f, np.roll(f, -1)))
        assert edges and all(count == 2 for count in edges.values()), 'mesh is not closed'
        directions = Counter((int(a), int(b)) for f in faces for a, b in zip(f, np.roll(f, -1)))
        assert all(directions[a, b] == directions[b, a] == 1 for a, b in edges), 'inconsistent face winding'
        a, b, c = triangles.transpose(1, 0, 2)
        assert np.sum(a * np.cross(b, c)) < 0, 'expected inward-facing lumen normals'
        lo, hi = triangles.min(axis=1), triangles.max(axis=1)
        network = get_phantom(root.phantom_id)
        assert inside_closed_mesh(np.array(network['paths'][0][0][0]), triangles)
        cap = root.guidewire_command_controller.max_length
        # A point between samples is at most half a spacing from a tested
        # sample. Distance to the mesh is 1-Lipschitz, so a shaft-sized
        # corridor remains clear continuously, not just at waypoints.
        required = SHAFT_RADIUS + CHECK_SPACING_MM / 2
        tested, goals, unique_samples = 0, set(), set()
        for branch, route in branch_routes(network):
            expected_access = target_before_end(route[-2], route[-1], END_STANDOFF_MM)
            scored = [name for name, target in network['targets'].items()
                      if math.dist(expected_access, target) < 1e-7]
            assert len(scored) <= 1 and not goals.intersection(scored)
            goals.update(scored)
            path = (*route[:-1], expected_access)
            length = sum(math.dist(a, b) for a, b in zip(path, path[1:]))
            assert length <= cap + 1e-6, (track, branch, length, cap)
            for start, end in zip(path, path[1:]):
                n = max(1, math.ceil(math.dist(start, end) / CHECK_SPACING_MM))
                for i in range(n + 1):
                    point = tuple(a + (b-a)*i/n for a, b in zip(start, end))
                    if point in unique_samples:
                        continue
                    unique_samples.add(point)
                    x = np.array(point)
                    # AABB distance is a conservative lower bound; check
                    # exact point-to-triangle distance only on candidates.
                    candidates = np.square(np.maximum(np.maximum(lo-x, x-hi), 0.)).sum(axis=1) <= required**2
                    if candidates.any():
                        distance = squared_triangle_distance(x, triangles[candidates]).min()
                        assert distance > required**2, (track, branch, point, math.sqrt(distance))
            tested += 1
            print(f'PASS {track} branch {branch}: {scored[0] if scored else "unscored"}, '
                  f'route {length:.2f} mm / {cap:.2f} mm limit', flush=True)
        assert tested == expected_leaves and goals == set(network['targets'])
        print(f'ALL {tested} TERMINAL ROUTES CLEAR FOR {track}; {len(goals)} SCORED GOALS', flush=True)
    finally:
        Sofa.Simulation.unload(root)


if __name__ == '__main__':
    with TemporaryDirectory(prefix='study-branch-access-') as temp:
        os.environ['SCENE_FILE'] = str(Path(temp) / 'scene.json')
        os.environ['SS_DISABLE'] = '1'
        os.environ['FF_DISABLE'] = '1'
        verify_mesh_routes('distal-a', 9)
        verify_mesh_routes('fork-a', 14)
