#!/usr/bin/env python3
"""CSS transitions in the window (`gui`), over VNC in real time: that they are started by the
pointer, the focus and a script's change of class, move, come to their end and stop, and that a
page at rest is neither laid out nor costs processor time. (What each moment looks like is
`run_transition_tests.py`'s.) And `overflow: hidden` on the page keeps its reader from scrolling it.

    tests/run_gui_moving_tests.py [-k WORDS]
"""
import http.server, os, sys, threading, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import snapshot
import run_gui_tests as g

BAR, RED, GREEN, BLUE, WHITE = g.BAR, g.RED, g.GREEN, g.BLUE, g.WHITE
STYLE = '<!DOCTYPE html><style>body { margin: 0; background: #fff } div { height: 50px }</style>'

g.SITE['/moving/hover.html'] = STYLE + """<style>
#a { width: 100px; background: #ff0000; transition: width .8s linear } #a:hover { width: 500px }
#m { width: 100px; background: #0000ff }
#m > a { display: block; width: 100px; height: 50px; margin-left: 100px; background: #00aa00; visibility: hidden; transition: visibility 0s linear .8s }
#m:hover > a { visibility: visible; transition-delay: 0s }
</style><div id=a></div><div></div><div id=m><a href=/moving/next.html></a></div>"""
g.SITE['/moving/next.html'] = STYLE + '<div style="background: #00aa00"></div>'
g.SITE['/moving/focus.html'] = STYLE + """<style>
input { display: block; margin: 0; width: 200px; height: 30px } #b { background: #ff0000; width: 200px; transition: background-color .5s steps(2, jump-none) .3s }
input:focus + #b { background: #00aa00 }
</style><input><div id=b></div>"""
g.SITE['/moving/class.html'] = STYLE + """<style>
#b { background: #ff0000; width: 100px; transition: margin-left .8s linear } #b.on { margin-left: 400px }
#h { background: #0000ff; width: 200px }
</style><div id=h onclick="document.getElementById('b').className = document.getElementById('b').className ? '' : 'on'"></div><div id=b></div>"""
g.SITE['/moving/locked.html'] = STYLE + """<style>html { overflow: hidden } div { height: 2000px }</style>
<div style="background: #ff0000"></div><div style="background: #0000ff"></div>"""
g.SITE['/moving/body.html'] = g.SITE['/moving/locked.html'].replace('html {', 'body {')
g.SITE['/moving/free.html'] = g.SITE['/moving/locked.html'].replace('html {', 'html { overflow: auto } body {')

g.SITE['/moving/busy.html'] = STYLE + """<style>
#b { background: #ff0000; width: 100px; transition: margin-left 3s linear } #b.on { margin-left: 400px }
#h { background: #0000ff; width: 200px }
</style><div id=h></div><div id=b></div><script>
const h = document.getElementById('h');
h.onclick = () => {
  document.getElementById('b').className = 'on';
  setTimeout(() => {
    h.style.background = '#ff0000';
    let n = 0;
    for (let i = 0; i < 2000000; i++) n += i;
    h.style.background = '#00aa00';
  }, 300);
};
</script>"""

BOTH = (['--no-js'], ['--engine', g.ENGINE])


def watch(c, seconds, look):
    """What `look()` sees, over and over, with when it was seen."""
    began, seen = time.time(), []
    while time.time() - began < seconds:
        c.request(True)
        c.sock.settimeout(0.05)
        try:
            c.message()
        except (TimeoutError, OSError):
            pass
        finally:
            c.sock.settimeout(20)
        seen.append((time.time() - began, look()))
    return seen


def edge(c, y, color):
    """How far right the run of `color` that row `y` starts with, or has first, reaches."""
    right = -1
    for x in range(0, g.W, 4):
        if g.near(g.at(c, x, y), color):
            right = x
        elif right >= 0:
            break
    return right


def rises(seen, low, high, what):
    """Checks that what was watched goes from `low` to `high` by steps in between."""
    values = [v for _, v in seen]
    between = sorted({v for v in values if low + 8 < v < high - 8})
    assert values[-1] >= high - 8, '%s: ended at %s' % (what, values[-1])
    assert len(between) >= 3, '%s: only %s between' % (what, between)
    kept = [v for v in values if v >= 0]
    assert kept == sorted(kept), '%s: it went back: %s' % (what, kept)


def spent(gui):
    """The processor time a gui has used, in seconds."""
    f = open('/proc/%d/stat' % gui.p.pid).read().rsplit(')', 1)[1].split()
    return (int(f[11]) + int(f[12])) / os.sysconf('SC_CLK_TCK')


def case_hover(base):
    """A width grows while the pointer is over it, and goes back from where it is when it leaves."""
    for args in BOTH:
        gui = g.Gui(base + '/moving/hover.html', args)
        try:
            c = gui.connect()
            assert edge(c, BAR + 25, RED) == 96, 'at rest'
            c.pointer(50, BAR + 25)
            rises(watch(c, 1.5, lambda: edge(c, BAR + 25, RED)), 100, 500, 'over it (%s)' % args[0])
            c.pointer(700, BAR + 300)
            watch(c, 0.4, lambda: 0)
            c.pointer(50, BAR + 25)
            seen = [v for _, v in watch(c, 1.2, lambda: edge(c, BAR + 25, RED))]
            assert 120 < min(seen) < 480, 'turned round at its end, or cut short: %s' % min(seen)
            assert seen[-1] >= 492, 'not back at full width'
        finally:
            gui.close()


def case_menu(base):
    """A menu that hides after a delay can be reached meanwhile, then is gone and takes no click."""
    for args in BOTH:
        gui = g.Gui(base + '/moving/hover.html', args)
        try:
            c = gui.connect()
            g.expect(c, 150, BAR + 125, WHITE, 'hidden at first')
            c.pointer(50, BAR + 125)
            g.update(c, 'open')
            g.expect(c, 150, BAR + 125, GREEN, 'shown at once')
            c.pointer(700, BAR + 300)
            seen = watch(c, 1.5, lambda: g.near(g.at(c, 150, BAR + 125), GREEN))
            gone = [at for at, shown in seen if not shown]
            assert gone and 0.6 < gone[0] < 1.3, 'hidden after %s s, not 0.8' % (gone[:1],)
            g.Handler.log.clear()
            c.click(150, BAR + 125)
            time.sleep(0.5)
            assert not any('next' in str(x) for x in g.Handler.log), 'a hidden link was followed'
            c.pointer(50, BAR + 125)
            g.update(c, 'open again')
            c.click(150, BAR + 125)
            time.sleep(0.5)
            assert any('next' in str(x) for x in g.Handler.log), 'the link of the menu was not followed'
        finally:
            gui.close()


def case_focus(base):
    """The focus starts one; after the delay, its color has one step in between."""
    gui = g.Gui(base + '/moving/focus.html', ['--no-js'])
    try:
        c = gui.connect()
        c.click(50, BAR + 15)
        seen = watch(c, 1.4, lambda: g.at(c, 100, BAR + 55))
        colors = []
        for _, v in seen:
            if not colors or colors[-1] != v:
                colors.append(v)
        assert g.near(colors[0], RED) and g.near(colors[-1], GREEN), ['%06x' % v for v in colors]
        first = [at for at, v in seen if not g.near(v, RED)][0]
        assert first > 0.25, 'it started after %.2f s, before its delay' % first
    finally:
        gui.close()


def case_class(base):
    """A script's change of class starts one, and another turns it round."""
    gui = g.Gui(base + '/moving/class.html', ['--engine', g.ENGINE])
    try:
        c = gui.connect()
        c.click(50, BAR + 25)
        rises(watch(c, 1.6, lambda: edge(c, BAR + 75, RED)), 100, 500, 'class on')
        c.click(50, BAR + 25)
        watch(c, 0.4, lambda: 0)
        middle = edge(c, BAR + 75, RED)
        assert 110 < middle < 490, 'not on its way back: %d' % middle
        watch(c, 1.0, lambda: 0)
        assert edge(c, BAR + 75, RED) == 96, 'not back'
    finally:
        gui.close()


def case_behind(base):
    """While another tab's page loads, which has the only fetcher, the page shown moves as ever."""
    gui = g.Gui(base + '/moving/hover.html', ['--no-js'])
    slow, g.SLOW = g.SLOW, 4
    try:
        c = gui.connect()
        g.ctrl(c, 't')
        g.update(c, 'a new tab')
        g.go_to(c, base + '/slow.html')
        time.sleep(0.3)
        g.ctrl(c, '1')
        g.update(c, 'the first tab')
        row = BAR + g.STRIP + 25
        assert edge(c, row, RED) == 96, 'at rest'
        c.pointer(50, row)
        rises(watch(c, 1.5, lambda: edge(c, row, RED)), 100, 500, 'over it')
        time.sleep(2.5)                    # for the slow page, which the server still sends
    finally:
        g.SLOW = slow
        gui.close()


def case_busy(base):
    """What a script has half done isn't shown for a transition that goes on meanwhile, and the
    transition gets to its end."""
    gui = g.Gui(base + '/moving/busy.html', ['--engine', g.ENGINE])
    try:
        c = gui.connect()
        c.click(50, BAR + 25)
        seen = watch(c, 8, lambda: (g.at(c, 100, BAR + 25), edge(c, BAR + 75, RED)))
        colors = [v[0] for _, v in seen]
        assert not any(g.near(v, RED) for v in colors), 'the page was shown half done'
        assert g.near(colors[-1], GREEN), 'the script did not end: %06x' % colors[-1]
        assert seen[-1][1][1] >= 492, 'the transition ended at %s' % seen[-1][1][1]
    finally:
        gui.close()


def case_rest(base):
    """Once a transition is over, the page is laid out no more and uses no processor time."""
    env = dict(os.environ, HOGNOSE_TRACE_LAYOUT='1')
    for args in BOTH:
        gui = g.Gui(base + '/moving/hover.html', args, env=env)
        try:
            c = gui.connect()
            c.pointer(50, BAR + 25)
            watch(c, 1.6, lambda: 0)
            before = spent(gui)
            os.set_blocking(gui.p.stderr.fileno(), False)
            assert (gui.p.stderr.read() or b'').count(b'laid out') > 5, 'it was not laid out while it moved'
            c.request(True)
            time.sleep(1.5)
            assert spent(gui) - before <= 0.03, 'it used %.2f s of processor time at rest' % (spent(gui) - before)
            assert not (gui.p.stderr.read() or b'').count(b'laid out'), 'it was laid out at rest'
        finally:
            gui.close()


def case_locked(base):
    """`overflow: hidden` on the root, or on the body of a root that says nothing, keeps the
    wheel and the keys from scrolling the page; on the body of a root that scrolls, it doesn't."""
    for page, moves in [('locked', False), ('body', False), ('free', True)]:
        gui = g.Gui(base + '/moving/%s.html' % page, ['--no-js'])
        try:
            c = gui.connect()
            c.tap(0xff57)                      # End
            watch(c, 0.5, lambda: 0)
            g.expect(c, 100, BAR + 200, BLUE if moves else RED, 'End on %s.html' % page)
            for _ in range(100):               # up from the end, or down from the top
                c.pointer(100, BAR + 100, 8 if moves else 16)
                c.pointer(100, BAR + 100, 0)
            watch(c, 0.8, lambda: 0)
            g.expect(c, 100, BAR + 200, RED, 'the wheel on %s.html' % page)
        finally:
            gui.close()


def main():
    words = sys.argv[sys.argv.index('-k') + 1] if '-k' in sys.argv else ''
    snapshot.make(g.ENGINE)
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), g.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = 'http://127.0.0.1:%d' % server.server_address[1]
    failed = 0
    for name, f in [(n[5:], f) for n, f in sorted(globals().items()) if n.startswith('case_') and words in n]:
        try:
            f(base)
            print('pass ', name)
        except Exception as e:
            failed += 1
            print('FAIL ', name, type(e).__name__, e)
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
