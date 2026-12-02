# sim/key_debug.py
#
# Opt-in diagnostic (KEY_DEBUG=1): logs every keyboard/mouse event the scene
# receives to logs/key_events_<time>.log, flushed per line, so it is possible
# to tell "the GUI never delivered the key" from "the controller ignored it".

import os
import time

import Sofa

LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "logs")


class KeyEventLogger(Sofa.Core.Controller):

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        os.makedirs(LOG_DIR, exist_ok=True)
        self.path = os.path.abspath(
            os.path.join(LOG_DIR, time.strftime("key_events_%Y%m%d_%H%M%S.log"))
        )
        self._file = open(self.path, "w", buffering=1)
        self._t0 = time.monotonic()
        self._steps = 0
        self._mouse = 0
        self._seen_kinds = set()
        self._write("logger started")

    def _write(self, text):
        self._file.write(f"{time.monotonic() - self._t0:9.3f}s  {text}\n")
        self._file.flush()

    def onKeypressedEvent(self, event):
        key = event["key"]
        self._write(f"KEY PRESSED  key={key!r} type={type(key).__name__}")

    def onKeyreleasedEvent(self, event):
        self._write(f"KEY RELEASED key={event['key']!r}")

    def onMouseEvent(self, event):
        self._mouse += 1
        if self._mouse <= 3 or self._mouse % 200 == 0:
            self._write(f"mouse event #{self._mouse}")

    def onEvent(self, event):
        kind = str(event.get("type"))
        detail = {k: v for k, v in event.items() if k not in ("type", "isHandled")}
        interesting = any(w in kind.lower() for w in ("key", "mouse", "text", "char", "scroll"))
        if interesting or kind not in self._seen_kinds:
            self._seen_kinds.add(kind)
            self._write(f"onEvent  {kind} {detail}")

    def onAnimateBeginEvent(self, event):
        self._steps += 1
        if self._steps == 1 or self._steps % 100 == 0:
            self._write(f"animation step {self._steps}")
