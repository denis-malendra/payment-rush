"""Concurrent incident indicators and recovery controls in both editions."""

import json
from pathlib import Path
import shutil
import subprocess
import unittest

from payment_rush import ui
from payment_rush.browser import BrowserSession
from payment_rush.engine import Game, Route


ROOT = Path(__file__).resolve().parents[1]
BOSS_INCIDENTS = ("gateway", "surge", "lag", "timeout", "liquidity")


def incident_session():
    session = BrowserSession()
    session.profile["career_unlocked"] = 8
    session.mode, session.stage = "career", 8
    session.start()
    game = session.g
    game.queue.clear()
    game.next_arrival = game.next_incident = 10000
    game.tick = 239
    game.advance(.1)
    game.start_event("liquidity", duration=60)
    game.liquidity = 20
    game.budget = 20
    game.inject_payment("API", 1000, sla_ticks=100)
    game.inject_payment("API", 1000, sla_ticks=1)
    game.advance(.1)
    return session


def compact(game):
    lines = ui.game_screen(game, False, "classic", False, rows=25, cols=78)
    assert len(lines) == 25 and all(len(line) < 78 for line in lines)
    return "\n".join(lines)


class IncidentRecoveryTests(unittest.TestCase):
    def test_stage_eight_costs_holds_and_confirmations(self):
        session = incident_session()
        game = session.g
        short_credit = json.loads(session.frame())["view"]
        self.assertCountEqual([inc["event"] for inc in short_credit["incidents"]], BOSS_INCIDENTS)
        terminal = compact(game)
        for label in ("Std down", "Surge", "Broker lag", "API timeout", "Liquidity"):
            self.assertIn(label, terminal)
        self.assertIn("Backup 35 CR (low CR)", terminal)
        self.assertIn("Liq 25CR low", terminal)
        self.assertIn("Breaker Free", terminal)
        self.assertIn("DLQ Free", terminal)
        options = short_credit["recovery_options"]
        self.assertFalse(options["failover"]["enabled"])
        self.assertFalse(options["rebalance"]["enabled"])
        self.assertTrue(options["breaker"]["enabled"])
        self.assertTrue(options["dlq"]["enabled"])
        self.assertIn("15 more", options["failover"]["reason"])
        self.assertIn("5 more", options["rebalance"]["reason"])
        self.assertFalse(game.failover())
        self.assertFalse(game.rebalance_liquidity())
        self.assertEqual(game.budget, 20)

        session.key("b")
        breaker = json.loads(session.frame())
        self.assertIn("breaker_tripped", [e["kind"] for e in breaker["events"]])
        self.assertIn("Std isolated", compact(game))
        self.assertIn("HELD", compact(game))
        self.assertTrue(breaker["view"]["shortest_other_sla_held"])
        self.assertTrue(breaker["view"]["queue"][0]["deadline_held"])
        game.advance(.2)
        self.assertEqual(breaker["view"]["queue"][0]["remaining_ticks"],
                         json.loads(session.frame())["view"]["queue"][0]["remaining_ticks"])

        game.budget = 65
        self.assertIn("Backup 35 CR", compact(game))
        self.assertIn("Liq 25CR", compact(game))
        self.assertTrue(json.loads(session.frame())["view"]["controls"]["can_failover"])
        session.key("f")
        backup = json.loads(session.frame())
        self.assertEqual(game.budget, 30)
        self.assertIn("failover_activated", [e["kind"] for e in backup["events"]])
        self.assertFalse(backup["view"]["queue"][0]["deadline_held"])
        self.assertIn("Std backup", compact(game))

        session.key("e")
        dlq = json.loads(session.frame())
        self.assertEqual(game.budget, 30)
        self.assertEqual(dlq["view"]["broker"]["dlq_count"], 0)
        self.assertIn("dlq_recovered", [e["kind"] for e in dlq["events"]])
        session.key("v")
        liquidity = json.loads(session.frame())
        self.assertEqual(game.budget, 5)
        self.assertEqual(liquidity["view"]["liquidity"]["value"], 100)
        self.assertIn("liquidity_rebalanced", [e["kind"] for e in liquidity["events"]])

    def test_incident_commander_free_backup_and_breaker_release(self):
        game = Game("career", stage=6)
        game.next_incident = game.next_arrival = 10000
        game.upgrades[2] = 1
        game.budget = 0
        game.start_event("database", duration=65)
        game.start_event("timeout", duration=60)
        game.inject_payment("API", 1000, risk=True, sla_ticks=100)
        self.assertIn("Review DB down", compact(game))
        self.assertIn("Backup Free", compact(game))
        self.assertTrue(game.trip_breaker())
        game.advance(3)
        self.assertEqual(game.lane_state(Route.REVIEW), "DOWN")
        self.assertIn("Buffered deadlines resumed", game.message)
        self.assertNotIn("HELD", compact(game))
        self.assertTrue(game.failover())
        self.assertEqual(game.budget, 0)
        self.assertEqual(game.lane_state(Route.REVIEW), "BACKUP")
        game.advance(2)
        self.assertIn("Resolved: Datastore outage", game.message)
        self.assertEqual([inc["event"] for inc in game.active_incidents()], ["timeout"])

    def test_operations_requires_inspection_and_check_before_retry(self):
        for state, event, detail_prompt in (
            ("UNKNOWN", "timeout", "Check status before retrying"),
            ("MISMATCH", "reconcile", "Reconcile ledger before retrying"),
        ):
            with self.subTest(state=state):
                session = BrowserSession()
                session.ruleset = "operations"
                session.start()
                game = session.g
                game.queue.clear()
                game.next_arrival = game.next_incident = 10000
                game.start_event(event, duration=80)
                tx = game.inject_payment("API", 1000, urgent=True, sla_ticks=150)
                tx.state = state
                tx.route_used = Route.INSTANT
                frame = json.loads(session.frame())
                row = frame["view"]["queue"][0]
                for flag in ("urgent", "risk", "duplicate"):
                    self.assertIsNone(row.get(flag))
                self.assertFalse(frame["view"]["controls"]["can_check"])
                self.assertFalse(frame["view"]["controls"]["can_retry"])
                self.assertIn("C before retry", compact(game))
                session.key("enter")
                frame = json.loads(session.frame())
                self.assertEqual(frame["view"]["detail"]["actions"], ["c"])
                self.assertIn("Check settlement before retrying", frame["view"]["control_reasons"]["retry"])
                self.assertTrue(any(detail_prompt in ui.plain(line) for line in frame["lines"]))
                session.key("r")
                self.assertEqual(tx.state, state)
                self.assertEqual(game.retries, 0)
                session.key("c")
                self.assertIn(tx.state, ("CHECK", "RECONCILE"))
                game.advance(3)
                self.assertEqual(tx.state, "RETRY")


# Route every request locally through Playwright. Feed the real view model to the
# browser renderer so the layout check requires neither Pyodide nor any service.
MOBILE_CHECK = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { spawnSync } = require("node:child_process");
let chromium;
try { ({ chromium } = require("playwright")); }
catch (err) {
  if (err.code !== "MODULE_NOT_FOUND") throw err;
  process.exit(77);
}
const executablePath = fs.existsSync(chromium.executablePath())
  ? chromium.executablePath()
  : spawnSync("which", ["chromium"], { encoding: "utf8" }).stdout.trim();
if (!executablePath) process.exit(77);
const frames = JSON.parse(fs.readFileSync(0, "utf8"));

(async () => {
  let browser;
  try { browser = await chromium.launch({ executablePath }); }
  catch (err) {
    if (/crashpad.*setsockopt: Operation not permitted/.test(err.message)) process.exit(78);
    throw err;
  }
  try {
    const ctx = await browser.newContext({ viewport: { width: 320, height: 568 },
      isMobile: true, hasTouch: true, serviceWorkers: "block" });
    await ctx.route("**/*", route => {
      const url = new URL(route.request().url());
      if (url.origin !== "https://payment-rush.test") return route.abort();
      if (url.pathname === "/") return route.fulfill({ path: "web/index.html" });
      if (["/app.js", "/style.css"].includes(url.pathname)) {
        return route.fulfill({ path: "web" + url.pathname });
      }
      return route.abort();
    });
    const page = await ctx.newPage();
    await page.goto("https://payment-rush.test/");
    const render = view => page.evaluate(view => {
      document.getElementById("online-panel").hidden = false;
      renderGameView(view);
    }, view);
    await render(frames.initial);
    const banner = page.locator("#incident-banner");
    assert.equal(await banner.locator(".incident-chip").count(), 5);
    assert(await banner.getByRole("button", { name: "F Backup · 35 CR · low CR" }).isDisabled());
    assert(await banner.getByRole("button", { name: "V Liquidity · 25 CR · low CR" }).isDisabled());
    assert(await banner.getByRole("button", { name: "E DLQ · Free" }).isEnabled());
    assert(await banner.getByRole("button", { name: "B Breaker · Free" }).isEnabled());
    const toggle = banner.getByRole("button", { name: "Incident details" });
    await toggle.tap();
    assert.match(await page.locator("#incident-expanded").innerText(), /Check UNKNOWN with C before retrying/);
    const openToggle = banner.getByRole("button", { name: "Hide details" });
    await openToggle.focus();
    await render(frames.held);
    assert.equal(await openToggle.evaluate(el => el === document.activeElement), true);
    assert.match(await banner.innerText(), /Std isolated/);
    assert.match(await page.locator("#queue-list").innerText(), /HELD/);
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
"""


class IncidentMobileTests(unittest.TestCase):
    def test_mobile_incident_controls_and_held_state(self):
        if not shutil.which("node"):
            self.skipTest("Node is unavailable")
        session = incident_session()
        initial = json.loads(session.frame())["view"]
        session.key("b")
        held = json.loads(session.frame())["view"]
        result = subprocess.run(
            ["node", "-e", MOBILE_CHECK], cwd=ROOT, text=True, capture_output=True,
            input=json.dumps({"initial": initial, "held": held}), timeout=30,
        )
        if result.returncode == 77:
            self.skipTest("Playwright or Chromium is unavailable")
        if result.returncode == 78:
            self.skipTest("The sandbox prevents Chromium from starting its crash handler")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
