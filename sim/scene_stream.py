# sim/scene_stream.py
#
# Feeds the participant page (tools/participant.html via tools/force_display.py):
#
#   - at construction, writes the static scene (vessel centerline tubes, targets,
#     entry, view definitions from sim/views.py) to run/scene.json, atomically;
#   - after every physics step, at most SS_HZ (default 30) times per second
#     wall-clock, sends the guidewire's real node positions over UDP to the
#     display as {"kind": "wire", ...}; the scene itself is also sent as
#     {"kind": "scene", ...} every 2 s (the file is only a fallback).
#
# Environment: SS_DISABLE=1 turns it off; SCENE_FILE overrides the scene path;
# FF_HOST / FF_PORT (shared with the force feedback) pick the display.

import json
import os
import socket
import time

import Sofa

from sim.views import build_scene_description, write_json_atomic

DEFAULT_SCENE_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "run", "scene.json"
)
DEFAULT_PORT = 5557


def scene_file_path():
    return os.path.abspath(os.environ.get("SCENE_FILE", DEFAULT_SCENE_FILE))


class SceneStreamController(Sofa.Core.Controller):

    def __init__(
        self,
        network,
        phantom_id,
        phantom_name,
        variant,
        wire_dofs,
        deploy_controller,
        wire_radius,
        study_track=None,
        **kwargs
    ):
        super().__init__(**kwargs)

        self.wire_dofs = wire_dofs
        self.deploy_controller = deploy_controller

        self.scene = build_scene_description(
            network, phantom_id, phantom_name, variant, wire_radius,
            study_track=study_track,
        )
        self.version = self.scene["version"]
        self.scene_path = scene_file_path()
        write_json_atomic(self.scene_path, self.scene)

        self._address = (
            os.environ.get("FF_HOST", "127.0.0.1"),
            int(os.environ.get("FF_PORT", DEFAULT_PORT)),
        )
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket.setblocking(False)
        self._min_interval = 1.0 / float(os.environ.get("SS_HZ", 30))
        self._last_send = 0.0
        self._last_scene_send = float("-inf")

    def wire_points(self):
        """Active (simulated) guidewire nodes, as [[x, y, z], ...] in mm."""

        first = int(self.deploy_controller.indexFirstNode.value)
        positions = self.wire_dofs.position.value
        return positions[first:, :3].round(2).tolist()

    def _send(self, payload):
        try:
            self._socket.sendto(
                json.dumps(payload, separators=(",", ":")).encode(), self._address
            )
        except OSError:
            pass

    def onAnimateEndEvent(self, event):
        now = time.monotonic()

        # The scene travels with the wire, so the page always draws the geometry of
        # the very simulation it is showing (a shared file could belong to another
        # run). Resent every 2 s so a display started later still gets it.
        if now - self._last_scene_send >= 2.0:
            self._last_scene_send = now
            self._send({"kind": "scene", "scene": self.scene})

        if now - self._last_send < self._min_interval:
            return
        self._last_send = now

        payload = {
            "kind": "wire",
            "scene_version": self.version,
            "xtip": float(self.deploy_controller.xtip.value[0]),
            "wire": self.wire_points(),
            "t": time.time(),
        }
        self._send(payload)
