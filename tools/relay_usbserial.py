#!/usr/bin/env python3
"""Read a USB serial controller on the Docker host and relay it into a Linux PTY."""
import argparse
import os
import select
import stat
import subprocess
import sys
import termios
import tty

WORKER = r'''
import fcntl, os, pty, stat, sys, tty
from pathlib import Path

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
                    while chunk := os.read(0, 4096):
                        while chunk:
                            chunk = chunk[os.write(master, chunk):]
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
        with subprocess.Popen(command + ['-u', '-c', WORKER, args.direct_test_target or args.target], stdin=subprocess.PIPE) as worker:
            try:
                while worker.poll() is None:
                    if not select.select([fd], [], [], 0.5)[0]:
                        continue
                    try:
                        chunk = os.read(fd, 4096)
                    except BlockingIOError:
                        continue
                    if not chunk:
                        raise OSError('serial device disconnected')
                    worker.stdin.write(chunk)
                    worker.stdin.flush()
            except KeyboardInterrupt:
                pass
            finally:
                worker.stdin.close()
            status = worker.wait()
            if status != 0:
                raise SystemExit(status)
    finally:
        if original is not None:
            try:
                termios.tcsetattr(fd, termios.TCSANOW, original)
            except OSError:
                pass
        os.close(fd)


if __name__ == '__main__':
    main()
