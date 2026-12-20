// For run_hit_tests.py: loads pages in Chromium and prints, for each point given, the number (in
// tree order among elements) of document.elementFromPoint's answer. Input (a JSON file named
// on the command line): [{html, width, height, points: [[x, y], ...]}].
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const cases = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const out = [];
  for (const c of cases) {
    await page.setViewportSize({ width: c.width, height: c.height });
    await page.setContent(c.html, { waitUntil: 'load' });
    out.push(await page.evaluate(points => {
      const all = [...document.getElementsByTagName('*')];
      return points.map(([x, y]) => all.indexOf(document.elementFromPoint(x + 0.5, y + 0.5)));
    }, c.points));
  }
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})();
