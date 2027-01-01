"""Offline browser accessibility regression using real BrowserSession frames."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

from payment_rush import ui
from payment_rush.browser import BrowserSession, make_game


ROOT = Path(__file__).resolve().parents[1]


def fill_queue(session):
    game = session.g
    game.queue.clear()
    game.next_arrival = 10000 if game.ruleset == "operations" else 11
    game.next_incident = 10000
    game.inject_payment("WEB", 1200, sla_ticks=120)
    short_deadline = game.inject_payment("API", 2500, urgent=True, sla_ticks=25)
    game.inject_payment("ATM", 5000, sla_ticks=120).state = "UNKNOWN"
    if game.ruleset == "operations":
        record = game.get_record(short_deadline.id)
        for index in range(20):
            record.add_event(game.tick, "received", detail=f"Fixture observation {index + 1}")


def replay_browser_calls(calls):
    def make_fixture_game(mode, diff, stage, seed, sandbox, day=None, ruleset="standard"):
        return make_game(mode, diff, stage, 42 if seed is None else seed, sandbox, day, ruleset)

    session = BrowserSession()
    methods = {
        "frame", "key", "tick", "open_payment", "close_payment", "start_demo",
        "set_audit_tab", "act_on_payment", "set_storage_status", "set_ascii_viewport",
    }
    result = None
    with patch("payment_rush.browser.make_game", make_fixture_game):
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
      viewport: { width: 640, height: 360 }, hasTouch: true,
      reducedMotion: "no-preference", serviceWorkers: "block",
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

    // At phone width, touch the queue and evidence shortcuts on a live Operations shift.
    await page.setViewportSize({ width: 320, height: 568 });
    await press("o");
    await press("Enter");
    const shortDeadline = loc("#queue-list .queue-item:nth-child(2)");
    const queueIds = await page.evaluate(() => latestFrame.view.queue.map(payment => payment.id));
    await shortDeadline.tap();
    const panel = loc("#payment-detail-panel");
    const inspectedId = await loc("#detail-id").innerText();
    assert.equal(await page.evaluate(() => latestFrame.view.detail.id), queueIds[1]);
    assert.match(await loc("#detail-amount").innerText(), /25\.00 CR/);
    assert.equal(await loc("#detail-status").innerText(), "Pending routing");

    const back = loc("#detail-back-btn");
    await back.focus();
    for (const [key, index] of [["ArrowUp", 0], ["ArrowUp", 0], ["ArrowDown", 1],
      ["ArrowDown", 2], ["ArrowDown", 2], ["ArrowUp", 1]]) {
      await press(key);
      assert.equal(await page.evaluate(() => latestFrame.view.detail.id), queueIds[index]);
      await checkFocus("#detail-back-btn");
    }

    for (const [label, heading] of [
      ["Parties", "#detail-parties"], ["Findings", "#detail-findings"], ["History", "#detail-history"],
    ]) {
      await panel.getByRole("button", { name: label, exact: true }).tap();
      await checkFocus(heading);
      assert(await loc(heading).evaluate(el => {
        const heading = el.getBoundingClientRect();
        const body = document.getElementById("detail-scroll-body").getBoundingClientRect();
        const hit = document.elementFromPoint(heading.x + heading.width / 2, heading.y + heading.height / 2);
        return heading.top >= Math.max(0, body.top - 1) &&
          heading.bottom <= Math.min(innerHeight, body.bottom + 1) && el.contains(hit);
      }), `Section heading clipped: ${label}`);
    }
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await panel.getByRole("button", { name: "History", exact: true }).focus();
    await press("Enter");
    await checkFocus("#detail-history");
    const evidence = loc("#detail-scroll-body");
    const scrollTop = () => evidence.evaluate(el => el.scrollTop);
    const atHistory = await scrollTop();
    await press("ArrowDown");
    assert.equal(await loc("#detail-id").innerText(), inspectedId);
    await checkFocus("#detail-history");
    await page.waitForFunction(top => document.getElementById("detail-scroll-body").scrollTop > top, atHistory);
    const afterDown = await scrollTop();
    await press("ArrowUp");
    assert.equal(await loc("#detail-id").innerText(), inspectedId);
    await checkFocus("#detail-history");
    await page.waitForFunction(top => document.getElementById("detail-scroll-body").scrollTop < top, afterDown);

    await page.evaluate(() => {
      for (let i = 0; i < 12; i++) session.tick(.2);
      renderSnapshot();
    });
    assert.equal(await loc("#detail-sla").innerText(), "! 1s");
    const route = loc("#btn-route-2");
    assert.equal(await route.getAttribute("aria-disabled"), "false");
    await route.scrollIntoViewIfNeeded();
    const anchorOffset = await evidence.evaluate(body => {
      window.historyAnchor = document.querySelectorAll("#detail-event-list li")[5];
      const offset = () => historyAnchor.getBoundingClientRect().top - body.getBoundingClientRect().top;
      body.scrollTop += offset() + 5;
      return offset();
    });
    assert(Math.abs(anchorOffset + 5) <= 1, "History did not overflow to the anchor");

    const paymentState = () => page.evaluate(() => {
      const { queue, flights, metrics, detail } = latestFrame.view;
      const { score, combo, health, missed, wrong } = metrics;
      return { queue: queue.map(payment => payment.id), flights, score, combo, health, missed, wrong,
        attempts: detail.attempts };
    });
    const cdp = await context.newCDPSession(page);
    const routeBox = await route.boundingBox();
    const touchPoint = { x: routeBox.x + routeBox.width / 2, y: routeBox.y + routeBox.height / 2 };
    const beforeExpiry = await paymentState();
    await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [touchPoint] });
    assert.equal(await route.getAttribute("data-pressed-payment-id"), String(queueIds[1]));
    await page.evaluate(() => {
      session.tick(.2);
      renderSnapshot();
    });
    assert.equal(await loc("#detail-id").innerText(), inspectedId);
    assert.match(await loc("#detail-status").innerText(), /Expired/);
    assert.match(await loc("#detail-event-list li").first().innerText(), /SLA expired/i);
    assert.equal(await route.getAttribute("aria-disabled"), "true");
    await checkFocus("#detail-history");
    assert(await evidence.evaluate((body, offset) => historyAnchor.isConnected &&
      Math.abs(historyAnchor.getBoundingClientRect().top - body.getBoundingClientRect().top - offset) <= 1,
    anchorOffset), "Expiry displaced the visible history event");
    const afterExpiry = await paymentState();
    assert.deepEqual(afterExpiry.queue, [queueIds[0], queueIds[2]]);
    assert.deepEqual(afterExpiry.flights, []);
    assert.equal(afterExpiry.missed, beforeExpiry.missed + 1);
    assert.equal(afterExpiry.health, beforeExpiry.health - 1);
    assert.equal(afterExpiry.wrong, beforeExpiry.wrong);
    await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    await page.waitForFunction(() => latestFrame.events.some(event => event.kind === "payment_changed"));
    assert.deepEqual(await paymentState(), afterExpiry, "Stale release changed game state");
    await back.focus();
    await press("ArrowDown");
    assert.equal(await loc("#detail-id").innerText(), inspectedId);
    await press("Escape");
    await page.waitForFunction(() => document.querySelector("#payment-detail-panel").hidden &&
      document.activeElement.matches("#queue-list .queue-item, #queue-heading"));

    // Start a fresh shift and expire a payment while the player is at the start of History.
    await page.setViewportSize({ width: 390, height: 844 });
    await press("q");
    await checkFocus("#res-title");
    await press("Escape");
    await checkFocus("#view-menu h1");
    await press("Enter");
    await shortDeadline.tap();
    const historyPayment = await page.evaluate(() => latestFrame.view.detail.id);
    await page.evaluate(() => {
      for (let i = 0; i < 12; i++) session.tick(.2);
      renderSnapshot();
    });
    assert.equal(await loc("#detail-sla").innerText(), "! 1s");
    await panel.getByRole("button", { name: "History", exact: true }).tap();
    await checkFocus("#detail-history");
    const firstEvent = loc("#detail-event-list li").first();
    const firstEventKey = await firstEvent.getAttribute("data-event-key");
    const initialHistoryOffset = await firstEvent.evaluate(row => {
      const body = document.getElementById("detail-scroll-body").getBoundingClientRect();
      const heading = document.getElementById("detail-history").getBoundingClientRect();
      const event = row.getBoundingClientRect();
      const top = Math.max(0, body.top);
      const bottom = Math.min(innerHeight, body.bottom);
      return heading.top >= top - 1 && heading.bottom <= bottom &&
        event.top > top && event.bottom <= bottom ? event.top - body.top : null;
    });
    assert(initialHistoryOffset > 0, "Expected to see the History heading above the first event");

    await page.evaluate(() => { session.tick(.2); renderSnapshot(); });
    assert.equal(await page.evaluate(() => latestFrame.view.detail.id), historyPayment);
    assert.match(await loc("#detail-status").innerText(), /Expired/);
    assert.match(await firstEvent.innerText(), /SLA expired/i);
    await checkFocus("#detail-history");
    const retained = loc(`#detail-event-list li[data-event-key="${firstEventKey}"]`);
    const retainedOffset = await retained.evaluate(row => row.getBoundingClientRect().top -
      document.getElementById("detail-scroll-body").getBoundingClientRect().top);
    assert(Math.abs(retainedOffset - initialHistoryOffset) <= 1, "Expiry displaced the first visible History event");

    await press("Escape");
    await press("a");
    await loc("#audit-tab-payments").tap();
    await loc(`#audit-payments-list [data-payment-id="${historyPayment}"]`).tap();
    const auditEvents = await page.evaluate(() => latestFrame.view.audit_detail.events.map(event => event.label));
    assert.match(auditEvents.at(-1), /SLA expired/i);
    assert.deepEqual(await loc("#audit-det-events li > span:last-child").allTextContents(), auditEvents);

    // Check painted pixels after reaching the desktop region through the tab order.
    await press("Escape");
    await press("a");
    await page.setViewportSize({ width: 1440, height: 900 });
    await loc("#queue-list .queue-item").first().focus();
    await press("Space");
    await checkFocus("#detail-back-btn");
    for (const name of ["findings", "parties", "history"]) {
      await press("Tab");
      await checkFocus(`#detail-evidence-nav [data-detail-section="detail-${name}"]`);
    }
    await press("Tab");
    await checkFocus("#detail-scroll-body");
    const screenshot = await evidence.screenshot({ scale: "css" });
    const visibleEdges = await evidence.evaluate(async (body, png) => {
      const image = new Image();
      image.src = `data:image/png;base64,${png}`;
      await image.decode();
      const canvas = document.createElement("canvas");
      canvas.width = image.width;
      canvas.height = image.height;
      const ctx = canvas.getContext("2d");
      ctx.drawImage(image, 0, 0);
      const ring = getComputedStyle(body).outlineColor.match(/\d+/g).map(Number);
      const isRing = (x, y) => ctx.getImageData(x, y, 1, 1).data.slice(0, 3)
        .every((value, channel) => value === ring[channel]);
      return [
        [1, 2, 3].some(y => isRing(Math.floor(image.width / 2), y)),
        [1, 2, 3].some(x => isRing(x, Math.floor(image.height / 2))),
      ];
    }, screenshot.toString("base64"));
    assert.deepEqual(visibleEdges, [true, true], "Expected a visible focus ring below the header and inside the panel edge");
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
            text=True, capture_output=True, timeout=120,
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
