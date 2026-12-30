"""Regressions for overlapping incidents and read-only debrief navigation."""

from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

from payment_rush import __main__ as cli, ui
from payment_rush.browser import BrowserSession
from payment_rush.engine import Game
from payment_rush.storage import fresh
from payment_rush.terminal import Terminal


ROOT = Path(__file__).resolve().parents[1]


def play_shift(session):
    while not session.g.over:
        session.g.auto_action()
        session.tick(.1)


def completed_session():
    session = BrowserSession()
    with patch("payment_rush.browser.make_game", autospec=True, return_value=Game(seed=42)):
        session.start()
    play_shift(session)
    return session


def replay_browser_calls(calls):
    session = completed_session()
    methods = {"frame", "key", "set_ascii_viewport", "set_storage_status"}
    result = None
    for method, args in calls:
        if method not in methods:
            raise ValueError(method)
        result = getattr(session, method)(*args)
    return {"state": session.state, "result": result}


class DebriefNavigationTests(unittest.TestCase):
    def test_boss_wave_extends_active_broker_lag(self):
        game = Game(seed=9, mode="career", stage=8)
        game.next_arrival = 10_000
        game.duration = 296
        while not game.over:
            game.advance(.1)

        trace = [(event["tick"], event["kind"], event.get("until_tick"))
                 for event in game.events if event.get("event") == "lag"]
        self.assertEqual(trace, [
            (210, "incident_cascaded", 250),
            (240, "incident_cascaded", 295),
            (295, "incident_resolved", None),
        ])
        rows, omitted = game.debrief()
        self.assertEqual(omitted, 0)
        self.assertEqual([row for row in rows if row[1].startswith("Broker lag")], [
            (210, "Broker lag started."),
            (240, "Broker lag extended."),
            (295, "Broker lag ended."),
        ])
        self.assertIn((240, "Gateway outage started."), rows)

    def test_seed_replay_reproduces_debrief_and_gameplay_totals(self):
        session = completed_session()
        original = session.g
        results = json.loads(session.frame())["view"]
        session.key("d")
        session.key("down")
        session.key("escape")
        session.key("r")
        self.assertEqual(session.g.seed, original.seed)
        play_shift(session)

        replay = session.g
        self.assertEqual(replay.debrief(), original.debrief())
        self.assertGreater(replay.debrief()[1], 0)
        self.assertEqual(replay.shift_report(), original.shift_report())
        replay_results = json.loads(session.frame())["view"]
        for name in ("table_rows", "incidents_total"):
            self.assertEqual(replay_results[name], results[name], name)

    def test_terminal_keeps_review_page_and_accepts_first_undersized_quit(self):
        full = os.terminal_size((78, 25))
        small = os.terminal_size((77, 25))
        game = completed_session().g
        frames = [
            (full, ["\r"]), (full, []), (full, ["d"]), (full, ["down"]),
            (small, ["up", "\x1b"]), (full, []), (small, ["q"]),
        ]
        terminal = Terminal()
        output = StringIO()
        screens = []
        timeline = iter(frames)
        size, keys = full, []
        draw = terminal.draw

        def next_frame():
            nonlocal size, keys
            size, keys = next(timeline)
            return 0

        def capture(lines):
            output.seek(0)
            output.truncate()
            draw(lines)
            screens.append(ui.plain(output.getvalue()))

        with (
            patch.object(cli, "Terminal", autospec=True, return_value=terminal),
            patch.object(Terminal, "__enter__", autospec=True, return_value=terminal),
            patch.object(Terminal, "__exit__", autospec=True) as exit_terminal,
            patch.object(terminal, "supports_unicode", autospec=True, return_value=False),
            patch("payment_rush.terminal.shutil", autospec=True) as terminal_os,
            patch("payment_rush.terminal.sys.stdout", output),
            patch.object(terminal, "_read_keys", autospec=True, side_effect=lambda: keys) as read_keys,
            patch.object(terminal, "draw", autospec=True, side_effect=capture),
            patch.object(cli, "load_profile", autospec=True, return_value=fresh()),
            patch.object(cli, "save_profile", autospec=True, return_value=True) as save,
            patch.object(cli, "make_game", autospec=True, return_value=game),
            patch.object(cli, "time", autospec=True) as clock,
        ):
            terminal_os.get_terminal_size.side_effect = lambda fallback: size
            clock.monotonic.side_effect = lambda: 0 if clock.monotonic.call_count == 1 else next_frame()
            self.assertEqual(cli.main(["--no-color"]), 0)

        save.assert_called_once()
        exit_terminal.assert_called_once_with(terminal, None, None, None)
        self.assertEqual(read_keys.call_count, len(frames))
        _, results, first, second, warning, restored = screens
        self.assertIn("[D] Debrief", results)
        self.assertIn("Page 1 of 5", first)
        self.assertIn("Page 2 of 5", second)
        self.assertIn("Current: 77x25. Q: quit", warning)
        self.assertEqual(restored.replace("\x1b[2J", "", 1), second)

    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_browser_keyboard_and_touch_at_compact_size(self):
        run = subprocess.run(
            ["node", "-e", BROWSER_TEST, sys.executable], cwd=ROOT,
            capture_output=True, text=True, timeout=60,
        )
        if run.returncode == 77:
            self.skipTest("Playwright or Chromium is unavailable")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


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
  ? chromium.executablePath() : spawnSync("which", ["chromium"], { encoding: "utf8" }).stdout?.trim();
if (!executablePath) process.exit(77);
const replay = "import json, sys; sys.path.insert(0, 'tests'); "
  + "from test_ai_debrief_navigation import replay_browser_calls; "
  + "print(json.dumps(replay_browser_calls(json.load(sys.stdin))))";

(async () => {
  const browser = await chromium.launch({ executablePath });
  try {
    const context = await browser.newContext({
      viewport: { width: 320, height: 568 }, hasTouch: true, reducedMotion: "reduce",
      serviceWorkers: "block",
    });
    const origin = "https://payment-rush.test";
    await context.route("**/*", route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) return route.abort();
      if (url.pathname === "/") return route.fulfill({ path: "web/index.html" });
      if (["/app.js", "/style.css"].includes(url.pathname)) {
        return route.fulfill({ path: "web" + url.pathname });
      }
      if (url.pathname !== "/replay" || route.request().method() !== "POST") return route.abort();
      const result = spawnSync(process.argv[1], ["-B", "-c", replay], {
        input: route.request().postData(), encoding: "utf8", timeout: 5000,
      });
      return route.fulfill({ status: result.status === 0 ? 200 : 500,
        body: result.status === 0 ? result.stdout : result.stderr || String(result.error) });
    });
    const page = await context.newPage();
    page.setDefaultTimeout(5000);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(origin);
    await page.evaluate(() => {
      const calls = [];
      session = { state: "results" };
      for (const method of ["frame", "key", "set_ascii_viewport", "set_storage_status"]) {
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
      renderSnapshot();
    });
    const loc = selector => page.locator(selector);
    const press = key => page.keyboard.press(key);
    const focused = el => el.evaluate(node => node === document.activeElement);

    for (const ascii of [false, true]) {
      if (ascii) await loc("#view-toggle").tap();
      const opener = loc(ascii ? '#actions [data-ascii-key="d"]' : "#res-debrief-btn");
      const next = loc(ascii ? '#actions [data-ascii-key="down"]' : "#debrief-next");
      const previous = loc(ascii ? '#actions [data-ascii-key="up"]' : "#debrief-prev");
      const back = loc(ascii ? '#actions [data-ascii-key="escape"]' : '#view-debrief [data-key="escape"]');
      const review = loc(ascii ? "#output" : "#view-debrief");
      assert(await opener.isVisible());
      await opener.focus();
      await press("Enter");
      assert.match(await review.innerText(), /Page 1 of 5/);
      assert.match(await review.innerText(), /45 earlier events omitted/);
      assert.equal(await previous.getAttribute("aria-disabled"), "true");
      await next.focus();
      await press("Enter");
      for (let i = 0; i < 3; i++) await press("ArrowDown");
      assert.match(await review.innerText(), /Page 5 of 5/);
      assert.equal(await next.getAttribute("aria-disabled"), "true");
      assert(await focused(next));
      await press("Enter");
      assert.match(await review.innerText(), /Page 5 of 5/);
      if (ascii) await loc("#screen").focus();
      await press("Escape");
      assert(await focused(opener));

      await opener.tap();
      assert.match(await review.innerText(), /Page 1 of 5/);
      await next.tap();
      assert.match(await review.innerText(), /Page 2 of 5/);
      await previous.tap();
      assert.match(await review.innerText(), /Page 1 of 5/);
      for (const control of [previous, next, back]) {
        assert((await control.boundingBox()).height >= 44, "compact touch target");
        assert.equal(await control.evaluate(el => getComputedStyle(el).transitionDuration), "0s");
      }
      assert(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));
      if (!ascii) assert.equal(await loc("#debrief-rows tr").count(), 16);
      await back.tap();
      assert(await focused(opener));
    }
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
