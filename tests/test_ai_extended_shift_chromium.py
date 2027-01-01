"""Emit the offline, sandboxed Chromium extended-shift regression for Node."""

import json

from test_ai_portable_browser_gameplay import RUNTIME_FILES


BROWSER_PROFILE = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const [site, runtime, executablePath] = process.argv.slice(2);
const origin = "https://payment-rush.test";
const runtimeURL = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
const siteFiles = new Set(["/", "/app.js", "/style.css", "/payment-rush.pyz", "/cover.webp", "/cover.png"]);

async function profile() {
  assert(site && runtime, "Pass the built site and local Pyodide 0.27.7 directories");
  for (const file of runtimeFiles) fs.accessSync(path.join(runtime, file), fs.constants.R_OK);
  const browser = await chromium.launch({ chromiumSandbox: true, executablePath, timeout: 15000,
    args: ["--disable-background-networking", "--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND"] });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 },
      serviceWorkers: "block" });
    await context.route("**/*", route => {
      const request = route.request();
      const url = new URL(request.url());
      if (request.method() !== "GET") return route.abort();
      if (url.origin === origin && siteFiles.has(url.pathname)) {
        const file = url.pathname === "/" ? "index.html" : url.pathname.slice(1);
        return route.fulfill({ path: path.join(site, file) });
      }
      const file = runtimeFiles.find(asset => new URL(asset, runtimeURL).href === url.href);
      if (file) return route.fulfill({ path: path.join(runtime, file),
        headers: { "access-control-allow-origin": "*" },
        ...(file.endsWith(".wasm") ? { contentType: "application/wasm" } : {}) });
      return route.abort();
    });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(origin, { waitUntil: "domcontentloaded" });
    await page.locator("#online").click();
    await page.locator("#view-menu").waitFor({ timeout: 20000 });
    await page.evaluate(() => {
      stop();
      pyodideInstance.globals.set("profile_session", session);
      pyodideInstance.runPython(`
import payment_rush.browser as adapter
from payment_rush.engine import Game, TICKS
assert adapter.__file__.startswith('/tmp/payment-rush.pyz/')
assert isinstance(profile_session, adapter.BrowserSession)
profile_session.mode = "sandbox"
profile_session.start()
profile_session.g = Game("sandbox", seed=42)

def profile_step():
    profile_session.g.auto_action()
    profile_session.tick(1 / TICKS)
`);
      audio.sfxEnabled = false;
      renderSnapshot();
      const sounds = [];
      const messages = [];
      const play = audio.play.bind(audio);
      const publish = announce;
      audio.play = (kind, combo) => { sounds.push(kind); play(kind, combo); };
      announce = (message, immediate) => { messages.push(message); publish(message, immediate); };
      window.shiftProfile = {
        step: pyodideInstance.globals.get("profile_step"),
        seq: latestFrame.events.at(-1)?.seq ?? 0,
        sounds,
        messages,
      };
    });
    const liveRegion = page.locator('#sr-announcements[aria-live="polite"]');
    await liveRegion.waitFor({ state: "attached" });
    const cdp = await context.newCDPSession(page);
    let start = 0;
    for (const checkpoint of [18000, 72000]) {
      const sample = await page.evaluate(async ([start, checkpoint]) => {
        const state = window.shiftProfile;
        const dispositionKinds = new Set(["settled", "reviewed", "rejected"]);
        const dispositionText = /^#.+ (?:settled via |sent to |rejected(?: \(|$))/;
        const tickMs = [];
        const frameMs = [];
        const sampleStart = checkpoint - 1000;
        let previousFrame;
        let liveReference;
        for (let tick = start; tick < checkpoint;) {
          const sampled = tick >= sampleStart;
          const frame = await new Promise(requestAnimationFrame);
          if (sampled && previousFrame !== undefined) frameMs.push(frame - previousFrame);
          previousFrame = sampled ? frame : undefined;
          const end = Math.min(tick + (sampled ? 10 : 100), sampled ? checkpoint : sampleStart);
          for (; tick < end; tick++) {
            state.sounds.length = state.messages.length = 0;
            const before = sampled ? performance.now() : 0;
            state.step();
            renderSnapshot();
            if (sampled) tickMs.push(performance.now() - before);
            const dispositions = latestFrame.events.filter(event => dispositionKinds.has(event.kind));
            const sounds = state.sounds.filter(kind => dispositionKinds.has(kind));
            const messages = state.messages.filter(message => dispositionText.test(message));
            if (sounds.join() !== dispositions.map(event => event.kind).join() ||
                messages.length !== dispositions.length ||
                !messages.every((message, i) => message.startsWith(`#${dispositions[i].reference} `))) {
              throw new Error(`Disposition feedback differs from engine events at tick ${latestFrame.view.tick}`);
            }
            for (const event of latestFrame.events) {
              if (event.seq !== ++state.seq) throw new Error("Numeric events must arrive once in sequence");
              if (sampled || liveReference || event.kind !== "settled") continue;
              const phrase = `#${event.reference} settled via `;
              if (!srPending.slice(0, 2).some(message => message.startsWith(phrase))) continue;
              // Let this interval's own settlement reach the real debounced live region.
              await new Promise(resolve => setTimeout(resolve, 220));
              if (!srAnnouncer.textContent.includes(phrase)) {
                throw new Error(`Confirmed settlement ${event.reference} did not reach the live region`);
              }
              liveReference = event.reference;
            }
          }
        }
        const summary = values => {
          values.sort((a, b) => a - b);
          return { p50: values[Math.ceil(values.length * .50) - 1],
            p95: values[Math.ceil(values.length * .95) - 1], samples: values.length };
        };
        return {
          tick: latestFrame.view.tick,
          events: state.seq,
          engineEvents: pyodideInstance.runPython("profile_session.g.event_seq"),
          eventKeys: seenEventKeys.size,
          liveReference,
          wasmMiB: pyodideInstance._module.HEAPU8.buffer.byteLength / 1024 ** 2,
          tickMs: summary(tickMs),
          frameMs: summary(frameMs),
        };
      }, [start, checkpoint]);
      assert.equal(sample.tick, checkpoint);
      assert.equal(sample.events, sample.engineEvents);
      assert(sample.events > checkpoint / 4, "Expected sustained payment activity");
      assert.equal(sample.eventKeys, 0);
      assert(sample.liveReference, `A settlement from ticks ${start + 1}–${checkpoint} must reach the live region`);
      assert.equal(sample.tickMs.samples, 1000);
      assert.equal(sample.frameMs.samples, 99);
      await cdp.send("HeapProfiler.collectGarbage");
      const heap = await cdp.send("Runtime.getHeapUsage");
      const dom = await cdp.send("Memory.getDOMCounters");
      console.log(JSON.stringify({ chromium: browser.version(), ...sample,
        jsHeapMiB: heap.usedSize / 1024 ** 2, domNodes: dom.nodes }));
      start = checkpoint;
    }
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}

profile().catch(error => { console.error(error); process.exitCode = 1; });
"""


if __name__ == "__main__":
    print(f"const runtimeFiles = {json.dumps(RUNTIME_FILES)};")
    print(BROWSER_PROFILE)
