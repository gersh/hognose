// Each element's border box and some computed values in Chromium, for run_devtools_tests.py.
// Input (a JSON file named on the command line): [{html, width, height, images}], images
// by src, in base64. Output: one JSON
// array per page, in tree order, of {tag, rect: [x, y, w, h] or null, style: {...}}.
const { chromium } = require('playwright');
const fs = require('fs');
const PROPS = ['display', 'float', 'margin-top', 'margin-right', 'margin-bottom', 'margin-left',
  'border-top-width', 'border-right-width', 'border-bottom-width', 'border-left-width',
  'padding-top', 'padding-right', 'padding-bottom', 'padding-left', 'font-size', 'color',
  'background-color', 'box-sizing', 'border-collapse'];
(async () => {
  const cases = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const browser = await chromium.launch();
  const page = await browser.newPage();
  let current = null;
  await page.route('http://devtools.test/**', route => {
    const path = decodeURIComponent(new URL(route.request().url()).pathname.slice(1));
    if (path === 'page.html') return route.fulfill({ contentType: 'text/html; charset=utf-8', body: current.html });
    const data = (current.images || {})[path];
    if (data === undefined) return route.fulfill({ status: 404, body: '' });
    // SVG is drawn only when served as SVG.
    const svg = /\.svg$/i.test(path) ? { contentType: 'image/svg+xml' } : {};
    return route.fulfill({ ...svg, body: Buffer.from(data, 'base64') });
  });
  const out = [];
  for (const c of cases) {
    current = c;
    await page.setViewportSize({ width: c.width, height: c.height });
    await page.goto('http://devtools.test/page.html', { waitUntil: 'load' });
    out.push(await page.evaluate(props => [...document.getElementsByTagName('*')].map(e => {
      const cs = getComputedStyle(e);
      const style = {};
      for (const p of props) style[p] = cs.getPropertyValue(p);
      let rect = null;
      if (e.getClientRects().length > 0) {
        const r = e.getBoundingClientRect();
        rect = [r.left, r.top, r.width, r.height];
      }
      return { tag: e.localName, rect, style };
    }), PROPS));
  }
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})();
