const assert = require("node:assert/strict");

module.exports = async function touchRouting(browser, url) {
  const page = await browser.newPage({ hasTouch: true, reducedMotion: "reduce" });
  try {
    await page.goto(url);
    await page.getByRole("button", { name: /Play Online/ }).tap();
    await page.locator("#view-menu").waitFor({ timeout: 120000 });
    const tap = selector => page.locator(selector).tap();
    const check = async () => {
      await page.waitForFunction(() => document.querySelector("#btn-check").getBoundingClientRect().bottom <= innerHeight + 1 && document.querySelector("#detail-back-btn").getBoundingClientRect().top >= -1, null, {timeout:3000});
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const issues = await page.evaluate(() => {
        const bad = [];
        if (document.documentElement.scrollWidth > innerWidth + 1) bad.push("overflow");
        for (const el of document.querySelectorAll("#detail-back-btn, #action-dock .route-btn, #btn-check, #btn-retry")) {
          const r = el.getBoundingClientRect();
          if (r.width < 44 || r.height < 44 || r.top < -1 || r.bottom > innerHeight + 1 ||
              r.left < -1 || r.right > innerWidth + 1) bad.push([el.id,r.x,r.y,r.width,r.height]);
        }
        const body = document.querySelector("#detail-scroll-body").getBoundingClientRect();
        const dock = document.querySelector("#action-dock").getBoundingClientRect();
        if (body.height < 64 || (body.right > dock.left && body.bottom > dock.top)) bad.push("covered evidence");
        const id = document.querySelector("#detail-action-id");
        if (!id.textContent.includes(document.querySelector("#detail-id").textContent) ||
            id.getBoundingClientRect().top < 0 || id.getBoundingClientRect().bottom > innerHeight) bad.push("identity");
        return bad;
      });
      assert.deepEqual(issues, [], JSON.stringify(page.viewportSize()) + " " + issues);
    };
    for (const mode of ["standard", "operations"]) {
      for (const [width, height] of [[320,568],[390,844],[768,1024],[844,390]]) {
        await page.setViewportSize({width, height});
        await tap("#btn-ruleset-" + mode);
        await tap("#menu-start-btn");
        const rows = page.locator("#queue-list .queue-item");
        if (width === 320) await rows.nth(2).waitFor({timeout:15000});
        const row = width === 320 ? rows.nth(2) : rows.first();
        await row.waitFor();
        const id = await row.getAttribute("data-payment-id");
        const origin = page.locator('#queue-list [data-payment-id="' + id + '"]');
        await origin.scrollIntoViewIfNeeded();
        const queue = page.locator("#queue-card");
        await origin.evaluate(row => row.addEventListener("pointerdown", () => {
          row.dataset.scrollAtTouch = document.querySelector("#queue-card").scrollTop;
        }, {once: true}));
        await origin.tap();
        await page.locator("#detail-id").waitFor();
        await check();
        if (width === 390) {
          await page.setViewportSize({width:844,height:390});
          await check();
          await page.setViewportSize({width,height});
          await check();
        }
        await tap("#detail-back-btn");
        await origin.waitFor();
        if (width === 320) {
          const scroll = Number(await origin.getAttribute("data-scroll-at-touch"));
          assert(scroll > 0, "Scrolled row must exercise queue restoration");
          const restored = await queue.evaluate(el => el.scrollTop);
          assert(Math.abs(restored - scroll) <= 1, "Queue scroll " + scroll + " -> " + restored);
        }
        assert.equal(await origin.getAttribute("aria-selected"), "true");
        await origin.tap();
        await check();
        const target = await page.locator("#detail-id").innerText();
        await tap("#btn-route-2");
        await page.waitForFunction(t => document.querySelector("#payment-detail-panel").hidden ||
          document.querySelector("#detail-id").textContent !== t ||
          document.querySelector("#btn-route-2").getAttribute("aria-disabled") === "true", target, {timeout:3000});
        await page.keyboard.press("q");
        await tap("#view-results button[data-key='enter']");
        await page.locator("#view-menu").waitFor();
        console.log("Touch routing passed", mode, width, height);
      }
    }
  } finally { await page.close(); }
};
