// Loads a page in Playwright's Chromium and hands out what the browser received, for
// tools/pagecheck.py's `through_chromium`. One JSON request per line on stdin, one JSON answer
// per line on stdout:
//
//   {"open": URL}  loads the page, scripts on, and answers with its document as served
//   {"get": URL}   answers with a part of it: as the page received it, else asked for now
//
// An answer is {url, status, type, body} (body in base64), or {error}. Chromium says what it is
// (HeadlessChrome) to every site; nothing here hides that or answers a site's checks.
const { chromium } = require('playwright');
const readline = require('readline');

const SETTLE = 8000; // ms a page has after its load event, for what it goes on to load

(async () => {
  const proxy = process.env.HTTPS_PROXY || process.env.https_proxy;
  const browser = await chromium.launch(proxy ? { proxy: { server: proxy } } : {});
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const page = await context.newPage();
  let got = new Map(), documents = [];
  page.on('response', (r) => {
    got.set(r.url(), r);
    const q = r.request();
    if (q.isNavigationRequest() && q.frame() === page.mainFrame() && (r.status() < 300 || r.status() >= 400)) documents.push(r);
  });
  const answer = async (r) => ({
    url: r.url(), status: r.status(), type: r.headers()['content-type'] || '',
    body: (await r.body()).toString('base64'),
  });
  const bodies = new Map(); // read while the page is open: a later navigation drops them
  for await (const line of readline.createInterface({ input: process.stdin })) {
    let out;
    try {
      const q = JSON.parse(line);
      if (q.open) {
        got = new Map(); documents = []; bodies.clear();
        await page.goto(q.open, { timeout: 60000, waitUntil: 'load' }).catch((e) => { if (!documents.length) throw e; });
        await page.waitForTimeout(SETTLE);
        for (const [u, r] of got) {
          try { bodies.set(u, await answer(r)); } catch (e) { /* a redirect, or dropped */ }
        }
        if (q.shot) await page.screenshot({ path: q.shot, timeout: 20000 }).catch(() => {});
        const r = documents[documents.length - 1];
        out = bodies.get(r.url()) || await answer(r);
      } else {
        out = bodies.get(q.get) || await answer(await context.request.get(q.get, { timeout: 30000 }));
      }
    } catch (e) {
      out = { error: String(e.message || e).split('\n')[0] };
    }
    process.stdout.write(JSON.stringify(out) + '\n');
  }
  await browser.close();
})();
