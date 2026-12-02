"""Numerical parity between the scalar and accelerated mesh paths."""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.phantoms.engine import marching_tetrahedra


def test_accelerated_mesh_preserves_surface_and_order():
    segments = [
        ((0.1, -0.3, 0.4), 2.0, (1.2, 0.3, 6.1), 1.6),
        ((1.2, 0.3, 6.1), 1.6, (3.2, 1.7, 9.1), 1.0),
        ((1.2, 0.3, 6.1), 1.6, (-2.6, -1.7, 9.5), 0.9),
    ]
    vertices, faces = marching_tetrahedra(segments, 2.0, 0.8, accelerated=False)
    fast_vertices, fast_faces = marching_tetrahedra(segments, 2.0, 0.8, accelerated=True)
    assert faces and fast_faces == faces and len(fast_vertices) == len(vertices)
    assert all(math.dist(a, b) < 1e-12 for a, b in zip(fast_vertices, vertices))


if __name__ == '__main__':
    test_accelerated_mesh_preserves_surface_and_order()
    print('PASS accelerated mesh matches scalar vertices and triangle order')
