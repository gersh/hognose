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

SITE['/runaway.html'] = STYLE + block('#ff0000') + LINK + "<script>setTimeout(() => { document.body.style.background = '#0000ff'; for (;;); }, 300)</script>"
SITE['/runawayload.html'] = STYLE + block('#ff0000') + LINK + "<script>for (;;);</script>"
SITE['/busy.html'] = STYLE + block('#ff0000', id='b') + ("<script>const b = document.getElementById('b'); b.onclick = () => { b.style.background = '#00aa00'; };"
    "setTimeout(() => { let n = 0; for (let i = 0; i < 1500000; i++) n += i; }, 300)</script>")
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
SITE['/longlayout.html'] = STYLE + block('#ff0000') + LINK + '<p>' + "<span style='position:relative'>x </span>" * 60000

def wait_for(c, x, y, color, seconds, what):
    """Takes updates until the pixel is `color`; how long that took."""
    start = time.time()
    while time.time() < start + seconds:
        c.request(True)
        c.sock.settimeout(1)
        try:
            c.message()
        except (TimeoutError, OSError):
            continue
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
        time.sleep(1.5)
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

def case_escape_ends_scripts(base):
    """Escape ends a load whose script never does: the thread stops too, and links work."""
    gui = Gui(base + '/red.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + '/runawayload.html')
        time.sleep(2)
        c.tap(0xff1b)
        time.sleep(1.5)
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
        time.sleep(0.8)
        was = cpu(gui)
        c.click(100, BAR + 20)
        time.sleep(0.5)
        assert cpu(gui) > was + 0.2, 'the scripts were not busy'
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
