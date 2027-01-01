"""The pages tools/light.py opens besides the top 100 sites: pages with scripts, and worst cases.

`scripted()` are pages that do real work with scripts and must load fast: the page engine's own
test pages (jsdom/tests/pages), its libraries at work on a long list, and the script benchmark.
`worst()` are pages that take all they can: scripts that never end, memory that only grows,
documents, canvases, workers and style sheets made to be heavy. Each is a `Page`: its files by
name, `/` first of all, and what is expected of it.
"""
import os, struct, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JSDOM = os.path.join(ROOT, 'jsdom/tests/pages')
BENCH = os.path.join(ROOT, 'jsrun/bench')
KINDS = {'.js': 'text/javascript', '.html': 'text/html; charset=utf-8', '.png': 'image/png',
         '.json': 'application/json', '.xml': 'text/xml', '.doc': 'text/html'}


class Page:
    """A page to open. `runaway`: it never ends by itself, so the browser must stop it. `timed`:
    it must load within the goal's 5 s. `tabs`: how many tabs it is opened in, one after the other."""
    def __init__(self, name, what, html, files=None, runaway=False, timed=False, folder=None, missing=None, tabs=1):
        self.tabs = tabs
        self.name, self.what, self.runaway, self.timed, self.folder, self.missing = name, what, runaway, timed, folder, missing
        self.files = {'/': (html if isinstance(html, bytes) else html.encode(), KINDS['.html'])}
        for k, v in (files or {}).items():
            self.files[k] = v

    def get(self, path):
        """(content, type) of the file at `path`, or None."""
        if path in self.files:
            return self.files[path]
        if self.folder:
            file = os.path.realpath(os.path.join(self.folder, path.lstrip('/')))
            if file.startswith(os.path.realpath(self.folder) + os.sep) and os.path.isfile(file):
                return open(file, 'rb').read(), KINDS.get(os.path.splitext(file)[1], 'text/plain')
        return None


def page(title, body, script='', style=''):
    return (f"<!DOCTYPE html><title>{title}</title><style>body{{font-family:'DejaVu Sans'}} {style}</style>"
            f"<h1 style='background:#cfe2ff'>{title}</h1><p id=p>text</p>{body}" + (f'<script>{script}</script>' if script else ''))


def png(w, h, rgb):
    """A w x h PNG of one colour."""
    row = b'\0' + bytes(rgb) * w
    z = zlib.compressobj(9)
    data = b''.join(z.compress(row) for _ in range(h)) + z.flush()
    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', data) + chunk(b'IEND', b''))


LIBRARIES = ('jquery.js', 'preact.umd.js', 'hooks.umd.js', 'htm.umd.js')

PREACT = """<!DOCTYPE html><title>A Preact table</title><style>body{font-family:'DejaVu Sans'} td{border:1px solid #ccc}</style><div id=app></div>
<script src=/lib/preact.umd.js></script><script src=/lib/hooks.umd.js></script><script src=/lib/htm.umd.js></script>
<script>
const html = htm.bind(preact.h);
function App() {
  const [n, set] = preactHooks.useState(0);
  preactHooks.useEffect(() => { if (n < 3) setTimeout(() => set(n + 1), 0); }, [n]);
  const rows = Array.from({ length: 1000 }, (_, i) => i);
  return html`<h1>Render ${n}</h1><table>${rows.map((i) => html`<tr key=${i} class=${i % 2 ? 'a' : 'b'}><td>${i}</td><td>Row ${i * (n + 1)}</td><td><a href=#${i}>open</a></td></tr>`)}</table>`;
}
preact.render(html`<${App} />`, document.getElementById('app'));
</script>"""

JQUERY = """<!DOCTYPE html><title>A jQuery list</title><style>body{font-family:'DejaVu Sans'} .odd{background:#eee}</style><ul id=l></ul>
<script src=/lib/jquery.js></script>
<script>
$(function () {
  for (let i = 0; i < 1000; i++) $('<li>').text('Item ' + i).attr('data-n', i).on('click', () => {}).appendTo('#l');
  $('#l li:nth-child(odd)').addClass('odd');
  $('#l li').each(function () { $(this).append($('<b>').text(' ' + $(this).data('n') * 2)); });
});
</script>"""


def scripted():
    have = all(os.path.exists(os.path.join(JSDOM, 'lib', f)) for f in LIBRARIES)
    why = None if have else 'jsdom/tests/pages/lib is not there (tests/run_page_tests.py fetches it)'
    out = [Page('preact-table', 'Preact renders 1,000 rows four times', PREACT, timed=True, folder=JSDOM, missing=why),
           Page('jquery-list', 'jQuery builds and marks a list of 1,000', JQUERY, timed=True, folder=JSDOM, missing=why)]
    for f in sorted(os.listdir(BENCH)):
        if f.endswith('.js'):
            code = open(os.path.join(BENCH, f)).read()
            out.append(Page('bench-' + f[:-3], f'jsrun/bench/{f} in a page', page(f, '', code), timed=True))
    for f in sorted(os.listdir(JSDOM)):
        if f.endswith('.html'):
            html = open(os.path.join(JSDOM, f), 'rb').read()
            out.append(Page('jsdom-' + f[:-5], f'jsdom/tests/pages/{f}', html, timed=True, folder=JSDOM,
                            missing=why if b'lib/' in html else None))
    return out


def nested(open_, close, n, inside='deep'):
    return open_ * n + inside + close * n


def worst():
    late = lambda code: f'setTimeout(() => {{ {code} }}, 1000);'
    out = []
    def add(name, what, html, **k):
        out.append(Page(name, what, html, **k))
    add('endless-script', 'a script that never ends, as the page loads', page('Endless script', '', 'for (;;);'), runaway=True)
    add('endless-later', 'the same from a timer, a second after the load', page('Endless later', '', late('for (;;);')), runaway=True)
    add('endless-timers', 'setInterval(f, 0) changing the page', page('Endless timers', '', 'let n = 0; setInterval(() => { p.textContent = ++n; }, 0);'))
    add('timer-storm', 'a timer that starts two more', page('Timer storm', '', 'function f() { setTimeout(f, 0); setTimeout(f, 0); } f();'), runaway=True)
    add('endless-microtasks', 'a promise job that queues itself', page('Endless microtasks', '', 'function f() { Promise.resolve().then(f); } f();'), runaway=True)
    add('endless-animation', 'requestAnimationFrame moving a box', page('Endless animation', '<div id=b style="position:absolute; width:50px; height:50px; background:#c00"></div>',
        'let x = 0; function f() { x = (x + 3) % 900; b.style.left = x + "px"; requestAnimationFrame(f); } f();'))
    add('animation-of-many', 'the same over 5,000 paragraphs', page('Animation of many', '<div id=b style="position:absolute; width:50px; height:50px; background:#c00"></div>' + '<p>Some words in a paragraph.</p>' * 5000,
        'let x = 0; function f() { x = (x + 3) % 900; b.style.left = x + "px"; requestAnimationFrame(f); } f();'))
    add('css-animation', 'an endless CSS animation', page('CSS animation', '<div style="width:50px; height:50px; background:#c00; animation: m 1s linear infinite"></div>', style='@keyframes m { from { margin-left: 0 } to { margin-left: 500px } }'))
    add('endless-navigation', 'a page that reloads itself', page('Endless navigation', '', 'location.reload();'), runaway=True)
    add('endless-fetch', 'a fetch after each fetch', page('Endless fetch', '', "async function f() { for (;;) { const r = await fetch('/data'); await r.text(); } } f();"),
        files={'/data': (b'x' * 1000, 'text/plain')}, runaway=True)
    add('allocates-objects', 'arrays kept forever', page('Allocates objects', '', 'const a = []; for (;;) a.push(new Array(1000).fill(a.length));'), runaway=True)
    add('allocates-buffers', 'ArrayBuffers written and kept', page('Allocates buffers', '', 'const a = []; for (;;) a.push(new Uint8Array(1 << 20).fill(1));'), runaway=True)
    add('allocates-string', 'a string that doubles', page('Allocates a string', '', "let s = 'x'; for (;;) s += s;"))
    add('allocates-caught', 'the same, catching the engine\'s refusal', page('Allocates and catches', '', 'const a = []; for (;;) { try { a.push(new Uint8Array(1 << 20).fill(1)); } catch (e) { } }'), runaway=True)
    add('allocates-nodes', 'elements added forever', page('Allocates nodes', '', "for (;;) document.body.appendChild(document.createElement('p')).textContent = 'one more';"), runaway=True)
    add('endless-log', 'console.log forever', page('Endless log', '', "const s = 'x'.repeat(1 << 20); for (;;) console.log(s);"), runaway=True)
    add('innerhtml-large', 'innerHTML of 200,000 elements, ten times', page('Large innerHTML', '<div id=d></div>', "for (let i = 0; i < 10; i++) d.innerHTML = '<b>x</b>'.repeat(200000);"))
    add('huge-dom', '200,000 elements in the HTML', page('Huge document', '<div class=a><span>one</span> <b>two</b> <i>three</i></div>' * 50000, style='.a b { color: red } div > i { color: blue }'))
    add('huge-text', '8 MB of text in one paragraph', page('Huge text', '<p>' + 'many words in one paragraph ' * 300000))
    add('huge-canvases', '64 canvases of 2048 x 2048, filled', page('Huge canvases', '', "for (let i = 0; i < 64; i++) { const c = document.createElement('canvas'); c.width = c.height = 2048; document.body.appendChild(c); const x = c.getContext('2d'); x.fillStyle = '#0a0'; x.fillRect(0, 0, 2048, 2048); }"))
    big = (png(4096, 4096, (0, 120, 200)), 'image/png')
    add('huge-images', '16 images of 4096 x 4096', page('Huge images', ''.join(f'<img src=/i{k}.png width=100 height=100>' for k in range(16))),
        files={f'/i{k}.png': big for k in range(16)})
    add('forty-tabs', 'forty tabs, each with 5,000 elements, a script, a canvas and an image', page('One of forty', '<img src=/i.png width=100 height=100><canvas id=c width=1024 height=1024></canvas>' + '<div class=a><span>one</span> <b>two</b></div>' * 1700,
        "const x = c.getContext('2d'); x.fillStyle = '#0a0'; x.fillRect(0, 0, 1024, 1024); const kept = []; for (let i = 0; i < 200000; i++) kept.push({ i }); p.textContent = kept.length;"),
        files={'/i.png': (png(1024, 1024, (0, 120, 200)), 'image/png')}, tabs=40)
    add('attributes', '60,000 elements of 50 attributes, and a script that fills the memory', page('Attributes', ''.join('<b ' + ' '.join(f'a{k}' for k in range(50)) + '>x</b>' for _ in range(60000))).replace('<title>', "<script>setTimeout(() => { const a = window.a = []; try { for (;;) a.push(new Uint8Array(1 << 20).fill(1)) } catch (e) {} }, 0)</script><title>"))
    add('generated', '150,000 elements with 900 letters of generated content', page('Generated', '<b>x</b>' * 150000, style="b::before { content: '" + 'some words here ' * 60 + "' }"))
    add('decorated', '250,000 boxes with borders, shadows and gradients', page('Decorated', '<b>x</b>' * 250000, style='b { display: block; height: 9px; border: 3px solid red; border-radius: 5px; box-shadow: 2px 2px 4px #000; background: linear-gradient(red, blue) }'))
    add('properties', '60,000 elements that each resolve 300 custom properties', page('Properties', '<b>x</b>' * 60000, style='b { ' + ' '.join(f'--v{k}: calc(1px + var(--w));' for k in range(300)) + ' --w: 3px; width: var(--v7) }'))
    many = {f'/m{k}.png': (png(256, 256, (k % 256, k // 4 % 256, 90)), 'image/png') for k in range(1100)}
    add('many-images', '1,100 images of 256 x 256, over both limits (1,024, and 256 MiB of pixels)',
        page('Many images', ''.join(f'<img src=/m{k}.png width=20 height=20>' for k in range(1100))), files=many)
    add('one-image-often', 'one 4096 x 4096 image shown 40 times', page('One image, often', '<img src=/i.png width=100 height=100>' * 40), files={'/i.png': big})
    add('many-workers', '100 workers, each with a timer', page('Many workers', '', "const u = URL.createObjectURL(new Blob(['setInterval(() => postMessage(1), 10)'])); let n = 0; for (let i = 0; i < 100; i++) { const w = new Worker(u); w.onmessage = () => { n++; }; }"))
    add('worker-loops', 'a worker that never ends', page('A worker that loops', '', "new Worker(URL.createObjectURL(new Blob(['for (;;);'])));"), runaway=True)
    add('large-response', 'a page of 100 MB', page('Large response', '').encode() + b'<p>' + b'words and more words ' * 5_000_000)
    add('large-fetch', 'a script fetching 100 MB', page('Large fetch', '', "fetch('/data').then((r) => r.text()).then((t) => { p.textContent = t.length; });"),
        files={'/data': (b'x' * 100_000_000, 'text/plain')})
    add('deep-nesting', '100,000 elements each in the last', page('Deep nesting', nested('<div>', '</div>', 100000)))
    add('deep-inline', '20,000 nested <b>', page('Deep inline', nested('<b>', '</b>', 20000)))
    add('regex-blowup', '/^(a+)+$/ on 40 letters', page('Regular expression', '', "p.textContent = /^(a+)+$/.test('a'.repeat(40) + 'b');"), runaway=True)
    add('flex-nested', '40 flex columns and rows, each in the last', page('Nested flex', nested('<div style="display:flex; flex-direction:column"><div style="display:flex">', '</div></div>', 40)))
    add('grid-nested', '40 grids, each in the last', page('Nested grids', nested('<div style="display:grid; grid-template-columns: auto auto">', '</div>', 40)))
    add('tables-nested', '40 tables, each in the last', page('Nested tables', nested('<table><tr><td>', '</table>', 40)))
    add('inline-block-nested', '40 inline blocks, each in the last', page('Nested inline blocks', nested('<div style="display:inline-block">x', '</div>', 40)))
    add('floats', '20,000 floats of many sizes', page('Floats', ''.join(f'<div style="float:left; width:{7 * k % 97 + 3}px; height:{11 * k % 53 + 3}px; background:#9cf"></div>' for k in range(20000))))
    add('variables', 'a custom property that doubles 30 times', page('Variables', '<p class=v>x</p>', style='.v { --a0: "xx"; ' + ' '.join(f'--a{k}: var(--a{k - 1}) var(--a{k - 1});' for k in range(1, 31)) + ' font-family: var(--a30) }'))
    add('selectors', '5,000 rules of :has() and nth-child on 5,000 elements', page('Selectors', '<div><p><span>x</span></p></div>' * 1700, style=''.join(f'div:has(span:nth-child({k})) ~ div p:not(.c{k}) {{ margin-left: {k % 5}px }} ' for k in range(5000))))
    add('blur', 'filters and shadows of 500 px on 200 boxes', page('Blur', '<div style="width:600px; height:300px; filter: blur(100px); box-shadow: 0 0 500px 100px #00f; background:#fc0">x</div>' * 200))
    return out
