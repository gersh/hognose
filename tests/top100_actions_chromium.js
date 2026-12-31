// For tools/top100_actions.py: does each site's action in Chromium, on its snapshot, and says what
// came of it. Input (a JSON file named on the command line): {width, height, text, out (a folder
// for the frames), cases: [{domain, page (a file), images: {name: file}, action}]}; an action is
// an entry of tests/top100_actions.json. Prints a line of JSON for each case, as it is done:
//
//   tags      the page's elements, their names in tree order
//   index     the action's element, by its number in tree order (-1 if there is none)
//   request   {method, url, body} of the first navigation the action started, or null
//   typed     whether typing changed the field's pixels
//   panel     a menu's content once open, [x, y, w, h] in the window; `before`, `after`: PNGs
//   item      {index, point, request} of the menu's item that `then` names, once clicked
//   scroll    {moves: 'page', 'box' or 'none', most: how far, last: the lowest element wholly in
//             view at the end, by number}
//
// The page is at its own address (https://DOMAIN/), answered from the snapshot. Every other
// request is answered here too (a navigation with a short page) or refused: none goes out.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

// The point a visitor would click on `el`: the middle of its first box, or the first of a grid
// of points over it where it isn't covered.
function pointOf(el) {
  const rects = [...el.getClientRects()].filter(r => r.width > 0 && r.height > 0);
  const r = rects[0] || el.getBoundingClientRect();
  const tries = [[0.5, 0.5]];
  for (const v of [0.5, 0.25, 0.75, 0.1, 0.9]) for (const u of [0.5, 0.25, 0.75, 0.1, 0.9]) tries.push([u, v]);
  for (const [u, v] of tries) {
    const x = r.left + r.width * u, y = r.top + r.height * v;
    const h = document.elementFromPoint(x, y);
    if (h && (el.contains(h) || (el.control && el.control === h))) return [x, y];
  }
  return [r.left + r.width / 2, r.top + r.height / 2];
}

(async () => {
  const input = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const { width, height, text } = input;
  const browser = await chromium.launch();
  for (const c of input.cases) {
    const out = { domain: c.domain };
    const context = await browser.newContext({ viewport: { width, height } });
    try {
      const home = `https://${c.domain}/`;
      const going = [];
      let loaded = false;
      const answer = async route => {
        const req = route.request();
        // A link that opens a tab: its page has no frame to ask of yet.
        const top = () => { try { return req.frame().parentFrame() === null; } catch (e) { return true; } };
        if (loaded && req.isNavigationRequest() && top()) {
          going.push({ method: req.method(), url: req.url(), body: req.postData() || '' });
          return route.fulfill({ contentType: 'text/html', body: '<p>arrived' });
        }
        // As tests/boxes_chromium.js: no script of the page's runs, inline handlers included.
        if (req.url() === home && !loaded) {
          return route.fulfill({ headers: { 'content-type': 'text/html; charset=utf-8', 'content-security-policy': "script-src 'none'" },
            body: fs.readFileSync(c.page, 'utf8') });
        }
        const name = decodeURIComponent(new URL(req.url()).pathname.split('/').pop());
        if (Object.hasOwn(c.images, name)) {
          return route.fulfill({ body: fs.readFileSync(c.images[name]), ...(/\.svg$/i.test(name) ? { contentType: 'image/svg+xml' } : {}) });
        }
        return route.abort();
      };
      // A request still under way when its page goes can't be answered: that is no error.
      await context.route('**/*', route => answer(route).catch(() => {}));
      const page = await context.newPage();
      page.setDefaultTimeout(60000);
      await page.goto(home, { waitUntil: 'load' });
      await page.evaluate(() => document.fonts.ready);
      await page.evaluate(() => {
        for (const a of document.getAnimations()) {
          try { a.finish(); } catch (e) { a.pause(); a.currentTime = 0; }
        }
      });
      loaded = true;
      out.tags = await page.evaluate(() => [...document.getElementsByTagName('*')].map(e => e.localName));

      // Scrolling: the wheel in the middle of the window, until nothing moves.
      await page.mouse.move(width / 2, height / 2);
      const offsets = () => page.evaluate(() => {
        const all = [...document.getElementsByTagName('*')];
        const root = document.scrollingElement;
        const o = { page: window.scrollY };
        all.forEach((e, i) => { if (e !== root && e !== document.body && e.scrollTop > 0) o[i] = e.scrollTop; });
        // In standards mode a body with its own `overflow` scrolls apart from the page.
        if (document.body && document.body !== root && document.body.scrollTop > 0) o[all.indexOf(document.body)] = document.body.scrollTop;
        return o;
      });
      const start = await offsets();
      let last = JSON.stringify(start);
      for (let k = 0; k < 400; k++) {
        await page.mouse.wheel(0, 4000);
        await page.waitForTimeout(60);
        let now = JSON.stringify(await offsets());
        if (now === last) { await page.waitForTimeout(250); now = JSON.stringify(await offsets()); }
        if (now === last) break;
        last = now;
      }
      const end = JSON.parse(last);
      const moved = Object.keys(end).filter(k => end[k] !== (start[k] || 0));
      const byBox = moved.filter(k => k !== 'page').sort((a, b) => end[b] - end[a]);
      out.scroll = moved.includes('page') ? { moves: 'page', most: end.page }
        : byBox.length > 0 ? { moves: 'box', most: end[byBox[0]], box: Number(byBox[0]) } : { moves: 'none', most: 0 };
      out.scroll.last = await page.evaluate(([w, h]) => {
        let best = -1, low = -1;
        [...document.getElementsByTagName('*')].forEach((e, i) => {
          const own = [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim() !== '') || ['img', 'svg', 'input', 'button'].includes(e.localName);
          if (!own) return;
          const r = e.getBoundingClientRect();
          if (r.width < 2 || r.height < 2 || r.bottom > h || r.top < 0 || r.left < 0 || r.right > w) return;
          if (!e.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return;
          // What scrolls with the page, not what stays put on the window.
          for (let p = e; p; p = p.parentElement) if (['fixed', 'sticky'].includes(getComputedStyle(p).position)) return;
          const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
          if (!hit || !(e.contains(hit) || hit.contains(e))) return;
          if (r.bottom > low) { low = r.bottom; best = i; }
        });
        return best;
      }, [width, height]);
      await page.evaluate(() => {
        for (const e of document.getElementsByTagName('*')) if (e.scrollTop) e.scrollTop = 0;
        window.scrollTo({ top: 0, behavior: 'instant' });
      });
      await page.mouse.move(width - 2, height - 2);
      await page.waitForTimeout(100);

      const a = c.action;
      if (a.element) {
        const el = await page.$(a.element);
        out.index = el ? await el.evaluate(e => [...document.getElementsByTagName('*')].indexOf(e)) : -1;
        out.request = null;
        if (el) {
          await el.evaluate(e => { const r = e.getBoundingClientRect(); if (r.top < 0 || r.bottom > innerHeight) e.scrollIntoView({ block: 'center', behavior: 'instant' }); });
          await page.waitForTimeout(50);
          const [x, y] = await el.evaluate(pointOf);
          const waitGoing = async () => { for (let k = 0; k < 50 && going.length === 0; k++) await page.waitForTimeout(60); };
          if (a.kind === 'menu') {
            fs.writeFileSync(out.before = path.join(input.out, c.domain + '-before.png'), await page.screenshot());
            await page.mouse.move(x, y);
            if (a.by !== 'hover') await page.mouse.click(x, y);
            await page.waitForTimeout(700);
            // Then to the end of the transitions it started (some menus' take longer).
            await page.waitForFunction(() => !document.getAnimations().some(a => a instanceof CSSTransition && a.playState === 'running'), null, { timeout: 10000 });
            await page.waitForTimeout(100);
            fs.writeFileSync(out.after = path.join(input.out, c.domain + '-after.png'), await page.screenshot());
            const panel = await page.$(a.opens);
            out.panel = panel ? await panel.evaluate(e => {
              const r = e.getBoundingClientRect();
              return e.checkVisibility({ opacityProperty: true, visibilityProperty: true }) ? [r.left, r.top, r.width, r.height] : null;
            }) : null;
            const item = a.then ? await page.$(a.then) : null;
            if (item) {
              const [u, v] = await item.evaluate(pointOf);
              await page.mouse.move(u, v, { steps: 12 });
              await page.mouse.click(u, v);
              await waitGoing();
              out.item = { index: 0, point: [u, v], request: going[0] || null };
            }
          } else {
            const box = await el.boundingBox();
            await page.mouse.click(x, y);
            if (a.kind === 'search' || a.kind === 'form') {
              const clip = { x: Math.max(0, box.x), y: Math.max(0, box.y), width: Math.max(1, box.width), height: Math.max(1, box.height) };
              const was = await page.screenshot({ clip, caret: 'hide' });
              await page.keyboard.type(text);
              const is = await page.screenshot({ clip, caret: 'hide' });
              out.typed = !was.equals(is);
              if (a.send) await page.click(a.send); else await page.keyboard.press('Enter');
            }
            await waitGoing();
            out.request = going[0] || null;
          }
        }
      }
    } catch (e) {
      out.error = String(e).slice(0, 300);
    }
    await context.close();
    process.stdout.write(JSON.stringify(out) + '\n');
  }
  await browser.close();
})();
