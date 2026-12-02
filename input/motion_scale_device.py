# input/motion_scale_device.py
#
# pyserial-backed reader for the Motion Scaling ID physical input
# device (see MS_ID_Final/MS_ID_Final.ino). Parsing is delegated to
# input.motion_scale_protocol so it stays testable without hardware.

import glob
import time

from input.motion_scale_protocol import parse_line

DEFAULT_BAUDRATE = 115200

AUTO_PORT = "auto"
AUTO_PATTERNS = (
    "/dev/tty.usbserial*",
    "/dev/tty.usbmodem*",
    "/dev/tty.wchusbserial*",
    "/dev/tty.SLAB_USBtoUART*",
)


class MotionScaleDevice:
    """
    Non-blocking-ish serial reader: poll() drains whatever bytes are
    currently available, parses every complete line found, and keeps
    the most recent valid (distance_mm, rotation_deg) reading. Designed
    to be called once per SOFA animation step.
    """

    def __init__(
        self, port, baudrate=DEFAULT_BAUDRATE, timeout=0.0, reconnect_interval_s=2.0
    ):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.reconnect_interval_s = reconnect_interval_s

        # Increments on every successful (re)connect; the input controller
        # re-homes when it changes, because the device restarts with a new
        # power-on zero when it is unplugged and plugged back in.
        self.generation = 0
        self.resolved_port = None
        self._last_connect_attempt = None

        self._serial = None
        self._buffer = ""

        self.connected = False
        self.latest_distance_mm = 0.0
        self.latest_rotation_deg = 0.0
        self.reading_count = 0
        self.last_error = None
        self.log = None  # optional MotionScaleLog; set by the entry point

    def resolve_port(self):
        """self.port, or with port="auto" the first USB serial device present."""

        if self.port != AUTO_PORT:
            return self.port

        # AUTO_PATTERNS is in priority order (usbserial bridges first); sorted within each.
        matches = [p for pattern in AUTO_PATTERNS for p in sorted(glob.glob(pattern))]
        self.candidates = matches
        if not matches:
            raise OSError(
                "no USB serial device found (looked for "
                + ", ".join(AUTO_PATTERNS) + ")"
            )
        return matches[0]

    def connect(self):
        import serial  # imported lazily so parsing/tests don't need pyserial installed as hardware

        port = self.resolve_port()
        self._serial = serial.Serial(
            port,
            self.baudrate,
            timeout=self.timeout,
        )
        self.resolved_port = port
        if self.port == AUTO_PORT and len(getattr(self, "candidates", [])) > 1:
            print(
                f"MOTION SCALE DEVICE | several serial ports found {self.candidates}; "
                f"using {port} (set MS_PORT=<path> to choose another)"
            )
        self._buffer = ""
        self.connected = True
        self.last_error = None
        self.generation += 1
        print(f"MOTION SCALE DEVICE | connected on {port} @ {self.baudrate} baud")
        if self.log:
            self.log.note(f"connected on {port} (connection #{self.generation})")

    def _maybe_reconnect(self):
        """Retry a lost or never-made connection every reconnect_interval_s."""

        now = time.monotonic()
        if (
            self._last_connect_attempt is not None
            and now - self._last_connect_attempt < self.reconnect_interval_s
        ):
            return
        self._last_connect_attempt = now

        try:
            self.connect()
        except Exception as exc:
            message = str(exc)
            if message != self.last_error:     # log a failure once, not every retry
                self.last_error = message
                if self.log:
                    self.log.note(f"connect attempt failed: {message}")

    def disconnect(self):
        if self._serial is not None:
            try:
                self._serial.close()
            except Exception:
                pass
        self.connected = False

    def poll(self):
        """
        Read whatever is available and parse any complete lines.
        Returns True if latest_distance_mm/latest_rotation_deg were
        updated by a new valid reading. Never raises: a lost/unplugged
        device just stops producing updates and sets last_error.
        """

        if not self.connected or self._serial is None:
            self._maybe_reconnect()
            if not self.connected:
                return False

        try:
            waiting = self._serial.in_waiting
            if waiting:
                chunk = self._serial.read(waiting)
                self._buffer += chunk.decode("utf-8", errors="ignore")
        except Exception as exc:
            self.last_error = str(exc)
            self.connected = False
            self._last_connect_attempt = time.monotonic()
            try:
                self._serial.close()
            except Exception:
                pass
            if self.log:
                self.log.note(f"serial read failed, device marked disconnected: {exc}")
            return False

        updated = False

        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            parsed = parse_line(line)

            if parsed is not None:
                self.latest_distance_mm, self.latest_rotation_deg = parsed
                self.reading_count += 1
                updated = True
                if self.log:
                    self.log.reading(line, *parsed)
            elif self.log and line.strip():
                self.log.bad_line(line)

        return updated
