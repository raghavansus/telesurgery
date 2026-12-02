"""Live browser tap and repeat tests without SOFA or UDP sockets."""
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / 'sim' / 'remote_keys.py'
spec = importlib.util.spec_from_file_location('remote_keys_under_test', path)
remote = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'Sofa': SimpleNamespace(Core=SimpleNamespace(Controller=object))}):
    spec.loader.exec_module(remote)


class Socket:
    def __init__(self, *messages):
        self.messages = iter(messages)

    def recvfrom(self, _):
        message = next(self.messages, None)
        if message is None:
            raise BlockingIOError()
        return json.dumps(message).encode(), None


class BrowserInput(unittest.TestCase):
    def setUp(self):
        self.keys = []
        self.cc = SimpleNamespace(_pending_translation=0, _pending_rotation=0,
                                  translation_step=.5, rotation_step=.125,
                                  onKeypressedEvent=self.press)
        with patch.object(remote, '_shared_socket', return_value=Socket()):
            self.ctrl = remote.RemoteKeyController(self.cc, 5558)

    def press(self, event):
        key = event['key']
        self.keys.append(key)
        if key in 'da':
            self.cc._pending_translation += self.cc.translation_step * (1 if key == 'd' else -1)
        else:
            self.cc._pending_rotation += self.cc.rotation_step * (1 if key == 'e' else -1)

    def poll(self, *messages, now=10.0):
        self.ctrl._socket = Socket(*messages)
        with patch.object(remote.time, 'monotonic', return_value=now):
            self.ctrl.onAnimateBeginEvent({})

    def test_repeats_coalesce_per_axis_and_expired_repeats_are_ignored(self):
        self.poll(dict(key='q', sent_at=9.7, tap=False))
        self.assertEqual(self.keys, [])
        self.poll(*[dict(key='d', sent_at=9.95)] * 7,
                  dict(key='a', sent_at=9.98), dict(key='d', sent_at=9.96),
                  dict(key='e', sent_at=9.97))
        self.cc._pending_translation = self.cc._pending_rotation = 0
        self.poll()
        self.assertEqual(self.keys, ['a', 'e'])
        self.assertEqual(self.ctrl.presses, 2)

    def test_repeats_on_busy_axis_are_not_replayed(self):
        self.cc._pending_translation = .5
        self.poll(*[dict(key='d', sent_at=9.99, tap=False)] * 20)
        self.cc._pending_translation = 0
        self.poll(now=10.01)
        self.assertEqual(self.keys, [])

    def test_tap_takes_priority_over_newer_repeat_on_its_axis(self):
        self.poll(dict(key='a', sent_at=9.7, tap=True),
                  dict(key='d', sent_at=9.99, tap=False),
                  dict(key='e', sent_at=9.99, tap=False))
        self.cc._pending_translation = self.cc._pending_rotation = 0
        self.poll()
        self.assertEqual(self.keys, ['a', 'e'])

    def test_distinct_taps_on_one_axis_run_in_order_without_cancelling(self):
        self.poll(dict(key='d', sent_at=9.91, tap=True),
                  dict(key='d', sent_at=9.92, tap=True),
                  dict(key='a', sent_at=9.93, tap=True))
        self.assertEqual(self.keys, ['d'])
        self.poll(dict(key='d', sent_at=10.01, tap=False), now=10.02)
        self.assertEqual(self.keys, ['d'])
        for expected in (['d', 'd'], ['d', 'd', 'a'], ['d', 'd', 'a']):
            self.cc._pending_translation = 0
            self.poll(now=10.03)
            self.assertEqual(self.keys, expected)

    def test_tap_queue_is_bounded_per_axis(self):
        self.cc._pending_translation = .5
        self.poll(*(dict(key='d', sent_at=9.9, tap=True) for _ in range(10)),
                  dict(key='a', sent_at=9.95, tap=True),
                  dict(key='e', sent_at=9.95, tap=True))
        self.assertEqual(self.keys, ['e'])
        for _ in range(11):
            self.cc._pending_translation = 0
            self.poll()
        self.assertEqual(self.keys, ['e'] + ['d'] * 10)
        self.assertEqual(self.ctrl.dropped, 1)

    def test_queued_and_incoming_expired_taps_are_not_played(self):
        self.cc._pending_translation = .5
        self.poll(*(dict(key='d', sent_at=9.0, tap=True) for _ in range(10)))
        self.cc._pending_translation = 0
        self.poll(dict(key='q', sent_at=8.0, tap=True),
                  dict(key='a', sent_at=10.59, tap=True), now=10.6)
        self.assertEqual(self.keys, ['a'])

    def test_delayed_repeats_cannot_reverse_newer_input_across_polls(self):
        for tap in (True, False):
            with self.subTest(reversal_is_tap=tap):
                self.setUp()
                self.poll(dict(key='d', sent_at=9.9, tap=False))
                self.cc._pending_translation = 0
                self.poll(dict(key='a', sent_at=9.96, tap=tap))
                self.cc._pending_translation = 0
                self.poll(dict(key='d', sent_at=9.95, tap=False))
                self.assertEqual(self.keys, ['d', 'a'])
                self.poll(dict(key='a', sent_at=9.99, tap=False))
                self.assertEqual(self.keys, ['d', 'a', 'a'])

    def test_untimestamped_presses_use_legacy_backlog_limit(self):
        self.cc._pending_translation = 4.5
        self.poll(dict(key='d'), dict(key='a'), dict(key='e'), dict(key='q'))
        self.assertEqual(self.keys, ['d', 'e', 'q'])
        self.assertEqual(self.ctrl.presses, 3)
        self.assertEqual(self.ctrl.dropped, 1)


if __name__ == '__main__':
    unittest.main()
