"""Compare narrow-band cold mesh builds to the prior dense NumPy sampling."""
from pathlib import Path
import json
import statistics
import sys
from time import perf_counter
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from sim.phantoms import get_phantom
from sim.phantoms import engine

sampler = engine._sample_grid


def dense(np, axes, segments, **kwargs):
    return sampler(np, axes, segments)


def main(ids):
    for phantom in ids:
        network = get_phantom(phantom)
        timings = {name: [] for name in ('dense', 'narrow')}
        meshes = {}
        for name in ('narrow', 'dense', 'dense', 'narrow'):
            with patch.object(engine, '_sample_grid', dense if name == 'dense' else sampler):
                start = perf_counter()
                mesh = engine.build_vessel_mesh(network, use_cache=False)
                timings[name].append(perf_counter() - start)
            if meshes:
                assert mesh == next(iter(meshes.values())), f'phantom {phantom} mesh changed'
            meshes[name] = mesh
        print('MESH', json.dumps(dict(phantom=phantom,
              dense_s=round(statistics.median(timings['dense']), 4),
              narrow_s=round(statistics.median(timings['narrow']), 4),
              vertices=len(mesh[0]), faces=len(mesh[1]), exact=True)), flush=True)


if __name__ == '__main__':
    main([int(x) for x in sys.argv[1:]] or [8, 9, 7])
