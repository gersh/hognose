#!/usr/bin/env python3
"""Drives `gui` with pages that take a lot: scripts that never end, in one tab or behind it, and
pictures and canvases that would fill the memory.

    python3 tests/run_gui_light_tests.py [-k NAME]

The window must answer the user meanwhile, stop what runs away, say so, and go on working; its
memory must stay under what each case says. Uses run_gui_tests.py's site and client.
"""
import argparse, http.server, os, sys, threading, time
import run_gui_tests as g
import snapshot
from run_gui_tests import BAR, BLUE, ENGINE, GREEN, H, RED, SITE, STRIP, STYLE, W, Gui, at, block, ctrl, expect, go_to, near, png, requested, update

NOTICE = 0xfef7e0
# How soon the window must answer (1 s is the goal; more here, for a busy machine).
SOON = 2.5
LINK = "<p><a href=/green.html style='font-size:30px'>green</a>"

SITE['/runaway.html'] = STYLE + block('#ff0000') + LINK + "<script>setTimeout(() => { document.body.style.background = '#0000ff'; for (;;); }, 1500)</script>"
SITE['/runawayload.html'] = STYLE + block('#ff0000') + LINK + "<script>for (;;);</script>"
SITE['/busy.html'] = STYLE + block('#ff0000', id='b') + ("<script>const b = document.getElementById('b'); b.onclick = () => { b.style.background = '#00aa00'; };"
    "setTimeout(() => { let n = 0; for (let i = 0; i < 3000000; i++) n += i; }, 1500)</script>")
SITE['/busyclick.html'] = STYLE + block('#ff0000', id='b') + "<script>document.getElementById('b').onclick = () => { for (;;); }</script>"
g.FILES['/big.png'] = (png(4096, 4096, (0, 0xaa, 0)), 'image/png')
SITE['/elements.html'] = STYLE + '<div class=a><span>one</span> <b>two</b> <i>three</i></div>' * 5000
# As the pages of some frameworks do: many custom properties on the root, and more on each element.
SITE['/properties.html'] = (STYLE + '<style>:root {' + ''.join(f'--root-{i}: 1px solid rgb({i % 256}, 2, 3);' for i in range(400)) + '}'
    '* {' + ''.join(f'--own-{i}: 0 0 #0000;' for i in range(50)) + '}'
    'div {--own-0: 1px} p {--own-0: 2px}</style>' + '<div><p>x</p></div>' * 1500)
SITE['/often.html'] = STYLE + "<img src=/big.png width=100 height=50 style='display:block'>" + '<img src=/big.png width=10 height=10>' * 30
SITE['/canvases.html'] = STYLE + block('#ff0000', id='b') + """<script>
let drawn = 0;
for (let i = 0; i < 64; i++) {
  const c = document.createElement('canvas');
  c.width = c.height = 2048;
  const x = c.getContext('2d');
  x.fillStyle = '#0a0';
  x.fillRect(0, 0, 1, 1);
  if (x.getImageData(0, 0, 1, 1).data[1] === 170) drawn++;
}
// A page's scripts may hold 160 MB of pixels, a canvas's counted twice (the window keeps what it last
// drew of it): five of 4 million, and a small one more has no room.
document.getElementById('b').style.background = drawn === 5 ? '#00aa00' : '#0000ff';
</script>"""

SITE['/interval.html'] = STYLE + block('#ff0000', id='b') + ("<p id=p>0</p><script>let n = 0; setInterval(() => { p.textContent = ++n; if (n === 20) b.style.background = '#00aa00'; }, 0)</script>")
# At every tick, everything set to what it is: nothing to lay out.
SITE['/same.html'] = STYLE + block('#ff0000', id='b') + "<input id=i value=x><p id=p>text</p>" + '<p>Some words in a paragraph.</p>' * 3000 + """<script>
const t = p.firstChild;
setInterval(() => { b.style.background = '#00aa00'; b.className = 'x'; b.removeAttribute('title'); t.data = 'text'; i.value = 'y'; }, 100);
</script>"""
SITE['/storm.html'] = STYLE + block('#ff0000') + LINK + "<script>function f() { setTimeout(f, 0); setTimeout(f, 0); } f();</script>"
SITE['/animation.html'] = STYLE + block('#ff0000', id='b') + '<p>Some words in a paragraph.</p>' * 3000 + (
    "<script>let x = 0; function f() { x = (x + 3) % 300; b.style.marginLeft = x + 'px'; requestAnimationFrame(f); } f();</script>")
SITE['/microtasks.html'] = STYLE + block('#ff0000') + LINK + "<script>setTimeout(() => { function f() { Promise.resolve().then(f); } f(); }, 300)</script>"
SITE['/messages.html'] = STYLE + block('#ff0000') + LINK + "<script>addEventListener('message', () => postMessage(1, '*')); postMessage(1, '*')</script>"
SITE['/regexp.html'] = STYLE + block('#ff0000') + LINK + "<script>setTimeout(() => /^(a+)+$/.test('a'.repeat(40) + 'b'), 300)</script>"
SITE['/workerloop.html'] = STYLE + block('#ff0000') + LINK + "<script>new Worker(URL.createObjectURL(new Blob(['for (;;);'])))</script>"
SITE['/workers.html'] = STYLE + block('#ff0000', id='b') + """<script>
const u = URL.createObjectURL(new Blob(['setInterval(() => postMessage(1), 10)']));
let n = 0;
for (let i = 0; i < 50; i++) new Worker(u).onmessage = () => { if (++n === 100) b.style.background = '#00aa00'; };
</script>"""
SITE['/reloads.html'] = STYLE + block('#ff0000') + LINK + '<script>location.reload()</script>'
SITE['/pong.html'] = STYLE + block('#ff0000') + LINK + "<script>setTimeout(() => { location.href = '/ping.html' }, 1)</script>"
SITE['/ping.html'] = SITE['/pong.html'].replace('ping', 'pong')
SITE['/lazy.html'] = STYLE + block('#ff0000', id='b') + ("<div style='height:2000px'></div><script>setTimeout(() => fetch('/slow.html').then(r => r.text()).then(() => { b.style.background = '#0000ff'; }), 200)</script>")
# Laid out again, all of it, soon after it shows.
SITE['/grows.html'] = STYLE + block('#ff0000', id='top') + '<p>x</p>' * 20000 + "<script>setTimeout(() => { document.getElementById('top').style.background = '#0000ff'; }, 300)</script>"
# Its painting takes minutes: each positioned element of a paragraph is looked for in all of it.
for n in (10000, 40000):
    SITE[f'/lines{n}.html'] = STYLE + '<div><span>one</span> <b>two</b></div>' * n + block('#ff0000')
SITE['/inner.html'] = STYLE + block('#ff0000', id='b') + "<div id=d></div><script>d.innerHTML = '<b>x</b>'.repeat(25000); d.innerHTML = ''; b.style.background = '#00aa00';</script>"
SITE['/toomany.html'] = STYLE + block('#ff0000') + "<div id=d></div><script>for (let i = 0; i < 4; i++) d.innerHTML = '<b>x</b>'.repeat(100000);</script>"
SITE['/longpage.html'] = STYLE + block('#ff0000') + '<p>Some words in a <b>paragraph</b>.</p>' * 30000
SITE['/longlayout.html'] = STYLE + block('#ff0000') + LINK + ''.join(f'<div style="float:left;width:{k % 7 + 1}px;height:{k % 900 + 1}px"></div>' for k in range(120000))
# Quick to lay out, and minutes to draw: one picture larger than the window over the other.
SITE['/longpainting.html'] = (STYLE + '<style>b {display: block; height: 600px; margin-bottom: -600px; background: linear-gradient(45deg, rgba(255, 0, 0, .5), rgba(0, 0, 255, .5))}</style>'
    + block('#ff0000') + LINK + '<b></b>' * 20000)
# Deep in boxes that clip, many boxes over the others; and many inline elements drawn apart.
SITE['/questions.html'] = STYLE + '<div id=box style="width:200px;height:200px;background:#ff0000">' + '<div>' * 30 + '<b id=deep>text</b>' + '</div>' * 31 + '<p><i>x</i></p>' * 10000 + '''<script>
let right = 0;
const deep = document.getElementById('deep');
deep.addEventListener('near', () => right++);
for (let i = 0; i < 300; i++) {
  if (document.getElementById('deep').textContent === 'text') right++;
  if (deep.matches('div > b') && document.querySelector('#box') && document.baseURI) right++;
  deep.dispatchEvent(new Event('near'));
}
document.getElementById('box').style.background = right === 900 ? '#00aa00' : '#ff0000';
</script>'''
SITE['/clipped.html'] = STYLE + block('#ff0000') + '<div style="overflow:hidden;position:relative">' * 1500 + '<div style="position:absolute">x</div>' * 20000
SITE['/apart.html'] = STYLE + block('#ff0000') + '<p>' + "<span style='position:relative'>x </span>" * 20000

# Pointing at its link has all of it laid out again, before its scripts hear of a click.
SITE['/hovered.html'] = (STYLE + '<style>a:hover {padding-left: 9px}</style>' + LINK + block('#ff0000') + '<p><b>one</b> <i>two</i> three</p>' * 25000
    + '<script>window.n = 1</script>')

# Pointing at its bar turns the block green, by a transition, and so slowly that the page has used
# its share of the processor by the first frame.
SITE['/hovermenu.html'] = (STYLE + '<style>#m {height: 40px} #m div {height: 40px; background: #ff0000; transition: background-color 0.3s}'
    '#m:hover div {background: #00aa00}</style><div id=m><div></div></div>' + '<p><b>one</b> <i>two</i> three</p>' * 8000)

g.FILES['/web.ttf'] = (open(os.path.join(g.ROOT, 'third_party/dejavu/DejaVuSans.ttf'), 'rb').read(), 'font/ttf')
SITE['/webfont.html'] = "<style>@font-face { font-family: W; src: url(/web.ttf) } p { font-family: W }</style><p>words</p>"
# Three of these together are more than the tabs behind may keep, as canvases are counted.
HEAVY = ("<script>for (let i = 0; i < 4; i++) { const c = document.createElement('canvas'); c.width = c.height = 2048; c.style.display = 'none'; document.body.append(c); "
    "const x = c.getContext('2d'); x.fillStyle = '#0a0'; x.fillRect(0, 0, 2048, 2048); }</script>")
SITE['/grows/generated.html'] = "<style>b::before { content: '" + 'some words here ' * 60 + "' }</style>" + '<b>x</b>' * 150000
SITE['/grows/properties.html'] = '<style>b { ' + ' '.join(f'--v{k}: calc(1px + var(--w));' for k in range(300)) + ' --w: 3px; width: var(--v7) }</style>' + '<b>x</b>' * 60000
SITE['/grows/attributes.html'] = '<script>setTimeout(() => { const a = window.a = []; try { for (;;) a.push(new Uint8Array(1 << 20).fill(1)) } catch (e) {} }, 0)</script>' + ('<b ' + ' '.join(f'a{k}' for k in range(50)) + '>x</b>') * 60000
SITE['/heavy.html'] = STYLE + block('#0000ff') + HEAVY
SITE['/resting.html'] = STYLE + block('#ff0000') + "<div style='height:1500px'></div>" + "<div style='height:1500px;background:#00aa00'></div>" + HEAVY
SITE['/typedin.html'] = STYLE + block('#ff0000') + "<input id=i style='position:absolute;left:0;top:60px;width:200px;height:30px'>" + HEAVY
# Text put in the document until it is refused: the script is told, and goes on.
SITE['/fills.html'] = STYLE + block('#ff0000', id='b') + '''<div id=d hidden></div><script>
let told = '', n = 0;
const text = document.createTextNode('x'.repeat(8 << 20));
try { for (; n < 200; n++) d.append(text.cloneNode()); } catch (e) { told = String(e); }
d.textContent = '';
if (/memory/.test(told) && n > 5) b.style.background = '#00aa00';
</script>'''
# Recursion without end, through the engine's calls of all kinds: each must end in an error that the script can catch.
SITE['/deep.html'] = STYLE + block('#ff0000', id='b') + """<script>
let ended = 0;
const deep = f => { try { f(); } catch (e) { if (e instanceof Error) ended++; } };
const plain = () => plain() + 1;
const mapped = () => [1].map(mapped);
const sorted = () => [2, 1].sort(sorted);
const text = { toString() { return '' + text; } };
const got = { get x() { return this.x; } };
const replaced = () => 'a'.replace(/a/, replaced);
const json = { toJSON() { return JSON.stringify(json); } };
const proxy = new Proxy({}, { get: (t, k, p) => p[k] });
class Made { constructor() { new Made(); } }
[plain, mapped, sorted, () => '' + text, () => got.x, replaced, () => JSON.stringify(json), () => proxy.a, () => new Made(),
 () => new RegExp('('.repeat(1e6))].forEach(deep);
document.title = ended;
document.getElementById('b').style.background = ended === 10 ? '#00aa00' : '#0000ff';
</script>"""

def wait_for(c, x, y, color, seconds, what):
    """Takes updates until the pixel is `color`; how long that took."""
    start = time.time()
    while time.time() < start + seconds:
        c.request(True)
        c.sock.settimeout(1)
        try:
            c.message()
        except (TimeoutError, OSError):
            # Nothing changes any more: what is awaited may have come with an earlier update.
            pass
        finally:
            c.sock.settimeout(20)
        if near(at(c, x, y), color):
            return time.time() - start
    raise AssertionError(f'{what}: pixel {x},{y} is #{at(c, x, y):06x}, not #{color:06x}, after {seconds} s')

def comes(c, x, y, color, seconds, what):
    """The same, or the pixel is `color` already."""
    if not near(at(c, x, y), color):
        wait_for(c, x, y, color, seconds, what)

def soon(took, what):
    assert took < SOON, f'{what} took {took:.1f} s'

def cpu(gui):
    f = open(f'/proc/{gui.p.pid}/stat').read().rsplit(')', 1)[1].split()
    return (int(f[11]) + int(f[12])) / 100

def wait_busy(gui):
    """Returns as soon as the page's scripts keep the processor busy, while they still do."""
    end, was = time.time() + 20, [cpu(gui)] * 5
    while time.time() < end:
        time.sleep(0.05)
        was = was[1:] + [cpu(gui)]
        if was[-1] - was[0] >= 0.04:
            return
    raise AssertionError('the scripts were not busy')

def peak(gui):
    """The most memory the gui has had, in MB."""
    for l in open(f'/proc/{gui.p.pid}/status'):
        if l.startswith('VmHWM'):
            return int(l.split()[1]) / 1000

def idle(gui, what):
    was = cpu(gui)
    time.sleep(1.5)
    used = cpu(gui) - was
    assert used < 0.4, f'{what}: {used:.2f} s of CPU in 1.5 s'

def case_runaway_timer(base):
    """A timer that never ends: the window answers while it runs (a new tab, and back), then the
    scripts are stopped and a notice says so, the process idles, and a link still works."""
    gui = Gui(base + '/runaway.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        wait_busy(gui)
        ctrl(c, 't')
        soon(wait_for(c, W - 100, BAR + 10, 0xdee1e6, 15, 'the strip of tabs'), 'a new tab')
        ctrl(c, 'w')
        soon(wait_for(c, 20, BAR + 20, RED, 15, 'the page again'), 'closing it')
        wait_for(c, W - 5, H - 10, NOTICE, 90, 'the notice')
        idle(gui, 'after the stop')
        c.click(30, BAR + 50 + 30 + 15)
        wait_for(c, 100, BAR + 20, GREEN, 10, 'a link after the stop')
        assert not near(at(c, W - 5, H - 10), NOTICE), 'the notice stayed on the next page'
    finally:
        gui.close()

def case_busy_at_speed(base):
    """Scripts in the middle of something that the user asked for get most of the time: the window's look for the user's
    events between their steps waits at least as long as the kernel's clock ticks, so the steps can't be as short as
    those. (What a page does by itself gets its share only.)"""
    shares = []
    for _ in range(3):          # another program may take the processor meanwhile
        gui = Gui(base + '/busyclick.html', ['--engine', ENGINE])
        try:
            c = gui.connect()
            time.sleep(1)
            c.click(100, BAR + 20)
            wait_busy(gui)
            start, was = time.time(), cpu(gui)
            time.sleep(0.3)
            shares.append((cpu(gui) - was) / (time.time() - start))
        finally:
            gui.close()
    assert max(shares) > 0.55, 'shares of the time: ' + ' '.join('%.2f' % x for x in shares)

def case_runaway_load(base):
    """A page whose script never ends as it loads: another tab opens at once, and what is typed
    there loads as soon as the first tab is closed, which ends its load."""
    gui = Gui(None, ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + '/runawayload.html')
        wait_for(c, 100, BAR + 20, RED, 15, 'the page as parsed')
        ctrl(c, 't')
        soon(wait_for(c, W - 100, BAR + 10, 0xdee1e6, 15, 'the strip of tabs'), 'a new tab')
        go_to(c, base + '/green.html')
        ctrl(c, '1')
        soon(wait_for(c, 100, BAR + STRIP + 20, RED, 15, 'the first tab'), 'the first tab again')
        ctrl(c, 'w')
        soon(wait_for(c, 100, BAR + 20, GREEN, 15, 'the page typed in the other tab'), 'the other tab')
        idle(gui, 'after its tab was closed')
    finally:
        gui.close()

def case_runaway_load_stopped(base):
    """Left alone, a script that never ends as the page loads is stopped, with the notice."""
    gui = Gui(None, ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + '/runawayload.html')
        wait_for(c, W - 5, H - 10, NOTICE, 240, 'the notice')
        idle(gui, 'after the stop')
        c.click(30, BAR + 50 + 30 + 15)
        wait_for(c, 100, BAR + 20, GREEN, 10, 'a link after the stop')
    finally:
        gui.close()

def case_deep_recursion(base):
    """Scripts that call without end get an error, in the thread that runs a page's scripts too: its stack holds as
    many calls as native code makes before it goes on in the interpreter."""
    gui = Gui(None, ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + '/deep.html')
        wait_for(c, 100, BAR + 20, GREEN, 60, 'the page after its scripts')
    finally:
        gui.close()

def case_escape_ends_scripts(base):
    """Escape ends a load whose script never does: the thread stops too, the page's scripts are said to be stopped, and the process idles."""
    gui = Gui(base + '/red.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + '/runawayload.html')
        time.sleep(0.5)
        c.tap(0xff1b)
        time.sleep(0.2)
        wait_for(c, W - 5, H - 10, NOTICE, 5, 'the notice')
        idle(gui, 'after Escape')
    finally:
        gui.close()

def case_load_behind(base):
    """A load goes on behind another tab, and its page is there when its tab is shown; the page
    the other tab asked for meanwhile comes after it."""
    gui = Gui(None, ['--engine', ENGINE])
    try:
        c = gui.connect()
        n = len(requested('/blue.html'))
        go_to(c, base + '/slow.html')
        time.sleep(0.3)
        ctrl(c, 't')
        soon(wait_for(c, W - 100, BAR + 10, 0xdee1e6, 15, 'the strip of tabs'), 'a new tab')
        go_to(c, base + '/blue.html')
        wait_for(c, 100, BAR + STRIP + 20, BLUE, 15, 'the second tab\'s page')
        assert len(requested('/blue.html')) == n + 1, 'the second tab asked more than once'
        ctrl(c, '1')
        update(c, 'the first tab')
        expect(c, 100, BAR + STRIP + 20, GREEN, 'the page that loaded behind')
    finally:
        gui.close()

def case_click_while_busy(base):
    """A click while the page's scripts are in the middle of something is heard after it."""
    gui = Gui(base + '/busy.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        wait_busy(gui)
        was = cpu(gui)
        c.click(100, BAR + 20)
        time.sleep(0.3)
        assert cpu(gui) > was + 0.1, 'the scripts were not busy after the click'
        wait_for(c, 100, BAR + 20, GREEN, 60, 'the click')
    finally:
        gui.close()

def case_image_often(base):
    """An image of 64 MB shown 31 times is held once."""
    gui = Gui(base + '/often.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        expect(c, 50, BAR + 20, GREEN, 'the image')
        assert peak(gui) < 600, f'{peak(gui):.0f} MB'
    finally:
        gui.close()

def case_canvas_budget(base):
    """64 canvases of 16 MB: a page holds five of them, and those past it draw nothing."""
    gui = Gui(base + '/canvases.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        expect(c, 100, BAR + 20, GREEN, 'five canvases drawn')
        assert peak(gui) < 400, f'{peak(gui):.0f} MB'
    finally:
        gui.close()

def fill_tabs(c, base, n=3):
    """Opens `n` more tabs that hold a lot each."""
    for k in range(n):
        ctrl(c, 't')
        wait_for(c, 20, BAR + STRIP + 20, 0xffffff, 15, 'an empty tab')
        go_to(c, base + '/heavy.html')
        wait_for(c, 100, BAR + STRIP + 20, BLUE, 20, f'heavy tab {k}')
        loads(c, 60)

def case_tab_rests(base):
    """A tab behind gives up its page when those after it need the memory, the oldest first; shown
    again, it loads and is where it was scrolled to."""
    gui = Gui(None, ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + '/resting.html')
        loads(c, 60)
        wheel(c, 16)
        for _ in range(8):
            wheel(c, 16)
        comes(c, 100, BAR + 60, GREEN, 10, 'the page below')
        n, m = len(requested('/resting.html')), len(requested('/heavy.html'))
        fill_tabs(c, base)
        assert peak(gui) < 900, f'{peak(gui):.0f} MB'
        ctrl(c, '4')
        assert len(requested('/heavy.html')) == m + 3, 'the last tab was let go'
        assert len(requested('/resting.html')) == n, 'loaded while behind'
        ctrl(c, '1')
        wait_for(c, 100, BAR + STRIP + 60, GREEN, 20, 'the place it was scrolled to')
        assert len(requested('/resting.html')) == n + 1, 'the first tab kept its page, or asked twice'
        loads_no_more(c)
        expect(c, 100, BAR + STRIP + 60, GREEN, 'the place, once loaded')
        assert peak(gui) < 900, f'{peak(gui):.0f} MB'
        idle(gui, 'afterwards')
    finally:
        gui.close()

def case_typed_tab_stays(base):
    """A tab with something typed in its page isn't let go."""
    gui = Gui(None, ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + '/typedin.html')
        loads(c, 60)
        c.click(50, BAR + 75)
        c.tap(ord('a'))
        time.sleep(0.5)
        n = len(requested('/typedin.html'))
        fill_tabs(c, base)
        ctrl(c, '1')
        wait_for(c, 100, BAR + STRIP + 20, RED, 20, 'the first tab')
        time.sleep(1)
        assert len(requested('/typedin.html')) == n, 'it was loaded again'
        assert peak(gui) < 1000, f'{peak(gui):.0f} MB'
    finally:
        gui.close()

def loads_no_more(c, seconds=30):
    """Waits until no loading strip is there."""
    until = time.time() + seconds
    while g.strip_shown(c):
        assert time.time() < until, 'still loading'
        c.request(True)
        c.sock.settimeout(1)
        try:
            c.message()
        except TimeoutError:
            pass

def case_fonts_shared(base):
    """Tabs whose pages have a web font share the browser's own fonts, 20 MB of them."""
    gui = Gui(None, ['--no-js'])
    try:
        c = gui.connect()
        before = peak(gui)
        for k in range(5):
            go_to(c, base + '/webfont.html')
            loads(c, 30)
            ctrl(c, 't')
            time.sleep(0.3)
        assert len(requested('/web.ttf')) > 0, 'the font was not asked for'
        assert peak(gui) < before + 100, f'{before:.0f} MB, then {peak(gui):.0f} MB'
    finally:
        gui.close()

def case_script_out_of_memory(base):
    """A script that fills the document gets an out-of-memory error it can catch, and goes on."""
    gui = Gui(None, ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + '/fills.html')
        comes(c, 100, BAR + 20, GREEN, 30, 'the script was told')
        assert peak(gui) < 1000, f'{peak(gui):.0f} MB'
    finally:
        gui.close()

def case_many_elements(base):
    """A page of 20,000 elements is laid out in under 900 MB."""
    gui = Gui(base + '/elements.html', ['--no-js'])
    try:
        gui.connect()
        assert peak(gui) < 900, f'{peak(gui):.0f} MB'
    finally:
        gui.close()

def case_many_properties(base):
    """3,000 elements that each declare 50 custom properties, not all as their parent's are, and
    inherit 400 share their values."""
    gui = Gui(base + '/properties.html', ['--no-js'])
    try:
        gui.connect()
        assert peak(gui) < 700, f'{peak(gui):.0f} MB'
    finally:
        gui.close()

def case_many_siblings(base):
    """Laying out a page of paragraphs takes time in proportion to them: not four times as long
    for twice as many."""
    took = []
    for n in (30000, 60000):
        SITE['/siblings.html'] = STYLE + '<p>x</p>' * n
        gui = Gui(base + '/siblings.html', ['--no-js'])
        try:
            took.append(cpu(gui))
        finally:
            gui.close()
    assert took[1] < 3 * took[0], f'{took[0]:.1f} s, then {took[1]:.1f} s'

def share(gui, seconds=5):
    """The share of a processor core the gui takes for a while."""
    was = cpu(gui)
    time.sleep(seconds)
    return (cpu(gui) - was) / seconds

def drain(c, seconds):
    """Asks for each change for a while, as a viewer does: how many came."""
    n, end = 0, time.time() + seconds
    while time.time() < end:
        c.request(True)
        c.sock.settimeout(0.5)
        try:
            c.message()
            n += 1
        except (TimeoutError, OSError):
            pass
        finally:
            c.sock.settimeout(20)
    return n

def wheel(c, button):
    """Four notches of the wheel: 16 is down, 8 up."""
    for _ in range(4):
        c.pointer(300, 300, button)
        c.pointer(300, 300, 0)

def light(gui, c, what, most=0.25, seconds=5):
    was = cpu(gui)
    n = drain(c, seconds)
    used = (cpu(gui) - was) / seconds
    assert used < most, f'{what}: {used:.2f} of a core'
    return n

def answers(c):
    """Another tab opens and closes at once."""
    ctrl(c, 't')
    soon(wait_for(c, W - 100, BAR + 10, 0xdee1e6, 15, 'the strip of tabs'), 'a new tab')
    ctrl(c, 'w')
    soon(wait_for(c, 20, BAR + 20, RED, 15, 'the page again'), 'closing it')

def runs_away(base, path, what, seconds=60):
    """The page at `path` is stopped, with the notice, while the window answers; it takes under
    10 s of processor time; a link works after."""
    gui = Gui(None, ['--engine', ENGINE])
    try:
        c = gui.connect()
        was = cpu(gui)
        go_to(c, base + path)
        wait_for(c, 20, BAR + 20, RED, 15, 'the page')
        time.sleep(1)
        answers(c)
        wait_for(c, W - 5, H - 10, NOTICE, seconds, f'{what}: the notice')
        used = cpu(gui) - was
        assert used < 14, f'{what}: {used:.1f} s of CPU'
        idle(gui, f'{what}, after the stop')
        c.click(30, BAR + 50 + 30 + 15)
        wait_for(c, 100, BAR + 20, GREEN, 10, 'a link after the stop')
    finally:
        gui.close()

def case_endless_interval(base):
    """A page that changes itself at every tick of a timer without a delay takes a share of a core,
    and goes on; behind another tab, nearly nothing."""
    gui = Gui(base + '/interval.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        comes(c, 100, BAR + 20, GREEN, 15, 'twenty ticks')
        assert light(gui, c, 'the timer') > 3, 'the page stopped changing'
        ctrl(c, 't')
        drain(c, 1)
        used = share(gui)
        assert used < 0.03, f'behind another tab: {used:.2f} of a core'
    finally:
        gui.close()

def case_same_again(base):
    """A script that sets things to what they are has nothing laid out or drawn."""
    gui = Gui(base + '/same.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        comes(c, 100, BAR + 20, GREEN, 10, 'the first change')
        drain(c, 1)
        assert light(gui, c, 'ten times a second, no change', most=0.05) == 0, 'an update came'
    finally:
        gui.close()

def case_endless_storm(base):
    """Timers that start two more each: the window answers, and a core isn't kept busy."""
    gui = Gui(base + '/storm.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        time.sleep(2)
        answers(c)
        light(gui, c, 'the storm')
        answers(c)
    finally:
        gui.close()

def case_endless_animation(base):
    """requestAnimationFrame that moves a box above 3,000 paragraphs, for ever."""
    gui = Gui(base + '/animation.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        time.sleep(1)
        assert light(gui, c, 'the animation') > 1, 'the box stopped'
    finally:
        gui.close()

def case_busy_workers(base):
    """50 workers with a timer each: they are heard, for a share of a core."""
    gui = Gui(base + '/workers.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        comes(c, 100, BAR + 20, GREEN, 30, 'a hundred messages')
        light(gui, c, 'the workers')
    finally:
        gui.close()

def case_runaway_microtasks(base):
    runs_away(base, '/microtasks.html', 'microtasks')

def case_runaway_regexp(base):
    runs_away(base, '/regexp.html', 'a regular expression')

def case_runaway_worker(base):
    runs_away(base, '/workerloop.html', 'a worker')

def case_runaway_layout(base):
    """A page whose layout never ends: the window answers, says that it was stopped, and shows
    another page."""
    gui = Gui(None, ['--no-js'])
    try:
        c = gui.connect()
        was = cpu(gui)
        go_to(c, base + '/longlayout.html')
        time.sleep(1.5)
        ctrl(c, 't')
        soon(wait_for(c, W - 100, BAR + 10, 0xdee1e6, 15, 'the strip of tabs'), 'a new tab')
        ctrl(c, 'w')
        wait_for(c, W - 5, H - 10, NOTICE, 60, 'the notice')
        used = cpu(gui) - was
        assert used < 14, f'{used:.1f} s of CPU'
        idle(gui, 'after the stop')
        go_to(c, base + '/green.html')
        wait_for(c, 100, BAR + 20, GREEN, 10, 'the next page')
        assert not near(at(c, W - 5, H - 10), NOTICE), 'the notice stayed on the next page'
    finally:
        gui.close()

def case_runaway_painting(base):
    """A page that takes minutes to draw: the window answers meanwhile; the drawing is stopped, with
    a notice, and what there is of it is shown, also once its tab is shown again; the process
    idles, after a scroll too; and a link works."""
    gui = Gui(None, ['--engine', ENGINE])
    try:
        c = gui.connect()
        was = cpu(gui)
        go_to(c, base + '/longpainting.html')
        wait_busy(gui)
        ctrl(c, 't')
        soon(wait_for(c, W - 100, BAR + 10, 0xdee1e6, 15, 'the strip of tabs'), 'a new tab')
        ctrl(c, 'w')
        for what in 'the page', 'its tab shown again':
            wait_for(c, 20, BAR + 20, RED, 20, what)
            wait_for(c, W - 5, H - 10, NOTICE, 5, f'{what}: the notice')
            idle(gui, f'{what}, after the stop')
            wheel(c, 16)
            drain(c, 1)
            idle(gui, f'{what}, after a scroll')
            wheel(c, 8)
            ctrl(c, 't')
            wait_for(c, W - 100, BAR + 10, 0xdee1e6, 15, 'the strip of tabs')
            ctrl(c, 'w')
        used = cpu(gui) - was
        assert used < 24, f'two drawings: {used:.1f} s of CPU'
        wait_for(c, 20, BAR + 20, RED, 20, 'the page once more')
        c.click(30, BAR + 50 + 30 + 15)
        wait_for(c, 100, BAR + 20, GREEN, 10, 'a link after the stop')
    finally:
        gui.close()

def case_painting_left(base):
    """One that is being drawn when its tab is left doesn't keep the next tab from being drawn."""
    gui = Gui(None, ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + '/longpainting.html')
        started = time.time()
        while cpu(gui) < 2:
            assert time.time() < started + 15, 'the page is not being drawn'
            drain(c, 0.2)
        ctrl(c, 't')
        go_to(c, base + '/green.html')
        soon(wait_for(c, 100, BAR + STRIP + 20, GREEN, 60, 'the other tab'), 'the other tab')
        idle(gui, 'with the other tab shown')
    finally:
        gui.close()

def case_runaway_navigation(base):
    """Pages that go to themselves, or to each other, are stopped after twenty loads that the user
    didn't ask for; the notice says so, and a link starts anew."""
    for path in ('/reloads.html', '/ping.html'):
        gui = Gui(None, ['--engine', ENGINE])
        try:
            c = gui.connect()
            n = len(requested(path))
            go_to(c, base + path)
            wait_for(c, W - 5, H - 10, NOTICE, 60, f'{path}: the notice')
            idle(gui, f'{path}, after the stop')
            assert 5 <= len(requested(path)) - n <= 21, f'{path}: {len(requested(path)) - n} requests'
            c.click(30, BAR + 50 + 30 + 15)
            wait_for(c, 100, BAR + 20, GREEN, 10, 'a link after the stop')
        finally:
            gui.close()

def case_loads_side_by_side(base):
    """A load whose script never ends doesn't hold up another tab's."""
    gui = Gui(None, ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + '/runawayload.html')
        wait_for(c, 100, BAR + 20, RED, 15, 'the page as parsed')
        ctrl(c, 't')
        wait_for(c, W - 100, BAR + 10, 0xdee1e6, 15, 'the strip of tabs')
        go_to(c, base + '/blue.html')
        soon(wait_for(c, 100, BAR + STRIP + 20, BLUE, 8, 'the second tab\'s page'), 'the second tab')
    finally:
        gui.close()

def case_fetch_off_window(base):
    """While a script's fetch waits for a slow server, the page scrolls and tabs open."""
    gui = Gui(base + '/lazy.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        time.sleep(0.5)
        wheel(c, 16)
        soon(wait_for(c, 20, BAR + 20, 0xffffff, 10, 'the page below'), 'scrolling')
        wheel(c, 8)
        answers(c)
        wait_for(c, 100, BAR + 20, BLUE, 20, 'what was fetched')
    finally:
        gui.close()

def case_scroll_during_layout(base):
    """A page of 20,000 paragraphs that is being laid out again scrolls meanwhile."""
    gui = Gui(base + '/grows.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        time.sleep(0.6)
        wheel(c, 16)
        soon(wait_for(c, 20, BAR + 20, 0xffffff, 10, 'the page below'), 'scrolling')
        wheel(c, 8)
        wait_for(c, 20, BAR + 20, BLUE, 30, 'the change')
    finally:
        gui.close()

def case_many_lines(base):
    """Four times as many blocks of inline elements take about four times as long, not sixteen."""
    took = []
    for n in (10000, 40000):
        gui = Gui(None, ['--no-js'])
        try:
            c = gui.connect()
            before = cpu(gui)
            go_to(c, base + f'/lines{n}.html')
            loads(c, 60)
            took.append(cpu(gui) - before)
        finally:
            gui.close()
    assert took[1] < 8 * took[0], '%.2f s of CPU, then %.2f s' % tuple(took)

def case_many_questions(base):
    """A script that asks a large document small things (an element by its id, a node's text, whether
    one matches, events in depth) goes through all of it for none of them."""
    gui = Gui(None, ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + '/questions.html')
        loads(c, 60)
        assert near(at(c, 100, BAR + 20), GREEN), 'the script failed: %06x' % at(c, 100, BAR + 20)
        assert cpu(gui) < 6, '%.2f s of CPU' % cpu(gui)
    finally:
        gui.close()

def case_many_apart(base):
    """Pages with many boxes over the others are drawn in a moment."""
    for page in ('/clipped.html', '/apart.html'):
        gui = Gui(None, ['--no-js'])
        try:
            c = gui.connect()
            go_to(c, base + page)
            loads(c, 60)
            assert near(at(c, 100, BAR + 20), RED), page
            assert cpu(gui) < 6, '%s: %.2f s of CPU' % (page, cpu(gui))
        finally:
            gui.close()

def loads(c, seconds):
    """Waits until the loading strip has come and gone."""
    until, seen = time.time() + seconds, None
    while seen is None or time.time() - seen < 0.5:
        assert time.time() < until, 'still loading'
        c.request(True)
        c.sock.settimeout(1)
        try:
            c.message()
        except TimeoutError:
            pass
        if g.strip_shown(c):
            seen = time.time()

def case_inner_html(base):
    """25,000 elements put in and taken out at once take a moment, not a minute."""
    gui = Gui(None, ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + '/inner.html')
        comes(c, 100, BAR + 20, GREEN, 15, 'the script\'s end')
        assert cpu(gui) < 6, '%.2f s of CPU' % cpu(gui)
    finally:
        gui.close()

def case_too_many(base):
    """A page with more nodes than are laid out gets a notice, and takes no memory for them."""
    gui = Gui(None, ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + '/toomany.html')
        comes(c, W - 5, H - 10, NOTICE, 40, 'the notice')
        for l in open(f'/proc/{gui.p.pid}/status'):
            if l.startswith('VmHWM'):
                assert int(l.split()[1]) < 1e6, l
        idle(gui, 'given up')
    finally:
        gui.close()

def case_small_pages_that_grow(base):
    """What styling adds counts too: generated content, custom properties, the attributes copied."""
    for name in ('generated', 'properties', 'attributes'):
        gui = Gui(None, ['--engine', ENGINE])
        try:
            c = gui.connect()
            go_to(c, f'{base}/grows/{name}.html')
            comes(c, W - 5, H - 10, NOTICE, 60, f'the notice for {name}')
            assert peak(gui) < 1000, f'{name}: {peak(gui):.0f} MB'
        finally:
            gui.close()

def case_hover_is_answered(base):
    """What pointing at something starts (a transition) is shown to its end at once, whatever the
    page has used of its share, and a viewer that asks for whole windows all the time costs it none."""
    gui = Gui(None, ['--no-js'])
    try:
        c = gui.connect()
        go_to(c, base + '/hovermenu.html')
        loads(c, 60)
        until = time.time() + 6
        while time.time() < until:
            c.request(False)
            c.message()
        assert near(at(c, 300, BAR + 20), RED), '%06x' % at(c, 300, BAR + 20)
        c.pointer(300, BAR + 20, 0)
        took = wait_for(c, 300, BAR + 20, GREEN, 60, 'the end of the transition')
        assert took < 4, 'the transition took %.1f s' % took
    finally:
        gui.close()

def case_strip_until_answered(base):
    """A click the page hears late (it is being laid out for the pointer) shows the strip meanwhile."""
    gui = Gui(None, ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + '/hovered.html')
        loads(c, 60)
        assert near(at(c, 100, BAR + 100), RED), 'the page: %06x' % at(c, 100, BAR + 100)
        c.click(30, BAR + 25)
        start, seen = time.time(), None
        while not near(at(c, 100, BAR + 20), GREEN):
            now = time.time() - start
            if g.strip_shown(c):
                seen = now
            assert now < 30, 'the click was lost'
            assert now < 0.5 or seen is not None and now - seen < 0.5, 'nothing says that the click was heard, %.1f s after it' % now
            c.request(True)
            c.sock.settimeout(1)
            try:
                c.message()
            except TimeoutError:
                pass
        assert time.time() - start > 0.6, 'too soon to tell'
    finally:
        gui.close()

def case_strip_until_shown(base):
    """The loading strip runs until the page is laid out and drawn, not only until it has come."""
    gui = Gui(None, ['--no-js'])
    try:
        c = gui.connect()
        go_to(c, base + '/longpage.html')
        until, seen = time.time() + 30, None
        while at(c, 20, BAR + 20) != RED:
            if g.strip_shown(c):
                seen = time.time()
            # (It is out of sight for a moment at each turn.)
            assert seen is None or time.time() - seen < 0.4, 'the strip ended before the page was there'
            assert time.time() < until, 'the page never came'
            c.request(True)
            c.message()
        assert seen, 'no strip'
        while g.strip_shown(c):
            assert time.time() < until, 'the strip runs on'
            c.request(True)
            c.message()
        idle(gui, 'once loaded')
    finally:
        gui.close()

CASES = [(n[5:], f) for n, f in sorted(globals().items()) if n.startswith('case_')]

def main():
    snapshot.make(ENGINE)
    ap = argparse.ArgumentParser()
    ap.add_argument('-k')
    a = ap.parse_args()
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), g.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_address[1]}'
    run = [(n, f) for n, f in CASES if not a.k or a.k in n]
    passed = 0
    for name, f in run:
        t = time.time()
        try:
            f(base)
            passed += 1
            print(f'pass  {name}  ({time.time() - t:.1f}s)', flush=True)
        except Exception as e:
            print(f'FAIL  {name}: {type(e).__name__}: {e}', flush=True)
    print(f'{passed}/{len(run)} heavy-page GUI tests passed')
    sys.exit(0 if passed == len(run) else 1)

if __name__ == '__main__':
    main()
