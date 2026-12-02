"""Display transport must preserve a full-length XL wire frame."""
import importlib.util
import json
import socket
import threading
import time
from pathlib import Path

path = Path(__file__).resolve().parents[1] / 'tools' / 'force_display.py'
spec = importlib.util.spec_from_file_location('force_display', path)
display = importlib.util.module_from_spec(spec)
spec.loader.exec_module(display)


def test_receives_full_xl_wire_datagram():
    points = [[10.25, -12.75, round(i * .73, 2)] for i in range(369)]
    packet = dict(kind='wire', wire=points, xtip=300.0, scene_version=1)
    payload = json.dumps(packet, separators=(',', ':')).encode()
    assert len(payload) > 4096
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        receiver.bind(('127.0.0.1', 0))
        receiver.settimeout(.2)

        def listen():
            try:
                display.udp_listener(receiver)
            except (TimeoutError, OSError):
                pass

        thread = threading.Thread(target=listen)
        thread.start()
        sender.sendto(payload, receiver.getsockname())
        thread.join(timeout=1)
        assert not thread.is_alive()
        with display.LOCK:
            assert display.STATE['wire'] == packet, f'{len(payload)}-byte wire frame did not reach the display'


if __name__ == '__main__':
    test_receives_full_xl_wire_datagram()
    print('PASS display received a complete 369-node wire frame')
