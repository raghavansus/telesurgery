"""Profile native study-scene steps at several broad-phase tree depths."""
from collections import defaultdict
from pathlib import Path
import json
import os
import statistics
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import numpy as np
import Sofa
import Sofa.Simulation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.scene import build_scene


def run(family, depth):
    os.environ['SOFA_COLLISION_TREE_DEPTH'] = str(depth)
    root = Sofa.Core.Node('root')
    try:
        build_scene(root, study_track=f'{family}-a')
        Sofa.Simulation.init(root)
        c = root.guidewire_command_controller
        dt = float(root.dt.value)
        times = defaultdict(list)
        trace = []
        sequence = ((0., 0., 6, None), (.5, 0., 55, 'shallow'),
                    (.5, .018, 55, 'mid'), (.5, .014, 57, 'deep'),
                    (-.5, -.02, 14, 'deep'))
        for delta, turn, frames, phase in sequence:
            for _ in range(frames):
                c.apply_command(translation=delta, rotation=turn)
                start = perf_counter_ns()
                Sofa.Simulation.animate(root, dt)
                elapsed = (perf_counter_ns() - start) / 1e6
                if phase:
                    times[phase].append(elapsed)
                    x = root.Guidewire.DOFs.position.value[-1, :3]
                    s = root.force_feedback.sample
                    trace.append([*x, s.wall_contact_raw_mN, s.n_contacts])
        arr = np.array(trace)
        assert np.isfinite(arr).all()
        metrics = {phase: [round(statistics.median(a), 3), round(float(np.quantile(a, .95)), 3)]
                   for phase, a in times.items()}
        return arr, metrics
    finally:
        Sofa.Simulation.unload(root)


def main():
    with TemporaryDirectory(prefix='study-native-perf-') as tmp:
        os.environ['SCENE_FILE'] = str(Path(tmp) / 'scene.json')
        os.environ['FF_PORT'] = '28969'
        for family in ('distal', 'fork'):
            ref = None
            for depth in (14, 12, 16, 10, 14):
                trace, metrics = run(family, depth)
                if ref is None:
                    ref = trace
                tip_delta = np.linalg.norm(trace[:, :3] - ref[:, :3], axis=1)
                force_delta = np.abs(trace[:, 3] - ref[:, 3])
                print('COMPARISON', json.dumps(dict(family=family, depth=depth, ms=metrics,
                    tip_delta_max_mm=round(float(tip_delta.max()), 6),
                    force_delta_max_mN=round(float(force_delta.max()), 6),
                    differing_contact_frames=int(np.count_nonzero(trace[:, 4] != ref[:, 4])))), flush=True)


if __name__ == '__main__':
    main()
