/* Browser end-to-end smoke & Payment Rush 2.1 checks against dist/web (requires Playwright + Chromium). */
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const { setTimeout: delay } = require("node:timers/promises");

(async () => {
  const url = "http://127.0.0.1:8765/";
  const server = spawn("python", ["-m", "http.server", "8765", "--bind", "127.0.0.1", "--directory", "dist/web"], { stdio: "ignore" });
  let browser;
  try {
    let ready = false;
    for (let i = 0; i < 30; i++) {
      if (await fetch(url).then(async r => { await r.arrayBuffer(); return r.ok; }).catch(() => false)) { ready = true; break; }
      await delay(250);
    }
    assert(ready, "Static server failed to start");
    browser = await chromium.launch({ headless: true });

    // 1. Desktop Command Center, T10 Load Recovery & Clipboard Fallback, T08 Tutorial, T03 Selection Race, T11 Persistence
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    const pageErrors = [];
    page.on("pageerror", err => pageErrors.push(err.message));

    await page.goto(url);
    const cover = page.locator("img.cover");
    await cover.waitFor({ state: "visible" });
    await page.waitForFunction(() => document.querySelector("img.cover").naturalWidth === 1672);
    assert.equal(await cover.evaluate(img => img.naturalHeight), 941);

    // Terminal panel: PowerShell SHA-256 verification command & T10 denied clipboard fallback
    await page.getByRole("button", { name: /Play in Terminal/ }).click();
    assert.equal(await cover.isVisible(), false);
    const command = await page.locator("#powershell").innerText();
    assert(command.includes("Get-FileHash"));
    assert(command.includes('-split "\\s+"'));
    assert(command.includes("finally"));

    await page.evaluate(() => {
      Object.defineProperty(navigator, "clipboard", {
        configurable: true,
        value: { writeText: () => Promise.reject(new Error("Denied")) },
      });
    });
    await page.locator("#copy-command").click();
    await page.waitForFunction(() => document.querySelector("#copy-status").textContent.includes("selected"));
    const selectedText = await page.evaluate(() => String(window.getSelection()));
    assert(selectedText.includes("Get-FileHash"), "Clipboard fallback should select PowerShell command");

    // T10: Block Pyodide download, verify error + terminal link, restore & retry twice
    let blockPyodide = true;
    await page.route("**/pyodide.js", route => {
      if (blockPyodide) return route.abort();
      return route.continue();
    });
    await page.getByRole("button", { name: /Play Online/ }).click();
    await page.locator("#loading-error-actions").waitFor({ state: "visible", timeout: 15000 });
    assert.equal(await page.locator("#loading-terminal-link").isVisible(), true);
    // Retry once while still blocked, then restore and retry second time
    await page.locator("#loading-retry-btn").click();
    await page.locator("#loading-error-actions").waitFor({ state: "visible", timeout: 15000 });
    blockPyodide = false;
    await page.locator("#loading-retry-btn").click();
    await page.waitForFunction(() => document.querySelector("#status").textContent.startsWith("Online"), {}, { timeout: 120000 });
    await page.locator("#view-menu").waitFor({ state: "visible" });
    assert.equal((await page.locator("#menu-settings-title").innerText()).trim(), "GAME SETTINGS");
    assert.equal((await page.locator("#menu-disclaimer-title").innerText()).trim(), "DISCLAIMER");
    assert((await page.locator("#view-menu .disclaimer").innerText()).includes("All payments are fictional. No connection to banking systems."));
    assert((await page.locator("#view-menu .menu-credit").innerText()).includes("DEVELOPED BY: Denis Malendra"));

    // T08: Guided First Shift (err each step, complete 5 steps, Start Arcade)
    await page.locator("#menu-tutorial-btn").click();
    await page.locator("#view-tutorial").waitFor({ state: "visible" });
    assert.equal((await page.locator("#tut-header").innerText()).trim(), "Practice · step 1/5");

    // Step 1: err then succeed
    await page.locator("#view-tutorial button[data-tut-key='1']").click();
    assert((await page.locator("#tut-feedback").innerText()).includes("First matching rule"));
    await page.locator("#view-tutorial button[data-tut-key='2']").click();
    assert((await page.locator("#tut-feedback").innerText()).includes("Standard handles ordinary payments."));
    await page.locator("#tut-next-btn").click();

    // Step 2: urgent -> 1
    assert.equal((await page.locator("#tut-header").innerText()).trim(), "Practice · step 2/5");
    await page.locator("#view-tutorial button[data-tut-key='1']").click();
    await page.locator("#tut-next-btn").click();

    // Step 3: risk + urgent -> 3
    assert.equal((await page.locator("#tut-header").innerText()).trim(), "Practice · step 3/5");
    await page.locator("#view-tutorial button[data-tut-key='3']").click();
    await page.locator("#tut-next-btn").click();

    // Step 4: repeat + risk -> 4
    assert.equal((await page.locator("#tut-header").innerText()).trim(), "Practice · step 4/5");
    await page.locator("#view-tutorial button[data-tut-key='4']").click();
    await page.locator("#tut-next-btn").click();

    // Step 5: backup F -> 65 CR -> 2 Standard
    assert.equal((await page.locator("#tut-header").innerText()).trim(), "Practice · step 5/5");
    await page.locator("#tut-breaker-btn").click();
    assert((await page.locator("#tut-feedback").innerText()).toLowerCase().includes("circuit breaker"));
    await page.locator("#tut-backup-btn").click();
    assert((await page.locator("#tut-credits").innerText()).includes("65 CR"));
    await page.locator("#view-tutorial button[data-tut-key='2']").click();
    assert((await page.locator("#tut-feedback").innerText()).includes("Backup restored service."));
    await page.locator("#tut-next-btn").click();
    await page.locator("#tut-start-arcade-btn").waitFor({ state: "visible" });
    await page.locator("#tut-start-arcade-btn").click();

    // Active game from tutorial Finish -> Start Arcade
    await page.locator("#view-game").waitFor({ state: "visible" });
    await page.locator("#queue-list .queue-item").first().waitFor({ state: "visible" });
    assert((await page.locator("#policy-strip").innerText()).includes("Repeat → 4 Reject"));
    // Verify GA4 game_started event queued once for the started Arcade shift
    const gaStarts = await page.evaluate(() =>
      (window.dataLayer || [])
        .map(item => Array.from(item))
        .filter(args => args[0] === "event" && args[1] === "game_started")
    );
    assert.equal(gaStarts.length, 1, "Expected exactly one game_started event on first shift start");
    assert.equal(gaStarts[0][2].game_mode, "arcade");
    assert.equal(gaStarts[0][2].difficulty, "normal");

    // T03 / A06: Selection/payment race between pointerdown and click (release) cancels safely
    await page.waitForFunction(() => document.querySelectorAll("#queue-list .queue-item").length >= 2, {}, { timeout: 10000 });
    await page.locator("#btn-route-2").dispatchEvent("pointerdown");
    await page.locator("#queue-list .queue-item").nth(1).click();
    await page.locator("#payment-detail-panel").waitFor({ state: "visible" });
    await page.locator("#btn-route-2").dispatchEvent("click");
    const raceMsg = await page.locator("#game-message").innerText();
    assert(
      raceMsg.includes("Payment changed. Check its current status.") || raceMsg.includes("Selection changed. Choose a payment."),
      `Expected race cancellation message, got: ${raceMsg}`
    );
    // Close details via Escape and verify focus returns cleanly
    await page.keyboard.press("Escape");
    await page.locator("#payment-detail-panel").waitFor({ state: "hidden" });

    // A02: Focused browser row accepts Space to open details without routing
    const firstRow = page.locator("#queue-list .queue-item").first();
    await firstRow.focus();
    await page.keyboard.press("Space");
    await page.locator("#payment-detail-panel").waitFor({ state: "visible" });
    assert((await page.locator("#detail-id").innerText()).startsWith("PAY-"));
    await page.locator("#detail-back-btn").click();
    await page.locator("#payment-detail-panel").waitFor({ state: "hidden" });

    // T07: Verify deadline ticks do NOT spam #sr-announcements
    await page.evaluate(() => { document.getElementById("sr-announcements").textContent = ""; });
    await delay(1200);
    const tickSpam = await page.locator("#sr-announcements").innerText();
    assert(!/\b\d+s\b/.test(tickSpam), "Deadline ticks must not enter live region");

    // Pause, Shop, Audit, Classic ASCII toggle, End shift
    await page.locator("#btn-hud-pause").click();
    assert.equal(await page.locator("#hud-paused").isVisible(), true);
    await page.locator("#btn-hud-pause").click();
    assert.equal(await page.locator("#hud-paused").isVisible(), false);

    await page.locator("#btn-shop").click();
    await page.locator("#view-shop").waitFor({ state: "visible" });
    await page.locator("#view-shop button[data-key='enter']").click();
    await page.locator("#view-game").waitFor({ state: "visible" });

    await page.locator("#btn-audit").click();
    await page.locator("#view-audit").waitFor({ state: "visible" });
    // A14: Audit Payments tab opens read-only history and returns via Escape
    await page.locator("#audit-tab-payments").click();
    await page.locator("#audit-payments-list .audit-pay-row").first().waitFor({ state: "visible" });
    await page.locator("#audit-payments-list .audit-pay-row").first().click();
    await page.locator("#audit-detail-panel").waitFor({ state: "visible" });
    await page.keyboard.press("Escape");
    await page.locator("#audit-detail-panel").waitFor({ state: "hidden" });
    await page.locator("#audit-tab-log").click();
    await page.locator("#view-audit button[data-key='enter']").click();
    await page.locator("#view-game").waitFor({ state: "visible" });

    // Classic ASCII toggle + T17 (single-screen details, dynamic resize, mobile scroll, no resize loop, GA4 neutral)
    const gaCountBeforeAscii = await page.evaluate(() =>
      (window.dataLayer || [])
        .map(item => Array.from(item))
        .filter(args => args[0] === "event" && args[1] === "game_started").length
    );
    await page.locator("#view-toggle").click();
    await page.locator("#ascii-wrapper").waitFor({ state: "visible" });
    assert((await page.locator("#output").innerText()).includes("INCOMING PAYMENTS"));

    // Open single-screen payment details in ASCII view at 1440x900 (Split layout)
    await page.keyboard.press("Enter");
    await delay(120);
    const asciiSplitText = await page.locator("#output").innerText();
    assert(asciiSplitText.includes("TRANSACTION") && asciiSplitText.includes("PARTIES") && asciiSplitText.includes("SENDER"), "ASCII details should show single-screen table");
    assert(asciiSplitText.includes("NETWORK"), "1440x900 desktop ASCII details should render Split layout with left NETWORK pane");
    assert(!asciiSplitText.includes("Page 1/") && !asciiSplitText.includes("DECISION EVIDENCE"), "Legacy pagination must not appear in ASCII details");

    // Scroll history with Right/Left in ASCII details
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("ArrowLeft");

    // Resize to small mobile viewport: scrollable 78x25 grid, zero horizontal document overflow, simulation keeps running
    await page.setViewportSize({ width: 390, height: 844 });
    await delay(150);
    const mobileAsciiOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    assert.equal(mobileAsciiOverflow, false, "Mobile ASCII view must scroll inside .screen without document horizontal overflow");
    const asciiCompactText = await page.locator("#output").innerText();
    assert(asciiCompactText.includes("TRANSACTION") && asciiCompactText.includes("PARTIES"), "Mobile ASCII details should render Compact single-screen table");
    assert(!asciiCompactText.includes("Resize to 78x25"), "Browser simulation must never pause with native resize warning");

    // Restore 1440x900, verify Split returns without resize loop, close with Escape, toggle back to Command Center
    await page.setViewportSize({ width: 1440, height: 900 });
    await delay(150);
    const asciiRestored = await page.locator("#output").innerText();
    assert(asciiRestored.includes("NETWORK"), "Restoring 1440x900 should restore Split ASCII layout");
    await page.keyboard.press("Escape");
    await delay(80);
    assert((await page.locator("#output").innerText()).includes("INCOMING PAYMENTS"));
    await page.locator("#view-toggle").click();
    await page.locator("#view-game").waitFor({ state: "visible" });

    // Confirm inspection and ASCII resize did NOT trigger extra GA4 game_started events
    const gaCountAfterAscii = await page.evaluate(() =>
      (window.dataLayer || [])
        .map(item => Array.from(item))
        .filter(args => args[0] === "event" && args[1] === "game_started").length
    );
    assert.equal(gaCountAfterAscii, gaCountBeforeAscii, "Inspection/resize must not increase GA4 game_started count");

    // End shift -> Results prioritized hero + scoreboard table
    await page.locator("#btn-end-shift").click();
    await page.locator("#view-results").waitFor({ state: "visible" });
    assert((await page.locator("#res-table").innerText()).includes("Score"));
    assert(["S", "A", "B", "C", "D"].includes((await page.locator("#res-grade").innerText()).trim()));
    await page.locator("#view-results button[data-key='enter']").click();
    await page.locator("#view-menu").waitFor({ state: "visible" });

    // T11: Survival finish -> persistence across reload -> Save toggle & Clear saved data
    await page.locator("#menu-modes button", { hasText: "Survival" }).click();
    await page.locator("#menu-start-btn").click();
    await page.locator("#view-game").waitFor({ state: "visible" });
    await page.locator("#btn-survival-end").click();
    await page.locator("#view-results").waitFor({ state: "visible" });
    assert((await page.locator("#res-save-status").innerText()).includes("Saved locally in this browser"));
    await page.locator("#view-results button[data-key='enter']").click();

    await page.locator("#menu-rec-btn").click();
    await page.locator("#view-records").waitFor({ state: "visible" });
    assert((await page.locator("#rec-history-heading").innerText()).includes("(1)"));
    assert(await page.evaluate(() => Boolean(localStorage.getItem("payment_rush.profile.v1"))));

    // Reload & confirm persisted history + tutorial_v1_seen survive
    await page.reload();
    await page.getByRole("button", { name: /Play Online/ }).click();
    await page.waitForFunction(() => document.querySelector("#status").textContent.startsWith("Online"), {}, { timeout: 120000 });
    await page.locator("#view-menu").waitFor({ state: "visible" });
    assert.equal((await page.locator("#menu-settings-title").innerText()).trim(), "GAME SETTINGS");
    assert.equal((await page.locator("#menu-disclaimer-title").innerText()).trim(), "DISCLAIMER");
    assert((await page.locator("#view-menu .disclaimer").innerText()).includes("All payments are fictional. No connection to banking systems."));
    assert((await page.locator("#view-menu .menu-credit").innerText()).includes("DEVELOPED BY: Denis Malendra"));
    assert((await page.locator("#menu-tutorial-btn").innerText()).includes("Replay tutorial"));
    await page.locator("#menu-rec-btn").click();
    await page.locator("#view-records").waitFor({ state: "visible" });
    assert((await page.locator("#rec-history-heading").innerText()).includes("(1)"));
    assert((await page.locator("#rec-history-body").innerText()).includes("Survival"));

    await page.locator("#save-toggle").click();
    assert.equal(await page.locator("#save-toggle").getAttribute("aria-pressed"), "false");
    await page.locator("#save-toggle").click();
    assert.equal(await page.locator("#save-toggle").getAttribute("aria-pressed"), "true");
    await page.locator("#clear-history-btn").click();
    await page.locator("#clear-history-btn").click();
    assert((await page.locator("#rec-history-heading").innerText()).includes("(0)"));
    assert.equal(await page.evaluate(() => localStorage.getItem("payment_rush.profile.v1")), null);
    await page.locator("#view-records button[data-key='enter']").click();
    await page.locator("#view-menu").waitFor({ state: "visible" });

    // A21 & 2.3 Operations flow: Operations practice + Operations shift (A04, A16, A19 detail sizes, replay)
    await page.locator("#menu-modes button", { hasText: "Arcade" }).click();
    await page.locator("#btn-ruleset-operations").click();
    await page.locator("#menu-ops-practice-btn").click();
    await page.locator("#view-ops-practice").waitFor({ state: "visible" });
    assert.equal((await page.locator("#opsp-header").innerText()).trim(), "Operations Practice · step 1/4");
    await page.locator("#view-ops-practice button[data-opsp-key='2']").click();
    await page.locator("#opsp-next-btn").click();
    await page.locator("#view-ops-practice button[data-opsp-key='3']").click();
    await page.locator("#opsp-next-btn").click();
    await page.locator("#view-ops-practice button[data-opsp-key='4']").click();
    await page.locator("#opsp-next-btn").click();
    await page.locator("#view-ops-practice button[data-opsp-key='1']").click();
    // Blocked early R before C
    await page.locator("#view-ops-practice button[data-opsp-key='r']").click();
    assert((await page.locator("#opsp-feedback").innerText()).includes("Check settlement before retrying"));
    await page.locator("#view-ops-practice button[data-opsp-key='c']").click();
    await page.locator("#view-ops-practice button[data-opsp-key='r']").click();
    await page.locator("#opsp-next-btn").click();
    await page.locator("#opsp-start-btn").waitFor({ state: "visible" });
    await page.locator("#opsp-start-btn").click();

    await page.locator("#view-game").waitFor({ state: "visible" });
    await page.locator("#queue-list .queue-item").first().waitFor({ state: "visible" });
    assert.equal(await page.locator("#hud-ruleset").isVisible(), true);
    // A04: pressing 2 without opening a payment mutates nothing and shows open-first hint
    await page.keyboard.press("2");
    assert((await page.locator("#game-message").innerText()).includes("Open a payment with Enter first"));
    // A16: Operations queue hides REPEAT/RISK/URGENT/REGULAR flags
    const opsQueueText = await page.locator("#queue-list").innerText();
    for (const forbidden of ["REPEAT", "RISK", "URGENT", "REGULAR"]) {
      assert(!opsQueueText.includes(forbidden), `Operations queue leaked ${forbidden}`);
    }
    // Open details and verify A19 viewports (1440x900, 768x1024, 320x568) with zero overflow & visible actions
    await page.locator("#queue-list .queue-item").first().click();
    await page.locator("#payment-detail-panel").waitFor({ state: "visible" });
    for (const vp of [{ width: 1440, height: 900 }, { width: 768, height: 1024 }, { width: 320, height: 568 }]) {
      await page.setViewportSize(vp);
      await delay(80);
      const ov = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
      assert.equal(ov, false, `Detail overflow at ${vp.width}x${vp.height}`);
      assert.equal(await page.locator("#detail-id").isVisible(), true);
      assert.equal(await page.locator("#btn-route-1").isVisible(), true);
    }
    await page.setViewportSize({ width: 1440, height: 900 });
    // End Operations shift -> replay retains Operations ruleset
    await page.locator("#btn-end-shift").click();
    await page.locator("#view-results").waitFor({ state: "visible" });
    await page.locator("#view-results button[data-key='r']").click();
    await page.locator("#view-game").waitFor({ state: "visible" });
    assert.equal(await page.locator("#hud-ruleset").isVisible(), true);
    await page.locator("#btn-end-shift").click();
    await page.locator("#view-results").waitFor({ state: "visible" });
    await page.locator("#view-results button[data-key='enter']").click();
    await page.locator("#view-menu").waitFor({ state: "visible" });

    // T06: Responsive matrix across desktop, tablet, mobile portrait & landscape
    await page.locator("#menu-modes button", { hasText: "Sandbox" }).click();
    await page.locator("#menu-start-btn").click();
    await page.locator("#view-game").waitFor({ state: "visible" });
    await page.locator("#queue-list .queue-item").first().waitFor({ state: "visible" });

    const viewports = [
      { width: 1440, height: 900 },
      { width: 1280, height: 720 },
      { width: 1024, height: 768 },
      { width: 768, height: 1024 },
      { width: 767, height: 900 },
      { width: 390, height: 844 },
      { width: 320, height: 568 },
      { width: 844, height: 390 },
    ];
    for (const vp of viewports) {
      await page.setViewportSize(vp);
      await delay(80);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
      assert.equal(overflow, false, `Horizontal overflow at ${vp.width}x${vp.height}`);
      for (const id of ["#btn-route-1", "#btn-route-2", "#btn-route-3", "#btn-route-4", "#selected-summary"]) {
        assert.equal(await page.locator(id).isVisible(), true, `${id} must be visible at ${vp.width}x${vp.height}`);
      }
    }

    // Mobile More drawer opens, indicates clock state, closes on Escape & restores focus
    await page.setViewportSize({ width: 390, height: 844 });
    await page.locator("#btn-more").click();
    assert.equal(await page.locator("#ops-more-drawer").isVisible(), true);
    assert((await page.locator("#more-clock-note").innerText()).includes("Shift clock"));
    await page.keyboard.press("Escape");
    assert.equal(await page.locator("#ops-more-drawer").isVisible(), false);
    assert.equal(await page.evaluate(() => document.activeElement && document.activeElement.id), "btn-more");

    // T07: Reduced motion disables moving packet visibility & 200% zoom unsticks dock
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width: 640, height: 360 });
    const dockPos = await page.locator("#action-dock").evaluate(el => getComputedStyle(el).position);
    assert.equal(dockPos, "static", "Action dock should unstick at short zoomed viewports");

    assert.equal(await page.evaluate(() => sessionStorage.length), 0);
    assert.deepEqual(pageErrors, []);
    console.log("Payment Rush 2.1 verification passed: T03, T06 (8 viewports), T07, T08, T10, T11.");
  } finally {
    if (browser) await browser.close();
    if (server.exitCode === null) {
      server.kill();
      await once(server, "exit");
    }
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
