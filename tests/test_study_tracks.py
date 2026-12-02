"""Verify study-track anatomy and display-only mirror equivalence without SOFA."""
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.phantoms import get_phantom
from sim.phantoms.engine import compute_longest_route_length, point_segment_distance_t, sample_polyline
from sim.study_tracks import STUDY_TRACKS, get_study_track
from sim.views import build_scene_description


def ends(network):
    starts = {path[0][0] for path in network['paths']}
    return {path[-1][0] for path in network['paths'] if path[-1][0] not in starts}


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def screen_paths(scene, name):
    view = scene['views'][name]
    return frozenset(tuple((dot(p, view['right']), dot(p, view['up']), p[3]) for p in path)
                     for path in scene['paths'])


class Tracks(unittest.TestCase):
    def test_four_distinct_detector_layouts_share_one_physics_anatomy_per_family(self):
        expected = {f'{f}-{c}' for f in ('distal', 'fork') for c in 'abcd'}
        self.assertEqual(set(STUDY_TRACKS), expected)
        for group in ('distal', 'fork'):
            anatomy = set()
            silhouettes = set()
            for letter in 'abcd':
                track_id = f'{group}-{letter}'
                track = get_study_track(track_id)
                anatomy.add(track.phantom)
                network = get_phantom(track.phantom)
                scene = build_scene_description(network, track.phantom, 'Study', 0, .445,
                                                study_track=track_id)
                self.assertEqual(scene['phantom']['track'], track_id)
                for name in ('top', 'front'):
                    view = scene['views'][name]
                    self.assertTrue(all(dot(p, view['right']) < dot(scene['entry'], view['right'])
                                        for p in scene['targets'].values()))
                silhouettes.add(tuple(screen_paths(scene, name) for name in ('top', 'front')))
            self.assertEqual(len(anatomy), 1)
            self.assertEqual(len(silhouettes), 4)

    def test_each_original_goal_becomes_a_fork_with_a_long_scored_arm(self):
        base = get_phantom(get_study_track('distal-a').phantom)
        fork = get_phantom(get_study_track('fork-a').phantom)
        self.assertEqual(len(base['targets']), 5)
        self.assertEqual(len(ends(base)), 9)
        self.assertEqual(len(ends(fork)), 14)
        self.assertEqual(set(base['targets']), set(fork['targets']))
        self.assertTrue(ends(base) - {min(ends(base), key=lambda p: math.dist(p, goal))
                                       for goal in base['targets'].values()} <= ends(fork))
        for name, junction in base['targets'].items():
            arms = [p for p in fork['paths'] if p[0][0] == junction]
            self.assertEqual(len(arms), 2, name)
            length = lambda p: sum(math.dist(a[0], b[0]) for a, b in zip(p, p[1:]))
            short, long = sorted(arms, key=length)
            self.assertGreaterEqual(length(long) - length(short), 10, name)
            self.assertGreaterEqual(math.dist(junction, fork['targets'][name]), 17, name)
            self.assertAlmostEqual(math.dist(fork['targets'][name], long[-1][0]), 5)
        self.assertGreater(compute_longest_route_length(fork) - compute_longest_route_length(base), 15)
        self.assertLess(compute_longest_route_length(fork), 180)

    def test_new_arms_do_not_open_into_unrelated_distal_branches(self):
        base = get_phantom(get_study_track('distal-a').phantom)
        fork = get_phantom(get_study_track('fork-a').phantom)
        for name, junction in base['targets'].items():
            foreign_segments = [(a, ra, b, rb) for p in fork['paths']
                                if p[0][0] != junction and p[-1][0] != junction
                                for (a, ra), (b, rb) in zip(p, p[1:])]
            for arm in [p for p in fork['paths'] if p[0][0] == junction]:
                for point, radius in sample_polyline(arm, spacing=.7):
                    if math.dist(point, junction) <= 5:
                        continue
                    for a, ra, b, rb in foreign_segments:
                        distance, t = point_segment_distance_t(point, a, b)
                        self.assertGreater(distance - radius - ra - t * (rb - ra), 0,
                                           (name, point, a, b))


if __name__ == '__main__':
    unittest.main(verbosity=2)
