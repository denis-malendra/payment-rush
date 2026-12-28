"""Regression coverage for terminal incident inspection and browser recovery input."""

import json
from pathlib import Path
import shutil
import subprocess
import unittest

from payment_rush import ui
from payment_rush.browser import BrowserSession
from test_ai_incident_recovery import compact, incident_session


ROOT = Path(__file__).resolve().parents[1]


def payment_notice(ruleset, kind):
    session = BrowserSession()
    session.ruleset = ruleset
    session.start()
    game = session.g
    game.queue.clear()
    game.next_incident = game.next_arrival = 10000
    game.start_event("timeout" if kind == "unknown" else "reconcile", duration=100)
    game.inject_payment(
        "API", 1000, urgent=True, sla_ticks=150,
        force_timeout=kind == "unknown", force_mismatch=kind == "mismatch",
    )
    if ruleset == "operations":
        session.key("enter")
    session.key("1")
    session.frame()
    game.advance(3)
    return json.loads(session.frame())


# Load the real script and its registered handlers. Model native button activation
# through delegated click events, and flush the real live-region batching callback.
BROWSER_LOGIC = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const fixtures = JSON.parse(fs.readFileSync(0, "utf8"));
const elements = new Map();
const timers = new Map();
const documentHandlers = new Map();
let nextTimer = 0;
function element() {
  const attributes = new Map();
  return {
    classList: new Set(),
    dataset: {},
    addEventListener(name, handler) { this[name] = handler; },
    setAttribute(name, value) { attributes.set(name, value); },
    getAttribute(name) { return attributes.get(name); },
    querySelector() { return null; },
    after() {},
  };
}
function byId(id) {
  if (!elements.has(id)) elements.set(id, element());
  return elements.get(id);
}
const context = vm.createContext({
  URL,
  clearTimeout: id => timers.delete(id),
  performance: { now: () => 0 },
  document: { getElementById: byId, createElement: element,
    addEventListener: (name, handler) => documentHandlers.set(name, handler) },
  window: { location: { href: "https://payment-rush.test/" }, addEventListener() {},
    setTimeout: handler => { timers.set(++nextTimer, handler); return nextTimer; } },
});
const run = code => vm.runInContext(code, context);
run(fs.readFileSync("web/app.js", "utf8"));
run('active = true; const dispatched = []; sendKey = key => dispatched.push(key);');
const drawer = byId("ops-more-drawer");
drawer.classList.remove = drawer.classList.delete.bind(drawer.classList);
const more = byId("btn-more");
const backup = byId("btn-failover");
backup.dataset.key = "f";
backup.closest = selector => ["button", "button,a", "button[data-key]"].includes(selector)
  ? backup : selector === "#ops-more-drawer" ? drawer : null;
more.click();
backup.setAttribute("aria-disabled", "true");
const activate = detail => byId("console").click({ target: backup, detail });
activate(1); // Pointer or touch
assert.equal(more.getAttribute("aria-expanded"), "true");
documentHandlers.get("keydown")({
  key: "Enter", target: backup, preventDefault() { assert.fail("Native button activation was swallowed"); },
});
activate(0); // Native keyboard-generated click
documentHandlers.get("keyup")({ key: "Enter" });
assert.equal(more.getAttribute("aria-expanded"), "true");
assert.deepEqual(Array.from(run("dispatched")), []);
backup.setAttribute("aria-disabled", "false");
activate(1);
assert.equal(more.getAttribute("aria-expanded"), "false");
assert.deepEqual(Array.from(run("dispatched")), ["f"]);

for (const [index, { frame, kind }] of fixtures.entries()) {
  const event = frame.events.find(ev => ev.kind === kind);
  assert(event, `No confirmed ${kind} event`);
  context.frame = frame;
  context.event = event;
  context.runId = index + 1;
  run("handleEngineEvents(runId, [event], frame.view)");
  const ops = frame.view.ruleset === "operations";
  const payment = frame.view.queue.find(tx => tx.id === event.payment_id);
  const id = ops ? payment.display_id : "#" + event.reference;
  const feedback = run("lastEventFeedback.text");
  assert(feedback.startsWith(id + " "));
  const status = kind === "unknown" ? "status UNKNOWN" : "ledger MISMATCH";
  const action = kind === "unknown" ? "check" : "reconcile";
  const step = ops ? "open" : "select";
  assert(feedback.includes(`${status} — ${step} the payment and press C to ${action} before retrying.`));
  for (const [timer, callback] of timers) {
    timers.delete(timer);
    callback();
  }
  assert.equal(byId("sr-announcements").textContent, feedback);
}
"""


class IncidentInspectionTests(unittest.TestCase):
    def test_stage_eight_audit_keeps_impacts_after_latest_notice_changes(self):
        session = incident_session()
        game = session.g
        self.assertIn("[A] Audit / incidents", compact(game))
        session.key("enter")
        detail_lines = [ui.plain(line) for line in json.loads(session.frame())["lines"]]
        detail_controls = " ".join(detail_lines[-3:])
        self.assertIn("[A] Impacts", detail_controls)
        self.assertIn("[Q] End", detail_controls)
        session.key("a")
        before = " ".join(ui.plain(line).strip() for line in json.loads(session.frame())["lines"])
        self.assertIn("[B] Breaker Free - Isolate STANDARD; holds buffered deadlines.", before)
        session.key("a")
        session.key("b")
        game.notify("Unrelated latest notice.")
        self.assertIn("Unrelated latest notice.", compact(game))
        self.assertIn("HELD", compact(game))

        session.key("a")
        frame = json.loads(session.frame())
        self.assertEqual(frame["state"], "audit")
        tick = game.tick
        session.tick(1)
        self.assertEqual(game.tick, tick)
        self.assertTrue(frame["view"]["queue"][0]["deadline_held"])
        self.assertLessEqual(len(frame["lines"]), 25)
        self.assertTrue(all(ui.cell_width(line) < 78 for line in frame["lines"]))
        screen = " ".join(ui.plain(line).strip() for line in frame["lines"])
        for impact in (
            "Standard gateway outage (6s) - Breaker open. Buffered payment deadlines are held.",
            "Traffic surge (6s) - Peak traffic! More arrivals than usual.",
            "Broker lag (6s) - Consumer lag: broker backlog slows standard processing.",
            "API timeout (6s) - API acknowledgements lost. Check UNKNOWN with C before retrying.",
            "Liquidity (6s) - Settlement liquidity constrained; V rebalances capacity.",
            "[B] Breaker SLA held - Breaker isolating STANDARD; buffered deadlines held.",
            "[F] Backup 35 CR (low CR) - Needs 35 CR (15 more).",
            "[E] DLQ Free - Recover the oldest of 1 failed payments.",
            "[V] Liquidity 25 CR (low CR) - Needs 25 CR (5 more).",
            "Return to shift",
        ):
            self.assertIn(impact, screen)

    def test_browser_notice_announcements_and_drawer_activation(self):
        if not shutil.which("node"):
            self.skipTest("Node.js is unavailable")
        fixtures = [
            {"frame": payment_notice(ruleset, kind), "kind": kind}
            for ruleset in ("standard", "operations") for kind in ("unknown", "mismatch")
        ]
        result = subprocess.run(
            ["node", "-e", BROWSER_LOGIC], cwd=ROOT, input=json.dumps(fixtures),
            text=True, capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
