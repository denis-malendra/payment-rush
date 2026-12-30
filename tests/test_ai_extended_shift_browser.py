"""Run the extended Sandbox regression and profile in offline Chromium."""

import json
import unittest

from test_ai_portable_browser_gameplay import RUNTIME_FILES


BROWSER_TEST = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const [site, runtime] = process.argv.slice(2);
const origin = "https://payment-rush.test";
const runtimeURL = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
const siteFiles = new Set(["/", "/app.js", "/style.css", "/payment-rush.pyz", "/cover.webp", "/cover.png"]);

async function startSandbox(page) {
  await page.locator("#online").click();
  await page.locator("#view-menu").waitFor({ timeout: 20000 });
  await page.evaluate(() => {
    // Drive the real adapter and snapshot renderer with a controlled clock.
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
    renderSnapshot();

    const sounds = [];
    const announcements = [];
    const play = audio.play.bind(audio);
    const originalAnnounce = announce;
    audio.sfxEnabled = false;
    audio.play = (kind, combo) => {
      sounds.push(kind);
      play(kind, combo);
    };
    announce = (message, immediate) => {
      announcements.push(message);
      originalAnnounce(message, immediate);
    };
    window.shiftTest = {
      step: pyodideInstance.globals.get("profile_step"),
      seq: latestFrame.events.at(-1)?.seq ?? 0,
      dispositions: 0,
      liveSettlements: 0,
      sounds,
      announcements,
    };
    new MutationObserver(() => {
      if (srAnnouncer.textContent.includes(" settled via ")) shiftTest.liveSettlements++;
    }).observe(srAnnouncer, { childList: true });
  });
}

async function advance(page, start, checkpoint) {
  return page.evaluate(async ([start, checkpoint]) => {
    const { step, sounds, announcements } = window.shiftTest;
    const dispositionKinds = new Set(["settled", "reviewed", "rejected"]);
    const dispositionText = /^#.+ (?:settled via |sent to |rejected(?: \(|$))/;
    const tickMs = [];
    const rafMs = [];
    let previousFrame;
    const checkFrame = () => {
      const expected = [];
      const expectedMessages = [];
      for (const event of latestFrame.events) {
        if (event.seq !== ++shiftTest.seq) throw new Error("Numeric events must arrive once in sequence");
        if (!dispositionKinds.has(event.kind)) continue;
        expected.push(event.kind);
        expectedMessages.push(`#${event.reference} `);
      }
      const actual = sounds.filter(kind => dispositionKinds.has(kind));
      const messages = announcements.filter(text => dispositionText.test(text));
      if (actual.join(",") !== expected.join(",") ||
          messages.length !== expectedMessages.length ||
          !messages.every((text, index) => text.startsWith(expectedMessages[index]))) {
        throw new Error(`Missing, duplicate, or misordered disposition feedback at tick ${latestFrame.view.tick}`);
      }
      shiftTest.dispositions += actual.length;
      if (seenEventKeys.size !== 0) {
        throw new Error(`Regular shift retains ${seenEventKeys.size} event keys at tick ${latestFrame.view.tick}`);
      }
    };
    for (let tick = start; tick < checkpoint;) {
      const sampled = tick >= checkpoint - 1000;
      const frame = await new Promise(requestAnimationFrame);
      if (sampled && previousFrame !== undefined) rafMs.push(frame - previousFrame);
      previousFrame = sampled ? frame : undefined;
      // Leave a paint opportunity between batches; accelerate the warm-up.
      const batchEnd = Math.min(tick + (sampled ? 10 : 100), sampled ? checkpoint : checkpoint - 1000);
      for (; tick < batchEnd; tick++) {
        sounds.length = announcements.length = 0;
        const before = performance.now();
        step();
        renderSnapshot();
        if (sampled) tickMs.push(performance.now() - before);
        checkFrame();
      }
    }
    const summary = values => {
      values.sort((a, b) => a - b);
      return { p50: values[Math.ceil(values.length * .5) - 1],
        p95: values[Math.ceil(values.length * .95) - 1], samples: values.length };
    };
    return {
      tick: latestFrame.view.tick,
      events: shiftTest.seq,
      engineEvents: pyodideInstance.runPython("profile_session.g.event_seq"),
      dispositions: shiftTest.dispositions,
      liveSettlements: shiftTest.liveSettlements,
      eventKeys: seenEventKeys.size,
      wasmMiB: pyodideInstance._module.HEAPU8.buffer.byteLength / 1024 ** 2,
      tickMs: summary(tickMs),
      batchFrameMs: summary(rafMs),
    };
  }, [start, checkpoint]);
}

async function checkNoticeDeduplication(page) {
  // Observe the actual polite live region after its application debounce.
  await page.waitForFunction(() => srFlushTimer === null);
  const settled = await page.evaluate(() => {
    session.start_demo();
    renderSnapshot();
    for (let tick = 0; tick < 900; tick++) {
      shiftTest.sounds.length = shiftTest.announcements.length = 0;
      session.tick(.1);
      renderSnapshot();
      const event = latestFrame.events.find(event => event.kind === "settled");
      if (!event) continue;
      const keys = seenEventKeys.size;
      if (!keys) throw new Error("Demo did not cache its confirmed events");
      handleEngineEvents(latestFrame.run_id, [event], latestFrame.view, true);
      if (seenEventKeys.size !== keys) throw new Error("Demo replay added an event key");
      return [shiftTest.sounds.filter(kind => kind === "settled"),
        shiftTest.announcements.filter(text => text.includes(" settled via "))];
    }
    throw new Error("Seeded Demo did not settle a payment");
  });
  assert.deepEqual(settled[0], ["settled"]);
  assert.equal(settled[1].length, 1);
  assert.match(settled[1][0], /settled via/);
  const liveRegion = page.locator('#sr-announcements[aria-live="polite"]');
  await page.waitForFunction(message =>
    document.getElementById("sr-announcements").textContent.includes(message), settled[1][0]);
  assert.equal((await liveRegion.textContent()).split(settled[1][0]).length, 2);

  const notice = "Test notice: check the payment before retrying.";
  const feedback = await page.evaluate(message => {
    session.exit_demo_to_menu();
    renderSnapshot();
    pyodideInstance.globals.set("notice_message", message);
    pyodideInstance.runPython(`
profile_session.start()
profile_session._push_session_event("action_blocked", message=notice_message)
del notice_message
`);
    shiftTest.sounds.length = shiftTest.announcements.length = 0;
    renderSnapshot();
    const event = latestFrame.events.find(event => event.kind === "action_blocked");
    if (typeof event?.seq !== "string") throw new Error("Expected a real adapter session notice");
    handleEngineEvents(latestFrame.run_id, [event], latestFrame.view, false);
    return [shiftTest.sounds.filter(kind => kind === "warn"),
      shiftTest.announcements.filter(text => text === message), seenEventKeys.size];
  }, notice);
  assert.deepEqual(feedback, [["warn"], [notice], 1]);
  await page.waitForFunction(message =>
    document.getElementById("sr-announcements").textContent === message, notice);
}

(async () => {
  assert(site && runtime, "Pass the built site directory and local Pyodide 0.27.7 directory");
  for (const asset of runtimeFiles) {
    assert(fs.existsSync(path.join(runtime, asset)), `Missing Pyodide 0.27.7 asset ${asset}`);
  }
  const browser = await chromium.launch();
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 },
      serviceWorkers: "block" });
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
    await page.goto(origin, { waitUntil: "domcontentloaded" });
    await startSandbox(page);
    const cdp = await context.newCDPSession(page);
    let start = 0;
    for (const checkpoint of [18000, 72000]) {
      const sample = await advance(page, start, checkpoint);
      assert.equal(sample.tick, checkpoint);
      assert.equal(sample.events, sample.engineEvents);
      assert(sample.events > checkpoint / 4 && sample.dispositions > checkpoint / 20);
      assert(sample.liveSettlements > 0, "Confirmed settlements must reach the live region");
      assert.equal(sample.eventKeys, 0);
      assert.equal(sample.tickMs.samples, 1000);
      assert.equal(sample.batchFrameMs.samples, 99);
      await cdp.send("HeapProfiler.collectGarbage");
      const heap = await cdp.send("Runtime.getHeapUsage");
      const dom = await cdp.send("Memory.getDOMCounters");
      console.log(JSON.stringify({ chromium: browser.version(), ...sample,
        jsHeapMiB: heap.usedSize / 1024 ** 2, domNodes: dom.nodes }));
      start = checkpoint;
    }
    await checkNoticeDeduplication(page);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""


class ExtendedShiftBrowserTests(unittest.TestCase):
    def test_demo_confirmation_is_drained_before_the_next_render(self):
        from payment_rush.browser import BrowserSession

        session = BrowserSession()
        session.start_demo(seed=42)
        for _ in range(900):
            frame = json.loads(session.frame())
            if any(event["kind"] == "settled" for event in frame["events"]):
                self.assertEqual(json.loads(session.frame())["events"], [])
                return
            session.tick(.1)
        self.fail("The seeded Demo did not supply a confirmed settlement")


if __name__ == "__main__":
    print(f"const runtimeFiles = {json.dumps(RUNTIME_FILES)};")
    print(BROWSER_TEST)
