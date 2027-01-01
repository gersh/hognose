// What Chromium makes of colors: reads JSON lines of [scheme, color, value] on standard input and
// prints, for each, what `background-color: value` computes to on an element of that `color` and
// `color-scheme` (or null if it is invalid), and the pixel it paints over white.
const { chromium } = require('playwright');
const SIDE = 4, ACROSS = 300, DOWN = 200;

(async () => {
  const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || '/opt/pw-browsers/chromium' });
  const page = await browser.newPage({ viewport: { width: SIDE * ACROSS, height: SIDE * DOWN } });
  const out = [];
  for (let at = 0; at < input.length; at += ACROSS * DOWN) {
    const part = input.slice(at, at + ACROSS * DOWN);
    await page.setContent('<!DOCTYPE html><style>html,body{margin:0;background:#fff}i{float:left;width:' + SIDE + 'px;height:' + SIDE + 'px}</style>');
    const texts = await page.evaluate((list) => {
      const all = document.createDocumentFragment();
      const made = list.map(([scheme, color, value]) => {
        const e = document.createElement('i');
        e.style.colorScheme = scheme;
        e.style.color = color;
        e.style.backgroundColor = value;
        all.append(e);
        return e;
      });
      document.body.append(all);
      return made.map((e) => (e.style.backgroundColor === '' ? null : getComputedStyle(e).backgroundColor));
    }, part);
    const shot = (await page.screenshot()).toString('base64');
    const pixels = await page.evaluate(async ([shot, n, side, across]) => {
      const i = new Image();
      i.src = 'data:image/png;base64,' + shot;
      await i.decode();
      const c = document.createElement('canvas');
      [c.width, c.height] = [i.width, i.height];
      const x = c.getContext('2d');
      x.drawImage(i, 0, 0);
      const d = x.getImageData(0, 0, c.width, c.height).data;
      const got = [];
      for (let k = 0; k < n; k++) {
        const p = ((Math.floor(k / across) * side + 1) * c.width + (k % across) * side + 1) * 4;
        got.push([d[p], d[p + 1], d[p + 2]]);
      }
      return got;
    }, [shot, part.length, SIDE, ACROSS]);
    texts.forEach((t, k) => out.push([t, pixels[k]]));
  }
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})();
