"""ANSI rendering + nonblocking keyboard input on Windows and POSIX."""
import os
import shutil
import sys
import time
from .performance import load_performance_history, retained_performance_history, summarize_performance

from .tutorial import TrainingSession

ESC = "\033"
CLEAR = ESC + "[H" + ESC + "[2J"


class Terminal:
    def __init__(self):
        self.buffer = b""
        self.escape_since = None
        self.original = None
        self._reviewable_results = None
        self._debrief_page = None
        self._records_screen = None
        self._performance_page = None
        self._performance_summary = None
        self._saved_history = []
        self._training_entry = None
        self._training_requested = False
        self._training = None
        self._training_exit_pending = False
        self._undersized = False

    def __enter__(self):
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise RuntimeError("An interactive terminal is required.")
        # Keep the metric omissions visible before any profile saves during play.
        self._saved_history = load_performance_history()
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            self.kernel.GetStdHandle.argtypes = [wintypes.DWORD]
            self.kernel.GetStdHandle.restype = wintypes.HANDLE
            self.kernel.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
            self.kernel.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            self.handle = self.kernel.GetStdHandle(-11 & 0xFFFFFFFF)
            mode = wintypes.DWORD()
            if not self.kernel.GetConsoleMode(self.handle, ctypes.byref(mode)):
                raise RuntimeError("Could not read Windows console mode.")
            self.original = mode.value
            if not self.kernel.SetConsoleMode(self.handle, mode.value | 0x0004 | 0x0001):
                raise RuntimeError("ANSI output unavailable; try Windows Terminal.")
        else:
            import termios
            import tty
            self.fd = sys.stdin.fileno()
            self.original = termios.tcgetattr(self.fd)
            tty.setcbreak(self.fd)
        sys.stdout.write(ESC + "[?1049h" + ESC + "[?25l")
        sys.stdout.flush()
        return self

    def __exit__(self, *exc):
        try:
            sys.stdout.write(ESC + "[0m" + ESC + "[?25h" + ESC + "[?1049l")
            sys.stdout.flush()
        finally:
            if os.name == "nt":
                self.kernel.SetConsoleMode(self.handle, self.original)
            else:
                import termios
                termios.tcsetattr(self.fd, termios.TCSADRAIN, self.original)

    def size(self):
        from . import ui
        size = shutil.get_terminal_size((80, 24))
        # The CLI samples size before reading input and drawing the resize warning.
        self._undersized = size.columns < ui.MIN_COLS or size.lines < ui.MIN_ROWS
        return size

    @staticmethod
    def supports_unicode():
        from . import ui
        return ui.can_use_unicode(getattr(sys.stdout, "encoding", ""), sys.stdout.isatty())

    def draw(self, lines):
        # Rewrite the visible screen without clearing between frames; clear on resize.
        from . import ui
        if isinstance(lines, ui.RecordsScreen):
            self._records_screen = lines
            if self._performance_page is not None:
                lines = ui.performance_lines(self._performance_summary, self._performance_page, lines.theme, lines.color)
        elif not self._undersized:
            self._records_screen = None
            self._performance_page = None
        if isinstance(lines, ui.ReviewableResults):
            self._reviewable_results = lines
            if self._debrief_page is not None:
                view = ui.debrief_view(lines.debrief, self._debrief_page)
                lines = ui.debrief_lines(view, lines.theme, lines.color)
        elif not self._undersized:
            # The resize warning temporarily replaces the review screen.
            self._reviewable_results = None
            self._debrief_page = None
        paused_for_resize = self._undersized
        size = self.size()
        if paused_for_resize or self._undersized:
            if self._training is not None:
                lines = [
                    f"Resize to {ui.MIN_COLS}x{ui.MIN_ROWS}. Game paused.",
                    f"Current: {size.columns}x{size.lines}. Esc / Q: main menu",
                ]
        else:
            self._training_entry = lines if isinstance(lines, ui.TrainingEntry) else None
            if self._training_entry is None:
                self._training = None
            else:
                if self._training_requested:
                    self._training = TrainingSession()
                if self._training is not None:
                    lines = ui.training_screen(
                        self._training.snapshot(), lines.theme, lines.color, cols=size.columns,
                    )
        self._training_requested = False
        max_cells = max(1, size.columns - 1)
        frame = [CLEAR if getattr(self, "last_size", None) != size else ESC + "[H"]
        for i, line in enumerate(lines[:size.lines]):
            frame.extend((ui.clip_ansi(line, max_cells), ESC + "[0m" + ESC + "[K"))
            if i < size.lines - 1:
                frame.append("\r\n")
        frame.append(ESC + "[J")
        sys.stdout.write("".join(frame))
        sys.stdout.flush()
        self.last_size = size

    def keys(self):
        keys = self._read_keys()
        if self._undersized:
            if self._training is not None:
                if "\x1b" in keys or "q" in keys:
                    self._training = None
                    self._training_exit_pending = True
                return []
            return keys
        if self._training_exit_pending:
            # The CLI only processes menu navigation at a supported size.
            self._training_exit_pending = False
            return ["\x1b"]
        if self._records_screen is not None:
            return self._records_keys(keys)
        training_key = keys.index("n") if self._training_entry is not None and "n" in keys else None
        # Records and achievements accept return keys from the same menu batch.
        opens_training = training_key is not None and not {"a", "l"}.intersection(keys[:training_key])
        if not (opens_training or self._training is not None or self._reviewable_results is not None):
            return keys
        if "\x03" in keys:
            return ["\x03"]

        if self._training is not None:
            for key in keys:
                if self._training.handle_key(key) == "menu":
                    self._training = None
                    return ["\x1b"]
            return []
        if opens_training:
            # Let the CLI process earlier keys, then open only if it draws a menu or Guide.
            self._training_requested = True
            return keys[:training_key]

        from . import ui
        if self._debrief_page is None:
            if keys and keys[0] == "d":
                self._debrief_page = 1
                return []
            return keys

        for key in keys:
            if key == "\x1b":
                self._debrief_page = None
                break
            if key in ("up", "down"):
                delta = -1 if key == "up" else 1
                view = ui.debrief_view(self._reviewable_results.debrief, self._debrief_page + delta)
                self._debrief_page = view["page"]
        return []

    def _records_keys(self, keys):
        from . import ui

        if self._performance_page is None:
            if keys and keys[0] == "p":
                history = retained_performance_history(self._records_screen.history, self._saved_history)
                self._performance_summary = summarize_performance(history)
                self._performance_page = 0
                return []
            return keys

        for key in keys:
            if key in ("\r", "\n", "q", "\x1b", "\x03"):
                self._performance_page = None
                return [key]
            if key == "p":
                self._performance_page = None
                break
            if key in ("up", "down"):
                step = -1 if key == "up" else 1
                last_page = ui.performance_last_page(self._performance_summary)
                self._performance_page = max(0, min(last_page, self._performance_page + step))
        return []

    def _read_keys(self):
        if os.name == "nt":
            import msvcrt
            keys = []
            while msvcrt.kbhit():
                c = msvcrt.getwch()
                if c in ("\x00", "\xe0"):
                    c = {"H": "up", "P": "down", "K": "left", "M": "right"}.get(msvcrt.getwch(), "")
                elif c == "\t":
                    c = "tab"
                elif c in ("\x08", "\x7f"):
                    c = "backspace"
                keys.append(c.lower())
            return keys
        import select
        while select.select([self.fd], [], [], 0)[0]:
            data = os.read(self.fd, 128)
            if not data:
                raise EOFError
            self.buffer += data
        keys = []
        while self.buffer:
            if self.buffer.startswith((b"\x1b[A", b"\x1bOA")):
                keys.append("up")
                self.buffer = self.buffer[3:]
            elif self.buffer.startswith((b"\x1b[B", b"\x1bOB")):
                keys.append("down")
                self.buffer = self.buffer[3:]
            elif self.buffer.startswith((b"\x1b[C", b"\x1bOC")):
                keys.append("right")
                self.buffer = self.buffer[3:]
            elif self.buffer.startswith((b"\x1b[D", b"\x1bOD")):
                keys.append("left")
                self.buffer = self.buffer[3:]
            elif self.buffer.startswith(b"\x1b"):
                if self.escape_since is None:
                    self.escape_since = time.monotonic()
                if self.buffer in (b"\x1b", b"\x1b[", b"\x1bO") and time.monotonic() - self.escape_since < 0.05:
                    break
                self.buffer = self.buffer[1:]
                self.escape_since = None
                keys.append("\x1b")
            else:
                b0 = self.buffer[0]
                self.buffer = self.buffer[1:]
                self.escape_since = None
                if b0 == 9:
                    keys.append("tab")
                elif b0 in (8, 127):
                    keys.append("backspace")
                else:
                    keys.append(chr(b0).lower())
        return keys
