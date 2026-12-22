"""Interactive Linux/macOS test: actual ANSI screen, keyboard, resize and menus."""
import errno
import os
import subprocess
import sys
import time
import unittest
import tempfile

if os.name != "nt":
    import fcntl
    import pty
    import select
    import struct
    import termios

@unittest.skipIf(os.name=="nt","POSIX PTY smoke")
class TerminalSmokeTest(unittest.TestCase):
    def test_route_pause_shop_log_resize_and_exit(self):
        master,slave=pty.openpty()
        def resize(rows,cols): fcntl.ioctl(master,termios.TIOCSWINSZ,struct.pack("HHHH",rows,cols,0,0))
        resize(30,100)
        temp=tempfile.TemporaryDirectory()
        env=dict(os.environ,PAYMENT_RUSH_DATA_DIR=temp.name)
        process=subprocess.Popen([sys.executable,"-m","payment_rush","--seed","1","--no-color"],
                                 stdin=slave,stdout=slave,stderr=slave,env=env)
        os.close(slave)
        def expect(text):
            output=b""
            deadline=time.monotonic()+6
            while time.monotonic()<deadline:
                if select.select([master],[],[],.1)[0]:
                    try: output+=os.read(master,65536)
                    except OSError: break
                    marker=output.find(text)
                    if marker >= 0 and b"\x1b[J" in output[marker+len(text):]: return
            self.fail(f"Expected {text!r}, received {output[-1800:]!r}")
        def key(k): os.write(master,k)
        try:
            expect(b"SELECT MODE")
            key(b"h");expect(b"QUICK GUIDE")
            key(b"\r");expect(b"SELECT MODE")
            key(b"\r");expect(b"INCOMING PAYMENTS")
            key(b"1");expect(b"sent to INSTANT")
            expect(b"-> INSTANT")
            key(b"p");expect(b"PAUSED")
            key(b"p");expect(b"INFRASTRUCTURE: NORMAL")
            key(b"u");expect(b"INFRASTRUCTURE SHOP")
            key(b"2");expect(b"Queue upgraded")
            key(b"\r");expect(b"INCOMING PAYMENTS")
            key(b"a");expect(b"AUDIT LOG")
            key(b"\r");expect(b"INCOMING PAYMENTS")
            resize(10,40);expect(b"Resize to")
            resize(30,100);expect(b"INCOMING PAYMENTS")
            key(b"q");expect(b"SCOREBOARD")
            expect(b"METRIC")
            key(b"\r");expect(b"SELECT MODE")
            key(b"l");expect(b"PERSONAL RECORDS")
            key(b"\r");expect(b"SELECT MODE")
            key(b"q")
            deadline=time.monotonic()+5
            output=b""
            while time.monotonic()<deadline:
                if select.select([master],[],[],.1)[0]:
                    try: chunk=os.read(master,65536)
                    except OSError as exc:
                        if exc.errno != errno.EIO: raise
                        break
                    if not chunk: break
                    output=(output+chunk)[-1800:]
                elif process.poll() is not None:
                    break
            code=process.wait(timeout=max(0,deadline-time.monotonic()))
            self.assertEqual(code,0,output)
            self.assertIn(b"\x1b[?1049l",output)
        finally:
            if process.poll() is None:process.kill();process.wait()
            os.close(master)
            temp.cleanup()

    def test_non_interactive_clear_failure(self):
        r=subprocess.run([sys.executable,"-m","payment_rush"],stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=8)
        self.assertEqual(r.returncode,1)
        self.assertIn(b"interactive terminal",r.stderr)
