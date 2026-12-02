#!/usr/bin/env python3
"""Forward an existing Docker demo to the host's loopback, without publishing a container port."""
import argparse
import base64
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import itertools
import json
import subprocess
import sys
import threading

WORKER = r'''
import base64, http.client, json, sys, threading
from concurrent.futures import ThreadPoolExecutor
lock = threading.Lock()
def request(j):
    conn = http.client.HTTPConnection('127.0.0.1', int(sys.argv[1]), timeout=5)
    try:
        conn.request(j['method'], j['path'], body=base64.b64decode(j['body']), headers=j['headers'])
        r = conn.getresponse()
        msg = [j['id'], r.status, r.getheader('Content-Type', 'application/octet-stream'), base64.b64encode(r.read()).decode()]
    except Exception as e:
        msg = [j['id'], 502, 'text/plain', base64.b64encode(str(e).encode()).decode()]
    finally:
        conn.close()
    with lock:
        print(json.dumps(msg), flush=True)
with ThreadPoolExecutor(max_workers=8) as pool:
    for line in sys.stdin:
        pool.submit(request, json.loads(line))
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('container', help='Docker container ID or name')
    parser.add_argument('--port', type=int, default=18765, help='host loopback port')
    parser.add_argument('--container-port', type=int, default=18765, help='container loopback port')
    parser.add_argument('--self-test-direct', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    command = [sys.executable] if args.self_test_direct else ['docker', 'exec', '-i', '--', args.container, 'python3']
    process = subprocess.Popen(command + ['-u', '-c', WORKER, str(args.container_port)], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, text=True, encoding='utf8', bufsize=1)
    waiting = {}
    lock = threading.Lock()
    ids = itertools.count()

    def read_replies():
        try:
            for line in process.stdout:
                seq, status, kind, payload = json.loads(line)
                with lock:
                    future = waiting.pop(seq, None)
                if future is not None:
                    future.set_result((status, kind, base64.b64decode(payload)))
        finally:
            with lock:
                for future in waiting.values():
                    future.set_exception(ConnectionError('Docker relay disconnected'))
                waiting.clear()

    threading.Thread(target=read_replies, daemon=True).start()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            self.relay()

        def do_POST(self):
            if self.path != '/command' or self.headers.get('X-Requested-With') != 'fetch':
                self.send_error(403)
                return
            self.relay()

        def relay(self):
            allowed = {f'127.0.0.1:{args.port}', f'localhost:{args.port}'}
            if self.headers.get('Host') not in allowed or not self.path.startswith('/') or self.path.startswith('//'):
                self.send_error(403)
                return
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 <= size <= 16384:
                self.send_error(413)
                return
            body = base64.b64encode(self.rfile.read(size)).decode()
            headers = {k: self.headers[k] for k in ('Content-Type', 'X-Requested-With') if k in self.headers}
            seq = next(ids)
            future = Future()
            try:
                with lock:
                    waiting[seq] = future
                    process.stdin.write(json.dumps(dict(id=seq, method=self.command, path=self.path, body=body, headers=headers)) + '\n')
                    process.stdin.flush()
                status, kind, data = future.result(timeout=8)
            except (OSError, TimeoutError) as e:
                self.send_error(502, str(e))
                return
            finally:
                with lock:
                    waiting.pop(seq, None)
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)

    try:
        with ThreadingHTTPServer(('127.0.0.1', args.port), Handler) as server:
            print(f'Participant: http://127.0.0.1:{args.port}/participant', flush=True)
            print(f'Operator display: http://127.0.0.1:{args.port}/', flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        process.stdin.close()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.terminate()


if __name__ == '__main__':
    main()
