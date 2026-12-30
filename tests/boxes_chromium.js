// Lays out pages in Chromium and prints each element's border box, for run_box_tests.py.
// Input (a JSON file named on the command line): [{html, width, height}]. Output: one JSON
// array per page of [tag, x, y, w, h] in pixels, in tree order, or null for an element
// without a box; then the page's scroll height. A case with `screenshot` (a path) also saves
// a PNG of the viewport there.
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const cases = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 800, height: 600 } });
  // Pages are served from a made-up origin, with their images from the JSON, each page from a
  // folder of its own: `srcset` may choose an image an earlier page left in memory.
  let current = null;
  // Anything from elsewhere fails at once, as it does for Hognose here: otherwise an image from
  // a host the test machine can't reach is still loading, or has failed, by chance.
  await page.route('**/*', route => route.abort());
  await page.route('http://boxes.test/**', route => {
    const path = decodeURIComponent(route.request().url().replace(/^http:\/\/[^/]*\/\d*\/?/, ''));
    // Lazy images start loading (and so fail) as the others do: Hognose loads every image.
    // No script runs, inline handlers included, as none does in boxdump: an `onerror` that loads
    // another image, which fails too, would go round for ever and the page never finish loading.
    // (A policy rather than scripting turned off, which would show what is in `<noscript>`.)
    if (path === 'page.html') return route.fulfill({ headers: { 'content-type': 'text/html; charset=utf-8', 'content-security-policy': "script-src 'none'" }, body: current.html.replace(/\sloading=("lazy"|'lazy'|lazy\b)/gi, '') });
    const data = (current.images || {})[path];
    if (data === undefined) return route.fulfill({ status: 404, body: '' });
    // SVG is drawn only when served as SVG.
    const svg = /\.svg$/i.test(path) ? { contentType: 'image/svg+xml' } : {};
    return route.fulfill({ ...svg, body: Buffer.from(data, 'base64') });
  });
  const out = [];
  for (const [k, c] of cases.entries()) {
    current = c;
    await page.setViewportSize({ width: c.width, height: c.height });
    await page.goto(`http://boxes.test/${k}/page.html`, { waitUntil: 'load' });
    // Web fonts load as the page is laid out: measured once they are in.
    await page.evaluate(() => document.fonts.ready);
    // Animations that end are measured at their end, as a reader sees the page a moment after
    // it loads (hognose draws that frame: a box's own values, or the last keyframe's where the
    // animation fills forwards). Endless ones are measured at their start, as hognose draws
    // them: left running, they would be wherever they had got to by chance. One that a scroll
    // position drives (`animation-timeline`) stays where that puts it: nothing has scrolled.
    await page.evaluate(() => {
      for (const a of document.getAnimations()) {
        if (!(a.timeline instanceof DocumentTimeline)) continue;
        try { a.finish(); } catch (e) { a.pause(); a.currentTime = 0; }
      }
      // SVG's own animations (`<animate>`, `<animateTransform>`) at their start too.
      for (const svg of document.querySelectorAll('svg')) {
        if (svg.ownerSVGElement) continue;
        svg.pauseAnimations();
        svg.setCurrentTime(0);
      }
    });
    // A scroller that snaps with `scroll-behavior: smooth` glides, over the first few hundred
    // milliseconds, to where it had to snap when the page was first laid out, half read:
    // Chromium leaves it there until something is laid out again (CSS Scroll Snap 1 §6.2 has it
    // snap again whenever that changes). It is put back at its start to snap to the page as it is.
    await page.evaluate(async () => {
      const frames = () => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
      const gliding = [...document.querySelectorAll('*')].filter(e => {
        const s = getComputedStyle(e);
        return s.scrollBehavior === 'smooth' && s.scrollSnapType !== 'none';
      });
      if (gliding.length === 0) return;
      const sheet = new CSSStyleSheet();
      sheet.replaceSync('* { scroll-behavior: auto !important; scroll-snap-type: none !important }');
      document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
      await frames();
      for (const e of gliding) e.scrollTo(0, 0);
      await frames();
      sheet.replaceSync('* { scroll-behavior: auto !important }');
      await frames();
    });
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
