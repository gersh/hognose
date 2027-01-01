// Each element's border box and some computed values in Chromium, for run_devtools_tests.py.
// Input (a JSON file named on the command line, then how many pages to keep open at a time):
// [{html, width, height, images}], images by src, in base64. Output: one JSON array per page,
// in tree order, of {tag, rect: [x, y, w, h] or null, style: {...}}.
const { chromium } = require('playwright');
const fs = require('fs');
const { opener } = require('./chromium_pages.js');
const PROPS = ['display', 'float', 'margin-top', 'margin-right', 'margin-bottom', 'margin-left',
  'border-top-width', 'border-right-width', 'border-bottom-width', 'border-left-width',
  'padding-top', 'padding-right', 'padding-bottom', 'padding-left', 'font-size', 'color',
  'background-color', 'box-sizing', 'border-collapse'];
(async () => {
  const cases = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const browser = await chromium.launch();
  const out = new Array(cases.length);
  let next = 0;
  // One browser, and a page for each of a few cases at a time.
  const work = async () => {
    const context = await browser.newContext();
    const page = await context.newPage();
    const open = await opener(page);
    while (next < cases.length) {
      const k = next++;
      await open(cases[k]);
      out[k] = await page.evaluate(props => [...document.getElementsByTagName('*')].map(e => {
        const cs = getComputedStyle(e);
        const style = {};
        for (const p of props) style[p] = cs.getPropertyValue(p);
        let rect = null;
        if (e.getClientRects().length > 0) {
          const r = e.getBoundingClientRect();
          rect = [r.left, r.top, r.width, r.height];
        }
        return { tag: e.localName, rect, style };
      }), PROPS);
    }
  };
  await Promise.all(Array.from({ length: +process.argv[3] || 1 }, work));
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})();
