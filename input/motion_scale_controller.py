# input/motion_scale_controller.py
#
# SOFA controller that drives the SAME GuidewireCommandController
# (guidewire_controller.py) used by keyboard_control.py, but from the
# Motion Scaling physical device instead of the keyboard. This is the
# only piece that differs between the two entry points; everything
# downstream (BeamAdapter guidewire, phantom, collision, physics) is
# identical, built once by sim.scene.build_scene().
#
# Mapping: on the first device reading this controller "homes" to the
# guidewire's current insertion depth/rotation and the device's
# current distance/rotation, then every step maps further device
# displacement onto further guidewire displacement:
#
#   target_insertion = base_insertion + translation_scale * (distance - zero_distance)
#   target_rotation   = base_rotation   + rotation_scale    * (rotation - zero_rotation)
#
# translation_scale / rotation_scale are the "motion scaling ratio"
# (device mm -> sim mm, device deg -> sim deg); both default to 1.0
# (1:1) and are the extension point for future motion-scaling-ratio
# experiments (task: "different motion scaling ratios").
#
# Absolute mapping (not incremental delta-per-step integration) is
# used deliberately: it is immune to dropped/garbled serial lines
# (a skipped reading just means the next good reading still lands on
# the right absolute target) rather than accumulating drift.

import Sofa

LOG_HEARTBEAT_STEPS = 50
MIN_INSERTION_STEP_MM = 0.05


class MotionScaleInputController(Sofa.Core.Controller):

    def __init__(
        self,
        command_controller,
        device,
        translation_scale=1.0,
        rotation_scale=1.0,
        debug_print_interval=60,
        log=None,
        **kwargs
    ):
        super().__init__(**kwargs)

        self.command_controller = command_controller
        self.device = device

        # Optional MotionScaleLog (input/motion_scale_log.py): a
        # crash-safe CSV of every step's targets, for diagnosing
        # segfaults. Logged when the target changes, plus a heartbeat
        # row every LOG_HEARTBEAT_STEPS so quiet periods are visible.
        self.log = log
        self._step_count = 0
        self._last_logged_target = None
        self._have_reading = False

        self.translation_scale = translation_scale
        self.rotation_scale = rotation_scale

        self._zero_distance_mm = None
        self._zero_rotation_deg = None

        self._base_insertion_depth = command_controller.get_insertion_depth()
        self._base_rotation_deg = command_controller.get_rotation_degrees()

        self.last_target_insertion = self._base_insertion_depth
        self.last_target_rotation_deg = self._base_rotation_deg

        # Debug visibility: onAnimateBeginEvent runs at physics rate
        # (3000+ Hz per PROGRESS.md), so this is throttled to one
        # print every `debug_print_interval` steps instead of per-step.
        self.debug_print_interval = debug_print_interval
        self._debug_step_count = 0
        self._last_seen_reading_count = -1

    def onAnimateBeginEvent(self, event):

        self._step_count += 1

        if self.device.poll():
            self._have_reading = True

        self._debug_print(homed=self._zero_distance_mm is not None)

        # Never home (or move the wire) before the device has delivered
        # a real reading. Homing on the device's default 0.0/0.0 made the
        # first genuine reading look like a huge displacement from the
        # device's power-on zero and slammed the wire to full insertion
        # in one step.
        if not self._have_reading:
            return

        if self._zero_distance_mm is None:
            # Home on the first reading, whatever it is, so the
            # guidewire does not jump the moment the device connects.
            self._zero_distance_mm = self.device.latest_distance_mm
            self._zero_rotation_deg = self.device.latest_rotation_deg
            if self.log:
                self.log.note(
                    f"homed at step {self._step_count}: zero_distance_mm="
                    f"{self._zero_distance_mm} zero_rotation_deg="
                    f"{self._zero_rotation_deg}"
                )
            return

        delta_distance_mm = (
            self.device.latest_distance_mm - self._zero_distance_mm
        )
        delta_rotation_deg = (
            self.device.latest_rotation_deg - self._zero_rotation_deg
        )

        target_insertion = (
            self._base_insertion_depth
            + self.translation_scale * delta_distance_mm
        )
        target_rotation_deg = (
            self._base_rotation_deg
            + self.rotation_scale * delta_rotation_deg
        )

        # BeamAdapter segfaults (out-of-bounds read in
        # InterventionalRadiologyController step 3) when xtip advances by
        # about its 0.01mm d_threshold -- exactly this device's quantum.
        # Only ever send no change or a change well above the threshold.
        command_insertion = target_insertion
        current_insertion = self.command_controller.get_insertion_depth()
        if abs(target_insertion - current_insertion) < MIN_INSERTION_STEP_MM:
            command_insertion = current_insertion

        self.command_controller.set_insertion_depth(command_insertion)
        self.command_controller.set_rotation_degrees(target_rotation_deg)

        self.last_target_insertion = target_insertion
        self.last_target_rotation_deg = target_rotation_deg

        if self.log:
            target = (target_insertion, target_rotation_deg)
            if (
                target != self._last_logged_target
                or self._step_count % LOG_HEARTBEAT_STEPS == 0
            ):
                self._last_logged_target = target
                self.log.step(
                    self._step_count,
                    self.device.latest_distance_mm,
                    self.device.latest_rotation_deg,
                    target_insertion,
                    target_rotation_deg,
                    self.command_controller.get_insertion_depth(),
                    self.command_controller.get_rotation_degrees(),
                )

    def _debug_print(self, homed):

        self._debug_step_count += 1
        if self._debug_step_count % self.debug_print_interval != 0:
            return

        new_data = self.device.reading_count != self._last_seen_reading_count
        self._last_seen_reading_count = self.device.reading_count

        print(
            "MOTION SCALE INPUT | "
            f"connected={self.device.connected} | "
            f"reading_count={self.device.reading_count} | "
            f"new_data={new_data} | "
            f"distance_mm={self.device.latest_distance_mm:.2f} | "
            f"rotation_deg={self.device.latest_rotation_deg:.2f} | "
            f"homed={homed} | "
            f"target_insertion={self.last_target_insertion:.3f} | "
            f"target_rotation_deg={self.last_target_rotation_deg:.1f}"
        )

    def rehome(self):
        """Re-zero to the device's current reading without moving the
        guidewire; useful after a reconnect."""

        self._zero_distance_mm = self.device.latest_distance_mm
        self._zero_rotation_deg = self.device.latest_rotation_deg
        self._base_insertion_depth = self.command_controller.get_insertion_depth()
        self._base_rotation_deg = self.command_controller.get_rotation_degrees()
