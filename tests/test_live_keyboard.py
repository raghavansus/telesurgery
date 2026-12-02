"""Fast tests for coalescing live browser repeats without a SOFA install."""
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
    def test_repeats_coalesce_per_axis_and_expired_repeats_are_ignored(self):
        keys = []
        cc = SimpleNamespace(_pending_translation=0, _pending_rotation=0, translation_step=.5,
                             rotation_step=.1, onKeypressedEvent=lambda event: keys.append(event['key']))
        ctrl = remote.RemoteKeyController.__new__(remote.RemoteKeyController)
        ctrl.command_controller = cc
        ctrl.presses = ctrl.dropped = 0
        ctrl.manual_poll = False
        ctrl._socket = Socket(*[dict(key='d', sent_at=9.95)] * 7,
                              dict(key='a', sent_at=9.98), dict(key='e', sent_at=9.97),
                              dict(key='q', sent_at=8.0))
        with patch('time.monotonic', return_value=10.0):
            ctrl.onAnimateBeginEvent({})
            ctrl.onAnimateBeginEvent({})
        self.assertEqual(keys, ['a', 'e'])
        self.assertEqual(ctrl.presses, 2)


if __name__ == '__main__':
    unittest.main()
