"""Offline browser accessibility regression using real BrowserSession frames."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

from payment_rush import ui
from payment_rush.browser import BrowserSession


ROOT = Path(__file__).resolve().parents[1]


def fill_queue(session):
    game = session.g
    game.queue.clear()
    game.next_arrival = 11
    game.next_incident = 10000
    game.inject_payment("WEB", 1200, sla_ticks=120)
    game.inject_payment("API", 2500, urgent=True, sla_ticks=25)
    game.inject_payment("ATM", 5000, sla_ticks=120).state = "UNKNOWN"


def replay_browser_calls(calls):
    session = BrowserSession()
    methods = {
        "frame", "key", "tick", "open_payment", "close_payment", "start_demo",
        "set_audit_tab", "act_on_payment", "set_storage_status", "set_ascii_viewport",
    }
    result = None
    for method, args in calls:
        if method not in methods:
            raise ValueError(method)
        previous = session.state
        result = getattr(session, method)(*args)
        if previous == "menu" and session.state == "game":
            fill_queue(session)
    return {"state": session.state, "result": result}


BROWSER_TEST = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { spawnSync } = require("node:child_process");
let chromium;
try { ({ chromium } = require("playwright")); }
catch (error) {
  if (error.code !== "MODULE_NOT_FOUND") throw error;
  process.exit(77);
}
const executablePath = fs.existsSync(chromium.executablePath())
  ? chromium.executablePath() : spawnSync("which", ["chromium"], { encoding: "utf8" }).stdout.trim();
if (!executablePath) process.exit(77);
const python = JSON.parse(fs.readFileSync(0, "utf8"));
const replay = "import json, sys; sys.path.insert(0, 'tests'); "
  + "from test_ai_keyboard_motion import replay_browser_calls; "
  + "print(json.dumps(replay_browser_calls(json.load(sys.stdin))))";

(async () => {
  const browser = await chromium.launch({ executablePath });
  try {
    const context = await browser.newContext({
      viewport: { width: 640, height: 360 }, reducedMotion: "no-preference", serviceWorkers: "block",
      hasTouch: true,
    });
    const origin = "https://payment-rush.test";
    await context.route("**/*", async route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) return route.abort();
      if (url.pathname === "/") return route.fulfill({ path: "web/index.html" });
      if (["/app.js", "/style.css"].includes(url.pathname)) return route.fulfill({ path: "web" + url.pathname });
      if (url.pathname !== "/replay") return route.abort();
      const result = spawnSync(python, ["-c", replay], {
        input: route.request().postData(), encoding: "utf8", timeout: 5000,
      });
      return route.fulfill({
        status: result.status === 0 ? 200 : 500,
        body: result.status === 0 ? result.stdout : result.stderr || String(result.error),
      });
    });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(origin);
    await page.evaluate(() => {
      const calls = [];
      session = { state: "menu" };
      for (const method of ["frame", "key", "tick", "open_payment", "close_payment", "start_demo",
        "set_audit_tab", "act_on_payment", "set_storage_status", "set_ascii_viewport"]) {
        session[method] = (...args) => {
          calls.push([method, args]);
          const request = new XMLHttpRequest();
          request.open("POST", "/replay", false);
          request.send(JSON.stringify(calls));
          if (request.status !== 200) throw new Error(request.responseText);
          const response = JSON.parse(request.responseText);
          session.state = response.state;
          return response.result;
        };
      }
      saveEnabled = false;
      profileLoaded = true;
      active = true;
      document.getElementById("online-panel").hidden = false;
      document.getElementById("loading-text").focus();
      renderSnapshot();
    });
    const press = key => page.keyboard.press(key);
    const loc = selector => page.locator(selector);
    const checkFocus = async selector => {
      const focused = await loc(selector).evaluate(el => {
        const css = getComputedStyle(el);
        return [el === document.activeElement, css.outlineStyle, css.outlineWidth];
      });
      assert.deepEqual(focused, [true, "solid", "2px"], selector);
    };
    await checkFocus("#view-menu h1");
    await press("Tab");
    await checkFocus("#mode-card-arcade");
    for (const [key, view] of [
      ["h", "help"], ["a", "achievements"], ["l", "records"], ["g", "tutorial"], ["i", "ops-practice"],
    ]) {
      await press(key);
      await checkFocus(`#view-${view} h2 >> nth=0`);
      await press("Escape");
      await checkFocus("#mode-card-arcade");
    }
    await press("Tab");
    await press("Tab");
    await press("Tab");
    await checkFocus("#mode-card-demo");
    await press("Enter");
    await checkFocus("#demo-btn-pause");
    await press("Escape");
    await checkFocus("#mode-card-demo");

    await page.setViewportSize({ width: 320, height: 568 });
    const training = "#view-training";
    const action = key => loc(`#training-actions button[data-key="${key}"]`);
    const announcement = loc("#training-announcement[role=status][aria-atomic=true]");
    await loc("#menu-training-btn").focus();
    await press("Enter");
    await checkFocus("#training-title");
    assert.equal(await loc("#training-title").innerText(), "Training exercises");
    await press("2");
    await checkFocus("#training-title");
    assert.match(await loc("#training-announcement").textContent(), /Trip the breaker/);
    await press("f");
    assert.match(await loc("#training-feedback").innerText(), /Backup is out of sequence/);
    assert.match(await announcement.textContent(), /Backup is out of sequence.*Trip the breaker/);
    await action("b").focus();
    await press("Enter");
    await checkFocus('#training-actions button[data-key="b"]');
    assert.match(await loc("#training-prompt").innerText(), /Activate backup/);
    assert.match(await loc("#training-announcement[role=status][aria-atomic=true]").textContent(),
      /isolat.*Activate backup/i);
    const stable = await page.evaluate(() => {
      const status = document.getElementById("training-status");
      const firstLine = status.firstChild;
      const observer = new MutationObserver(() => {});
      observer.observe(status, { childList: true, characterData: true, subtree: true });
      session.tick(.1);
      renderSnapshot();
      const result = firstLine === status.firstChild && observer.takeRecords().length === 0;
      observer.disconnect();
      return result;
    });
    assert(stable, "idle refresh preserves training status nodes and text");
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await action("f").tap();
    assert.match(await loc("#training-announcement").textContent(), /Send the regular payment/);
    await action("2").tap();
    assert.match(await loc("#training-announcement").textContent(), /payment settled/);
    await action("x").tap();
    assert.match(await loc("#training-prompt").innerText(), /Trip the breaker/);
    await press("Escape");
    assert(await loc(training).isHidden());
    await checkFocus("#menu-training-btn");
    assert.equal(await announcement.textContent(), "");

    await loc("#view-toggle").click();
    assert(await loc("#ascii-wrapper").isVisible());
    await press("n");
    await press("2");
    assert.match(await loc("#output").innerText(), /GATEWAY OUTAGE/);
    await press("f");
    assert.match(await loc("#output").innerText(), /Backup is out of sequence/);
    assert.match(await announcement.textContent(), /Backup is out of sequence.*Trip the breaker/);
    await press("b");
    assert.match(await announcement.textContent(), /traffic isolated.*Activate backup/);
    assert(await announcement.evaluate(el => !el.closest('[hidden], [aria-hidden="true"]')));
    await press("Escape");
    assert.equal(await announcement.textContent(), "");
    await loc("#view-toggle").click();
    await page.setViewportSize({ width: 640, height: 360 });

    await press("1");
    await loc("#view-menu h1").focus();
    await press("Enter");
    await checkFocus("#hud-mode");

    // The effective CSS viewport of a 1280×720 window at 200% zoom.
    await press("Tab");
    await checkFocus("#btn-hud-pause");
    await press("Space");
    assert.match(await loc("#btn-hud-pause").ariaSnapshot(), /button "P Resume"/);
    await press("Space");
    for (let n = 0; n < 8; n++) {
      if (await loc("#network-toggle-btn").evaluate(el => el === document.activeElement)) break;
      await press("Tab");
    }
    await checkFocus("#network-toggle-btn");
    await press("Space");
    for (let n = 0; n < 8; n++) {
      if (await loc("#queue-list .queue-item").first().evaluate(el => el === document.activeElement)) break;
      await press("Tab");
      assert(await page.evaluate(() => Boolean(document.activeElement.closest("#view-game"))), "Tab missed the queue");
    }
    await checkFocus("#queue-list .queue-item:first-child");
    await press("ArrowDown");
    await checkFocus("#queue-list .queue-item:nth-child(2)");
    assert.match(await loc("#queue-list").ariaSnapshot(), /option .*Urgent.*! 3s.*\[selected\]/i);
    await press("Space");
    await checkFocus("#detail-back-btn");
    await press("Escape");
    await page.waitForFunction(() => document.activeElement.matches("#queue-list .queue-item:nth-child(2)"));
    await checkFocus("#queue-list .queue-item:nth-child(2)");
    await press("ArrowUp");
    await checkFocus("#queue-list .queue-item:first-child");

    const deadline = loc("#queue-list .queue-item:nth-child(2) .sla-sec");
    assert.equal(await deadline.innerText(), "! 3s");
    await page.evaluate(() => {
      window.announcements = [];
      const observer = new MutationObserver(() => announcements.push(srAnnouncer.textContent));
      observer.observe(srAnnouncer, { childList: true, subtree: true, characterData: true });
      for (let i = 0; i < 5; i++) session.tick(.2);
      renderSnapshot();
    });
    assert.equal(await deadline.innerText(), "! 2s");
    assert.match(await loc("#queue-list").ariaSnapshot(), /UNKNOWN/);
    await page.waitForTimeout(215);
    assert.deepEqual(await page.evaluate(() => announcements), []);

    // The motion preference changes while the same real engine flight is active.
    await press("2");
    await page.evaluate(() => { session.tick(.1); renderSnapshot(); });
    const dot = loc("#packet-layer .packet-dot:not(.inbound)");
    const inbound = loc("#packet-layer .packet-dot.inbound");
    assert(await dot.isVisible());
    assert(await inbound.first().isVisible());
    assert.match(await loc("#status-transit-body").innerText(), /STANDARD/);
    await page.emulateMedia({ reducedMotion: "reduce", forcedColors: "active" });
    assert(await dot.isHidden());
    await page.waitForFunction(() => !document.querySelector("#packet-layer .inbound"));
    assert.match(await loc("#status-transit-body").innerText(), /STANDARD/);
    assert.equal(await loc(".crt-backdrop").evaluate(el => getComputedStyle(el).display), "none");
    assert.equal(await loc(".loading-spinner").evaluate(el => getComputedStyle(el).animationName), "none");
    await page.emulateMedia({ reducedMotion: "no-preference", forcedColors: "none" });
    assert(await dot.isVisible());

    const routes = await page.locator(".route-actions button:visible").count();
    assert.equal(routes, 4);
    const contrast = await loc("#action-dock .route-btn").evaluateAll(buttons => {
      const luminance = color => {
        const rgb = color.match(/\d+(?:\.\d+)?/g).slice(0, 3).map(value => {
          const channel = Number(value) / 255;
          return channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4;
        });
        return .2126 * rgb[0] + .7152 * rgb[1] + .0722 * rgb[2];
      };
      return buttons.map(button => {
        const css = getComputedStyle(button);
        const colors = [luminance(css.color), luminance(css.backgroundColor)].sort((a, b) => b - a);
        return (colors[0] + .05) / (colors[1] + .05);
      });
    });
    assert(contrast.every(ratio => ratio >= 4.5), `Route label contrast: ${contrast}`);
    assert.equal(await loc("#action-dock").evaluate(el => getComputedStyle(el).position), "static");
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    // Tab to the dock like a keyboard user, including access to the More drawer.
    for (const selector of ["#btn-route-1", "#btn-route-2", "#btn-route-3", "#btn-route-4", "#btn-more"]) {
      for (let n = 0; n < 16; n++) {
        if (await loc(selector).evaluate(el => el === document.activeElement)) break;
        await press("Tab");
      }
      await checkFocus(selector);
      assert(await loc(selector).evaluate(el => {
        const box = el.getBoundingClientRect();
        const hit = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
        return box.x >= 0 && box.right <= innerWidth && el.contains(hit);
      }), `Clipped zoomed control: ${selector}`);
    }
    await press("Enter");
    await checkFocus("#btn-more-close");
    await press("u");
    await checkFocus("#view-shop h2");
    await press("Escape");
    await checkFocus("#btn-more");
    await press("a");
    await checkFocus("#view-audit h2");
    await press("Tab");
    await checkFocus("#audit-tab-log");
    await press("ArrowRight");
    await checkFocus("#audit-tab-payments");
    await press("Tab");
    await checkFocus("#audit-payments-list .audit-pay-row[aria-selected=true]");
    await press("Enter");
    await checkFocus("#audit-detail-back");
    await press("Escape");
    await checkFocus("#audit-payments-list .audit-pay-row[aria-selected=true]");
    await press("a");
    await checkFocus("#btn-more");
    await press("q");
    await checkFocus("#res-title");
    await press("Escape");
    await checkFocus("#view-menu h1");
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""


class KeyboardMotionTests(unittest.TestCase):
    def test_offline_browser_keyboard_and_motion(self):
        if not shutil.which("node"):
            self.skipTest("Node.js is unavailable")
        result = subprocess.run(
            ["node", "-e", BROWSER_TEST], cwd=ROOT, input=json.dumps(sys.executable),
            text=True, capture_output=True, timeout=45,
        )
        if result.returncode == 77:
            self.skipTest("Playwright or Chromium is unavailable")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_terminal_queue_status_and_deadline_without_color(self):
        session = BrowserSession()
        session.start()
        fill_queue(session)
        lines = ui.game_screen(session.g, False, "classic", False, rows=25, cols=78)
        frame = "\n".join(lines)
        self.assertNotIn("\x1b", frame)
        self.assertRegex(frame, r"(?m)^\s*>.*REGULAR")
        self.assertRegex(frame, r"URGENT.*!\s*3s")
        self.assertIn("UNKNOWN", frame)
