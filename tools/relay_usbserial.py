#!/usr/bin/env python3
"""Read a USB serial controller on the Docker host and relay it into a Linux PTY."""
import argparse
import os
import select
import signal
import stat
import subprocess
import sys
import termios
import tty

WORKER = r'''
import fcntl, os, pty, select, stat, sys, tty
from pathlib import Path

MAX_LINE = 512  # The firmware sends short newline-terminated absolute readings.

def write_ready(master, suffix, latest):
    # Never replace a partially written line. A whole unsent sample, on the
    # other hand, can be superseded by the next absolute reading.
    try:
        if suffix:
            suffix = suffix[os.write(master, suffix):]
        if not suffix and latest:
            suffix, latest = latest[os.write(master, latest):], b''
    except BlockingIOError:
        pass
    return suffix, latest

def forward(master):
    os.set_blocking(master, False)
    fragment = b''
    suffix = latest = b''
    while True:
        readable, writable, _ = select.select([0], [master] if suffix or latest else [], [])
        if writable:
            suffix, latest = write_ready(master, suffix, latest)
        if not readable:
            continue
        chunk = os.read(0, 4096)
        if not chunk:
            return  # Never wait for a PTY reader on EOF.
        parts = chunk.split(b'\n')
        for part in parts[:-1]:
            if fragment is not None and len(fragment) + len(part) < MAX_LINE:
                latest = fragment + part + b'\n'
                if not suffix:
                    suffix, latest = write_ready(master, suffix, latest)
            fragment = b''
        if fragment is not None:
            fragment += parts[-1]
            if len(fragment) >= MAX_LINE:
                fragment = None  # Ignore an oversized line through its next newline.

def run(link):
    # Keep all operations relative to the same, verified directory inode.
    parent = os.open(link.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(parent)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise SystemExit(f'{link.parent} must be a private directory owned by the simulator UID (mode 0700)')
        lock = os.open(link.name + '.lock', os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                       0o600, dir_fd=parent)
        try:
            info = os.fstat(lock)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
                raise SystemExit(f'Invalid relay lock for {link}')
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise SystemExit(f'Another relay holds the lock for {link}') from None
            master, slave = pty.openpty()
            try:
                name = os.ttyname(slave)
                tty.setraw(slave)
                try:
                    # symlink() fails atomically if any entry already exists.
                    os.symlink(name, link.name, dir_fd=parent)
                except FileExistsError:
                    raise SystemExit(f'{link} already exists; remove it manually if stale') from None
                created = os.stat(link.name, dir_fd=parent, follow_symlinks=False)
                try:
                    print(f'Controller relay connected: {link} -> {name}', flush=True)
                    forward(master)
                finally:
                    try:
                        current = os.stat(link.name, dir_fd=parent, follow_symlinks=False)
                        if os.path.samestat(created, current):
                            os.unlink(link.name, dir_fd=parent)
                    except FileNotFoundError:
                        pass
            finally:
                os.close(slave)
                os.close(master)
        finally:
            os.close(lock)
    finally:
        os.close(parent)

run(Path(sys.argv[1]))
'''


def stop_worker(worker):
    # Unbuffered stdin makes close an EOF, not a potentially blocking flush.
    worker.stdin.close()
    try:
        return worker.wait(timeout=1)
    except subprocess.TimeoutExpired:
        print('Relay worker did not exit on EOF; terminating the local worker process', file=sys.stderr)
        worker.terminate()
    try:
        return worker.wait(timeout=0.5)
    except subprocess.TimeoutExpired:
        worker.kill()
    try:
        return worker.wait(timeout=0.5)
    except subprocess.TimeoutExpired:
        print('Relay worker did not exit after kill', file=sys.stderr)
        return 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('container', help='Docker container name or ID')
    p.add_argument('serial_port', nargs='?', default='/dev/cu.usbserial-10')
    p.add_argument('--target', required=True,
                   help='Unused PTY link path in a mode-0700 directory owned by the simulator user inside Docker')
    p.add_argument('--container-user', required=True, help='Linux user or UID running the simulation')
    p.add_argument('--direct-test-target', help=argparse.SUPPRESS)
    args = p.parse_args()
    if not stat.S_ISCHR(os.stat(args.serial_port).st_mode):
        p.error('serial port must be a character device')
    stopping = False

    def request_stop(signum, frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    fd = os.open(args.serial_port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    original = None
    try:
        original = termios.tcgetattr(fd)
        tty.setraw(fd)
        attrs = termios.tcgetattr(fd)
        attrs[2] &= ~(termios.PARENB | termios.CSTOPB | termios.CSIZE | getattr(termios, 'CRTSCTS', 0) | getattr(termios, 'CCTS_OFLOW', 0) | getattr(termios, 'CRTS_IFLOW', 0))
        attrs[2] |= termios.CS8 | termios.CLOCAL | termios.CREAD
        attrs[4] = attrs[5] = termios.B115200
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        command = ([sys.executable] if args.direct_test_target else
                   ['docker', 'exec', '-i', '--user', args.container_user, '--', args.container, 'python3'])
        worker = subprocess.Popen(command + ['-u', '-c', WORKER, args.direct_test_target or args.target],
                                  stdin=subprocess.PIPE, bufsize=0, start_new_session=True)
        try:
            pipe = worker.stdin.fileno()
            os.set_blocking(pipe, False)
            pending = b''
            while not stopping and worker.poll() is None:
                # Preserve the byte stream to the worker (which handles whole-line
                # drops), while keeping a stalled Docker pipe interruptible.
                readable, writable, _ = select.select([] if pending else [fd], [pipe] if pending else [], [], 0.2)
                try:
                    if writable:
                        pending = pending[os.write(pipe, pending):]
                    elif readable:
                        pending = os.read(fd, 4096)
                        if not pending:
                            raise OSError('serial device disconnected')
                except BlockingIOError:
                    continue
                except BrokenPipeError:
                    break  # Report the worker's exit status instead.
        finally:
            status = stop_worker(worker)
        if status != 0:
            raise SystemExit(status if status > 0 else 128 - status)
    finally:
        if original is not None:
            try:
                termios.tcsetattr(fd, termios.TCSANOW, original)
            except OSError:
                pass
        os.close(fd)


if __name__ == '__main__':
    main()
