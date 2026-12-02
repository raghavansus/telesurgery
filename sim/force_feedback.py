# sim/force_feedback.py
#
# Reads the contact solver after every physics step, converts it to
# haptic forces (sim/force_model.py), and publishes them:
#
#   - rootNode.force_feedback.sample          latest ForceSample (for a
#                                             future haptic device)
#   - Data fields wallContactForce_mN /       visible in SOFA's own GUI
#     insertionForce_mN
#   - UDP JSON datagrams to tools/force_display.py, throttled to
#     FF_SEND_HZ wall-clock (default 30). The display is a separate
#     process, so it cannot slow or destabilise the simulation.
#
# Environment: FF_DISABLE=1 turns it off; FF_HOST / FF_PORT (default
# 127.0.0.1:5557) pick the display; FF_VALVE_MN sets the modelled
# introducer friction; FF_MU retargets the reported friction coefficient;
# FF_PRINT=1 prints a line about once a second.

import json
import os
import socket
import time

import Sofa

from sim.force_model import DEFAULT_INTRODUCER_FRICTION_MN, ForceModel

DEFAULT_PORT = 5557


class ForceFeedbackController(Sofa.Core.Controller):

    def __init__(self, solver, command_controller, solver_mu, **kwargs):
        super().__init__(**kwargs)

        self.solver = solver
        self.command_controller = command_controller

        reported_mu = os.environ.get("FF_MU")
        self.model = ForceModel(
            introducer_friction_mN=float(
                os.environ.get("FF_VALVE_MN", DEFAULT_INTRODUCER_FRICTION_MN)
            ),
            solver_mu=solver_mu,
            reported_mu=None if reported_mu is None else float(reported_mu),
        )
        self.sample = None
        self.remote_keys = None     # set by keyboard_control when remote keys are attached

        self._address = (
            os.environ.get("FF_HOST", "127.0.0.1"),
            int(os.environ.get("FF_PORT", DEFAULT_PORT)),
        )
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket.setblocking(False)
        self._min_send_interval = 1.0 / float(os.environ.get("FF_SEND_HZ", 30))
        self._last_send = 0.0
        self._last_print = 0.0
        self._print = os.environ.get("FF_PRINT") == "1"

        self.addData(
            name="wallContactForce_mN", type="float", value=0.0,
            help="Total wall contact normal force, mN",
        )
        self.addData(
            name="insertionForce_mN", type="float", value=0.0,
            help="Signed axial insertion resistance at the hand, mN "
                 "(positive resists insertion)",
        )

    def onAnimateEndEvent(self, event):
        sample = self.model.update(
            self.solver.constraintForces.value,
            self.command_controller.get_insertion_depth(),
            self.getContext().dt.value,
        )
        self.sample = sample

        self.wallContactForce_mN.value = float(sample.wall_contact_mN)
        self.insertionForce_mN.value = float(sample.insertion_mN)

        now = time.monotonic()

        if now - self._last_send >= self._min_send_interval:
            self._last_send = now
            payload = sample.as_dict()
            payload["t"] = time.time()
            if self.remote_keys is not None:
                payload["remote_presses"] = self.remote_keys.presses
                payload["remote_dropped"] = self.remote_keys.dropped
            try:
                self._socket.sendto(
                    json.dumps(payload).encode(), self._address
                )
            except OSError:
                pass

        if self._print and now - self._last_print >= 1.0:
            self._last_print = now
            print(
                "FORCE | "
                f"wall_contact={sample.wall_contact_mN:.2f} mN "
                f"(max single {sample.max_contact_mN:.2f}, "
                f"{sample.n_contacts} contacts) | "
                f"insertion={sample.insertion_mN:+.2f} mN | "
                f"xtip={sample.xtip_mm:.1f} mm"
            )
