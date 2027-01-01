// Lays out pages in Chromium and prints each element's border box, for run_box_tests.py.
// Input (a JSON file named on the command line): [{html, width, height}]. Output: one JSON
// array per page of [tag, x, y, w, h] in pixels, in tree order, or null for an element
// without a box; then the page's scroll height. A case with `screenshot` (a path) also saves
// a PNG of the viewport there.
const { chromium } = require('playwright');
const fs = require('fs');
const { opener } = require('./chromium_pages.js');
(async () => {
  const cases = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 800, height: 600 } });
  const open = await opener(page);
  const out = [];
  for (const c of cases) {
    await open(c);
    out.push(await page.evaluate(() => {
      const rects = [...document.getElementsByTagName('*')].map(e => {
        if (e.getClientRects().length === 0) return [e.localName, null];
        const r = e.getBoundingClientRect();
        return [e.localName, r.left, r.top, r.width, r.height];
      });
      return { rects, height: document.documentElement.scrollHeight };
    }));
    // A screenshot of the viewport too, if the case names a file for it (pagecheck's --png).
    if (c.screenshot) await page.screenshot({ path: c.screenshot });
  }
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})();
