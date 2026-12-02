# sim/remote_keys.py
#
# Receives d/a/e/q commands over UDP (127.0.0.1:RK_PORT, default 5558) and
# feeds them to the same GuidewireCommandController handler that SOFA key
# events use. tools/force_display.py's page forwards its on-screen buttons and
# keyboard to this port, which works even when SOFA's own window delivers no
# key events. Polled once per physics step, no threads.
#
# Presses are dropped while a backlog of unapplied motion is already queued, so
# holding a key on a slow scene cannot run the wire far past where it was let go.

import json
import os
import socket
import sys
import time

import Sofa

KEYS = "daeq"
DEFAULT_PORT = 5558
MAX_BACKLOG_STEPS = 10     # queued presses beyond this are ignored
REPEAT_MAX_AGE_S = 0.22
TAP_MAX_AGE_S = 1.5


def _shared_socket(port):
    """One bound socket per port for the life of the process.

    SOFA can rebuild the scene inside the same process (reload); the old
    scene's socket would still hold the port, so a rebuilt controller could
    not bind it and silently stopped reading commands. Keeping the socket on
    `sys` (which survives module reloads) lets every rebuilt scene reuse it.
    """

    sockets = getattr(sys, "_telesurgery_remote_key_sockets", None)
    if sockets is None:
        sockets = sys._telesurgery_remote_key_sockets = {}

    sock = sockets.get(port)
    if sock is None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", port))
        sock.setblocking(False)
        sockets[port] = sock
    return sock


class RemoteKeyController(Sofa.Core.Controller):

    def __init__(self, command_controller, port, **kwargs):
        super().__init__(**kwargs)
        self.command_controller = command_controller
        self.port = port
        self.presses = 0
        self.dropped = 0
        self.manual_poll = False

        self._socket = _shared_socket(port)

    def _backlog_full(self, key):
        cc = self.command_controller
        if key in "da":
            return abs(cc._pending_translation) >= MAX_BACKLOG_STEPS * cc.translation_step
        return abs(cc._pending_rotation) >= MAX_BACKLOG_STEPS * cc.rotation_step

    def onAnimateBeginEvent(self, event):
        if not self.manual_poll:
            self.poll()

    def poll(self):
        live = {}
        while True:
            try:
                data, _ = self._socket.recvfrom(256)
            except OSError:
                break
            try:
                message = json.loads(data)
            except ValueError:
                continue
            if not isinstance(message, dict):
                continue
            key = str(message.get("key", "")).lower()
            if key not in KEYS or len(key) != 1:
                continue
            if "sent_at" in message:
                age_limit = TAP_MAX_AGE_S if message.get("tap") is True else REPEAT_MAX_AGE_S
                sent_at = message["sent_at"]
                if not isinstance(sent_at, (int, float)) or not 0 <= time.monotonic() - sent_at <= age_limit:
                    continue
                axis = "translation" if key in "da" else "rotation"
                if axis not in live or sent_at >= live[axis][0]:
                    live[axis] = sent_at, key
                continue
            if self._backlog_full(key):
                self.dropped += 1
                continue
            self.presses += 1
            self.command_controller.onKeypressedEvent({"key": key})
        for axis, (_, key) in live.items():
            # Live browser input never builds or plays through a repeat queue.
            if not getattr(self.command_controller, f"_pending_{axis}"):
                self.presses += 1
                self.command_controller.onKeypressedEvent({"key": key})


def maybe_attach(rootNode):
    """Attach unless RK_DISABLE=1; skip with a message if the port is taken."""

    if os.environ.get("RK_DISABLE") == "1":
        return None

    port = int(os.environ.get("RK_PORT", DEFAULT_PORT))
    try:
        controller = RemoteKeyController(
            name="RemoteKeyController",
            command_controller=rootNode.guidewire_command_controller,
            port=port,
        )
    except OSError as exc:
        print(f"REMOTE KEYS | not available: cannot bind udp port {port} ({exc})")
        return None

    rootNode.addObject(controller)
    print(
        f"REMOTE KEYS | listening on udp 127.0.0.1:{port} for d/a/e/q from the "
        "force display page (RK_DISABLE=1 disables)"
    )
    return controller
