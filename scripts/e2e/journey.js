// End-to-end browser journey against the running container (http://localhost:8501).
// Usage: node journey.js <desktop|mobile|concurrency>
const { chromium, webkit, devices } = require('playwright');
const fs = require('fs');
const path = require('path');

const URL = process.env.APP_URL || 'http://localhost:8501';
const CLIPS = path.resolve(__dirname, '..', 'clips');
const OUT = process.env.E2E_OUT || path.resolve(__dirname, '..', 'e2e');
fs.mkdirSync(OUT, { recursive: true });
const results = [];
const t0 = Date.now();
function log(step, ok, detail = '') {
  const line = { step, ok, detail, t: ((Date.now() - t0) / 1000).toFixed(1) };
  results.push(line);
  console.log(`${ok ? 'PASS' : 'FAIL'} [${line.t}s] ${step}${detail ? ' — ' + detail : ''}`);
}
async function check(step, fn) {
  try { const d = await fn(); log(step, true, d || ''); return true; }
  catch (e) { log(step, false, String(e.message || e).split('\n')[0]); return false; }
}

async function openApp(page) {
  await page.goto(URL, { waitUntil: 'domcontentloaded' });
  await page.getByRole('tab', { name: 'Processing' }).waitFor({ timeout: 60000 });
  await page.waitForTimeout(1500);
}
async function switchMode(page, name) {
  const re = name === 'Demo' ? /^🎬\s+Demo$/ : /^▶\s+Live$/;
  const btn = page.getByRole('button', { name: re });
  if (await btn.isEnabled()) { await btn.click(); await page.waitForTimeout(2500); }
}
async function upload(page, file) {
  await page.getByText('Upload a clip', { exact: true }).click().catch(() => {});
  await page.locator('input[type=file]').first().setInputFiles(path.join(CLIPS, file));
  await page.getByText(file, { exact: false }).first().waitFor({ timeout: 30000 });
}
async function clickProcess(page) {
  const b = page.getByRole('button', { name: /Process Video/ });
  await b.waitFor(); await page.waitForTimeout(500); await b.click();
}
async function playFirstVideo(page) {
  const v = page.locator('video').first();
  await v.waitFor({ timeout: 60000 });
  await v.scrollIntoViewIfNeeded();
  const r = await v.evaluate(async (el) => {
    el.muted = true;
    if (el.readyState < 1) await new Promise((res, rej) => {
      el.addEventListener('loadedmetadata', res, { once: true });
      el.addEventListener('error', () => rej(new Error('media error ' + (el.error && el.error.code))), { once: true });
      setTimeout(() => rej(new Error('metadata timeout')), 20000);
    });
    await el.play();
    const start = el.currentTime;
    await new Promise((res) => setTimeout(res, 2500));
    return { start, now: el.currentTime, duration: el.duration, w: el.videoWidth, h: el.videoHeight };
  });
  if (!(r.now > r.start)) throw new Error('currentTime did not advance ' + JSON.stringify(r));
  return `currentTime ${r.start.toFixed(2)}→${r.now.toFixed(2)}s of ${r.duration.toFixed(2)}s, ${r.w}x${r.h}`;
}
async function download(page, nameRe, tag) {
  const btn = page.getByRole('button', { name: nameRe }).first();
  await btn.scrollIntoViewIfNeeded();
  const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 60000 }), btn.click()]);
  const dest = path.join(OUT, `${tag}_${dl.suggestedFilename()}`);
  await dl.saveAs(dest);
  return { dest, size: fs.statSync(dest).size };
}

async function desktop() {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  const ctx = await browser.newContext({ acceptDownloads: true, viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  const consoleErrors = [];
  page.on('pageerror', (e) => consoleErrors.push(String(e)));
  const cspViolations = []; const sockets = [];
  page.on('console', (m) => { if (/Content Security Policy|Refused to/i.test(m.text())) cspViolations.push(m.text().slice(0, 200)); });
  page.on('websocket', (ws) => sockets.push(ws.url()));
  await page.addInitScript(() => document.addEventListener('securitypolicyviolation', (e) => console.error('Refused to load (CSP) ' + e.violatedDirective + ' ' + e.blockedURI)));
  globalThis.__csp = cspViolations; globalThis.__ws = sockets;
  await check('desktop: app loads', async () => { await openApp(page); await page.screenshot({ path: `${OUT}/d01_home.png` }); });

  // Error state: random bytes with an .mp4 name must be rejected by content sniffing.
  await check('desktop: fake .mp4 rejected', async () => {
    await upload(page, 'fake_video.mp4');
    await clickProcess(page);
    await page.getByText(/Clip rejected/).waitFor({ timeout: 30000 });
    await page.screenshot({ path: `${OUT}/d02_rejected.png` });
    return (await page.getByText(/Clip rejected/).first().innerText()).slice(0, 140);
  });

  // Live journey on a real 3 s 1080p clip.
  let phases = new Set();
  const live = await check('desktop: live upload → processing → finished', async () => {
    await openApp(page);
    await upload(page, 'croatia_3s.mp4');
    await clickProcess(page);
    await page.getByRole('button', { name: /Cancel processing/ }).waitFor({ timeout: 60000 });
    const deadline = Date.now() + 20 * 60000;
    let shot = false;
    while (Date.now() < deadline) {
      const txt = await page.locator('body').innerText();
      for (const p of ['Analysis', 'Analyzing', 'Stabiliz', 'Encoding', 'Render']) if (txt.includes(p)) phases.add(p);
      if (!shot && /\d+ \/ 75/.test(txt)) { await page.screenshot({ path: `${OUT}/d03_progress.png` }); shot = true; }
      if (txt.includes('Processing finished')) break;
      if (/Processing failed|Clip rejected/.test(txt)) throw new Error('job failed: ' + txt.match(/(Processing failed|Clip rejected)[^\n]*/)[0]);
      await page.waitForTimeout(2000);
    }
    await page.getByText('Processing finished').waitFor({ timeout: 1000 });
    await page.screenshot({ path: `${OUT}/d04_finished.png` });
    return 'progress text seen: ' + [...phases].join(', ');
  });

  if (live) {
    await check('desktop: Match Centre shows Data Quality (Live result)', async () => {
      await page.getByRole('tab', { name: 'Match Centre' }).click();
      await page.getByText('Data Quality').first().waitFor({ timeout: 30000 });
      await page.getByText('Live result').first().waitFor({ timeout: 5000 });
      await page.screenshot({ path: `${OUT}/d05_match_centre.png`, fullPage: true });
    });
    await check('desktop: live output video plays', async () => {
      await page.getByRole('tab', { name: 'Outputs' }).click();
      return await playFirstVideo(page);
    });
    await check('desktop: download MP4', async () => {
      const r = await download(page, /Download .*\(MP4/, 'live');
      const head = fs.readFileSync(r.dest).subarray(4, 8).toString();
      if (head !== 'ftyp') throw new Error('not an MP4');
      return `${path.basename(r.dest)} ${r.size} B`;
    });
    await check('desktop: download tracking ZIP', async () => {
      const r = await download(page, /Download tracking data/, 'live');
      await page.screenshot({ path: `${OUT}/d06_outputs.png` });
      return `${path.basename(r.dest)} ${r.size} B`;
    });
  }

  // Cached demo journey.
  await check('desktop: demo loads with cached label', async () => {
    await openApp(page);
    await switchMode(page, 'Demo');
    const loadBtn = page.getByRole('button', { name: 'Load Demo' }).first();
    if (await loadBtn.isVisible().catch(() => false)) await loadBtn.click();
    await page.getByText(/CACHED DEMO/).first().waitFor({ timeout: 60000 });
    await page.getByText(/Cached demo · not live/).first().waitFor({ timeout: 10000 });
    await page.screenshot({ path: `${OUT}/d07_demo.png` });
  });
  await check('desktop: demo Match Centre labelled Cached demo', async () => {
    await page.getByRole('tab', { name: 'Match Centre' }).click();
    await page.getByText('Data Quality').first().waitFor({ timeout: 30000 });
    await page.getByText('Cached demo', { exact: false }).first().waitFor({ timeout: 5000 });
  });
  await check('desktop: demo video plays', async () => {
    await page.getByRole('tab', { name: 'Outputs' }).click();
    return await playFirstVideo(page);
  });
  await check('desktop: demo tracking ZIP download', async () => {
    const r = await download(page, /Download tracking data/, 'demo');
    return `${r.size} B`;
  });
  await check('desktop: no uncaught page errors', async () => {
    if (consoleErrors.length) throw new Error(consoleErrors.slice(0, 3).join(' | '));
  });
  await check('desktop: no CSP violations, WebSocket under base path', async () => {
    if (globalThis.__csp.length) throw new Error(globalThis.__csp.slice(0, 3).join(' | '));
    const bad = globalThis.__ws.filter((u) => !/\/_stcore\/stream/.test(u));
    if (!globalThis.__ws.length || bad.length) throw new Error('websockets: ' + JSON.stringify(globalThis.__ws));
    return 'ws=' + [...new Set(globalThis.__ws)].join(',');
  });
  await browser.close();
}

async function cancelAndBusy() {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  const a = await (await browser.newContext()).newPage();
  const b = await (await browser.newContext()).newPage();
  await openApp(a); await openApp(b);
  await upload(a, 'croatia_3s.mp4');
  await clickProcess(a);
  await check('concurrency: job A running', async () => {
    await a.getByRole('button', { name: /Cancel processing/ }).waitFor({ timeout: 60000 });
    await a.getByText(/[1-9]\d* \/ 75/).first().waitFor({ timeout: 120000 });
  });
  await check('concurrency: second session gets busy message', async () => {
    await upload(b, 'croatia_3s.mp4');
    await clickProcess(b);
    await b.getByText(/Another clip is being processed/).waitFor({ timeout: 30000 });
    await b.screenshot({ path: `${OUT}/c01_busy.png` });
  });
  await check('cancel: job A cancelled mid-run', async () => {
    await a.getByRole('button', { name: /Cancel processing/ }).click();
    await a.getByText(/Processing was cancelled/).waitFor({ timeout: 120000 });
    await a.screenshot({ path: `${OUT}/c02_cancelled.png` });
  });
  await browser.close();
}

async function mobile() {
  const browser = await webkit.launch({ headless: true });
  const ctx = await browser.newContext({ ...devices['iPhone 13'], acceptDownloads: true });
  const page = await ctx.newPage();
  await check('mobile: app loads', async () => { await openApp(page); await page.screenshot({ path: `${OUT}/m01_home.png` }); });
  await check('mobile: fake .mp4 rejected', async () => {
    await upload(page, 'fake_video.mp4');
    await clickProcess(page);
    await page.getByText(/Clip rejected/).waitFor({ timeout: 30000 });
    await page.screenshot({ path: `${OUT}/m02_rejected.png` });
  });
  await check('mobile: demo loads with cached label', async () => {
    await openApp(page);
    // On narrow screens the sidebar is collapsed; open it if the mode button is hidden.
    const expand = page.locator('[data-testid="stExpandSidebarButton"]').first();
    if (await expand.isVisible().catch(() => false)) { await expand.click(); await page.waitForTimeout(1000); }
    await switchMode(page, 'Demo');
    // Close the sidebar overlay again, as a phone user would.
    const collapse = page.locator('[data-testid="stSidebarCollapseButton"] button, [data-testid="stSidebarCollapseButton"]').first();
    if (await collapse.isVisible().catch(() => false)) { await collapse.click(); await page.waitForTimeout(800); }
    const loadBtn = page.getByRole('button', { name: 'Load Demo' }).first();
    if (await loadBtn.isVisible().catch(() => false)) await loadBtn.click();
    await page.getByText(/CACHED DEMO/).first().waitFor({ timeout: 60000 });
    await page.getByText(/Cached demo · not live/).first().waitFor({ timeout: 10000 });
    await page.screenshot({ path: `${OUT}/m03_demo.png` });
  });
  await check('mobile: Match Centre renders', async () => {
    await page.getByRole('tab', { name: 'Match Centre' }).click();
    await page.getByText('Data Quality').first().waitFor({ timeout: 30000 });
    await page.screenshot({ path: `${OUT}/m04_match.png`, fullPage: true });
  });
  await check('mobile: demo video plays', async () => {
    await page.getByRole('tab', { name: 'Outputs' }).click();
    const r = await playFirstVideo(page);
    await page.screenshot({ path: `${OUT}/m05_outputs.png` });
    return r;
  });
  await check('mobile: tracking ZIP download', async () => {
    const r = await download(page, /Download tracking data/, 'mobile');
    return `${r.size} B`;
  });
  await browser.close();
}

(async () => {
  const which = process.argv[2] || 'desktop';
  await ({ desktop, mobile, concurrency: cancelAndBusy })[which]();
  fs.writeFileSync(path.join(OUT, `results_${which}.json`), JSON.stringify(results, null, 2));
  process.exit(results.every((r) => r.ok) ? 0 : 1);
})();
