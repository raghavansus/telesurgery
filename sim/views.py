# sim/views.py
#
# The participant views (top and front active; isometric defined but off), defined once (pure Python, no SOFA import) so the
# browser page, the SOFA camera and the tests cannot disagree.
#
# World frame: +Z is the insertion axis. The vessel entrance is at z=0 (the
# wire is deployed from z=-8) and the branches end at large +Z. X and Y are
# lateral; the phantoms spread in X and use +/-Y as depth.
#
# Participant layout: the participant moves the device left to right, so the
# ENTRANCE IS ON THE RIGHT of every view and the END POINTS ARE ON THE LEFT:
# +Z always runs toward the left of the screen, and the wire travels
# right-to-left as it is inserted.
#
# Each view is an orthographic camera given by (right, up, forward) unit
# vectors, right-handed with right = forward x up:
#
#   front       looks along +Y.  right = -Z, up = +X.
#   top         looks down along -X (from above the front view's "up" side).
#               right = -Z, up = +Y.
#   isometric   viewer at (+1,-1,+1)/sqrt(3), i.e. above (+X), in front (-Y)
#               and toward the end points (+Z); up leans toward +X.
#               right = (0,-1,-1)/sqrt(2), so +Z (and +Y) still go left.

import json
import math
import os
import tempfile
import time

from sim.study_tracks import get_study_track

# Active participant views, in display order (top above front, sharing the insertion
# axis horizontally). "isometric" is defined below but switched off for now: add it
# back to VIEW_NAMES (and a panel to tools/participant.html) to re-enable it.
VIEW_NAMES = ("top", "front")

VIEW_TITLES = {"front": "Front", "top": "Top", "isometric": "Isometric"}


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _unit(v):
    n = math.sqrt(_dot(v, v))
    return (v[0] / n, v[1] / n, v[2] / n)


def view_basis(name):
    """Return {"right", "up", "forward"} (unit tuples) for a view name."""

    if name == "front":
        forward, up = (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)
        right = _cross(forward, up)
    elif name == "top":
        forward, up = (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
        right = _cross(forward, up)
    elif name == "isometric":
        forward = _unit((-1.0, 1.0, -1.0))
        right = _unit(_cross(forward, (1.0, 0.0, 0.0)))
        up = _cross(right, forward)
    else:
        raise ValueError(f"unknown view {name!r}; valid views are {VIEW_NAMES}")

    return {"right": right, "up": up, "forward": forward}


def project(name, point):
    """Orthographic projection: (screen_right_mm, screen_up_mm, depth_mm).
    Larger depth is farther from the viewer."""

    b = view_basis(name)
    return (_dot(point, b["right"]), _dot(point, b["up"]), _dot(point, b["forward"]))


def rotation_to_quaternion(right, up, forward):
    """Camera orientation quaternion (x, y, z, w) for SOFA/OpenGL, whose camera
    looks down its own -Z with +X right and +Y up. Columns of the rotation
    matrix are the camera axes in world coordinates: (right, up, -forward)."""

    m = (
        (right[0], up[0], -forward[0]),
        (right[1], up[1], -forward[1]),
        (right[2], up[2], -forward[2]),
    )
    trace = m[0][0] + m[1][1] + m[2][2]
    if trace > 0:
        s = math.sqrt(trace + 1.0) * 2
        w = 0.25 * s
        x = (m[2][1] - m[1][2]) / s
        y = (m[0][2] - m[2][0]) / s
        z = (m[1][0] - m[0][1]) / s
    elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        s = math.sqrt(1.0 + m[0][0] - m[1][1] - m[2][2]) * 2
        w = (m[2][1] - m[1][2]) / s
        x = 0.25 * s
        y = (m[0][1] + m[1][0]) / s
        z = (m[0][2] + m[2][0]) / s
    elif m[1][1] > m[2][2]:
        s = math.sqrt(1.0 + m[1][1] - m[0][0] - m[2][2]) * 2
        w = (m[0][2] - m[2][0]) / s
        x = (m[0][1] + m[1][0]) / s
        y = 0.25 * s
        z = (m[1][2] + m[2][1]) / s
    else:
        s = math.sqrt(1.0 + m[2][2] - m[0][0] - m[1][1]) * 2
        w = (m[1][0] - m[0][1]) / s
        x = (m[0][2] + m[2][0]) / s
        y = (m[1][2] + m[2][1]) / s
        z = 0.25 * s
    return (x, y, z, w)


def _round_point(p, digits=2):
    return [round(float(c), digits) for c in p]


def build_scene_description(network, phantom_id, phantom_name, variant, wire_radius, *, study_track=None):
    """Everything the participant page needs to draw the static scene, as plain
    JSON-able data. The vessel is described by the same centerline paths the
    mesh was generated from (with per-waypoint radius)."""

    track = get_study_track(study_track) if study_track is not None else None
    if track and (phantom_id != track.phantom or variant != 0):
        raise ValueError("Study detectors require their canonical, unmirrored physics anatomy")
    phantom = {"id": phantom_id, "name": phantom_name, "variant": variant}
    if track:
        phantom["track"] = study_track
    views = {}
    for name in VIEW_NAMES:
        b = view_basis(name)
        reverse = track and ((name == "front" and track.mirror_x) or
                             (name == "top" and track.mirror_y))
        sign = -1 if reverse else 1
        views[name] = {
            "title": VIEW_TITLES[name],
            "right": list(b["right"]),
            "up": [sign * axis for axis in b["up"]],
            "forward": [sign * axis for axis in b["forward"]],
        }

    return {
        "version": time.time_ns(),
        "units": "mm",
        "phantom": phantom,
        "views": views,
        "paths": [
            [_round_point(p) + [round(float(r), 3)] for (p, r) in path]
            for path in network["paths"]
        ],
        "targets": {n: _round_point(p) for n, p in network["targets"].items()},
        "entry": _round_point(network["entry_position"]),
        "wire_radius": wire_radius,
    }


def write_json_atomic(path, data):
    """Write JSON so a reader never sees a half-written file."""

    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, separators=(",", ":"))
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
