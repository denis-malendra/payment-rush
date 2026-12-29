"""Offline gameplay checks for installed browser engines and native POSIX terminals."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]

BROWSER_TEST = r"""
const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const [engine, python] = process.argv.slice(1);
let playwright;
try { playwright = require("playwright"); }
catch (error) {
  if (error.code !== "MODULE_NOT_FOUND") throw error;
  console.log("Playwright is unavailable");
  process.exit(77);
}
const executablePath = playwright[engine].executablePath();
if (!fs.existsSync(executablePath)) {
  console.log(`Playwright ${engine} browser is unavailable`);
  process.exit(77);
}

const replay = `
import json, sys
sys.path.insert(0, 'tests')
from payment_rush.browser import BrowserSession
session = BrowserSession()
for method, args in json.load(sys.stdin):
    if method not in {'frame', 'key', 'tick', 'open_payment', 'act_on_payment',
                      'set_persistence', 'set_storage_status'}:
        raise ValueError(method)
    previous = session.state
    result = getattr(session, method)(*args)
    if previous == 'menu' and session.state == 'game':
        session.g.queue.clear()
        session.g.inject_payment('WEB', 1200, sla_ticks=120)
print(json.dumps({'state': session.state, 'revision': session.profile_revision, 'result': result}))
`;

(async () => {
  const browser = await playwright[engine].launch({ executablePath });
  const viewport = { width: 390, height: 844 };
  const errors = [];
  let phase = "startup";
  try {
    const context = await browser.newContext({ viewport, hasTouch: true,
      reducedMotion: "reduce", serviceWorkers: "block" });
    const origin = "https://payment-rush.test";
    await context.route("**/*", async route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) return route.abort();
      if (url.pathname === "/") return route.fulfill({ path: "web/index.html" });
      if (["/app.js", "/style.css", "/cover.webp", "/cover.png"].includes(url.pathname)) {
        return route.fulfill({ path: "web" + url.pathname });
      }
      if (url.pathname === "/payment-rush.pyz") return route.fulfill({ body: "offline fixture" });
      if (url.pathname !== "/replay") return route.abort();
      const result = spawnSync(python, ["-B", "-c", replay], {
        input: route.request().postData(), encoding: "utf8", timeout: 5000,
      });
      return route.fulfill({ status: result.status === 0 ? 200 : 500,
        body: result.status === 0 ? result.stdout : result.stderr || String(result.error) });
    });
    // Replace the downloaded runtime, while running the production bootstrap and
    // forwarding UI calls through the same BrowserSession interface as Pyodide.
    await context.addInitScript(() => {
      const calls = [];
      const bridge = { state: "menu", profile_revision: 0, destroy() {} };
      for (const method of ["frame", "key", "tick", "open_payment", "act_on_payment",
        "set_persistence", "set_storage_status"]) {
        bridge[method] = (...args) => {
          calls.push([method, args]);
          const request = new XMLHttpRequest();
          request.open("POST", "/replay", false);
          request.send(JSON.stringify(calls));
          if (request.status !== 200) throw new Error(request.responseText);
          const response = JSON.parse(request.responseText);
          bridge.state = response.state;
          bridge.profile_revision = response.revision;
          return response.result;
        };
      }
      window.loadPyodide = async () => ({
        FS: { writeFile() {} }, runPython: () => bridge,
      });
    });
    const page = await context.newPage();
    page.setDefaultTimeout(5000);
    page.on("pageerror", error => errors.push(error.message));
    page.on("console", message => {
      if (message.type() === "error" && message.location().url.endsWith("/app.js")) {
        errors.push(message.text());
      }
    });
    await page.goto(origin, { waitUntil: "domcontentloaded" });
    const tap = selector => page.locator(selector).tap();
    await tap("#online");
    await page.locator("#view-menu").waitFor();
    // Keep the seeded queue stable during taps. Explicitly drive the real loop below.
    await page.evaluate(() => cancelAnimationFrame(rafId));
    phase = "touch routing";
    await tap("#menu-start-btn");
    const row = page.locator("#queue-list .queue-item").first();
    const id = Number(await row.getAttribute("data-payment-id"));
    assert(id > 0, "startup must expose a real queued payment ID");
    await row.tap();
    assert.equal(await page.evaluate(() => latestFrame.view.detail?.id), id, "tap opened the wrong payment");
    await tap("#btn-route-2");
    assert.deepEqual(await page.evaluate(() => latestFrame.view.flights.map(f => [f.payment_id, f.lane])),
      [[id, "STANDARD"]], "touch must dispatch the opened payment exactly once");

    phase = "hidden-tab clock";
    const ticks = await page.evaluate(() => {
      let now = lastEngineAt;
      let hidden = false;
      Object.defineProperty(performance, "now", { value: () => now });
      Object.defineProperty(document, "hidden", { get: () => hidden });
      const frame = delta => {
        now += delta;
        tickLoop(loopToken, now);
        cancelAnimationFrame(rafId);
        return latestFrame.view.tick;
      };
      const setHidden = value => {
        hidden = value;
        document.dispatchEvent(new Event("visibilitychange"));
      };
      const start = latestFrame.view.tick;
      const visible = frame(101);
      setHidden(true);
      const hiddenFrame = frame(5000);
      now += 5000;  // No animation frames arrive during the rest of the hidden interval.
      setHidden(false);
      return [start, visible, hiddenFrame, frame(50), frame(51)];
    });
    assert.deepEqual(ticks, [0, 1, 1, 1, 2], "hidden time must neither advance nor catch up on return");
    assert.deepEqual(errors, [], "unexpected browser errors");
  } catch (error) {
    console.error(`${engine} ${viewport.width}×${viewport.height}, ${phase}`, errors, error);
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(`${engine} launch/close failed`, error); process.exitCode = 1; });
"""


class BrowserGameplayTests(unittest.TestCase):
    def check_engine(self, engine):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is unavailable")
        try:
            result = subprocess.run(
                [node, "-e", BROWSER_TEST, engine, sys.executable],
                cwd=ROOT, text=True, capture_output=True, timeout=35,
            )
        except subprocess.TimeoutExpired as exc:
            self.fail(f"{engine} exceeded 35 seconds. Output: {exc.stdout!r} {exc.stderr!r}")
        if result.returncode == 77:
            self.skipTest(result.stdout.strip())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_chromium_touch_and_visibility(self):
        self.check_engine("chromium")

    def test_firefox_touch_and_visibility(self):
        self.check_engine("firefox")

    def test_webkit_touch_and_visibility(self):
        self.check_engine("webkit")


@unittest.skipUnless(sys.platform.startswith("linux") or sys.platform == "darwin",
                     "Native interactive check requires a Linux or macOS PTY")
class NativeGameplayTests(unittest.TestCase):
    def test_paused_resize_and_exit_restore_terminal(self):
        import errno
        import fcntl
        import pty
        import select
        import struct
        import termios

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)

        def resize(cols, rows):
            fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

        resize(100, 30)
        original = termios.tcgetattr(slave)
        process = subprocess.Popen(
            [sys.executable, "-B", "-m", "payment_rush", "--seed", "42", "--no-color"],
            cwd=ROOT, stdin=slave, stdout=slave, stderr=slave,
            env={"PAYMENT_RUSH_DATA_DIR": directory.name, "PYTHONUTF8": "1"},
        )

        def stop():
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)

        self.addCleanup(stop)
        pending = b""
        clock = rb"TIME LEFT\s+(\d\d:\d\d)"

        def expect(pattern, phase):
            nonlocal pending
            deadline = time.monotonic() + 5
            recent = b""
            while time.monotonic() < deadline:
                while b"\x1b[J" in pending:
                    frame, pending = pending.split(b"\x1b[J", 1)
                    if re.search(pattern, frame, re.DOTALL):
                        return frame
                    recent = frame[-1500:]
                if select.select([master], [], [], 0.1)[0]:
                    try:
                        pending += os.read(master, 65536)
                    except OSError as exc:
                        if exc.errno != errno.EIO:
                            raise
                        break
                elif process.poll() is not None:
                    break
            self.fail(f"{phase}: expected {pattern!r}, exit={process.poll()}, "
                      f"last screen={(recent + pending)[-1800:]!r}")

        menu = expect(rb"GAME MODES", "startup")
        self.assertIn(b"\x1b[?1049h\x1b[?25l", menu)
        self.assertFalse(termios.tcgetattr(slave)[3] & termios.ICANON)
        os.write(master, b"\r")
        expect(rb"INCOMING PAYMENTS", "start shift")
        os.write(master, b"p")
        paused = expect(rb"PAUSED", "pause before resize")
        before = re.search(clock, paused).group(1)
        resize(77, 25)
        expect(rb"Resize to 78x25.*Current: 77x25", "too narrow")
        resize(100, 24)
        expect(rb"Resize to 78x25.*Current: 100x24", "too short")
        resize(100, 30)
        restored = expect(rb"PAUSED", "restore paused shift")
        self.assertEqual(re.search(clock, restored).group(1), before, restored)
        os.write(master, b"p")
        expect(rb"TIME LEFT\s+(?!" + before + rb")\d\d:\d\d", "clock resumes after P")

        resize(77, 25)
        expect(rb"Resize to 78x25", "resize before quit")
        os.write(master, b"q")
        self.assertEqual(process.wait(timeout=5), 0, "quit from undersized warning")
        while select.select([master], [], [], 0)[0]:
            pending += os.read(master, 65536)
        self.assertIn(b"\x1b[?25h\x1b[?1049l", pending, "cursor and screen restoration")
        self.assertEqual(termios.tcgetattr(slave), original, "native terminal attributes restored")
