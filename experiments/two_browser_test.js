// Usage: start `python app.py` (QIMTEL_HOST=0.0.0.0), then
//   NODE_PATH=$(npm root -g) node experiments/two_browser_test.js http://<host-ip>:5000 <hops> <fidelity> <out-prefix>
// Two independent Chromium instances = two "laptops". Alice drives; Bob's page is wiretapped.
const { chromium } = require('playwright');
const fs = require('fs');
const [,, url, hops, fidelity, outPrefix] = process.argv;
(async () => {
  const alice = await chromium.launch();   // laptop 1
  const bobBrowser = await chromium.launch(); // laptop 2 (separate process, separate profile)
  const aCtx = await alice.newContext({ viewport: { width: 1200, height: 1000 } });
  const bCtx = await bobBrowser.newContext({ viewport: { width: 1200, height: 1000 } });
  const A = await aCtx.newPage(), B = await bCtx.newPage();
  const bobHttp = [], bobFrames = [];
  B.on('request', (r) => bobHttp.push(r.url()));
  const pending = [];
  B.on('response', (r) => { if (r.url().includes('/socket.io/') && r.request().method() === 'GET') pending.push(r.text().then((t) => bobFrames.push(t)).catch(() => {})); });
  B.on('websocket', (ws) => ws.on('framereceived', (f) => bobFrames.push(typeof f.payload === 'string' ? f.payload : '<binary>')));
  for (const p of [A, B]) p.on('pageerror', (e) => console.log('PAGE ERROR', e.message));
  await B.goto(url); await B.click('#boot'); await B.click('.role-card.bob');
  await A.goto(url); await A.click('#boot'); await A.click('.role-card.alice');
  await A.waitForSelector('.gitem');
  await A.fill('#hops', hops); await A.fill('#fidelity', fidelity);
  const t0 = Date.now();
  await A.click('#teleport-all');
  // wait until all 16 verification rows have Bob's corrected result
  await A.waitForFunction(() => {
    const rows = document.querySelectorAll('#verify-table tbody tr');
    return rows.length === 16 && [...rows].every((r) => r.children[3].innerText.includes('dB'));
  }, null, { timeout: 900000, polling: 1000 });
  const seconds = (Date.now() - t0) / 1000;
  const rows = await A.$$eval('#verify-table tbody tr', (trs) => trs.map((tr) => ({
    image: tr.children[0].innerText.replace('\n', ' '),
    no_correction: tr.children[2].innerText, corrected: tr.children[3].innerText, mitigated: tr.children[4].innerText })));
  const checks = await B.$$eval('#wire-checks li', (ls) => ls.map((l) => [l.className, l.innerText]));
  const wireTable = await B.$$eval('#wire-table tbody tr', (trs) => trs.map((tr) => [...tr.children].map((c) => c.innerText)));
  await A.screenshot({ path: `${outPrefix}_alice.png`, fullPage: true });
  await B.screenshot({ path: `${outPrefix}_bob.png`, fullPage: true });
  await Promise.all(pending);
  const allFrames = bobFrames.join('\n');
  const forbidden = ['phantom', 'cameraman', 'horse', 'retina', 'norm', '"image"', 'pixels', 'amplitude', 'alice_session', 'verification'];
  const out = {
    hops: +hops, fidelity: +fidelity, seconds, rows, checks, wireTable,
    bob_ws_frames: bobFrames.length, bob_ws_bytes: allFrames.length,
    forbidden_hits: forbidden.filter((w) => allFrames.includes(w)),
    float_numbers_in_frames: (allFrames.match(/\d+\.\d+/g) || []).filter((x) => true).length,
    bob_http_requests: [...new Set(bobHttp.map((u) => new URL(u).pathname))],
  };
  fs.writeFileSync(`${outPrefix}.json`, JSON.stringify(out, null, 1));
  console.log(JSON.stringify({ seconds, forbidden_hits: out.forbidden_hits, http: out.bob_http_requests, frames: out.bob_ws_frames, bytes: out.bob_ws_bytes }));
  await alice.close(); await bobBrowser.close();
})();
