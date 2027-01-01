#!/usr/bin/env python3
"""Drives `gui` with two tabs of one site at work at once, and looks at what they share: the
cookies (`loader/src/shared.rt`).

    python3 tests/run_gui_shared_tests.py [-k NAME]

A page's scripts work on a copy of the cookies, a step at a time, while another tab's responses set
some: what the two did is then put together, and a script must not get at a cookie that way that
it couldn't get at otherwise. Uses run_gui_tests.py's client, and a site of its own that says which
cookies each request had.
"""
import argparse, http.server, sys, threading, time
import snapshot
from run_gui_tests import BAR, ENGINE, H, STRIP, STYLE, W, Gui, block, ctrl, go_to
from run_gui_light_tests import NOTICE, wait_busy, wait_for

SEEN = {}       # path: the Cookie header of the last request for it
CAME = {}       # path: when it was answered


def written(what):
    """A page that is red and, half a second later, has its script do `what` without end."""
    return STYLE + block('#ff0000') + f'<script>setTimeout(() => {{ for (let i = 0; ; i++) {{ {what} }} }}, 500)</script>'


N = 16
NAMES = '[' + ', '.join(f'"x{k}"' for k in range(N)) + ']'
PAGES = {       # path: (body, its Set-Cookie headers)
    '/first.html': (STYLE + block('#ff0000'), ['d=old; Path=/']),
    '/overwrites.html': (written(f"for (const x of {NAMES}) document.cookie = x + '=script' + i + '; path=/'"), []),
    '/deletes.html': (written(f"for (const x of {NAMES}) document.cookie = x + '=' + i + '; path=/' + (i % 2 ? '; max-age=0' : ''); for (let j = 0; j < 4e5; j++);"), []),
    '/other.html': (written("document.cookie = 'mine=' + i % 2 + '; path=/'"), []),
    '/see.html': (STYLE + block('#0000ff'), []),
}
# A page whose frames come one after another, each with a cookie of its own: HttpOnly ones, and plain ones.
for name, more in ('signs', '; HttpOnly'), ('plain', ''):
    PAGES[f'/{name}.html'] = (STYLE + block('#00aa00') + ''.join(f'<iframe src=/{name}{k}.html></iframe>' for k in range(N)), [])
    for k in range(N):
        PAGES[f'/{name}{k}.html'] = ('<p>frame', [f'x{k}=server; Path=/{more}'])


def delay(path):
    """How long the server takes to answer, in seconds."""
    return 0 if not path.startswith(('/signs', '/plain')) else 2 if path in ('/signs.html', '/plain.html') else 0.5


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        SEEN[self.path] = self.headers.get('Cookie', '')
        body, cookies = PAGES.get(self.path, ('', []))
        time.sleep(delay(self.path))
        CAME[self.path] = time.time()
        self.send_response(200 if body else 404)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Cache-Control', 'no-store')
        for c in cookies:
            self.send_header('Set-Cookie', c)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *a):
        pass


def both(base, busy, sets):
    """The cookies the server sees after page `sets` came in a tab while the script of page `busy`
    ran in the one before it."""
    SEEN.clear()
    CAME.clear()
    gui = Gui(base + '/first.html', ['--engine', ENGINE])
    try:
        c = gui.connect()
        go_to(c, base + sets)
        ctrl(c, 't')
        go_to(c, base + busy)
        wait_busy(gui)
        assert sets not in CAME, f'{sets} came before the script ran'
        # The script is stopped, long after the page came.
        wait_for(c, W - 5, H - 10, NOTICE, 90, 'the notice')
        last = sets.replace('.html', f'{N - 1}.html')
        assert last in CAME and CAME[last] < time.time() - 1, f'{last} came after the script ran'
        go_to(c, base + '/see.html')
        wait_for(c, 100, BAR + STRIP + 20, 0x0000ff, 20, 'the page that looks')
        return dict(x.split('=', 1) for x in SEEN['/see.html'].split('; ') if x)
    finally:
        gui.close()


def case_http_only_kept(base):
    """A script that keeps writing cookies doesn't replace the HttpOnly ones that responses set meanwhile."""
    seen = both(base, '/overwrites.html', '/signs.html')
    assert [seen.get(f'x{k}') for k in range(N)] == ['server'] * N, f'the server sees {seen}'


def case_http_only_not_deleted(base):
    """Nor does one that keeps deleting them take away the HttpOnly ones that replaced them."""
    seen = both(base, '/deletes.html', '/signs.html')
    assert [seen.get(f'x{k}') for k in range(N)] == ['server'] * N, f'the server sees {seen}'


def case_both_written(base):
    """What the script and the responses set under different names is all kept."""
    seen = both(base, '/other.html', '/plain.html')
    assert [seen.get(f'x{k}') for k in range(N)] == ['server'] * N and seen.get('mine') in ('0', '1') and seen.get('d') == 'old', f'the server sees {seen}'


CASES = [(n[5:], f) for n, f in list(globals().items()) if n.startswith('case_')]


def main():
    snapshot.make(ENGINE)
    ap = argparse.ArgumentParser()
    ap.add_argument('-k')
    a = ap.parse_args()
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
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
    print(f'{passed}/{len(run)} shared-state GUI tests passed')
    sys.exit(0 if passed == len(run) else 1)


if __name__ == '__main__':
    main()
