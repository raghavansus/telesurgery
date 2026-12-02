"""Exercise the POSIX participant launcher without loading SOFA."""
from contextlib import contextmanager
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]


def reserve_port(kind):
    while True:
        sock = socket.socket(socket.AF_INET, kind)
        sock.bind(('127.0.0.1', 0))
        if sock.getsockname()[1] != 18769:
            return sock
        sock.close()


@contextmanager
def display_ports():
    with reserve_port(socket.SOCK_STREAM) as http, reserve_port(socket.SOCK_DGRAM) as udp:
        yield http, udp


class ParticipantLauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.marker = self.tmp / 'simulation-started'
        self.sim = self.tmp / 'sim'
        self.sim.write_text('#!/bin/sh\n: > "$SIM_MARKER"\n')
        self.sim.chmod(0o700)
        self.display_pid = self.tmp / 'display.pid'
        self.display = self.tmp / 'display-python'
        self.display.write_text(
            '#!/bin/sh\n'
            'if [ "$1" = -u ]; then printf "%s\\n" "$$" > "$DISPLAY_PID"; fi\n'
            'exec "$TEST_PYTHON" "$@"\n'
        )
        self.display.chmod(0o700)

    def launch(self, http_port, udp_port):
        with subprocess.Popen(
            ['sh', 'scripts/launch_participant.sh', '--phantom=3'], cwd=REPO,
            env={**os.environ, 'DISPLAY_HTTP_PORT': str(http_port),
                 'FF_PORT': str(udp_port), 'RK_PORT': str(udp_port),
                 'PARTICIPANT_INPUT': 'keyboard', 'DISPLAY_PYTHON': str(self.display),
                 'DISPLAY_PID': str(self.display_pid), 'TEST_PYTHON': sys.executable,
                 'SOFA_PYTHON': str(self.sim), 'SIM_MARKER': str(self.marker)},
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True,
        ) as proc:
            try:
                stdout, stderr = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    proc.communicate(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.communicate()
                raise
            return subprocess.CompletedProcess(proc.args, proc.returncode, stdout, stderr)

    def test_occupied_display_port_never_starts_simulation(self):
        for occupied in ('http', 'udp'):
            with self.subTest(occupied=occupied):
                with display_ports() as (http, udp):
                    http_port = http.getsockname()[1]
                    udp_port = udp.getsockname()[1]
                    if occupied == 'http':
                        http.listen()
                        udp.close()
                    else:
                        http.close()
                    result = self.launch(http_port, udp_port)
                started = self.marker.exists()
                self.marker.unlink(missing_ok=True)
                self.assertFalse(started, result.stdout + result.stderr)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f'{occupied} port', result.stderr)

    def launch_with_free_ports(self):
        with display_ports() as (http, udp):
            http_port, udp_port = http.getsockname()[1], udp.getsockname()[1]
        return self.launch(http_port, udp_port)

    def test_simulation_failure_stops_display_and_preserves_status(self):
        self.sim.write_text('#!/bin/sh\nexit 7\n')
        result = self.launch_with_free_ports()
        self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
        self.assertIn('Participant: ', result.stdout)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(self.display_pid.read_text()), 0)

    def test_display_failure_stops_running_simulation(self):
        self.sim.write_text(
            '#!/bin/sh\nprintf "%s\\n" "$$" > "$SIM_MARKER"\n'
            'while [ ! -s "$DISPLAY_PID" ]; do sleep 1; done\n'
            'read -r display_pid < "$DISPLAY_PID"\n'
            'kill -TERM "$display_pid" || exit 99\n'
            'exec sleep 30\n'
        )
        result = self.launch_with_free_ports()
        self.assertEqual(result.returncode, 128 + signal.SIGTERM, result.stdout + result.stderr)
        self.assertIn('Force display exited unexpectedly', result.stderr)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(self.marker.read_text()), 0)


if __name__ == '__main__':
    unittest.main()
