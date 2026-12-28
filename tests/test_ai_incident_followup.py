"""Compact incident details and focus after live recovery actions."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

from payment_rush import ui
from payment_rush.browser import BrowserSession
from test_ai_incident_recovery import compact, incident_session


ROOT = Path(__file__).resolve().parents[1]


class IncidentFollowupTests(unittest.TestCase):
    def test_outside_queue_detail_keeps_all_incidents_and_held_deadline(self):
        session = incident_session()
        game = session.g
        # The record that expired remains inspectable while the breaker holds
        # a different payment in the queue.
        self.assertTrue(session.open_payment(game.dlq[0].payment.id))
        session.key("b")
        frame = json.loads(session.frame())
        self.assertTrue(frame["view"]["shortest_other_sla_held"])
        self.assertFalse(frame["view"]["detail"]["in_queue"])
        lines = [ui.plain(line) for line in frame["lines"]]
        self.assertEqual(len(lines), 25)
        self.assertTrue(all(ui.cell_width(line) < 78 for line in lines))
        screen = "\n".join(lines)
        self.assertIn("Outside queue", screen)
        self.assertIn("Other SLA HELD 10s", screen)
        for label in ("Std isolated", "Surge", "Broker lag", "API timeout", "Liquidity"):
            self.assertIn(label, lines[1])

    def test_idle_backup_is_distinct_from_free_and_paid_backup(self):
        for backup_tier, price in ((0, "35 CR"), (1, "Free")):
            with self.subTest(backup_tier=backup_tier):
                session = BrowserSession()
                session.start()
                game = session.g
                game.upgrades[2] = backup_tier
                self.assertIn("[F] Backup idle", compact(game))
                game.start_event("gateway")
                self.assertIn(f"[F] Backup {price}", compact(game))

    def test_clean_audit_and_outage_resolve_together(self):
        for names in (("audit", "gateway"), ("gateway", "audit")):
            with self.subTest(names=names):
                session = BrowserSession()
                session.start()
                game = session.g
                game.next_incident = game.next_arrival = 10000
                score, budget = game.score, game.budget
                for name in names:
                    game.start_event(name, duration=10)
                game.advance(1)
                screen = compact(game)
                self.assertIn("Clean audit! +200 pts, +50 CR", screen)
                self.assertIn("Resolved: Gateway outage", screen)
                self.assertEqual((game.score - score, game.budget - budget), (200, 50))
                frame = json.loads(session.frame())
                resolved = [event for event in frame["events"] if event["kind"] == "incident_resolved"]
                self.assertEqual([event["event"] for event in resolved], list(names))


def browser_frame(scenario, keys):
    if scenario == "boss":
        session = incident_session()
        session.g.budget = 60
    else:
        session = BrowserSession()
        session.start()
        game = session.g
        game.next_incident = game.next_arrival = 10000
        if scenario == "dlq":
            game.inject_payment("API", 1000, sla_ticks=1)
            game.advance(.1)
        elif scenario == "audit":
            game.start_event("gateway", duration=10)
            game.start_event("audit", duration=10)
            game.advance(1)
        else:
            raise ValueError(scenario)
    frame = session.frame()
    for key in keys:
        session.key(key)
        frame = session.frame()
    return frame


# Intercept all traffic. The small session adapter forwards actual UI inputs
# to Python over a fulfilled Playwright route without fetching Pyodide.
MOBILE_RECOVERY = r"""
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
  ? chromium.executablePath()
  : spawnSync("which", ["chromium"], { encoding: "utf8" }).stdout.trim();
if (!executablePath) process.exit(77);
const python = JSON.parse(fs.readFileSync(0, "utf8"));
const fixture = "import json, sys; sys.path.insert(0, 'tests'); "
  + "from test_ai_incident_followup import browser_frame; "
  + "print(browser_frame(*json.load(sys.stdin)))";

(async () => {
  const browser = await chromium.launch({ executablePath });
  try {
    const ctx = await browser.newContext({ viewport: { width: 320, height: 568 },
      isMobile: true, hasTouch: true, serviceWorkers: "block", reducedMotion: "reduce" });
    const origin = "https://payment-rush.test";
    await ctx.route("**/*", async route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) return route.abort();
      if (url.pathname === "/") return route.fulfill({ path: "web/index.html" });
      if (["/app.js", "/style.css"].includes(url.pathname)) {
        return route.fulfill({ path: "web" + url.pathname });
      }
      if (url.pathname === "/frame") {
        const result = spawnSync(python, ["-c", fixture], {
          input: route.request().postData(), encoding: "utf8", timeout: 5000,
        });
        return route.fulfill({ status: result.status === 0 ? 200 : 500,
          body: result.status === 0 ? result.stdout : result.stderr || String(result.error) });
      }
      return route.abort();
    });
    const page = await ctx.newPage();
    const start = async scenario => {
      await page.goto(origin);
      await page.evaluate(scenario => {
        const keys = [];
        const load = () => {
          const request = new XMLHttpRequest();
          request.open("POST", "/frame", false);
          request.send(JSON.stringify([scenario, keys]));
          if (request.status !== 200) throw new Error(request.responseText);
          return request.responseText;
        };
        let frame = load();
        session = {
          state: "game",
          key(key) { keys.push(key); frame = load(); },
          frame: () => frame,
          set_storage_status() {},
        };
        active = true;
        saveEnabled = false;
        profileLoaded = true;
        document.getElementById("online-panel").hidden = false;
        renderSnapshot();
      }, scenario);
    };
    const banner = page.locator("#incident-banner");
    const action = key => banner.locator(`[data-recovery-key="${key}"]`);
    const confirmation = page.locator("#game-message");
    const focused = () => page.evaluate(() => document.activeElement.textContent.trim());
    const engineView = () => page.evaluate(() => latestFrame.view);

    await start("boss");
    assert.equal(await banner.locator(".incident-chip").count(), 5);
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    const breakerTarget = await action("B").boundingBox();
    assert(breakerTarget && breakerTarget.height >= 44 && breakerTarget.width >= 44);
    await action("B").tap();
    assert.match(await confirmation.innerText(), /Circuit breaker opened/);
    assert.match(await page.locator("#queue-list").innerText(), /HELD/);
    assert.equal(await focused(), "Incident details");
    await action("F").press("Enter");
    assert.match(await confirmation.innerText(), /Backup activated.*35 CR/);
    assert.equal((await engineView()).metrics.budget, 25);
    assert.equal((await engineView()).queue[0].deadline_held, false);
    assert.equal(await focused(), "Incident details");
    await action("V").tap();
    assert.match(await confirmation.innerText(), /Liquidity rebalanced to 100%/);
    assert.equal((await engineView()).metrics.budget, 0);

    await start("dlq");
    await action("E").press("Enter");
    assert.match(await confirmation.innerText(), /Recovered #\d+ from DLQ/);
    assert.equal((await engineView()).broker.dlq_count, 0);
    assert(await banner.isHidden());
    assert.equal(await page.evaluate(() => document.activeElement.id), "btn-hud-pause");
    await page.keyboard.press("Enter");
    assert(await page.locator("#hud-paused").isVisible());

    await start("audit");
    assert.match(await confirmation.innerText(), /Clean audit.*Resolved: Gateway outage/);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""


class IncidentMobileFollowupTests(unittest.TestCase):
    def test_mobile_tap_and_keyboard_reach_engine_and_keep_focus(self):
        if not shutil.which("node"):
            self.skipTest("Node is unavailable")
        result = subprocess.run(
            ["node", "-e", MOBILE_RECOVERY], cwd=ROOT, text=True, capture_output=True,
            input=json.dumps(sys.executable), timeout=45,
        )
        if result.returncode == 77:
            self.skipTest("Playwright or Chromium is unavailable")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
