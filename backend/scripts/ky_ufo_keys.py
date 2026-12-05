"""One deliberate Up-arrow hold in the operator's Windows terminal."""
import ctypes
import time


class _WindowsConsole:
    def __init__(self):
        import msvcrt

        self.keyboard = msvcrt
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.foreground = user32.GetForegroundWindow
        self.foreground.argtypes = []
        self.foreground.restype = ctypes.c_void_p
        self.key_state = user32.GetAsyncKeyState
        self.key_state.argtypes = [ctypes.c_int]
        self.key_state.restype = ctypes.c_short

    def up_down(self):
        return bool(self.key_state(0x26) & 0x8000)

    def read_up_press(self):
        found = False
        for _ in range(64):
            if not self.keyboard.kbhit():
                return found
            key = self.keyboard.getwch()
            if key == "\x1b":
                raise RuntimeError("Escape pressed. Check cancelled.")
            if key in ("\x00", "\xe0"):
                scan = self.keyboard.getwch()
                found = found or scan == "H"
        raise RuntimeError("Too much queued terminal input. Check cancelled.")


class ConsoleUpKey:
    def __init__(self, console=None):
        self.console = console if console is not None else _WindowsConsole()
        self.window = self.console.foreground()
        if not self.window:
            raise RuntimeError("No foreground terminal. Check cancelled.")
        self.active = False

    def _check_focus(self):
        if self.console.foreground() != self.window:
            self.active = False
            raise RuntimeError("Terminal lost focus. Check cancelled.")

    def wait_for_press(self):
        """Ignore keys queued during setup. Accept one new Up press within 10 seconds."""
        self.active = False
        deadline = time.monotonic() + 10
        self._check_focus()
        self.console.read_up_press()
        released = not self.console.up_down()
        while time.monotonic() < deadline:
            self._check_focus()
            pressed_here = self.console.read_up_press()
            down = self.console.up_down()
            if released and pressed_here and down:
                self._check_focus()
                self.active = True
                return
            if not down:
                released = True
            time.sleep(0.01)
        raise RuntimeError("Timed out waiting for a new Up-arrow press.")

    def is_held(self):
        if not self.active:
            return False
        self._check_focus()
        try:
            self.console.read_up_press()  # Consume repeats and notice Escape.
        except RuntimeError:
            self.active = False
            raise
        self.active = self.console.up_down()
        return self.active
