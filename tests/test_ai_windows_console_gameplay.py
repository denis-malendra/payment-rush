"""Exercise the game loop in a disposable Windows console."""

from contextlib import redirect_stderr
import ctypes
from ctypes import wintypes
from functools import partial
import io
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import traceback
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


class Coord(ctypes.Structure):
    _fields_ = [("x", wintypes.SHORT), ("y", wintypes.SHORT)]


class Rect(ctypes.Structure):
    _fields_ = [(name, wintypes.SHORT) for name in ("left", "top", "right", "bottom")]


class ScreenBufferInfo(ctypes.Structure):
    _fields_ = [("size", Coord), ("cursor", Coord), ("attributes", wintypes.WORD),
                ("window", Rect), ("maximum_window_size", Coord)]


class CursorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("visible", wintypes.BOOL)]


class KeyEvent(ctypes.Structure):
    _fields_ = [("down", wintypes.BOOL), ("repeat", wintypes.WORD),
                ("virtual_key", wintypes.WORD), ("scan_code", wintypes.WORD),
                ("character", wintypes.WCHAR), ("control_state", wintypes.DWORD)]


class InputRecord(ctypes.Structure):
    # KEY_EVENT_RECORD occupies the full payload of the INPUT_RECORD union.
    _fields_ = [("event_type", wintypes.WORD), ("key", KeyEvent)]


class WindowsConsole:
    def __init__(self):
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        signatures = {
            "GetStdHandle": (wintypes.HANDLE, wintypes.DWORD),
            "GetConsoleMode": (wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)),
            "GetConsoleCursorInfo": (wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(CursorInfo)),
            "GetConsoleScreenBufferInfo": (wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(ScreenBufferInfo)),
            "SetConsoleScreenBufferSize": (wintypes.BOOL, wintypes.HANDLE, Coord),
            "SetConsoleWindowInfo": (wintypes.BOOL, wintypes.HANDLE, wintypes.BOOL, ctypes.POINTER(Rect)),
            "WriteConsoleInputW": (wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(InputRecord),
                                   wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)),
        }
        for name, (restype, *argtypes) in signatures.items():
            function = getattr(self.kernel, name)
            function.restype = restype
            function.argtypes = argtypes
        self.input = self.kernel.GetStdHandle(wintypes.DWORD(-10).value)
        self.output = self.kernel.GetStdHandle(wintypes.DWORD(-11).value)

    def mode(self):
        mode = wintypes.DWORD()
        if not self.kernel.GetConsoleMode(self.output, ctypes.byref(mode)):
            raise ctypes.WinError(ctypes.get_last_error())
        return mode.value

    def cursor_visible(self):
        cursor = CursorInfo()
        if not self.kernel.GetConsoleCursorInfo(self.output, ctypes.byref(cursor)):
            raise ctypes.WinError(ctypes.get_last_error())
        return bool(cursor.visible)

    def resize(self, cols, rows):
        info = ScreenBufferInfo()
        if not self.kernel.GetConsoleScreenBufferInfo(self.output, ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        if info.size.x < cols or info.size.y < rows:
            size = Coord(max(info.size.x, cols), max(info.size.y, rows))
            if not self.kernel.SetConsoleScreenBufferSize(self.output, size):
                raise ctypes.WinError(ctypes.get_last_error())
        window = Rect(0, 0, cols - 1, rows - 1)
        if not self.kernel.SetConsoleWindowInfo(self.output, True, ctypes.byref(window)):
            raise ctypes.WinError(ctypes.get_last_error())

    def key(self, character):
        virtual_key = 13 if character == "\r" else ord(character.upper())
        events = (InputRecord * 2)(
            InputRecord(1, KeyEvent(True, 1, virtual_key, 0, character, 0)),
            InputRecord(1, KeyEvent(False, 1, virtual_key, 0, character, 0)),
        )
        written = wintypes.DWORD()
        if not self.kernel.WriteConsoleInputW(self.input, events, len(events), ctypes.byref(written)):
            raise ctypes.WinError(ctypes.get_last_error())
        if written.value != len(events):
            raise RuntimeError(f"Only {written.value} events were written for {character!r}")


def exercise_console(report):
    from payment_rush import __main__ as game

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise unittest.SkipTest("The runner did not supply a dedicated Windows console")
    console = WindowsConsole()
    try:
        original_mode = console.mode()
        original_cursor = console.cursor_visible()
        console.resize(80, 25)
    except OSError as error:
        raise unittest.SkipTest(f"The dedicated console cannot start at 80×25: {error}") from error

    check = unittest.TestCase()
    phase = "startup"
    paused_clock = None
    clock = re.compile(r"TIME LEFT\s+(\d\d:\d\d)")

    class ObservedTerminal(game.Terminal):
        def draw(self, lines):
            nonlocal phase, paused_clock
            super().draw(lines)
            frame = "\n".join(lines)
            report.write_text(f"Phase: {phase}\nLast screen:\n{frame[-1800:]}", encoding="utf-8")
            if phase == "startup" and "GAME MODES" in frame:
                check.assertEqual(console.mode() & 0x0005, 0x0005, "VT output mode")
                check.assertFalse(console.cursor_visible(), "game hides the cursor")
                console.key("\r")
                phase = "start shift"
            elif phase == "start shift" and "INCOMING PAYMENTS" in frame:
                console.key("p")
                phase = "pause shift"
            elif phase == "pause shift" and "PAUSED" in frame:
                paused_clock = clock.search(frame).group(1)
                console.resize(77, 25)
                phase = "shrink"
            elif phase == "shrink" and "Current: 77x25" in frame:
                check.assertIn("Resize to 78x25", frame)
                console.resize(80, 25)
                phase = "restore"
            elif phase == "restore" and "PAUSED" in frame:
                check.assertEqual(clock.search(frame).group(1), paused_clock, frame)
                console.key("p")
                phase = "resume"
            elif phase == "resume" and clock.search(frame).group(1) != paused_clock:
                check.assertNotIn("PAUSED", frame)
                console.resize(80, 24)
                phase = "shrink before quit"
            elif phase == "shrink before quit" and "Current: 80x24" in frame:
                check.assertIn("Resize to 78x25", frame)
                console.key("q")
                phase = "quit from undersized warning"

    errors = io.StringIO()
    with (patch.object(game, "Terminal", ObservedTerminal),
          patch.object(game, "load_profile", partial(game.load_profile, directory=report.parent)),
          patch.object(game, "save_profile", partial(game.save_profile, directory=report.parent)),
          redirect_stderr(errors)):
        result = game.main(["--seed", "42", "--no-color"])
    check.assertEqual(result, 0, errors.getvalue())
    check.assertEqual(phase, "quit from undersized warning")
    check.assertEqual(console.cursor_visible(), original_cursor, "cursor visibility restored")
    check.assertEqual(console.mode(), original_mode, "native console mode restored")


@unittest.skipUnless(sys.platform == "win32", "Interactive Windows check requires a native Windows console")
class WindowsConsoleGameplayTests(unittest.TestCase):
    def test_startup_resize_and_teardown(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "console.txt"
            # Run from the checkout so the child imports the same application as discovery.
            child = "import runpy; runpy.run_path('tests/test_ai_windows_console_gameplay.py', run_name='__main__')"
            start = time.monotonic()
            try:
                result = subprocess.run(
                    [sys.executable, "-B", "-c", child, str(report)], cwd=ROOT,
                    creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=20,
                )
            except subprocess.TimeoutExpired:
                details = report.read_text(encoding="utf-8") if report.exists() else "No console output"
                self.fail(f"Windows console check exceeded 20s\n{details}")
            details = report.read_text(encoding="utf-8") if report.exists() else "No console output"
            if result.returncode == 77:
                self.skipTest(details)
            self.assertEqual(result.returncode, 0, details)
            print(f"Windows console gameplay: {time.monotonic() - start:.2f}s", file=sys.stderr)


if __name__ == "__main__":
    report_path = Path(sys.argv[1])
    try:
        exercise_console(report_path)
    except unittest.SkipTest as skip:
        report_path.write_text(str(skip), encoding="utf-8")
        sys.exit(77)
    except Exception:
        previous = report_path.read_text(encoding="utf-8") if report_path.exists() else "Startup"
        report_path.write_text(f"{previous}\n{traceback.format_exc()}", encoding="utf-8")
        sys.exit(1)
