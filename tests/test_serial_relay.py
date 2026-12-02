"""Exercise the relay with kernel PTYs only (no Docker or USB device)."""
import os
from pathlib import Path
import pty
import select
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager


RELAY = Path(__file__).resolve().parents[1] / 'tools' / 'relay_usbserial.py'
TIMEOUT = 3


@contextmanager
def relay(target):
    master, slave = pty.openpty()
    try:
        with subprocess.Popen(
            [sys.executable, str(RELAY), 'unused', os.ttyname(slave),
             '--target', str(target), '--container-user', str(os.geteuid()),
             '--direct-test-target', str(target)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
        ) as proc:
            try:
                yield proc, master
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
    finally:
        os.close(master)
        os.close(slave)


class SerialRelayTest(unittest.TestCase):
    def wait_ready(self, proc):
        self.assertTrue(select.select([proc.stdout], [], [], TIMEOUT)[0], 'relay did not start')
        self.assertIn(b'Controller relay connected:', proc.stdout.readline())

    def stop(self, proc, target):
        proc.send_signal(signal.SIGINT)
        try:
            _, stderr = proc.communicate(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            self.fail('relay did not shut down on SIGINT')
        self.assertEqual(proc.returncode, 0, stderr)
        self.assertFalse(os.path.lexists(target))

    def feed(self, master, payload):
        data = memoryview(payload)
        deadline = time.monotonic() + TIMEOUT
        while data:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([], [master], [], remaining)[1]:
                break
            try:
                data = data[os.write(master, data):]
            except BlockingIOError:
                pass
        return len(data)

    def read_until(self, fd, suffix):
        data = bytearray()
        deadline = time.monotonic() + TIMEOUT
        while not data.endswith(suffix):
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
                self.fail(f'timed out waiting for {suffix!r}')
            data.extend(os.read(fd, 4096))
        return bytes(data)

    def test_normal_pty_preserves_fragmented_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'controller'
            with relay(target) as (proc, master):
                self.wait_ready(proc)
                fd = os.open(target, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
                try:
                    os.write(master, b'1.5,2')
                    self.assertFalse(select.select([fd], [], [], 0.1)[0], 'incomplete reading escaped')
                    os.write(master, b'.0\r\n-3,4\n')
                    self.assertEqual(self.read_until(fd, b'-3,4\n'), b'1.5,2.0\r\n-3,4\n')
                finally:
                    os.close(fd)
                self.stop(proc, target)

    def test_second_relay_cannot_take_over_active_target(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'controller'
            with relay(target) as (first, _):
                self.wait_ready(first)
                destination = os.readlink(target)
                with relay(target) as (second, _):
                    _, stderr = second.communicate(timeout=TIMEOUT)
                    self.assertNotEqual(second.returncode, 0)
                    self.assertIn(b'holds the lock', stderr)
                self.assertEqual(os.readlink(target), destination)
                self.stop(first, target)

    def test_no_reader_cannot_stall_feed_or_shutdown(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'controller'
            with relay(target) as (proc, master):
                self.wait_ready(proc)
                os.set_blocking(master, False)
                line = b'123.456,-789.012\r\n'
                remaining = self.feed(master, line * 65536)
                self.stop(proc, target)  # Stop while the destination still has no reader.
                self.assertEqual(remaining, 0, 'backpressure stalled serial ingestion')

    def test_reader_resuming_after_saturation_receives_only_intact_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'controller'
            with relay(target) as (proc, master):
                self.wait_ready(proc)
                os.set_blocking(master, False)
                lines = [f'{i:06d},-789.012\r\n'.encode() for i in range(32768)]
                self.assertEqual(self.feed(master, b''.join(lines)), 0)
                fd = os.open(target, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
                try:
                    data = bytearray(os.read(fd, 4096))  # Free PTY space before sending a fresh reading.
                    marker = b'-999.01,0\r\n'
                    self.assertEqual(self.feed(master, marker), 0)
                    data.extend(self.read_until(fd, marker))
                    received = bytes(data).splitlines(keepends=True)
                    self.assertEqual(received[-1], marker)
                    self.assertGreater(len(received), 1)
                    self.assertLess(len(received), len(lines))  # The PTY really saturated.
                    self.assertTrue(set(received[:-1]).issubset(set(lines)))
                    self.assertEqual(received[:-1], sorted(set(received[:-1])))
                finally:
                    os.close(fd)
                self.stop(proc, target)

    def test_occupied_target_is_not_replaced(self):
        for kind in ('file', 'symlink'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                target = Path(directory) / 'controller'
                if kind == 'file':
                    target.write_bytes(b'keep me')
                else:
                    target.symlink_to('unrelated-missing-file')
                with relay(target) as (proc, _):
                    try:
                        _, stderr = proc.communicate(timeout=TIMEOUT)
                    except subprocess.TimeoutExpired:
                        self.fail('relay started despite an occupied target')
                    self.assertNotEqual(proc.returncode, 0)
                    self.assertIn(b'already exists', stderr)
                    if kind == 'file':
                        self.assertFalse(target.is_symlink())
                        self.assertEqual(target.read_bytes(), b'keep me')
                    else:
                        self.assertEqual(os.readlink(target), 'unrelated-missing-file')

    def test_nonprivate_parent_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory) / 'shared'
            parent.mkdir(mode=0o755)
            parent.chmod(0o755)
            target = parent / 'controller'
            with relay(target) as (proc, _):
                try:
                    _, stderr = proc.communicate(timeout=TIMEOUT)
                except subprocess.TimeoutExpired:
                    self.fail('relay started in a nonprivate directory')
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn(b'private directory', stderr)
                self.assertFalse(os.path.lexists(target))
