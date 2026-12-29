// Chromium's answers for run_selector_tests.py and run_supports_tests.py: JSON on standard input,
// {match: [[html, selector]], win: [[html, css]], conditions: [text]}; JSON on standard output.
// match: the positions in tree order of the elements each selector matches, or null if it doesn't
// parse. win: the `display` of each element under the style sheet. conditions: whether an
// `@supports` rule with each one applies.
const { chromium } = require('playwright');
let input = '';
process.stdin.on('data', d => input += d);
process.stdin.on('end', async () => {
  const q = JSON.parse(input);
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.setContent('<!DOCTYPE html>');
  const out = await page.evaluate(q => {
    const parse = html => new DOMParser().parseFromString(html, 'text/html');
    const match = (q.match || []).map(([html, selector]) => {
      const doc = parse(html);
      const all = [...doc.getElementsByTagName('*')];
      try {
        const found = new Set(doc.querySelectorAll(selector));
        return all.map((e, i) => found.has(e) ? i : -1).filter(i => i >= 0);
      } catch (e) { return null; }
    });
    const win = (q.win || []).map(([html, css]) => {
      const frame = document.createElement('iframe');
      document.body.append(frame);
      const doc = frame.contentDocument;
      doc.open(); doc.write(html); doc.close();
      const all = [...doc.getElementsByTagName('*')];
      const sheet = doc.createElement('style');
      sheet.textContent = css;
      doc.head.append(sheet);
      const shown = all.map(e => frame.contentWindow.getComputedStyle(e).display);
      frame.remove();
      return shown;
    });
    const mark = document.createElement('i');
    document.body.append(mark);
    const conditions = (q.conditions || []).map(c => {
      const sheet = document.createElement('style');
      sheet.textContent = '@supports ' + c + '{i{display:block}}';
      document.head.append(sheet);
      const on = getComputedStyle(mark).display === 'block';
      sheet.remove();
      return on;
    });
    return { match, win, conditions };
  }, q);
  await browser.close();
  process.stdout.write(JSON.stringify(out));
});
