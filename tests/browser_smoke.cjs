/* Browser end-to-end smoke against the built site (requires Playwright + Chromium). */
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

    // 1. Desktop Command Center + Classic ASCII + Terminal Launcher smoke
    const page = await browser.newPage({ viewport: { width: 1280, height: 960 } });
    const pageErrors = [];
    page.on("pageerror", err => pageErrors.push(err.message));

    await page.goto(url);
    const cover = page.locator("img.cover");
    await cover.waitFor({ state: "visible" });
    await page.waitForFunction(() => document.querySelector("img.cover").naturalWidth === 1672);
    assert.equal(await cover.evaluate(img => img.naturalHeight), 941);

    // Terminal panel & PowerShell SHA-256 verification command
    await page.getByRole("button", { name: /Play in Terminal/ }).click();
    assert.equal(await cover.isVisible(), false);
    const command = await page.locator("#powershell").innerText();
    assert(command.includes("Get-FileHash"));
    assert(command.includes('-split "\\s+"'));
    assert(command.includes("finally"));

    // Open Payment Rush 2.0 Command Center
    await page.getByRole("button", { name: /Play Online/ }).click();
    await page.waitForFunction(() => document.querySelector("#status").textContent.startsWith("Online"), {}, { timeout: 120000 });
    assert.equal(await cover.isVisible(), false);
    await page.locator("#view-menu").waitFor({ state: "visible" });

    // Select Sandbox and start shift
    await page.locator("#menu-modes button", { hasText: "Sandbox" }).click();
    await page.locator("#menu-start-btn").click();
    await page.locator("#view-game").waitFor({ state: "visible" });
    await page.locator("#topology-svg").waitFor({ state: "visible" });
    await page.locator("#queue-body tr").first().waitFor({ state: "visible" });

    // Pause, verify paused badge, resume
    await page.locator("#btn-pause").click();
    assert.equal(await page.locator("#hud-paused").isVisible(), true);
    await page.locator("#btn-pause").click();
    assert.equal(await page.locator("#hud-paused").isVisible(), false);

    // Open Shop overlay and return
    await page.locator("#btn-shop").click();
    await page.locator("#view-shop").waitFor({ state: "visible" });
    await page.locator("#view-shop button[data-key='enter']").click();
    await page.locator("#view-game").waitFor({ state: "visible" });

    // Open Audit overlay and return
    await page.locator("#btn-audit").click();
    await page.locator("#view-audit").waitFor({ state: "visible" });
    await page.locator("#view-audit button[data-key='enter']").click();
    await page.locator("#view-game").waitFor({ state: "visible" });

    // Verify Classic ASCII View toggle works cleanly and returns to Command Center
    await page.locator("#view-toggle").click();
    await page.locator("#ascii-wrapper").waitFor({ state: "visible" });
    assert((await page.locator("#output").innerText()).includes("INCOMING PAYMENTS"));
    await page.locator("#view-toggle").click();
    await page.locator("#view-game").waitFor({ state: "visible" });

    // End shift and verify End-of-Shift Operational Report & Scoreboard Table
    await page.locator("#btn-end-shift").click();
    await page.locator("#view-results").waitFor({ state: "visible" });
    assert((await page.locator("#res-table").innerText()).includes("Score"));
    assert(["S", "A", "B", "C", "D"].includes((await page.locator("#res-grade").innerText()).trim()));

    // Return to main menu, verify zero browser storage persistence
    await page.locator("#view-results button[data-key='enter']").click();
    await page.locator("#view-menu").waitFor({ state: "visible" });
    assert.equal(await page.evaluate(() => localStorage.length + sessionStorage.length), 0);

    // 2. Mobile Gameplay smoke (390x844) — landing, menu, active gameplay, and results
    await page.locator("#back-home").click();
    assert.equal(await cover.isVisible(), true);
    await page.setViewportSize({ width: 390, height: 844 });
    assert.equal(await cover.isVisible(), true);
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "Mobile landing overflow");

    await page.getByRole("button", { name: /Play Online/ }).click();
    await page.locator("#view-menu").waitFor({ state: "visible" });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "Mobile menu overflow");

    await page.locator("#menu-modes button", { hasText: "Sandbox" }).click();
    await page.locator("#menu-start-btn").click();
    await page.locator("#view-game").waitFor({ state: "visible" });
    await page.locator("#queue-body tr").first().waitFor({ state: "visible" });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "Mobile gameplay overflow");

    // Tap a queue row & route button on mobile, then pause and end shift
    await page.locator("#queue-body tr").first().click();
    await page.locator(".route-btn.standard").click();
    await page.locator("#btn-pause").click();
    assert.equal(await page.locator("#hud-paused").isVisible(), true);
    await page.locator("#btn-end-shift").click();
    await page.locator("#view-results").waitFor({ state: "visible" });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "Mobile results overflow");

    // 3. Reduced motion smoke check
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.locator("#view-results button[data-key='enter']").click();
    await page.locator("#view-menu").waitFor({ state: "visible" });

    assert.equal(await page.evaluate(() => localStorage.length + sessionStorage.length), 0);
    assert.deepEqual(pageErrors, []);
    console.log("Payment Rush 2.0 desktop, mobile gameplay, reduced-motion, ASCII toggle, terminal launcher and memory-only profile passed.");
  } finally {
    if (browser) await browser.close();
    if (server.exitCode === null) {
      server.kill();
      await once(server, "exit");
    }
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
