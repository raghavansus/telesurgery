"""Native SOFA smoke replay: compare identical input through all eight tracks."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import Sofa
import Sofa.Simulation
from sim.scene import build_scene
from sim.study_tracks import STUDY_TRACKS


def replay(track):
    root = Sofa.Core.Node('root')
    try:
        build_scene(root, study_track=track)
        Sofa.Simulation.init(root)
        c = root.guidewire_command_controller
        dt = float(root.dt.value)
        frames = []
        for movement, rotation, steps in ((0, 0, 8), (.5, 0, 80), (.5, .035, 40), (-.5, -.035, 12)):
            for _ in range(steps):
                c.apply_command(translation=movement, rotation=rotation)
                Sofa.Simulation.animate(root, dt)
                pose = root.Guidewire.DOFs.position.value
                assert np.isfinite(pose).all(), track
                frames.append((c.get_insertion_depth(), c.get_rotation_degrees(), *pose[-1, :3]))
        scene = root.scene_stream.scene
        assert scene['phantom']['track'] == track and scene['phantom']['variant'] == 0
        return np.array(frames), c.max_length
    finally:
        Sofa.Simulation.unload(root)


def main():
    with TemporaryDirectory(prefix='study-track-test-') as temp:
        os.environ['SCENE_FILE'] = str(Path(temp) / 'scene.json')
        os.environ['FF_PORT'] = '0'  # no existing preview receives test telemetry
        os.environ.pop('SS_DISABLE', None)
        references = {}
        for track in STUDY_TRACKS:
            poses, cap = replay(track)
            family = track.split('-')[0]
            if family in references:
                baseline, limit = references[family]
                assert np.allclose(poses, baseline, rtol=0, atol=1e-8), track
                assert cap == limit, track
            else:
                references[family] = poses, cap
            print(f'PASS {track}: {len(poses)} frames, max insertion {cap:.2f} mm', flush=True)


if __name__ == '__main__':
    main()
