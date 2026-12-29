"""Offline gameplay through the built archive and a provisioned Pyodide runtime."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_FILES = (
    "pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm",
    "pyodide-lock.json", "python_stdlib.zip",
)

BROWSER_TEST = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const [engine, site, runtime, artifacts, mode, ...runtimeFiles] = process.argv.slice(1);
const headed = mode === "headed";
const viewport = { width: 390, height: 844 };
const origin = "https://payment-rush.test";
const runtimeURL = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
const siteFiles = new Set(["/", "/app.js", "/style.css", "/cover.webp", "/cover.png", "/payment-rush.pyz"]);

async function check() {
  let playwright;
  try { playwright = require("playwright"); }
  catch (error) {
    if (error.code !== "MODULE_NOT_FOUND" || !error.message.startsWith("Cannot find module 'playwright'")) throw error;
    console.log("Playwright is unavailable");
    return 77;
  }
  const executablePath = playwright[engine].executablePath();
  if (!fs.existsSync(executablePath)) {
    console.log(`Playwright ${engine} browser is unavailable`);
    return 77;
  }

  const browser = await playwright[engine].launch({ executablePath, headless: !headed, timeout: 15000 });
  const label = `${engine} ${browser.version()}, ${mode}, ${viewport.width}×${viewport.height}`;
  let page;
  let phase = "startup";
  const errors = [];
  const loaded = new Set();
  const failed = [];
  try {
    const context = await browser.newContext({ viewport, hasTouch: true, reducedMotion: "reduce",
      serviceWorkers: "block" });
    // Fulfil exact asset paths from the build and the matching local runtime.
    // Block all other traffic, including the page's analytics request.
    await context.route("**/*", route => {
      const request = route.request();
      if (request.method() !== "GET") return route.abort();
      const url = new URL(request.url());
      if (url.origin === origin && siteFiles.has(url.pathname)) {
        return route.fulfill({ path: path.join(site, url.pathname === "/" ? "index.html" : url.pathname.slice(1)) });
      }
      const runtimeFile = runtimeFiles.find(file => new URL(file, runtimeURL).href === url.href);
      if (runtimeFile) {
        return route.fulfill({ path: path.join(runtime, runtimeFile),
          headers: { "access-control-allow-origin": "*" },
          ...(runtimeFile.endsWith(".wasm") ? { contentType: "application/wasm" } : {}) });
      }
      return route.abort();
    });
    page = await context.newPage();
    page.setDefaultTimeout(5000);
    page.on("response", response => {
      if (response.ok()) loaded.add(response.url());
    });
    page.on("requestfailed", request => {
      if (request.url().startsWith(origin + "/") || request.url().startsWith(runtimeURL)) {
        failed.push(`${request.url()} (${request.failure()?.errorText})`);
      }
    });
    page.on("pageerror", error => errors.push(error.message));
    page.on("console", message => {
      const source = new URL(message.location().url || "/", origin);
      if (message.type() === "error" && (source.pathname === "/app.js" ||
          source.href.startsWith(runtimeURL))) errors.push(message.text());
    });
    await page.goto(origin, { waitUntil: "domcontentloaded" });
    const tap = selector => page.locator(selector).tap();
    await tap("#online");
    await page.locator("#view-menu").waitFor({ timeout: 20000 });
    assert(loaded.has(origin + "/payment-rush.pyz"), "portable archive did not load");
    assert(loaded.has(runtimeURL + "pyodide.asm.wasm"), "WebAssembly runtime did not load");
    await page.evaluate(() => {
      pyodideInstance.runPython(`
import payment_rush.browser as adapter
assert adapter.__file__.startswith('/tmp/payment-rush.pyz/')
original_make_game = adapter.make_game
def seeded_make_game(mode, difficulty, stage, seed, sandbox, day=None, ruleset="standard"):
    return original_make_game(mode, difficulty, stage, 42 if seed is None else seed,
                              sandbox, day, ruleset=ruleset)
adapter.make_game = seeded_make_game
`);
      // Drive a controlled clock below, starting before the first simulation tick.
      cancelAnimationFrame(rafId);
    });

    phase = "start shift";
    await tap("#menu-start-btn");
    const row = page.locator("#queue-list .queue-item").first();
    const id = Number(await row.getAttribute("data-payment-id"));
    assert(id > 0, "the shift must show a queued payment");

    phase = "controlled hidden-tab clock";
    const samples = await page.evaluate(id => {
      let now = lastEngineAt;
      let hidden = false;
      const clock = () => [latestFrame.view.tick,
        latestFrame.view.queue.find(payment => payment.id === id).remaining_ticks];
      const frame = delta => {
        now += delta;
        tickLoop(loopToken, now);
        cancelAnimationFrame(rafId);
        return clock();
      };
      const setHidden = value => {
        hidden = value;
        document.dispatchEvent(new Event("visibilitychange"));
      };
      Object.defineProperty(performance, "now", { configurable: true, value: () => now });
      Object.defineProperty(document, "hidden", { configurable: true, get: () => hidden });
      try {
        const start = clock();
        const visible = frame(101);
        setHidden(true);
        const background = frame(5000);
        now += 5000;
        setHidden(false);
        return [start, visible, background, frame(50), frame(51)];
      } finally {
        delete performance.now;
        delete document.hidden;
      }
    }, id);
    const sla = samples[0][1];
    assert(sla > 2, "fixture payment must have time remaining");
    assert.deepEqual(samples, [[0, sla], [1, sla - 1], [1, sla - 1], [1, sla - 1], [2, sla - 2]],
      "shift and SLA clocks must resume without catching up");

    let visibility = "real tab switching skipped in headless mode";
    if (headed) {
      phase = "native tab switching";
      await page.evaluate(id => {
        window.visibilitySamples = [];
        document.addEventListener("visibilitychange", () => {
          const payment = latestFrame.view.queue.find(payment => payment.id === id);
          visibilitySamples.push([document.hidden, latestFrame.view.tick, payment?.remaining_ticks]);
        });
        resume();
      }, id);
      const other = await context.newPage();
      try {
        await other.bringToFront();
        await page.waitForFunction(() => visibilitySamples.some(([hidden]) => hidden), null,
          { polling: 100, timeout: 3000 });
        visibility = "real tab switching checked";
      } catch (error) {
        if (error.name !== "TimeoutError") throw error;
        visibility = "real tab switching skipped: no native hidden event when switching tabs";
      }
      if (visibility === "real tab switching checked") {
        await new Promise(resolve => setTimeout(resolve, 1200));
        await page.bringToFront();
        await page.waitForFunction(() => visibilitySamples.at(-1)?.[0] === false, null, { polling: 100 });
        const [hidden, visible] = await page.evaluate(() => visibilitySamples.slice(-2));
        assert(visible[2] > 0, "the test payment must still be queued on return");
        assert.deepEqual(hidden, [true, ...visible.slice(1)], "shift and payment clocks must freeze while hidden");
        await page.waitForFunction(tick => latestFrame.view.tick > tick, visible[1]);
      }
      await other.close();
      await page.evaluate(() => cancelAnimationFrame(rafId));
    }

    phase = "touch routing";
    await page.locator(`#queue-list .queue-item[data-payment-id="${id}"]`).tap();
    assert.equal(await page.evaluate(() => latestFrame.view.detail?.id), id, "tap opened the wrong payment");
    // Seed 42 opens Arcade with an urgent payment.
    await tap("#btn-route-1");
    const outcome = await page.evaluate(id => ({
      flights: latestFrame.view.flights.map(f => [f.payment_id, f.lane]),
      stillQueued: latestFrame.view.queue.some(payment => payment.id === id),
    }), id);
    assert.deepEqual(outcome, { flights: [[id, "INSTANT"]], stillQueued: false },
      "touch must dispatch the opened payment exactly once");
    assert.deepEqual(errors, [], "unexpected browser errors");
    console.log(`${label} (${visibility})`);
    return 0;
  } catch (error) {
    console.error(`${label}, ${phase}`, error);
    console.error("Loaded assets:", [...loaded], "Failed assets:", failed, "Browser errors:", errors);
    if (page && artifacts) {
      const screenshot = path.join(artifacts, `${engine}-${mode}-${Date.now()}.png`);
      try {
        await page.screenshot({ path: screenshot, timeout: 3000 });
        console.error("Failure screenshot:", screenshot);
      } catch (captureError) {
        console.error("Screenshot failed:", captureError.message);
      }
    }
    return 1;
  } finally {
    await browser.close();
  }
}

check().then(code => { process.exitCode = code; }).catch(error => {
  console.error(`${engine} ${mode} launch/close failed`, error);
  process.exitCode = 1;
});
"""


class PortableBrowserGameplayTests(unittest.TestCase):
    runtime = None
    artifacts = None
    headed = False

    @classmethod
    def setUpClass(cls):
        if cls.runtime is None:
            raise unittest.SkipTest("Run this test file with --pyodide-dir pointing to local Pyodide 0.27.7 assets")
        missing = [name for name in RUNTIME_FILES if not (cls.runtime / name).is_file()]
        if missing:
            raise unittest.SkipTest(f"Pyodide 0.27.7 assets missing: {', '.join(missing)}")
        cls.node = shutil.which("node")
        if cls.node is None:
            raise unittest.SkipTest("Node.js is unavailable")
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.site = Path(directory.name) / "web"
        result = subprocess.run([sys.executable, "-B", "scripts/build_web.py", str(cls.site)],
                                cwd=ROOT, capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise RuntimeError(f"Web build failed\n{result.stdout}{result.stderr}")

    def check_engine(self, engine):
        mode = "headed" if self.headed else "headless"
        start = time.monotonic()
        try:
            result = subprocess.run(
                [self.node, "-e", BROWSER_TEST, engine, str(self.site), str(self.runtime),
                 str(self.artifacts) if self.artifacts else "", mode, *RUNTIME_FILES],
                cwd=ROOT, capture_output=True, text=True, timeout=70,
            )
        except subprocess.TimeoutExpired as exc:
            self.fail(f"{engine} {mode} exceeded 70s. Output: {exc.stdout!r} {exc.stderr!r}")
        if result.returncode == 77:
            self.skipTest(result.stdout.strip())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        print(f"{result.stdout.strip()}: {time.monotonic() - start:.2f}s", file=sys.stderr)

    def test_chromium_portable_gameplay(self):
        self.check_engine("chromium")

    def test_firefox_portable_gameplay(self):
        self.check_engine("firefox")

    def test_webkit_portable_gameplay(self):
        self.check_engine("webkit")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pyodide-dir", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path)
    parser.add_argument("--headed", action="store_true")
    options, unittest_args = parser.parse_known_args()
    PortableBrowserGameplayTests.runtime = options.pyodide_dir.resolve()
    PortableBrowserGameplayTests.headed = options.headed
    if options.artifacts:
        options.artifacts.mkdir(parents=True, exist_ok=True)
        PortableBrowserGameplayTests.artifacts = options.artifacts.resolve()
    unittest.main(argv=[sys.argv[0], *unittest_args])
