#!/bin/sh
# Starts a keyboard or serial-driven SOFA simulation and its browser displays.
# Usage: sh scripts/launch_participant.sh --phantom=3 --variant=0
set -eu
cd "$(dirname "$0")/.."
. scripts/sofa_env.sh

http_port=${DISPLAY_HTTP_PORT:-8765}
export FF_PORT=${FF_PORT:-5557}
export RK_PORT=${RK_PORT:-5558}
# The browser preview benefits from more selective collision bounding boxes.
export SOFA_COLLISION_TREE_DEPTH=${SOFA_COLLISION_TREE_DEPTH:-14}
case ${PARTICIPANT_INPUT:-keyboard} in
    keyboard) entry=keyboard_control.py ;;
    serial) entry=motion_scale_control.py ;;
    *) printf 'PARTICIPANT_INPUT must be keyboard or serial\n' >&2; exit 2 ;;
esac

# POSIX sh has no wait -n. Use Python to supervise both children and read a
# private readiness pipe rather than probing a port that may already be in use.
exec "${DISPLAY_PYTHON:-python3}" -c '
import os
import select
import signal
import subprocess
import sys
import time

http_port, entry, input_mode, *sim_args = sys.argv[1:]
children = []
stop = 0

def request_stop(signum, frame):
    global stop
    stop = 128 + signum

def status(code):
    return 128 - code if code < 0 else code

def run():
    read_fd, write_fd = os.pipe()
    try:
        try:
            display = subprocess.Popen([
                os.environ.get("DISPLAY_PYTHON") or sys.executable,
                "-u", "tools/force_display.py", "--http-port", http_port,
                "--udp-port", os.environ["FF_PORT"], "--command-port", os.environ["RK_PORT"],
                "--ready-fd", str(write_fd),
            ], pass_fds=(write_fd,))
            children.append(display)
        finally:
            os.close(write_fd)
        deadline = time.monotonic() + 10
        while not stop:
            if select.select([read_fd], [], [], 0.1)[0]:
                ready = os.read(read_fd, 1)
                code = display.poll()
                if ready == b"1" and code is None:
                    break
                print("Force display exited before it was ready", file=sys.stderr)
                return status(code or 1)
            if time.monotonic() >= deadline:
                print("Timed out waiting for force display readiness", file=sys.stderr)
                return 1
    finally:
        os.close(read_fd)
    if stop:
        return stop

    url = f"http://127.0.0.1:{http_port}"
    print(f"Operator display: {url}/ ({input_mode} input)", flush=True)
    print(f"Participant: {url}/participant", flush=True)
    # The web controls are the input source; the child has no terminal input.
    sim = subprocess.Popen([
        os.environ.get("SOFA_PYTHON") or "python3", "-u", entry, "--headless", *sim_args,
    ], stdin=subprocess.DEVNULL, env=dict(os.environ, TERMINAL_KEYS="0"))
    children.append(sim)
    while not stop:
        code = display.poll()
        if code is not None:
            print(f"Force display exited unexpectedly (status {status(code)})", file=sys.stderr)
            return status(code) or 1
        code = sim.poll()
        if code is not None:
            return status(code)
        time.sleep(0.1)
    return stop

signal.signal(signal.SIGINT, request_stop)
signal.signal(signal.SIGTERM, request_stop)
try:
    result = run()
finally:
    for child in children:
        child.terminate()
    for child in children:
        try:
            child.wait(timeout=2)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
sys.exit(stop or result)
' "$http_port" "$entry" "${PARTICIPANT_INPUT:-keyboard}" "$@"
