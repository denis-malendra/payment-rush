"""Run the compact debrief in Chromium with local Pyodide and the built archive."""

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_ai_portable_browser_gameplay import RUNTIME_FILES


ROOT = Path(__file__).resolve().parents[1]

BROWSER_TEST = r"""
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");
const [site, runtime, ...runtimeFiles] = process.argv.slice(1);
const origin = "https://payment-rush.test";
const runtimeURL = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
const siteFiles = new Set(["/", "/app.js", "/style.css", "/payment-rush.pyz", "/cover.webp", "/cover.png"]);

function luminance(color) {
  const rgb = color.match(/^rgb\((\d+), (\d+), (\d+)\)$/);
  assert(rgb, `Expected an opaque RGB color, got ${color}`);
  return rgb.slice(1).map(value => Number(value) / 255)
    .map(value => value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4)
    .reduce((total, value, channel) => total + value * [.2126, .7152, .0722][channel], 0);
}

async function checkContrast(page, text, surface) {
  const [foreground, background] = await page.evaluate(([fg, bg]) => [
    getComputedStyle(document.querySelector(fg)).color,
    getComputedStyle(document.querySelector(bg)).backgroundColor,
  ], [text, surface]);
  const values = [luminance(foreground), luminance(background)].sort((a, b) => b - a);
  assert((values[0] + .05) / (values[1] + .05) >= 4.5, `Text contrast for ${text}`);
}

async function checkDebrief(page) {
  const loc = selector => page.locator(selector);
  const press = key => page.keyboard.press(key);
  const graphicalOpener = loc("#res-debrief-btn");
  await graphicalOpener.focus();
  await press("Enter");
  assert.equal(await loc("#debrief-page").innerText(), "Page 1 of 5");
  assert.equal(await loc("#debrief-omitted").innerText(), "45 earlier events omitted.");
  const firstPage = await loc("#debrief-rows tr").evaluateAll(rows => rows.map(row =>
    Array.from(row.cells, cell => cell.textContent).join("  ")));
  assert.equal(firstPage.length, 16);
  assert.match(firstPage[0], /^\+\d{2}:\d{2}\.\d\s+\S/);
  assert(await loc("#view-debrief").evaluate(el => el.scrollWidth <= el.clientWidth));
  await checkContrast(page, "#debrief-rows td", ".debrief-table");
  await checkContrast(page, "#debrief-next", "#debrief-next");
  await press("Escape");
  assert(await graphicalOpener.evaluate(el => el === document.activeElement));

  await loc("#view-toggle").tap();
  const opener = loc('#actions [data-ascii-key="d"]');
  await opener.tap();
  const output = loc("#output");
  const screen = loc("#screen");
  const text = await output.textContent();
  assert.match(text, /45 earlier events omitted/);
  for (const row of firstPage) assert(text.includes(row), `Missing ASCII event ${row}`);
  assert(await screen.evaluate(el => el.scrollWidth <= el.clientWidth), "ASCII debrief panel overflows");
  assert(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));
  await checkContrast(page, "#output", "#screen");
  await checkContrast(page, "#output span", "#screen");
  const next = loc('#actions [data-ascii-key="down"]');
  assert((await next.boundingBox()).height >= 44);
  await page.setViewportSize({ width: 320, height: 480 });
  await screen.focus();
  await screen.evaluate(el => { el.scrollTop = el.scrollHeight; });
  assert(await screen.evaluate(el => el.scrollTop > 0), "Fixture needs vertical scrolling");
  await press("ArrowDown");
  assert.match(await output.textContent(), /Page 2 of 5/);
  assert.equal(await screen.evaluate(el => el.scrollTop), 0);
  assert(await screen.evaluate(el => el.scrollWidth <= el.clientWidth), "Second ASCII page overflows");
  await loc('#actions [data-ascii-key="escape"]').tap();
  assert(await opener.evaluate(el => el === document.activeElement));
}

(async () => {
  const browser = await chromium.launch();
  try {
    const context = await browser.newContext({ viewport: { width: 320, height: 568 },
      hasTouch: true, reducedMotion: "reduce", serviceWorkers: "block" });
    await context.route("**/*", route => {
      const url = new URL(route.request().url());
      if (route.request().method() !== "GET") return route.abort();
      if (url.origin === origin && siteFiles.has(url.pathname)) {
        return route.fulfill({ path: path.join(site, url.pathname === "/" ? "index.html" : url.pathname.slice(1)) });
      }
      const asset = runtimeFiles.find(file => new URL(file, runtimeURL).href === url.href);
      if (asset) return route.fulfill({ path: path.join(runtime, asset),
        headers: { "access-control-allow-origin": "*" },
        ...(asset.endsWith(".wasm") ? { contentType: "application/wasm" } : {}) });
      return route.abort();
    });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.setDefaultTimeout(5000);
    await page.goto(origin, { waitUntil: "domcontentloaded" });
    await page.locator("#online").tap();
    await page.locator("#view-menu").waitFor({ timeout: 20000 });
    await page.evaluate(() => {
      pyodideInstance.globals.set("debrief_session", session);
      pyodideInstance.runPython(`
import payment_rush.browser as adapter
assert adapter.__file__.startswith('/tmp/payment-rush.pyz/')
assert isinstance(debrief_session, adapter.BrowserSession)
from payment_rush.engine import Game
debrief_session.start()
debrief_session.g = Game(seed=42)
while not debrief_session.g.over:
    debrief_session.g.auto_action()
    debrief_session.tick(.1)
del debrief_session
`);
      renderSnapshot();
      cancelAnimationFrame(rafId);
    });
    await checkDebrief(page);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""


class PortableDebriefTests(unittest.TestCase):
    runtime = None

    def test_compact_debrief_with_packaged_runtime(self):
        if self.runtime is None:
            self.skipTest("Run this file with --pyodide-dir for the strict packaged Chromium check")
        for name in RUNTIME_FILES:
            self.assertTrue((self.runtime / name).is_file(), f"Missing Pyodide 0.27.7 asset {name}")

        with tempfile.TemporaryDirectory() as site:
            subprocess.run([sys.executable, "-B", "scripts/build_web.py", site],
                           cwd=ROOT, check=True, timeout=30)
            run = subprocess.run(["node", "-e", BROWSER_TEST, site, str(self.runtime), *RUNTIME_FILES],
                                 cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pyodide-dir", type=Path, required=True)
    args, unittest_args = parser.parse_known_args()
    PortableDebriefTests.runtime = args.pyodide_dir.resolve()
    unittest.main(argv=[sys.argv[0], *unittest_args])
