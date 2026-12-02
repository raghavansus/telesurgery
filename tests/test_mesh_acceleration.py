"""Numerical parity between the scalar and accelerated mesh paths."""
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.phantoms.engine import _sample_grid, marching_tetrahedra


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


def test_narrow_band_keeps_exact_crossing_corner_values():
    # Strongly tapered segments and overlap exercise the Lipschitz bound.
    segments = [((-2., 0., -1.), 4., (3., 1., 5.), 0.7),
                ((0., 0., .5), .75, (4., -1., 5.), 2.4),
                ((0., 0., 1.), 1., (0., 0., 1.), 2.)]
    spacing = 0.7
    axes = [np.arange(-10.1, 12, spacing)] * 3
    dense = _sample_grid(np, axes, segments)
    band = _sample_grid(np, axes, segments, grid_spacing=spacing)
    assert np.isinf(band[0, 0, 0])  # exterior grid work is skipped
    assert np.array_equal(dense <= 0, band <= 0)
    for i, j, k in np.ndindex(tuple(n - 1 for n in dense.shape)):
        cube = dense[i:i+2, j:j+2, k:k+2]
        if cube.min() <= 0 <= cube.max():
            assert np.array_equal(cube, band[i:i+2, j:j+2, k:k+2])


if __name__ == '__main__':
    test_accelerated_mesh_preserves_surface_and_order()
    test_narrow_band_keeps_exact_crossing_corner_values()
    print('PASS accelerated mesh matches scalar vertices and triangle order')
