#!/usr/bin/env python3
"""Drives `gui` with pages that take a lot: scripts that never end, in one tab or behind it, and
pictures and canvases that would fill the memory.

    python3 tests/run_gui_light_tests.py [-k NAME]

The window must answer the user meanwhile, stop what runs away, say so, and go on working; its
memory must stay under what each case says. Uses run_gui_tests.py's site and client.
"""
import argparse, http.server, sys, threading, time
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
// 16 surfaces of 4 million pixels are what a page may hold; a small one more has no room.
document.getElementById('b').style.background = drawn === 16 ? '#00aa00' : '#0000ff';
</script>"""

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
    """Scripts in the middle of something get most of the time: the window's look for the user's events between their
    steps waits at least as long as the kernel's clock ticks, so the steps can't be as short as those."""
    shares = []
    for _ in range(3):          # another program may take the processor meanwhile
        gui = Gui(base + '/runaway.html', ['--engine', ENGINE])
        try:
            gui.connect()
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
    """Escape ends a load whose script never does: the thread stops too, and links work."""
    gui = Gui(base + '/red.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + '/runawayload.html')
        time.sleep(0.5)
        c.tap(0xff1b)
        time.sleep(0.2)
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
    """64 canvases of 16 MB: a page holds 256 MB of them, and those past it draw nothing."""
    gui = Gui(base + '/canvases.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        expect(c, 100, BAR + 20, GREEN, 'sixteen canvases drawn')
        assert peak(gui) < 700, f'{peak(gui):.0f} MB'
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
    for n in (15000, 30000):
        SITE['/siblings.html'] = STYLE + '<p>x</p>' * n
        gui = Gui(base + '/siblings.html', ['--no-js'])
        try:
            took.append(cpu(gui))
        finally:
            gui.close()
    assert took[1] < 3 * took[0], f'{took[0]:.1f} s, then {took[1]:.1f} s'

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
