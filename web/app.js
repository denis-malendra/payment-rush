"use strict";
const byId = id => document.getElementById(id);
const online = byId("online-panel"), terminal = byId("terminal-panel");
const screen = byId("screen"), output = byId("output"), actions = byId("actions");
const status = byId("status"), retry = byId("load-retry");
const runtime = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
const gameURL = new URL("payment-rush.pyz", window.location.href).href;
let session = null, loading = false, active = false, timer = null, last = 0, previousActions = "";
let requestedPanel = null;

const colors = {32:"#339b60",33:"#d2a645",90:"#879b9d",91:"#ff7772",92:"#66f1ac",93:"#ffcc66",94:"#8dafff",96:"#75e1e9",97:"#e5efee"};
function renderLine(line) {
  const frag = document.createDocumentFragment();
  const regex = /\x1b\[([0-9;]*)m/g;
  let color = null, index = 0, match;
  const append = value => {
    if (!value) return;
    if (!color) frag.append(document.createTextNode(value));
    else {
      const span = document.createElement("span");
      span.style.color = color;
      span.textContent = value;
      frag.append(span);
    }
  };
  while ((match = regex.exec(line))) {
    append(line.slice(index, match.index));
    color = colors[match[1]] || null;
    index = regex.lastIndex;
  }
  append(line.slice(index));
  return frag;
}
function render() {
  const frame = JSON.parse(session.frame());
  const frag = document.createDocumentFragment();
  frame.lines.forEach((line,i) => {
    if (i) frag.append(document.createTextNode("\n"));
    frag.append(renderLine(line));
  });
  output.replaceChildren(frag);
  const signature = JSON.stringify(frame.actions);
  if (signature !== previousActions) {
    previousActions = signature;
    actions.replaceChildren();
    frame.actions.forEach(([key,label,selected]) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = label;
      if (frame.state === "menu" && /^[1-6]$/.test(key)) btn.setAttribute("aria-pressed", String(selected));
      btn.addEventListener("click", () => { sendKey(key); });
      actions.append(btn);
    });
  }
}
function stop() {
  active = false;
  if (timer !== null) cancelAnimationFrame(timer);
  timer = null;
}
function fail(err) {
  stop();
  status.textContent = "Could not load or run the game. Please retry.";
  output.textContent = "Game unavailable. Check your internet connection and browser settings.";
  retry.hidden = false;
  console.error(err);
  if (session) { session.destroy(); session = null; }
  previousActions = ""; actions.replaceChildren();
}
function frame(now) {
  if (!active) return;
  if (document.hidden) last = now;
  else if (now - last >= 75) {
    const dt = Math.min((now-last)/1000, .25);
    last = now;
    try { session.tick(dt); render(); }
    catch (err) { fail(err); return; }
  }
  timer = requestAnimationFrame(frame);
}
function resume() {
  if (active || !session) return;
  active = true;
  last = performance.now();
  render();
  timer = requestAnimationFrame(frame);
}
function sendKey(key) {
  if (!active || !session) return;
  try { session.key(key); render(); }
  catch (err) { fail(err); }
}
async function loadRuntime() {
  if (!window.loadPyodide) {
    await new Promise((resolve,reject) => {
      const script = document.createElement("script");
      script.src = runtime + "pyodide.js";
      script.onload = resolve;
      script.onerror = () => { script.remove(); reject(new Error("Python runtime could not load")); };
      document.head.append(script);
    });
  }
  return window.loadPyodide({indexURL:runtime});
}
async function openOnline() {
  requestedPanel = "online";
  terminal.hidden = true;
  online.hidden = false;
  retry.hidden = true;
  if (session) { resume(); screen.focus(); return; }
  if (loading) return;
  loading = true;
  status.textContent = "Loading Python game engine…";
  try {
    const [pyodide,response] = await Promise.all([loadRuntime(), fetch(gameURL)]);
    if (!response.ok) throw new Error("Game package unavailable: " + response.status);
    const archive = new Uint8Array(await response.arrayBuffer());
    pyodide.FS.writeFile("/tmp/payment-rush.pyz",archive);
    session = pyodide.runPython("import sys\nsys.path.insert(0, '/tmp/payment-rush.pyz')\nfrom payment_rush.browser import BrowserSession\nBrowserSession()");
    status.textContent = "Online · In-memory session";
    if (requestedPanel === "online") { resume(); screen.focus(); }
  } catch (err) { fail(err); }
  finally { loading = false; }
}
function closeOnline() { requestedPanel = null; stop(); online.hidden = true; }
function openTerminal() {
  closeOnline();
  requestedPanel = "terminal";
  terminal.hidden = false;
  terminal.scrollIntoView({block:"start"});
}
byId("online").addEventListener("click",openOnline);
retry.addEventListener("click",openOnline);
byId("terminal").addEventListener("click",openTerminal);
byId("back-home").addEventListener("click",closeOnline);
document.addEventListener("visibilitychange",() => { last = performance.now(); });
document.addEventListener("keydown",event => {
  if (!active || event.ctrlKey || event.altKey || event.metaKey ||
      event.target.closest("input,textarea,select") || (event.target.closest("button,a") && ["Enter"," "].includes(event.key))) return;
  const mapped = {ArrowUp:"up",ArrowDown:"down",Enter:"enter",Escape:"escape"};
  const key = mapped[event.key] || event.key.toLowerCase();
  if (/^[1-6dwstjakhlpucfrqx? ]$/.test(key) || ["up","down","enter","escape"].includes(key)) {
    event.preventDefault();
    sendKey(key);
  }
});
const quotedURL = "'" + gameURL.replace(/'/g,"''") + "'";
const command = [
  '$dir = Join-Path ([System.IO.Path]::GetTempPath()) ("payment-rush-" + [guid]::NewGuid())',
  'New-Item -ItemType Directory -Path $dir -ErrorAction Stop | Out-Null',
  'try {',
  '  $game = Join-Path $dir "payment-rush.pyz"',
  '  Invoke-WebRequest -Uri ' + quotedURL + ' -OutFile $game -ErrorAction Stop',
  '  $checksum = Join-Path $dir "payment-rush.pyz.sha256"',
  '  Invoke-WebRequest -Uri ' + "'" + (gameURL + ".sha256").replace(/'/g,"''") + "'" + ' -OutFile $checksum -ErrorAction Stop',
  '  $expected = ((Get-Content -LiteralPath $checksum -Raw).Trim() -split "\\s+")[0]',
  '  if ($expected -notmatch "^[A-Fa-f0-9]{64}$" -or (Get-FileHash -LiteralPath $game -Algorithm SHA256).Hash -ne $expected) { throw "Game checksum mismatch" }',
  '  if (Get-Command py -ErrorAction SilentlyContinue) { py -3 $game }',
  '  elseif (Get-Command python -ErrorAction SilentlyContinue) { python $game }',
  '  else { Write-Error "Python 3.10+ is required. See GitHub Releases for native builds." }',
  '} finally { Remove-Item -LiteralPath $dir -Recurse -Force -ErrorAction SilentlyContinue }'
].join("\n");
byId("powershell").textContent = command;
byId("copy-command").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(command);
    byId("copy-status").textContent = "Copied.";
  } catch {
    byId("copy-status").textContent = "Select the command above and copy it manually.";
  }
});

// Deep links for the two play options. No automatic download occurs for terminal.
if (window.location.hash === "#online") openOnline();
else if (window.location.hash === "#terminal") openTerminal();
