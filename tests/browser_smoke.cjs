/* Browser end-to-end smoke against the built site (requires Playwright + Chromium). */
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const { setTimeout: delay } = require("node:timers/promises");

(async () => {
  const url = "http://127.0.0.1:8765/";
  const server = spawn("python", ["-m","http.server","8765","--bind","127.0.0.1","--directory","dist/web"], {stdio:"ignore"});
  let browser;
  try {
    let ready = false;
    for (let i=0; i<30; i++) {
      if (await fetch(url).then(r=>r.ok).catch(()=>false)) { ready = true; break; }
      await delay(250);
    }
    assert(ready, "Static server failed to start");
    browser = await chromium.launch({headless:true});
    const page = await browser.newPage({viewport:{width:1280,height:960}});
    const pageErrors = [];
    page.on("pageerror",err=>pageErrors.push(err.message));
    await page.goto(url);
    const cover = page.locator("img.cover");
    await cover.waitFor({state:"visible"});
    await page.waitForFunction(()=>document.querySelector("img.cover").naturalWidth === 1672);
    assert.equal(await cover.evaluate(img=>img.naturalHeight),941);
    await page.getByRole("button",{name:"Play in Terminal"}).click();
    assert.equal(await cover.isVisible(),false);
    const command = await page.locator("#powershell").innerText();
    assert(command.includes("Get-FileHash"));
    assert(command.includes('-split "\\s+"'));
    assert(command.includes("finally"));
    await page.getByRole("button",{name:"Play Online"}).click();
    await page.waitForFunction(()=>document.querySelector("#status").textContent.startsWith("Online"),{},{timeout:120000});
    assert.equal(await cover.isVisible(),false);
    await page.getByRole("button",{name:"Sandbox",exact:true}).click();
    await page.getByRole("button",{name:"Start shift"}).click();
    assert((await page.locator("#output").innerText()).includes("INCOMING PAYMENTS"));
    await page.getByRole("button",{name:"Pause",exact:true}).click();
    assert((await page.locator("#output").innerText()).includes("PAUSED"));
    await page.getByRole("button",{name:"Resume",exact:true}).click();
    await page.getByRole("button",{name:"Shop",exact:true}).click();
    await page.getByRole("button",{name:"Return to shift",exact:true}).click();
    await page.getByRole("button",{name:"End shift",exact:true}).click();
    assert((await page.locator("#output").innerText()).includes("SCOREBOARD"));
    await page.getByRole("button",{name:"Main menu",exact:true}).click();
    assert((await page.locator("#output").innerText()).includes("SELECT MODE"));
    assert.equal(await page.evaluate(()=>localStorage.length + sessionStorage.length),0);
    await page.getByRole("button",{name:"Close game"}).click();
    assert.equal(await cover.isVisible(),true);
    await page.setViewportSize({width:390,height:844});
    assert.equal(await cover.isVisible(),true);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth <= window.innerWidth));
    assert.deepEqual(pageErrors,[]);
    console.log("Browser game, controls, terminal launcher and memory-only profile passed.");
  } finally {
    if (browser) await browser.close();
    if (server.exitCode === null) {
      server.kill();
      await once(server,"exit");
    }
  }
})().catch(err=>{console.error(err);process.exitCode=1;});
