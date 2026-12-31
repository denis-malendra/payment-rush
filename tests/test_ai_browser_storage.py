import argparse
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from payment_rush import __main__ as game, ui
from payment_rush.browser import BrowserSession
from payment_rush.engine import DIFFICULTIES
from payment_rush.performance import load_performance_history, retained_performance_history
from payment_rush.storage import load_profile, save_profile
from payment_rush.terminal import Terminal
from test_ai_portable_browser_gameplay import RUNTIME_FILES


ROOT = Path(__file__).resolve().parents[1]


def finish_shift(session, score):
    session.key("enter")
    session.g.queue = []
    session.g.score = score
    session.g.tick = session.g.duration - 1
    session.tick(0.1)


def mixed_history():
    run = {"mode": "arcade", "difficulty": "normal", "ruleset": "standard",
           "accuracy": 82, "availability": 96, "best_combo": 14, "grade": "B"}
    return [
        dict(run, score=1_000_000_001, best_combo=654321),
        dict(run, score=430, ruleset="operations", accuracy=92, grade="A"),
        dict(run, score=315, difficulty="easy", accuracy=72, availability=92),
        dict(run, score=227, mode="career", stage=2, best_combo=17, grade="S"),
        dict(run, score=1, accuracy=88, availability=98),
        {"mode": "arcade", "difficulty": "easy", "score": "bad", "grade": "bogus"},
        dict(run, score=999, mode="daily"),
        {"mode": "arcade", "difficulty": "invalid", "score": 180},
        None,
    ]


def native_performance(directory, pages=1):
    output = io.StringIO()
    terminal = Terminal()
    terminal._saved_history = load_performance_history(directory)
    with (
        patch.object(game, "load_profile", side_effect=lambda: load_profile(directory)),
        patch.object(game, "Terminal", autospec=True) as terminal_type,
        patch.object(game, "time", autospec=True),
        patch.object(terminal, "size", return_value=os.terminal_size((78, 25))),
        patch.object(terminal, "_read_keys", side_effect=[["l"], ["p"], *([["down"]] * (pages - 1)), ["\r"], ["q"]]),
        patch("sys.stdout", output),
    ):
        terminal_type.return_value.__enter__.return_value = terminal
        assert game.main(["--no-color"]) == 0
    frames = output.getvalue().split("\x1b[H")[2:2 + pages]
    return [line for frame in frames
            for line in ui.plain(frame.replace("\x1b[K", "").removesuffix("\x1b[J")).splitlines()]


# Serve every response through Playwright routing. The runtime stand-in supplies
# real BrowserSession frame fixtures and lets the browser drive storage offline.
BROWSER_TEST = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { spawnSync } = require("node:child_process");
let chromium;
try {
  ({ chromium } = require("playwright"));
} catch (err) {
  if (err.code !== "MODULE_NOT_FOUND") throw err;
  process.exit(77);
}
const systemChromium = spawnSync("which", ["chromium"], { encoding: "utf8" }).stdout?.trim();
const executablePath = fs.existsSync(chromium.executablePath()) ? chromium.executablePath() : systemChromium;
if (!executablePath) process.exit(77);

const fixtures = JSON.parse(fs.readFileSync(0, "utf8"));
const base = "https://payment-rush.test";
const profileKey = "payment_rush.profile.v1";
const prefKey = "payment_rush.save_enabled.v1";

(async () => {
  let browser;
  try {
    browser = await chromium.launch({ executablePath });
  } catch (error) {
    if (/crashpad.*setsockopt: Operation not permitted/.test(error.message)) process.exit(78);
    throw error;
  }
  try {
    const context = await browser.newContext({ serviceWorkers: "block" });
    await context.route("**/*", route => {
      const url = new URL(route.request().url());
      if (url.origin !== base) return route.abort();
      if (url.pathname === "/") return route.fulfill({ path: "web/index.html" });
      if (/^\/(app\.js|style\.css|cover\.(png|webp))$/.test(url.pathname)) {
        return route.fulfill({ path: "web" + url.pathname });
      }
      if (url.pathname === "/payment-rush.pyz") return route.fulfill({ body: "fixture" });
      return route.abort();
    });
    await context.addInitScript(({ fixtures, profileKey, prefKey }) => {
      const getItem = Storage.prototype.getItem;
      const setItem = Storage.prototype.setItem;
      const removeItem = Storage.prototype.removeItem;
      window.faults = { profile: false, pref: false, access: false, clear: false, writes: 0 };
      const storage = window.localStorage;
      Object.defineProperty(window, "localStorage", {
        get() {
          if (faults.access) throw new DOMException("Storage blocked", "SecurityError");
          return storage;
        },
      });
      Storage.prototype.setItem = function (key, value) {
        if (key === profileKey) {
          faults.writes++;
          if (faults.profile) throw new DOMException("Full", "QuotaExceededError");
        }
        if (key === prefKey && faults.pref) throw new DOMException("Blocked", "SecurityError");
        return setItem.call(this, key, value);
      };
      Storage.prototype.removeItem = function (key) {
        if (key === profileKey && faults.clear) throw new DOMException("Blocked", "SecurityError");
        return removeItem.call(this, key);
      };
      window.readStorage = key => getItem.call(storage, key);
      window.loadPyodide = async () => ({
        FS: { writeFile() {} },
        runPython() {
          let history = [];
          let theme = "classic";
          let storageStatus;
          return {
            state: "menu",
            profile_revision: 0,
            set_persistence() {},
            set_storage_status(status) { storageStatus = status; },
            key(key) {
              if (this.state === "menu" && key === "l") this.state = "records";
              else if (["records", "results"].includes(this.state) && key === "enter") this.state = "menu";
            },
            import_profile(raw, merge) {
              const saved = JSON.parse(raw);
              history = merge ? [...history, ...saved.history] : saved.history;
              if (!merge) theme = saved.theme;
              return true;
            },
            export_profile(preserveHistory = false) { return JSON.stringify({ history, theme }); },
            clear_profile() {
              history = [];
              theme = "classic";
              this.profile_revision++;
            },
            record(score) {
              this.state = "results";
              history.unshift({ ...fixtures.run, score });
              theme = "matrix";
              this.profile_revision++;
            },
            frame() {
              const frame = structuredClone(fixtures[this.state]);
              frame.theme = theme;
              frame.profile_revision = this.profile_revision;
              if (this.state === "results") frame.view.save_status = storageStatus;
              if (this.state === "records") {
                frame.view.history = history;
                frame.view.performance = fixtures.performance[history.map(run => run.score).join(",")];
              }
              return JSON.stringify(frame);
            },
            tick() {},
          };
        },
      });
    }, { fixtures, profileKey, prefKey });

    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", err => errors.push(err.message));
    await page.clock.install();
    const toolbar = page.locator("#status");
    const toggle = page.locator("#save-toggle");
    const retry = page.getByRole("button", { name: "Retry storage" });
    const open = async () => {
      await page.locator("#online").click();
      await page.locator("#view-menu").waitFor();
    };
    const record = score => page.evaluate(score => {
      session.record(score);
      renderSnapshot();
    }, score);
    const records = async () => {
      const menu = page.locator("#menu-rec-btn");
      if (await page.locator("#view-results").isVisible()) {
        await page.locator('#view-results [data-key="enter"]').click();
      }
      await menu.click();
      await page.locator("#view-records").waitFor();
    };
    const storedProfile = () => page.evaluate(key => JSON.parse(readStorage(key)), profileKey);
    const storedPref = () => page.evaluate(key => readStorage(key), prefKey);
    const writes = () => page.evaluate(() => faults.writes);
    const performanceCard = page.locator("#rec-performance-groups li");
    const performanceHistory = page.locator("#rec-performance-history");

    await page.goto(base);
    await open();
    await page.evaluate(() => { faults.profile = true; });
    await record(111);
    assert.equal(await toggle.textContent(), "Save Pending");
    assert.match(await toolbar.textContent(), /unsaved/i);
    assert.match(await page.locator("#res-save-status").textContent(), /unsaved/i);
    await records();
    assert.match(await page.locator("#rec-career").textContent(), /unsaved/i);
    assert.match(await page.locator("#rec-history-body").textContent(), /111/);
    assert.match(await performanceHistory.textContent(), /1 summarized \/ 1 retained shifts/);
    assert.equal(await storedProfile(), null);
    await page.clock.fastForward(1100);
    await page.clock.fastForward(3100);
    assert.equal(await writes(), 3);
    await record(222);
    await page.clock.fastForward(10000);
    assert.equal(await writes(), 3, "New revisions and frames must respect the retry budget");
    await page.evaluate(() => { faults.profile = false; });
    await retry.click();
    assert.equal(await toggle.textContent(), "Save On");
    assert.match(await page.locator("#res-save-status").textContent(), /saved locally/i);
    assert.deepEqual((await storedProfile()).history.map(run => run.score), [222, 111]);

    await page.evaluate(() => { faults.pref = true; });
    await toggle.click();
    assert.equal(await toggle.textContent(), "Save Paused");
    assert.match(await toolbar.textContent(), /pause could not be saved/i);
    await record(333);
    await page.clock.fastForward(1100);
    assert.equal(await writes(), 4, "A failed pause preference must still stop all profile writes");
    await page.setViewportSize({ width: 320, height: 568 });
    await records();
    assert.match(await performanceHistory.textContent(), /3 summarized \/ 3 retained shifts \(limit 50\)/);
    assert.match(await performanceCard.locator("h4").textContent(), /Arcade \/ Standard play \/ Normal/);
    assert.equal(await performanceCard.locator("dd").first().textContent(), "3");
    assert.equal(await performanceCard.locator("dd").last().textContent(), "+222");
    assert.ok(await performanceCard.evaluate(el => {
      const bounds = el.getBoundingClientRect();
      return bounds.left >= 0 && bounds.right <= innerWidth && el.scrollWidth <= el.clientWidth;
    }), "All performance metrics must fit on a narrow viewport");
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.evaluate(() => { faults.pref = false; });
    await retry.click();
    assert.equal(await storedPref(), "0");
    assert.equal(await writes(), 4, "Retrying a pause only writes the preference");

    await page.reload();
    await page.evaluate(() => { faults.access = true; });
    await open();
    assert.match(await toolbar.textContent(), /could not read save settings/i);
    await record(444);
    await page.evaluate(() => { faults.access = false; });
    await retry.click();
    assert.equal(await toggle.textContent(), "Save Paused");
    await records();
    assert.match(await page.locator("#rec-history-heading").textContent(), /\(3\)/);
    assert.deepEqual((await storedProfile()).history.map(run => run.score), [222, 111]);
    assert.equal(await writes(), 0, "Recovering storage must honor the saved pause preference");

    await page.evaluate(() => { faults.pref = true; });
    await toggle.click();
    assert.equal(await toggle.textContent(), "Save Pending");
    assert.match(await toolbar.textContent(), /could not enable saving/i);
    assert.equal(await writes(), 0, "Profile must wait until enabling saving succeeds");
    await page.evaluate(() => { faults.pref = false; });
    await retry.click();
    assert.equal(await storedPref(), "1");
    assert.deepEqual((await storedProfile()).history.map(run => run.score), [444, 222, 111]);

    await page.reload();
    await open();
    await records();
    assert.equal(await toggle.textContent(), "Save On");
    assert.match(await page.locator("#rec-history-heading").textContent(), /\(3\)/);
    await page.evaluate(() => { faults.clear = true; });
    const clear = page.locator("#clear-history-btn");
    await clear.click();
    await clear.click();
    assert.match(await page.locator("#rec-career").textContent(), /could not clear/i);
    assert.match(await page.locator("#rec-history-heading").textContent(), /\(3\)/);
    assert.match(await performanceHistory.textContent(), /3 summarized \/ 3 retained shifts/);
    assert.equal((await storedProfile()).history.length, 3);
    assert.equal(await page.getByText("Saved Data Cleared", { exact: true }).count(), 0);
    await page.evaluate(() => { faults.clear = false; });
    await clear.click();
    await clear.click();
    assert.match(await page.locator("#rec-history-heading").textContent(), /\(0\)/);
    assert.equal(await performanceCard.count(), 0);
    assert.match(await performanceHistory.textContent(), /0 summarized \/ 0 retained shifts/);
    assert.ok(await page.locator("#rec-performance-empty").isVisible());
    assert.equal(await storedProfile(), null);
    assert.equal(await storedPref(), "1");
    await page.reload();
    await open();
    await records();
    assert.match(await page.locator("#rec-history-heading").textContent(), /\(0\)/);

    await page.evaluate(({ profileKey, mixed }) => {
      localStorage.setItem(profileKey, JSON.stringify(mixed.profile));
    }, { profileKey, mixed: fixtures.mixed });
    await page.setViewportSize({ width: 320, height: 568 });
    await page.reload();
    await open();
    await records();
    const heading = page.locator("#rec-heading");
    const focused = () => heading.evaluate(el => el === document.activeElement);
    assert.ok(await focused(), "Opening graphical Records must focus its heading");
    assert.equal(await performanceHistory.textContent(), fixtures.mixed.historyNote);
    assert.match(await page.locator("#rec-performance-notes").textContent(), /Partial rows list known metric counts/);
    const cards = await performanceCard.evaluateAll(cards => cards.map(card => [
      card.querySelector("h4").textContent,
      ...Array.from(card.querySelectorAll("dd"), value => value.textContent === "—" ? "-" : value.textContent),
    ]));
    assert.deepEqual(cards, fixtures.mixed.nativeGroups);
    assert.ok(await performanceCard.evaluateAll(cards => cards.every(el => {
      const bounds = el.getBoundingClientRect();
      return bounds.left >= 0 && bounds.right <= innerWidth && el.scrollWidth <= el.clientWidth;
    })), "All groups must fit the narrow viewport");

    const firstCard = await performanceCard.first().elementHandle();
    await heading.scrollIntoViewIfNeeded();
    const scrollTop = () => page.evaluate(() => document.scrollingElement.scrollTop);
    const initialTop = await scrollTop();
    await page.keyboard.press("ArrowDown");
    await page.waitForFunction(top => document.scrollingElement.scrollTop > top, initialTop);
    assert.ok(await focused(), "Arrow scrolling must preserve heading focus");
    await page.clock.fastForward(500);
    assert.ok(await firstCard.evaluate(el => el === document.querySelector("#rec-performance-groups li")),
      "Unchanged snapshots must preserve the first card node");

    const touch = await context.newCDPSession(page);
    await touch.send("Emulation.setTouchEmulationEnabled", { enabled: true });
    const beforeSwipe = await scrollTop();
    await touch.send("Input.synthesizeScrollGesture", {
      x: 150, y: 410, yDistance: -250, gestureSourceType: "touch", preventFling: true,
    });
    await page.waitForFunction(top => document.scrollingElement.scrollTop > top, beforeSwipe);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
"""

STORAGE_LOGIC_TEST = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const app = fs.readFileSync("web/app.js", "utf8");
const profileKey = "payment_rush.profile.v1";
const prefKey = "payment_rush.save_enabled.v1";
const stored = new Map();
const elements = new Map();
function element() {
  return {
    dataset: {},
    addEventListener(event, callback) { this[event] = callback; },
    after() {},
    setAttribute() {},
  };
}
function byId(id) {
  if (!elements.has(id)) elements.set(id, element());
  return elements.get(id);
}
const faults = { access: false, quota: false, pref: false, clear: false, writes: 0 };
let now = 0;
const context = vm.createContext({
  URL,
  clearTimeout() {},
  performance: { now: () => now },
  document: { getElementById: byId, createElement: element, addEventListener() {} },
  window: {
    addEventListener() {},
    location: { href: "https://payment-rush.test/" },
    setTimeout: () => 1,
    get localStorage() {
      if (faults.access) throw new Error("access");
      return {
        getItem: key => stored.get(key) ?? null,
        setItem(key, value) {
          if (key === profileKey) {
            faults.writes++;
            if (faults.quota) throw new Error("quota");
          }
          if (key === prefKey && faults.pref) throw new Error("preference");
          stored.set(key, value);
        },
        removeItem(key) {
          if (faults.clear) throw new Error("deletion");
          stored.delete(key);
        },
      };
    },
  },
});
const run = code => vm.runInContext(code, context);
run(app);
run(`
  session = {
    state: "menu", profile_revision: 0, history: [],
    set_persistence() {},
    set_storage_status(status) { this.status = status; },
    export_profile(preserveHistory = false) { return JSON.stringify(this.history); },
    import_profile(raw, merge) {
      this.history = merge ? [...this.history, ...JSON.parse(raw)] : JSON.parse(raw);
      return true;
    },
    clear_profile() { this.history = []; this.profile_revision++; },
  };
  renderSnapshot = () => { syncBrowserPersistence(performance.now()); updateSaveUi(); };
  let toast;
  showToast = title => { toast = title; };
`);
stored.set(profileKey, JSON.stringify([1]));
faults.access = true;
run("renderSnapshot()");
assert.match(run("session.status"), /could not read save settings/i);
run("session.history.unshift(2); session.profile_revision++");
faults.access = false;
faults.quota = true;
run("saveRetryBtn.click()");
assert.match(run("session.status"), /unsaved/i);
for (now = 0; now < 10000; now += 100) run("renderSnapshot()");
assert.equal(faults.writes, 3);
run("session.history.unshift(3); session.profile_revision++; renderSnapshot()");
assert.equal(faults.writes, 3);
faults.quota = false;
run("saveRetryBtn.click()");
assert.deepEqual(JSON.parse(stored.get(profileKey)), [3, 2, 1]);

faults.pref = true;
run("saveToggleBtn.click(); session.history.unshift(4); session.profile_revision++; renderSnapshot()");
assert.match(run("session.status"), /pause could not be saved/i);
assert.equal(faults.writes, 4);
faults.pref = false;
run("saveRetryBtn.click()");
assert.equal(stored.get(prefKey), "0");
assert.equal(faults.writes, 4);

faults.clear = true;
run("clearHistoryBtn.click(); clearHistoryBtn.click()");
assert.match(run("toast"), /could not clear/i);
assert.equal(run("session.history.length"), 4);
assert.equal(JSON.parse(stored.get(profileKey)).length, 3);
faults.clear = false;
run("clearHistoryBtn.click(); clearHistoryBtn.click()");
assert.equal(run("session.history.length"), 0);
assert.equal(stored.has(profileKey), false);
assert.equal(stored.get(prefKey), "0");
"""


PACKAGED_DASHBOARD_TEST = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const data = JSON.parse(fs.readFileSync(0, "utf8"));
const origin = "https://payment-rush.test";
const runtime = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
const siteFiles = new Set(["/", "/app.js", "/style.css", "/cover.webp", "/cover.png", "/payment-rush.pyz"]);
const profileKey = "payment_rush.profile.v1";
const prefKey = "payment_rush.save_enabled.v1";

(async () => {
  const browser = await chromium.launch();
  try {
    const context = await browser.newContext({
      viewport: { width: 320, height: 480 }, hasTouch: true, reducedMotion: "reduce", serviceWorkers: "block",
    });
    await context.route("**/*", route => {
      const url = new URL(route.request().url());
      if (route.request().method() !== "GET") return route.abort();
      if (url.origin === origin && siteFiles.has(url.pathname)) {
        return route.fulfill({ path: path.join(data.web, url.pathname === "/" ? "index.html" : url.pathname.slice(1)) });
      }
      const file = data.runtimeFiles.find(name => url.href === runtime + name);
      if (file) {
        return route.fulfill({ path: path.join(data.runtime, file),
          headers: { "access-control-allow-origin": "*" },
          ...(file.endsWith(".wasm") ? { contentType: "application/wasm" } : {}) });
      }
      return route.abort();
    });
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(origin, { waitUntil: "domcontentloaded" });
    await page.evaluate(({ profileKey, prefKey, raw }) => {
      localStorage.setItem(profileKey, JSON.stringify(raw));
      localStorage.setItem(prefKey, "1");
    }, { profileKey, prefKey, raw: data.raw });

    const tap = selector => page.locator(selector).tap();
    const press = key => page.keyboard.press(key);
    const history = page.locator("#rec-performance-history");
    const cards = page.locator("#rec-performance-groups li");
    await tap("#online");
    await page.locator("#view-menu").waitFor({ timeout: 20000 });
    assert(await page.evaluate(() => pyodideInstance.runPython(
      "sys.modules['payment_rush.browser'].__file__.startswith('/tmp/payment-rush.pyz/')")));
    await tap("#menu-rec-btn");
    assert.equal(await history.textContent(), data.historyNote);
    assert.deepEqual(await cards.evaluateAll(nodes => nodes.map(card => [
      card.querySelector("h4").textContent,
      ...Array.from(card.querySelectorAll("dd"), value => value.textContent === "—" ? "-" : value.textContent),
    ])), data.nativeGroups);
    const easy = cards.filter({ hasText: "Arcade / Standard play / Easy" });
    assert.match(await easy.textContent(), /Avg\. availability \(1\/2 known\)/);
    assert(await cards.evaluateAll(nodes => nodes.every(el => {
      const bounds = el.getBoundingClientRect();
      return bounds.left >= 0 && bounds.right <= innerWidth && el.scrollWidth <= el.clientWidth;
    })), "Performance cards must fit the narrow viewport");

    await tap("#view-toggle");
    await page.addStyleTag({ content: "#output { font-size: 20px; }" });
    const pane = page.locator("#screen");
    const output = page.locator("#output");
    const next = page.locator('#actions [data-ascii-key="down"]');
    const previous = page.locator('#actions [data-ascii-key="up"]');
    const scrollPane = async () => {
      assert(await pane.evaluate(el => {
        el.scrollTop = el.scrollHeight;
        el.scrollLeft = el.scrollWidth;
        return el.scrollTop > 0 && el.scrollLeft > 0;
      }), "Enlarged ASCII text must make the pane scrollable");
    };
    const checkPage = async number => {
      const text = await output.textContent();
      assert.match(text, /PERSONAL PERFORMANCE/);
      assert.match(text, new RegExp("Page " + number + "/"));
      assert(text.includes(data.historyNote));
      assert.deepEqual(await pane.evaluate(el => [el.scrollTop, el.scrollLeft]), [0, 0]);
    };
    await scrollPane();
    await press("p");
    await checkPage(1);
    await next.focus();
    await scrollPane();
    await press("ArrowDown");
    await checkPage(2);
    assert(await next.evaluate(el => document.activeElement === el));
    await scrollPane();
    await previous.tap();
    await checkPage(1);
    assert(await previous.evaluate(el => document.activeElement === el));

    await tap("#view-toggle");
    await tap("#save-toggle");
    assert.equal(await page.locator("#save-toggle").textContent(), "Save Paused");
    const stored = () => page.evaluate(key => localStorage.getItem(key), profileKey);
    const before = await stored();
    await press("Escape");
    await tap("#menu-start-btn");
    await page.evaluate(() => {
      // Advance a real shift to its last tick to keep the regression short.
      pyodideInstance.globals.set("dashboard_session", session);
      pyodideInstance.runPython("dashboard_session.g.tick = dashboard_session.g.duration - 1");
      session.tick(0.1);
      renderSnapshot();
    });
    await page.locator("#view-results").waitFor();
    await tap('#view-results [data-key="enter"]');
    await tap("#menu-rec-btn");
    assert.equal(await history.textContent(), data.historyAfterShift);
    assert.equal(await stored(), before);
    await tap("#clear-history-btn");
    await tap("#clear-history-btn");
    assert.equal(await stored(), null);
    assert.equal(await cards.count(), 0);
    assert.equal(await history.textContent(), "0 summarized / 0 retained shifts (limit 50).");
    assert(await page.locator("#rec-performance-empty").isVisible());
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""


class BrowserStorageTests(unittest.TestCase):
    web = runtime = None

    def run_node(self, script, inputs=""):
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node.js is unavailable")
        return subprocess.run(
            [node, "-e", script], cwd=ROOT, input=inputs, capture_output=True, text=True, timeout=90,
        )

    def test_storage_logic_with_deterministic_clock(self):
        result = self.run_node(STORAGE_LOGIC_TEST)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_recovering_profile_keeps_completed_runs_and_latest_theme(self):
        previous = BrowserSession()
        finish_shift(previous, 420)
        current = BrowserSession()
        current.key("t")
        finish_shift(current, 123)
        current.set_storage_status("Changes are unsaved.")
        frame = json.loads(current.frame())
        self.assertEqual(frame["view"]["save_status"], "Changes are unsaved.")
        self.assertIn("Changes are unsaved.", "".join(frame["lines"]))
        self.assertTrue(current.import_profile(previous.export_profile(), merge_session=True))
        recovered = json.loads(current.export_profile())
        self.assertEqual([run["score"] for run in recovered["history"]], [123, 420])
        self.assertEqual(recovered["best"]["arcade:normal"], 420)
        self.assertEqual(recovered["stats"]["runs"], 2)
        self.assertEqual(recovered["theme"], current.theme)
        self.assertNotEqual(recovered["theme"], previous.theme)
        current.set_storage_status("Saved locally in this browser")
        self.assertEqual(json.loads(current.frame())["view"]["save_status"], current.storage_status)

    def test_compact_performance_from_local_history_and_after_clear(self):
        with TemporaryDirectory() as directory:
            self.assertTrue(save_profile({"history": mixed_history()}, directory))
            lines = native_performance(directory)
            self.assertLessEqual(len(lines), 25)
            self.assertTrue(all(len(line) <= 77 for line in lines))
            self.assertEqual(lines[1].strip(), "6 summarized / 7 retained shifts (limit 50).")
            report = "\n".join(lines)
            self.assertIn("Partial rows list known metric counts", report)
            self.assertIn("both endpoint scores", report)
            self.assertIn("+1,000,000,000", report)
            self.assertIn("654321", report)
            easy = next(line for line in lines if "Arcade / Standard play / Easy" in line)
            self.assertEqual(easy.strip().rsplit(maxsplit=6),
                             ["Arcade / Standard play / Easy", "2", "72.0%", "92.0%", "14", "B", "-"])
            self.assertIn("Known values: Acc 1  Avail 1  Combo 1  Grade 1  Score 1", report)
            (Path(directory) / "profile.json").unlink()
            empty = "\n".join(native_performance(directory))
            self.assertIn("0 summarized / 0 retained shifts (limit 50).", empty)
            self.assertIn("No Arcade or Career shifts in retained history.", empty)
            self.assertNotIn("Arcade / Standard play / Easy", empty)

    def test_performance_uses_endpoint_scores_and_preserves_large_values(self):
        run = mixed_history()[0]
        runs = [dict(run, score=10**360, best_combo=10**500),
                dict(run, score="invalid"), dict(run, score=1)]
        session = BrowserSession()
        session.key("l")
        session.key("p")
        self.assertTrue(session.import_profile(json.dumps({"history": runs})))
        frame = json.loads(session.frame())
        group = frame["view"]["performance"]["groups"][0]
        expected = {"Combo": str(10**500), "Score chg": f"{10**360 - 1:+,}"}
        self.assertEqual(group["best_combo"], expected["Combo"])
        self.assertEqual(group["score_change"], expected["Score chg"])
        chunks = {label: [] for label in expected}
        last_page = ui.performance_last_page(frame["view"]["performance"])
        self.assertGreater(last_page, 0)
        for page in range(last_page + 1):
            lines = [ui.plain(line) for line in json.loads(session.frame())["lines"]]
            self.assertLessEqual(len(lines), 25)
            self.assertIn(f"Page {page + 1}/{last_page + 1}", "\n".join(lines))
            for line in lines:
                self.assertLessEqual(len(line), 77)
                for label in expected:
                    prefix = f" * Arcade / Standard play / Normal {label}: "
                    if line.startswith(prefix):
                        chunks[label].append(line.removeprefix(prefix))
            session.key("down")
        self.assertEqual({label: "".join(parts) for label, parts in chunks.items()}, expected)
        for endpoints in (runs[:2], runs[1:]):
            self.assertTrue(session.import_profile(json.dumps({"history": endpoints})))
            group = json.loads(session.frame())["view"]["performance"]["groups"][0]
            self.assertIsNone(group["score_change"])

    def test_playwright_storage_failures_and_recovery(self):
        session = BrowserSession()
        menu = json.loads(session.frame())
        finish_shift(session, 42)
        results = json.loads(session.frame())
        session.key("enter")
        session.key("l")
        records = json.loads(session.frame())
        run = records["view"]["history"][0]
        performance = {}
        for scores in ((111,), (333, 222, 111), (444, 222, 111), ()):
            session.import_profile({"history": [dict(run, score=score) for score in scores]})
            performance[",".join(map(str, scores))] = json.loads(session.frame())["view"]["performance"]
        raw = {"history": mixed_history()}
        with TemporaryDirectory() as directory:
            self.assertTrue(save_profile(raw, directory))
            lines = native_performance(directory)
        self.assertTrue(session.import_profile(json.dumps(raw)))
        mixed = json.loads(session.export_profile())
        scores = ",".join(str(item["score"]) for item in mixed["history"])
        performance[scores] = json.loads(session.frame())["view"]["performance"]
        native_groups = [line.strip().rsplit(maxsplit=6) for line in lines if " / " in line and "%" in line]
        self.assertEqual(len(native_groups), 4)
        fixtures = {
            "menu": menu, "results": results, "records": records, "run": run, "performance": performance,
            "mixed": {"profile": mixed, "historyNote": lines[1].strip(), "nativeGroups": native_groups},
        }
        result = self.run_node(BROWSER_TEST, json.dumps(fixtures))
        if result.returncode == 77:
            self.skipTest("Playwright or Chromium is unavailable")
        if result.returncode == 78:
            self.skipTest("The sandbox prevents Chromium from starting its crash handler")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_zero_score_endpoints_and_partial_metrics_survive_saving(self):
        run = {"mode": "arcade", "difficulty": "normal"}
        for newest, oldest, delta in ((150, 0, "+150"), (0, 150, "-150"), (0, 0, "+0")):
            with self.subTest(newest=newest, oldest=oldest):
                raw = {"history": [
                    dict(run, score=newest, accuracy=0, availability=80, grade="D", best_combo=0),
                    dict(run, score=oldest, accuracy=True, availability=101, best_combo=-1),
                ]}
                session = BrowserSession()
                self.assertTrue(session.import_profile(json.dumps(raw)))
                session.key("l")
                group = json.loads(session.frame())["view"]["performance"]["groups"][0]
                self.assertEqual(group["score_change"], delta)
                self.assertEqual(group["accuracy"], "0.0%")
                self.assertEqual(group["availability"], "80.0%")
                self.assertEqual(group["best_grade"], "D")
                self.assertEqual(group["best_combo"], "0")
                self.assertEqual(group["metric_samples"], {
                    "accuracy": 1, "availability": 1, "best_combo": 1, "grade": 1, "score": 2,
                })
                exported = session.export_profile(preserve_history=True)
                self.assertTrue(session.import_profile(exported))
                self.assertEqual(json.loads(session.frame())["view"]["performance"]["groups"][0], group)
                with TemporaryDirectory() as directory:
                    self.assertTrue(save_profile(json.loads(exported), directory))
                    lines = native_performance(directory)
                row = next(line for line in lines if "Arcade / Standard play / Normal" in line)
                self.assertEqual(row.strip().rsplit(maxsplit=6),
                                 ["Arcade / Standard play / Normal", "2", "0.0%", "80.0%", "0", "D", delta])

    def test_terminal_keeps_metric_omissions_when_a_new_shift_displaces_old_history(self):
        run = {"mode": "arcade", "difficulty": "normal"}
        with TemporaryDirectory() as directory:
            self.assertTrue(save_profile({"history": [dict(run, score=i) for i in range(50)]}, directory))
            snapshot = load_performance_history(directory)
            history = load_profile(directory)["history"]
        new_shift = dict(history[0], score=150, grade="D", availability=80)
        current = [new_shift, *history[:-1]]
        recovered = retained_performance_history(current, snapshot)
        self.assertEqual(recovered, [new_shift, *snapshot[:-1]])
        self.assertNotIn("availability", recovered[1])
        self.assertEqual(retained_performance_history([], snapshot), [])
        self.assertEqual(retained_performance_history([new_shift], snapshot), [new_shift])

    def test_packaged_dashboard_matches_terminal_on_mobile(self):
        if self.web is None or self.runtime is None:
            self.skipTest("Supply --web-dir and --pyodide-dir for the offline packaged Chromium check")
        for name in RUNTIME_FILES:
            self.assertTrue((self.runtime / name).is_file(), f"Missing local Pyodide 0.27.7 asset {name}")
        self.assertTrue((self.web / "payment-rush.pyz").is_file(), "Build the web archive before running this test")
        history = mixed_history()
        history.append(dict(history[1], score=0))
        history.extend(dict(history[0], mode="career", stage=stage, difficulty=difficulty)
                       for difficulty in DIFFICULTIES for stage in range(1, 9))
        raw = {
            "history": history,
            "best": {f"career:{difficulty}:{stage}": 100
                     for difficulty in DIFFICULTIES for stage in range(1, 9)},
        }
        with TemporaryDirectory() as directory:
            self.assertTrue(save_profile(raw, directory))
            lines = native_performance(directory, pages=2)
        native_groups = [line.strip().rsplit(maxsplit=6) for line in lines if " / " in line and "%" in line]
        self.assertEqual(len(native_groups), 27)
        self.assertIn(["Arcade / Operations / Normal", "2", "92.0%", "96.0%", "14", "A", "+430"], native_groups)
        result = self.run_node(PACKAGED_DASHBOARD_TEST, json.dumps({
            "web": str(self.web.resolve()), "runtime": str(self.runtime.resolve()),
            "runtimeFiles": RUNTIME_FILES, "raw": raw, "historyNote": lines[1].strip(),
            "nativeGroups": native_groups,
            "historyAfterShift": "32 summarized / 33 retained shifts (limit 50).",
        }))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--web-dir", type=Path)
    parser.add_argument("--pyodide-dir", type=Path)
    options, unittest_args = parser.parse_known_args()
    if (options.web_dir is None) != (options.pyodide_dir is None):
        parser.error("--web-dir and --pyodide-dir must be supplied together")
    BrowserStorageTests.web = options.web_dir
    BrowserStorageTests.runtime = options.pyodide_dir
    unittest.main(argv=[__file__, *unittest_args])
