"""Actual TTY smoke test on POSIX. Windows builds run all unit tests."""
import os
import subprocess
import sys
import time
import unittest

if os.name != "nt":
    import fcntl
    import pty
    import select
    import struct
    import termios


@unittest.skipIf(os.name == "nt", "POSIX PTY smoke test")
class TerminalSmokeTest(unittest.TestCase):
    def test_open_play_pause_resume_quit(self):
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
        process = subprocess.Popen([sys.executable, "-m", "payment_rush", "--seed", "1", "--no-color"],
                                   stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)
        def expect(text):
            output = b""
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if select.select([master], [], [], .1)[0]:
                    try:
                        output += os.read(master, 16384)
                    except OSError:
                        break
                    if text in output:
                        return
            self.fail(f"Expected {text!r}, received {output[-1800:]!r}")
        try:
            expect(b"Start shift")
            os.write(master, b"\r")
            expect(b"OPERATIONS DESK")
            os.write(master, b"2")
            expect(b"-> STANDARD")
            os.write(master, b"p")
            expect(b"PAUSED")
            os.write(master, b"p")
            expect(b"OPERATIONS DESK")
            os.write(master, b"q")
            expect(b"SELECT DIFFICULTY")
            os.write(master, b"q")
            self.assertEqual(process.wait(timeout=5), 0)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            os.close(master)
