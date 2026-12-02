# sim/terminal_keys.py
#
# Fallback keyboard input: reads d/a/e/q typed into the Terminal that
# launched runSofa and feeds them to the same GuidewireCommandController
# handler the SOFA window's key events use. Added because on some setups
# SOFA's own GLFW/imgui windows deliver mouse events but never key events.
#
# Polled once per physics step (no threads). The terminal is put in cbreak
# mode (keys arrive without Enter, no echo, Ctrl+C still works) and restored
# at exit; if runSofa is killed hard, run `stty sane` to restore it.

import atexit
import os
import select
import sys

import Sofa

KEYS = "daeq"


class TerminalKeyController(Sofa.Core.Controller):

    def __init__(self, command_controller, stream=None, **kwargs):
        super().__init__(**kwargs)
        import termios
        import tty

        self.command_controller = command_controller
        self._fd = (stream or sys.stdin).fileno()
        # Keep the terminal's ORIGINAL mode across scene reloads (a rebuilt scene
        # would otherwise save the already-raw mode and "restore" to it at exit).
        self._saved = getattr(sys, "_telesurgery_terminal_original", None)
        if self._saved is None:
            self._saved = sys._telesurgery_terminal_original = termios.tcgetattr(self._fd)
            atexit.register(self.restore)
        tty.setcbreak(self._fd)
        self.presses = 0

    def restore(self):
        import termios

        try:
            termios.tcsetattr(self._fd, termios.TCSADRAIN, self._saved)
        except Exception:
            pass

    def onAnimateBeginEvent(self, event):
        while select.select([self._fd], [], [], 0)[0]:
            data = os.read(self._fd, 64)
            if not data:
                return
            for char in data.decode("utf-8", errors="ignore").lower():
                if char in KEYS:
                    self.presses += 1
                    self.command_controller.onKeypressedEvent({"key": char})


def maybe_attach(rootNode):
    """Attach to rootNode when stdin is a real terminal and TERMINAL_KEYS != 0."""

    if os.environ.get("TERMINAL_KEYS", "1") == "0" or not sys.stdin.isatty():
        return None

    controller = TerminalKeyController(
        name="TerminalKeyController",
        command_controller=rootNode.guidewire_command_controller,
    )
    rootNode.addObject(controller)
    print(
        "TERMINAL KEYS | click THIS terminal window and press d=insert "
        "a=retract e=rotate+ q=rotate-  (TERMINAL_KEYS=0 disables)"
    )
    return controller
