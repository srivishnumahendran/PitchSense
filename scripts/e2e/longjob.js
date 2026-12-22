// One 8 s clip (~200 frames, > Caddy's 5 min write / 2 min idle timeouts) through the proxy.
// Records WebSocket opens/closes and whether the job finishes and a video plays.
const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const t0 = Date.now(); const el = () => ((Date.now() - t0) / 1000).toFixed(0) + 's';
  const b = await chromium.launch({ channel: 'chrome', headless: true });
  const p = await (await b.newContext()).newPage();
  const ws = [];
  p.on('websocket', (w) => { ws.push({ open: el() }); const i = ws.length - 1; w.on('close', () => { ws[i].close = el(); console.log('ws closed at', el()); }); });
  await p.goto(process.env.APP_URL, { waitUntil: 'domcontentloaded' });
  await p.getByRole('tab', { name: 'Processing' }).waitFor({ timeout: 60000 });
  const live = p.getByRole('button', { name: /^▶\s+Live$/ }); if (await live.count() && await live.isEnabled()) await live.click();
  await p.getByText('Upload a clip', { exact: true }).click().catch(() => {});
  await p.locator('input[type=file]').first().setInputFiles(path.join(__dirname, '..', 'clips', 'croatia_8s.mp4'));
  await p.getByText('croatia_8s.mp4').first().waitFor({ timeout: 30000 });
  await p.waitForTimeout(500);
  await p.getByRole('button', { name: /Process Video/ }).click();
  const start = Date.now(); let result = 'timeout';
  while (Date.now() - start < 40 * 60000) {
    const txt = await p.locator('body').innerText();
    if (txt.includes('Processing finished')) { result = 'finished'; break; }
    if (/Processing failed|Clip rejected|timed out|deadline/i.test(txt)) { result = 'failed: ' + txt.slice(0, 200); break; }
    await p.waitForTimeout(5000);
  }
  const jobS = ((Date.now() - start) / 1000).toFixed(0);
  let play = 'n/a';
  if (result === 'finished') {
    const v = p.locator('video >> visible=true').first(); await v.waitFor({ timeout: 60000 }); await v.scrollIntoViewIfNeeded();
    play = await v.evaluate(async (e) => { e.muted = true; if (e.readyState < 1) await new Promise((r) => e.addEventListener('loadedmetadata', r, { once: true })); await e.play(); const s = e.currentTime; await new Promise((r) => setTimeout(r, 2500)); return `${s.toFixed(2)}->${e.currentTime.toFixed(2)} of ${e.duration.toFixed(2)}s`; });
  }
  console.log(JSON.stringify({ result, job_wall_s: Number(jobS), websockets: ws, play }));
  await b.close();
  process.exit(result === 'finished' ? 0 : 1);
})();
