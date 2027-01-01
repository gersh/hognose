#!/usr/bin/env python3
"""Drives `gui --x11`, the browser in its own window on an X server, on Xvfb: it draws the page
there, takes typing and clicks (sent with XTEST), scrolls with the wheel, lays the page out again
when the window changes size, ends when the window manager asks it to close, and connects with
an Xauthority cookie, pastes from and copies to the X clipboard, and shows a hand over links and a text bar over
fields.

    python3 tests/run_x11_tests.py [-k NAME] [--show DIR]

Needs Xvfb and python-xlib (`pip install python-xlib`); without them the cases are skipped and
it says so. Pixels are read back from the X server (GetImage on the root window), where pages
paint known colours at known places.
"""
import argparse, os, socket, struct, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUI = os.path.join(ROOT, 'bazel-bin/gui/gui')
W, H, BAR = 640, 480, 36
RED, GREEN, BLUE, WHITE, BLACK = 0xff0000, 0x00aa00, 0x0000ff, 0xffffff, 0x000000

try:
    from Xlib import X, XK, display as xdisplay, protocol
    from Xlib.ext import xtest
except ImportError:
    X = None


def block(color, h=50, extra=''):
    return f"<div style='height:{h}px; background:{color}{extra}'></div>"


STYLE = "<style>body{margin:0; font-family:'DejaVu Sans'} input{font-family:'DejaVu Sans'}</style>"
PAGES = {
    'first.html': STYLE + "<a href='second.html' style='display:block; height:60px; background:#ff0000'>go</a>"
                  + "<input id=q style='display:block; width:300px; height:30px; font-size:20px; border:1px solid #000'>",
    'second.html': STYLE + block('#00aa00', 200),
    'long.html': STYLE + block('#ff0000', 100) + block('#0000ff', 2000),
    'styled.html': STYLE + "<div style='height:60px; background:#ff0000; cursor:pointer'>button</div>"
                   + "<a href='x.html' style='display:block; height:60px; background:#00aa00; cursor:default'>link</a>"
                   + "<div style='height:60px; background:#0000ff; cursor:text'>words</div>",
    'text.html': STYLE + "<p style='font-size:30px; margin:0'>Copy me now</p>",
    'right.html': STYLE + "<div style='position:absolute; right:0; top:0; width:50px; height:50px; background:#0000ff'></div>",
}

failures = []
failed = [0]


def report(before, name):
    if len(failures) > before:
        failed[0] += 1
        print('FAIL', name)
    else:
        print('ok  ', name)


def check(ok, what):
    if not ok:
        failures.append(what)
        print('  FAIL', what)


class Session:
    """An Xvfb server, the browser in a window there, and an Xlib connection to look and act."""

    def __init__(self, page, folder, number, auth=None, cookie_env=True):
        self.number = number
        self.d = f':{number}'
        cmd = ['Xvfb', self.d, '-screen', '0', '1000x800x24', '-nolisten', 'tcp']
        if auth:
            cmd += ['-auth', auth]
        # Now and then Xvfb ends as it starts, by itself: then it is started again.
        for _ in range(5):
            self.x = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if self.listens(10):
                break
            self.x.kill()
            self.x.wait()
        env = dict(os.environ, DISPLAY=self.d)
        env.pop('XAUTHORITY', None)
        env['HOME'] = folder
        if auth and cookie_env:
            env['XAUTHORITY'] = auth
        self.g = subprocess.Popen([GUI, '--x11', '--no-js', '--size', f'{W}x{H}', 'file://' + os.path.join(folder, page)],
                                  cwd=ROOT, env=env, stderr=subprocess.PIPE)
        self.c = None
        if auth:
            os.environ['XAUTHORITY'] = auth
        for _ in range(100):
            try:
                self.c = xdisplay.Display(self.d)
                break
            except Exception:
                time.sleep(0.1)
        time.sleep(1.5)

    def listens(self, seconds):
        """Whether the server takes connections, once it does or has ended."""
        deadline = time.time() + seconds
        while self.x.poll() is None and time.time() < deadline:
            time.sleep(0.1)
            with socket.socket(socket.AF_UNIX) as s:
                try:
                    s.connect(f'/tmp/.X11-unix/X{self.number}')
                except OSError:
                    continue
            time.sleep(0.2)
            return self.x.poll() is None
        return False

    def pixel(self, x, y):
        raw = self.c.screen().root.get_image(x, y, 1, 1, X.ZPixmap, 0xffffffff).data
        b, g, r = raw[0], raw[1], raw[2]
        return (r << 16) | (g << 8) | b

    def near(self, x, y, color, tol=24):
        p = self.pixel(x, y)
        return all(abs(((p >> s) & 255) - ((color >> s) & 255)) <= tol for s in (0, 8, 16))

    def window(self):
        """The browser's window, by its title."""
        root = self.c.screen().root
        for w in root.query_tree().children:
            name = w.get_wm_name()
            if name == 'Hognose' or name == b'Hognose':
                return w
        return None

    def click(self, x, y, button=1):
        xtest.fake_input(self.c, X.MotionNotify, x=x, y=y)
        self.c.sync()
        time.sleep(0.1)
        xtest.fake_input(self.c, X.ButtonPress, button)
        xtest.fake_input(self.c, X.ButtonRelease, button)
        self.c.sync()
        time.sleep(0.5)

    def keys(self, *names):
        """Presses the keys named (keysym names), then releases them in reverse."""
        codes = [self.c.keysym_to_keycode(XK.string_to_keysym(n)) for n in names]
        for k in codes:
            xtest.fake_input(self.c, X.KeyPress, k)
        for k in reversed(codes):
            xtest.fake_input(self.c, X.KeyRelease, k)
        self.c.sync()
        time.sleep(0.5)

    def type(self, text):
        shift = self.c.keysym_to_keycode(XK.XK_Shift_L)
        for ch in text:
            sym = XK.string_to_keysym('space' if ch == ' ' else ch)
            code = self.c.keysym_to_keycode(sym)
            if ch.isupper():
                xtest.fake_input(self.c, X.KeyPress, shift)
            xtest.fake_input(self.c, X.KeyPress, code)
            xtest.fake_input(self.c, X.KeyRelease, code)
            if ch.isupper():
                xtest.fake_input(self.c, X.KeyRelease, shift)
            self.c.sync()
            time.sleep(0.05)
        time.sleep(0.5)

    def dark(self, x, y, w, h):
        raw = self.c.screen().root.get_image(x, y, w, h, X.ZPixmap, 0xffffffff).data
        return sum(1 for i in range(0, len(raw), 4) if raw[i] + raw[i + 1] + raw[i + 2] < 200)

    def save(self, path):
        raw = self.c.screen().root.get_image(0, 0, W, H, X.ZPixmap, 0xffffffff).data
        rows = b''.join(b'\0' + b''.join(bytes((raw[i + 2], raw[i + 1], raw[i])) for i in range(y * W * 4, (y + 1) * W * 4, 4)) for y in range(H))
        import zlib
        def chunk(t, d):
            return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
        with open(path, 'wb') as f:
            f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', W, H, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))

    def close(self):
        if self.c:
            try:
                self.c.close()
            except Exception:
                pass
        for p in (self.g, self.x):
            # (Told to end, Xvfb takes its socket and lock away, for the next one.)
            if p.poll() is None:
                p.terminate()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


def case_draws(s):
    check(s.near(10, BAR + 30, RED), 'the link block is drawn red under the bar')
    check(s.near(W + 20, 100, BLACK), 'the window is the size asked for')
    check(s.near(10, 10, 0xf0f0f0, 40), 'the bar is drawn')


def case_type(s):
    before = s.dark(10, BAR + 64, 290, 26)
    s.click(150, BAR + 75)
    s.type('Hi There')
    after = s.dark(10, BAR + 64, 290, 26)
    check(after > before + 60, f'typed text shows in the field ({before} dark pixels before, {after} after)')


def case_link(s):
    s.click(10, BAR + 30)
    time.sleep(1)
    check(s.near(10, BAR + 30, GREEN), 'a click on the link goes to the second page')


def case_wheel(s):
    check(s.near(10, BAR + 50, RED), 'the top of the long page is red')
    for _ in range(3):
        s.click(300, 300, 5)
    check(s.near(10, BAR + 50, BLUE), 'the wheel scrolls down past the red block')
    for _ in range(3):
        s.click(300, 300, 4)
    check(s.near(10, BAR + 50, RED), 'the wheel scrolls back up')


def case_resize(s):
    check(s.near(W - 25, BAR + 25, BLUE), 'the right-aligned box is at the right edge')
    w = s.window()
    check(w is not None, 'the window is found by its title, Hognose')
    if w is None:
        return
    w.configure(width=500, height=400)
    s.c.sync()
    time.sleep(1.5)
    check(s.near(500 - 25, BAR + 25, BLUE), 'after a resize to 500 wide, the box is at the new right edge')
    check(s.near(W - 25, BAR + 25, BLACK), 'and the window no longer covers where it was')


def case_close(s):
    w = s.window()
    check(w is not None, 'the window is found by its title, Hognose')
    if w is None:
        return
    protocols = s.c.intern_atom('WM_PROTOCOLS')
    delete = s.c.intern_atom('WM_DELETE_WINDOW')
    props = w.get_full_property(protocols, X.AnyPropertyType)
    check(props is not None and delete in list(props.value), 'the window takes WM_DELETE_WINDOW')
    ev = protocol.event.ClientMessage(window=w, client_type=protocols, data=(32, [delete, X.CurrentTime, 0, 0, 0]))
    w.send_event(ev)
    s.c.sync()
    try:
        status = s.g.wait(timeout=5)
    except subprocess.TimeoutExpired:
        status = None
    check(status == 0, f'closing the window ends the browser with status 0 (got {status})')


def cursor_at(s, x, y):
    """The cursor's image when the pointer is at (x, y), by XFixes, as (width, height, pixels)."""
    from Xlib.ext import xfixes
    xtest.fake_input(s.c, X.MotionNotify, x=x, y=y)
    s.c.sync()
    time.sleep(0.6)
    s.c.xfixes_query_version()
    img = s.c.xfixes_get_cursor_image(s.c.screen().root)
    return (img.width, img.height, tuple(img.cursor_image))


def case_cursor(s):
    blank = cursor_at(s, 400, BAR + 300)
    link = cursor_at(s, 10, BAR + 30)
    field = cursor_at(s, 150, BAR + 75)
    bar = cursor_at(s, 300, 18)
    back = cursor_at(s, 400, BAR + 300)
    check(link != blank, 'over a link the pointer is a different shape (a hand)')
    check(field != blank and field != link, 'over a field it is a third shape (a text bar)')
    check(bar == field, 'over the address it is the text bar too')
    check(back == blank, 'back over the page it is the arrow again')


def case_css_cursor(s):
    arrow = cursor_at(s, 400, BAR + 300)
    pointer = cursor_at(s, 10, BAR + 30)
    default_link = cursor_at(s, 10, BAR + 90)
    text = cursor_at(s, 10, BAR + 150)
    check(pointer != arrow, 'cursor: pointer on a div shows the hand')
    check(default_link == arrow, 'cursor: default on a link keeps the arrow')
    check(text != arrow and text != pointer, 'cursor: text shows the text bar')


def case_paste(s):
    # Another client owns the clipboard and answers for its text.
    import threading
    other = xdisplay.Display(s.d)
    w = other.screen().root.create_window(0, 0, 1, 1, 0, other.screen().root_depth)
    clipboard, utf8 = other.intern_atom('CLIPBOARD'), other.intern_atom('UTF8_STRING')
    w.set_selection_owner(clipboard, X.CurrentTime)
    other.sync()
    done = threading.Event()
    def serve():
        while not done.is_set():
            if other.pending_events() == 0:
                time.sleep(0.02)
                continue
            e = other.next_event()
            if e.type == X.SelectionRequest:
                prop = e.property or e.target
                ok = e.target == utf8
                if ok:
                    e.requestor.change_property(prop, utf8, 8, 'Pasted words'.encode())
                ev = protocol.event.SelectionNotify(time=e.time, requestor=e.requestor, selection=e.selection,
                                                    target=e.target, property=prop if ok else X.NONE)
                e.requestor.send_event(ev)
                other.sync()
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    try:
        before = s.dark(10, BAR + 64, 290, 26)
        s.click(150, BAR + 75)
        s.keys('Control_L', 'v')
        time.sleep(0.5)
        after = s.dark(10, BAR + 64, 290, 26)
        check(after > before + 80, f'Ctrl+V pastes the clipboard into the field ({before} dark pixels before, {after} after)')
    finally:
        done.set()
        t.join()
        other.close()


def case_copy(s):
    s.keys('Control_L', 'a')
    s.keys('Control_L', 'c')
    other = xdisplay.Display(s.d)
    try:
        w = other.screen().root.create_window(0, 0, 1, 1, 0, other.screen().root_depth)
        clipboard, utf8, prop = other.intern_atom('CLIPBOARD'), other.intern_atom('UTF8_STRING'), other.intern_atom('TEST_PASTE')
        owner = other.get_selection_owner(clipboard)
        check(owner != X.NONE, 'after Ctrl+C the browser owns the clipboard')
        w.convert_selection(clipboard, utf8, prop, X.CurrentTime)
        other.sync()
        text = None
        deadline = time.time() + 5
        while time.time() < deadline:
            if other.pending_events():
                e = other.next_event()
                if e.type == X.SelectionNotify:
                    if e.property != X.NONE:
                        p = w.get_full_property(prop, X.AnyPropertyType)
                        text = p.value if p else None
                    break
            else:
                time.sleep(0.02)
        if isinstance(text, bytes):
            text = text.decode('utf-8', 'replace')
        check(text is not None and 'Copy me now' in text, f'another program pastes what was copied ({text!r})')
    finally:
        other.close()


def xauthority(path, number, cookie):
    def field(b):
        return struct.pack('>H', len(b)) + b
    with open(path, 'wb') as f:
        f.write(struct.pack('>H', 256) + field(os.uname().nodename.encode()) + field(str(number).encode())
                + field(b'MIT-MAGIC-COOKIE-1') + field(cookie))


CASES = [
    ('draws', 'first.html', case_draws),
    ('type', 'first.html', case_type),
    ('link', 'first.html', case_link),
    ('wheel', 'long.html', case_wheel),
    ('resize', 'right.html', case_resize),
    ('close', 'first.html', case_close),
    ('paste', 'first.html', case_paste),
    ('cursor', 'first.html', case_cursor),
    ('css cursor', 'styled.html', case_css_cursor),
    ('copy', 'text.html', case_copy),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-k', help='only the cases whose name has this in it')
    ap.add_argument('--show', metavar='DIR', help='save each case\'s last frame as a PNG')
    args = ap.parse_args()
    if X is None or subprocess.run(['which', 'Xvfb'], capture_output=True).returncode != 0:
        print('x11: skipped (needs Xvfb and python-xlib)')
        return 0
    folder = tempfile.mkdtemp(prefix='hognose-x11-')
    for name, text in PAGES.items():
        with open(os.path.join(folder, name), 'w') as f:
            f.write(text)
    number = 80 + os.getpid() % 100
    ran = 0
    for name, page, case in CASES:
        if args.k and args.k not in name:
            continue
        ran += 1
        before = len(failures)
        s = Session(page, folder, number)
        try:
            case(s)
            if args.show and s.c:
                os.makedirs(args.show, exist_ok=True)
                s.save(os.path.join(args.show, name + '.png'))
        finally:
            s.close()
        report(before, name)
    # An X server that wants a cookie: with the right one the window shows, with none it refuses.
    if not args.k or 'auth' in args.k:
        ran += 2
        auth = os.path.join(folder, 'xauth')
        xauthority(auth, number, bytes(range(16)))
        before = len(failures)
        s = Session('first.html', folder, number, auth=auth)
        try:
            check(s.near(10, BAR + 30, RED), 'with the cookie, the page is drawn')
        finally:
            s.close()
        report(before, 'auth')
        before = len(failures)
        s = Session('first.html', folder, number, auth=auth, cookie_env=False)
        try:
            status = s.g.wait(timeout=10)
            err = s.g.stderr.read().decode(errors='replace')
            check(status == 1 and 'refused' in err, f'without the cookie, the server refuses and it says so (status {status}: {err.strip()})')
        except subprocess.TimeoutExpired:
            check(False, 'without the cookie, the browser ends')
        finally:
            s.close()
        report(before, 'no auth')
    print(f'x11: {ran - failed[0]}/{ran} cases passed')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
