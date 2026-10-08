# input/motion_scale_log.py
#
# Crash-safe CSV log of everything the Motion Scaling device path does.
# Every line is flushed to disk immediately, so if runSofa segfaults the
# last rows still show what was happening right before it died.
#
# Columns: t_s,event,step,raw_line,dist_mm,rot_deg,target_ins,target_rot_deg,xtip,rot_actual_deg
#   event = reading   a valid serial line was parsed
#           bad_line  a serial line failed to parse (raw_line holds it)
#           step      one physics step: targets commanded + values read back
#           note      free-text (connect/disconnect/errors) in raw_line

import os
import time

LOG_DIR = os.environ.get(
    "MS_LOG_DIR",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "logs"),
)

COLUMNS = (
    "t_s,event,step,raw_line,dist_mm,rot_deg,"
    "target_ins,target_rot_deg,xtip,rot_actual_deg"
)


class MotionScaleLog:

    def __init__(self, directory=LOG_DIR):
        os.makedirs(directory, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        self.path = os.path.abspath(
            os.path.join(directory, f"motion_scale_{stamp}.csv")
        )
        self._t0 = time.perf_counter()
        self._file = open(self.path, "w", buffering=1)
        self._file.write(COLUMNS + "\n")

    def _write(self, event, step="", raw="", dist="", rot="",
               target_ins="", target_rot="", xtip="", rot_actual=""):
        raw = str(raw).replace('"', "'").replace("\n", " ").replace("\r", " ")
        t = time.perf_counter() - self._t0
        self._file.write(
            f'{t:.4f},{event},{step},"{raw}",{dist},{rot},'
            f"{target_ins},{target_rot},{xtip},{rot_actual}\n"
        )
        self._file.flush()

    def note(self, text):
        self._write("note", raw=text)

    def reading(self, raw_line, distance_mm, rotation_deg):
        self._write("reading", raw=raw_line, dist=distance_mm, rot=rotation_deg)

    def bad_line(self, raw_line):
        self._write("bad_line", raw=raw_line)

    def step(self, step, distance_mm, rotation_deg, target_ins,
             target_rot_deg, xtip, rot_actual_deg):
        self._write(
            "step", step=step, dist=f"{distance_mm:.3f}",
            rot=f"{rotation_deg:.3f}", target_ins=f"{target_ins:.4f}",
            target_rot=f"{target_rot_deg:.3f}", xtip=f"{xtip:.4f}",
            rot_actual=f"{rot_actual_deg:.3f}",
        )

    def close(self):
        try:
            self._file.close()
        except Exception:
            pass
