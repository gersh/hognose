#!/usr/bin/env python3
"""Moz's top 100 sites, from snapshots: does each site's main action work in hognose's window?

    python3 tools/top100_actions.py [-k DOMAIN] [--report FILE] [--results FILE] [--jobs N]
        [--bin DIR] [--show DIR] [--teeth]

tests/top100_actions.json says, for each site with a snapshot (tools/top100.py takes them), what
its visitors come for and which action stands for it: a search box, a menu, a link, a button or a
form, the element, and what should happen. The snapshots have no scripts, so where a site's own
main action needs them (`scripts` says why) it is the best one that doesn't; a page with nothing
to act on has kind `none`. Every site is scrolled too. Each is done for real, in the `gui` binary,
driven over VNC (tests/rfb.py) at 1280 x 836 (the bar is 36 rows, so the page has 1280 x 800):

- the snapshot is served at the site's own address, https://DOMAIN/, by a server here;
- the element's place is the one `boxdump` gives, hognose's own layout: the window is scrolled to
  it by the wheel, and it is clicked where it is seen (its middle, if nothing covers that);
- a search box or form: "hognose browser" is typed, a key at a time, and must show in the field,
  and Enter must send the request Chromium sends: method, address and every parameter;
- a link or button: the click must ask for the address Chromium asks for, and the page that comes
  back must be shown;
- a menu: pointing at it (or clicking it) must show its content, by the pixels Chromium's menu
  changes; then the pointer goes to the item `then` names, and the click must open its address;
- scrolling: after three steps of the wheel, Page Down and End the window must show what
  `boxdump` paints at that offset; End must bring the element Chromium shows lowest at its end into
  view; Home must bring the first frame back. A page Chromium doesn't scroll must not scroll.

What should happen comes from Chromium (Playwright's), which does the same action on the same
snapshot in the same run (tests/top100_actions_chromium.js). An action or a scroll that does
nothing, or something else, is a FAIL, with the reason.

No request leaves the machine. The whole run, both browsers included, is in a network namespace
of its own (`unshare`), whose only interface is the loopback; it stops if it finds another way out.
The gui has `http_proxy` and `https_proxy` set to the server here, which answers for every host,
with certificates of a root made for the run (`HOGNOSE_EXTRA_ROOTS`). So links to other sites
are followed to their real addresses, and the server sees the whole request.

--teeth checks the checks: it breaks a page for hognose only (a form's action or field, a link's
address, a menu's rule, a shorter page), clicks beside the element or doesn't scroll, and each
must FAIL, where the page unbroken passes. --bin is the folder with gui/gui and boxdump/boxdump (bazel-bin); both must be of the
same build. The results file (TOP100_ACTIONS.json) is what tools/top100.py takes its column from;
the report (TOP100_ACTIONS.md) has every site. --show saves the frames as PNGs.
"""
import argparse, concurrent.futures, datetime, json, os, re, shutil, socket, ssl, struct, subprocess, sys, tempfile, threading, time, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import rfb
import run_box_tests as T
import top100

ACTIONS = os.path.join(ROOT, 'tests/top100_actions.json')
CHROMIUM = os.path.join(ROOT, 'tests/top100_actions_chromium.js')
W, H, BAR, STEP = 1280, 800, 36, 48
TEXT = 'hognose browser'
PIXEL = 16            # of 255, in each channel: as tools/top100.py has it
SAME = 0.97           # the share of pixels that must agree with the page as painted at an offset
OPENED = 0.8          # the share of a menu's pixels that must be as Chromium's once it is open
STRIP = 0x1a73e8      # the loading strip's colour
LOAD_SECONDS = 180
GREEN = 0x00aa00
ARRIVED = b"<!DOCTYPE html><title>arrived</title><body style='margin:0; height:3000px; background:#00aa00'>"


# ---- The network: none but the loopback ----

def alone(program=__file__):
    """Runs `program` again in a network namespace of its own, unless it is in one already;
    then brings the loopback up and checks that there is no way out."""
    if os.environ.get('TOP100_ACTIONS_ALONE') != '1':
        env = dict(os.environ, TOP100_ACTIONS_ALONE='1')
        how = ['unshare', '-n'] if os.geteuid() == 0 else ['unshare', '-r', '-n']
        os.execvpe('unshare', how + [sys.executable, os.path.abspath(program)] + sys.argv[1:], env)
    import fcntl
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        SIOCGIFFLAGS, SIOCSIFFLAGS, IFF_UP = 0x8913, 0x8914, 1
        flags = struct.unpack('16sh', fcntl.ioctl(s, SIOCGIFFLAGS, struct.pack('16sh', b'lo', 0)))[1]
        fcntl.ioctl(s, SIOCSIFFLAGS, struct.pack('16sh', b'lo', flags | IFF_UP))
    names = [n for _, n in socket.if_nameindex()]
    # The kernel may put its own idle tunnel devices in a new namespace; none is up.
    up = [n for n in names if n != 'lo' and int(open(f'/sys/class/net/{n}/flags').read(), 16) & 1] if os.path.isdir('/sys/class/net/lo') else []
    routes = open('/proc/net/route').read().splitlines()[1:]
    if up or routes:
        sys.exit(f'not alone on the network: interfaces {up}, routes {routes}')
    for address in ('192.0.2.1', '198.51.100.1'):   # documentation addresses, RFC 5737
        with socket.socket() as s:
            s.settimeout(1)
            if s.connect_ex((address, 443)) not in (101, 113):   # ENETUNREACH, EHOSTUNREACH
                sys.exit('a connection out of the machine was not refused')


class Certificates:
    """A root made for this run, and a certificate of its for each host asked for."""
    def __init__(self, folder):
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
        self.x, self.hashes, self.server = x509, hashes, ExtendedKeyUsageOID.SERVER_AUTH
        self.pem = serialization.Encoding.PEM
        self.name = lambda cn: x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
        self.folder, self.contexts, self.lock = folder, {}, threading.Lock()
        self.ca, self.key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
        self.roots = os.path.join(folder, 'root.pem')
        open(self.roots, 'wb').write(self.certificate('Top 100 test root', self.ca, None).public_bytes(self.pem))
        self.keyfile = os.path.join(folder, 'key.pem')
        open(self.keyfile, 'wb').write(self.key.private_bytes(self.pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))

    def certificate(self, subject, key, host):
        x, now = self.x, datetime.datetime.now(datetime.timezone.utc)
        b = (x.CertificateBuilder().subject_name(self.name(subject)).issuer_name(self.name('Top 100 test root'))
             .public_key(key.public_key()).serial_number(x.random_serial_number())
             .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
             .add_extension(x.BasicConstraints(ca=host is None, path_length=None), critical=True)
             .add_extension(x.KeyUsage(host is not None, False, False, False, False, host is None, host is None, False, False), critical=True))
        if host is not None:
            b = b.add_extension(x.ExtendedKeyUsage([self.server]), critical=False)
            b = b.add_extension(x.SubjectAlternativeName([x.DNSName(host)]), critical=False)
        return b.sign(self.ca, self.hashes.SHA256())

    def context(self, host):
        with self.lock:
            if host not in self.contexts:
                path = os.path.join(self.folder, f'{len(self.contexts)}.pem')
                open(path, 'wb').write(self.certificate(host[:60], self.key, host).public_bytes(self.pem))
                c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                c.load_cert_chain(path, self.keyfile)
                self.contexts[host] = c
            return self.contexts[host]


class Web:
    """Every host there is, for one gui: a proxy that opens each tunnel to itself. It serves the
    site's page and images; once `acting`, it keeps the requests that are not for images."""
    HEADERS = "Content-Security-Policy: script-src 'none'\r\n"

    def __init__(self, domain, html, images, certificates):
        self.home, self.html, self.certificates = f'https://{domain}/', html.encode(), certificates
        self.images = {os.path.basename(src): data for src, data in images}
        self.acting, self.asked, self.busy = False, [], 0
        self.s = socket.create_server(('127.0.0.1', 0))
        self.port = self.s.getsockname()[1]
        threading.Thread(target=self.accept, daemon=True).start()

    def accept(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            threading.Thread(target=self.tunnel, args=(c,), daemon=True).start()

    def tunnel(self, c):
        try:
            with c:
                f = c.makefile('rb', buffering=0)
                line = f.readline(65536).decode('latin-1').split()
                while f.readline(65536).strip():
                    pass
                if len(line) < 2 or line[0] != 'CONNECT':
                    c.sendall(b'HTTP/1.1 405 Only tunnels\r\nContent-Length: 0\r\n\r\n')
                    return
                host, _, port = line[1].rpartition(':')
                c.sendall(b'HTTP/1.1 200 Open\r\n\r\n')
                if port == '443':
                    with self.certificates.context(host).wrap_socket(c, server_side=True) as t:
                        self.requests(t, f'https://{host}')
                else:
                    self.requests(c, f'http://{host}' + ('' if port == '80' else ':' + port))
        except (OSError, ValueError):
            pass

    def requests(self, c, origin):
        f = c.makefile('rb')
        while True:
            line = f.readline(1 << 20).decode('latin-1').split(' ')
            if len(line) < 3:
                return
            self.busy += 1
            try:
                length = 0
                while True:
                    h = f.readline(1 << 20).strip()
                    if not h:
                        break
                    k, _, v = h.partition(b':')
                    if k.strip().lower() == b'content-length':
                        length = int(v)
                body = f.read(length).decode('latin-1')
                status, kind, out = self.answer(line[0], origin + line[1], body)
                c.sendall(f"HTTP/1.1 {status}\r\nContent-Type: {kind}\r\n{self.HEADERS}"
                          f'Content-Length: {len(out)}\r\n\r\n'.encode() + out)
            finally:
                # (The browser may hang up on what is too large for it.)
                self.busy -= 1

    def answer(self, method, url, body):
        name = urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit('/', 1)[-1])
        if name in self.images:
            return '200 OK', 'image/svg+xml' if name.endswith('.svg') else 'application/octet-stream', self.images[name]
        if self.acting:
            self.asked.append({'method': method, 'url': url, 'body': body})
            return '200 OK', 'text/html; charset=utf-8', ARRIVED
        if url == self.home:
            return '200 OK', 'text/html; charset=utf-8', self.html
        return '404 Not Found', 'text/plain', b''

    def close(self):
        self.s.close()


# ---- The window ----

class Screen(rfb.Client):
    """tests/rfb.py's client with its frame in a numpy array, and Raw only: whole windows, many a
    second, are more than it was made for."""
    def handshake(self, *a, **k):
        import numpy as np
        super().handshake(*a, **k)
        self.fb = np.zeros((self.height, self.width), dtype=np.uint32)

    def rect(self):
        import numpy as np
        x, y, w, h, enc = struct.unpack('>HHHHi', self.read(12))
        if enc == rfb.RAW:
            self.fb[y:y + h, x:x + w] = np.frombuffer(self.read(w * h * 4), dtype='<u4').reshape(h, w) & 0xffffff
        elif enc == rfb.EXTENDED_DESKTOP_SIZE:
            # For a client that said it takes it: x is the reason, y the status; then the screens.
            self.read(16 * self.read(4)[0])
            if y == 0 and (w, h) != (self.width, self.height):
                self.width, self.height = w, h
                self.fb = np.zeros((h, w), dtype=np.uint32)
        else:
            raise ValueError(f'unexpected encoding {enc}')
        return (x, y, w, h, enc)


class Window:
    """A gui at a page (or at none, with no `url`), and its screen."""
    def __init__(self, gui, web, url, roots):
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            port = s.getsockname()[1]
        proxy = f'http://127.0.0.1:{web.port}'
        env = {k: v for k, v in os.environ.items() if k.lower() not in ('http_proxy', 'https_proxy', 'no_proxy', 'all_proxy')}
        env.update(http_proxy=proxy, https_proxy=proxy, HOGNOSE_EXTRA_ROOTS=roots)
        self.web = web
        self.err = tempfile.TemporaryFile()
        self.p = subprocess.Popen([gui, '--listen', f'127.0.0.1:{port}', '--size', f'{W}x{H + BAR}'] + ([url] if url else []),
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=self.err)
        self.sock = None
        try:
            self.connect(port)
        except BaseException:
            self.close()
            raise

    def connect(self, port):
        self.c = None
        until = time.time() + 60
        while self.c is None:
            try:
                s = socket.create_connection(('127.0.0.1', port), timeout=LOAD_SECONDS)
            except OSError:
                if time.time() > until or self.p.poll() is not None:
                    raise RuntimeError('the gui did not start')
                time.sleep(0.05)
                continue
            self.sock = s
            self.c = Screen(self.exactly, s.sendall)
        self.c.handshake()
        self.c.set_encodings([rfb.RAW])
        self.look()

    def exactly(self, n):
        b = bytearray()
        while len(b) < n:
            more = self.sock.recv(min(n - len(b), 1 << 20))
            if not more:
                raise EOFError('the gui closed the connection')
            b += more
        return bytes(b)

    def look(self):
        """Brings the frame up to date. The gui answers a request for the whole window after it has
        done what was sent before it, so the frame shows what the last key or click did."""
        self.c.request(False)
        while self.c.message()[0] != 'update':
            pass

    def loading(self):
        return bool((self.c.fb[BAR - 3:BAR] == STRIP).any())

    def settle(self, limit=LOAD_SECONDS):
        """Waits until nothing is loading, and five frames running are the same. (The loading strip
        is out of sight for a moment at each turn, a longer one on a busy machine.)"""
        until, last, same = time.time() + limit, None, 0
        while True:
            self.look()
            calm = not self.loading() and self.web.busy == 0
            same = same + 1 if calm and last is not None and last.shape == self.c.fb.shape and (self.c.fb == last).all() else 0
            if same == 4:
                return
            last = self.c.fb.copy() if calm else None
            if time.time() > until:
                raise TimeoutError(f'still loading or changing after {limit} s')
            time.sleep(0.06)

    def page(self):
        return self.c.fb[BAR:].copy()

    def key(self, sym, settle=True):
        self.c.tap(sym)
        if settle:
            self.settle()

    def wheel(self, n, x=W // 2, y=H // 2):
        """`n` steps of the wheel, down (up if negative). The pointer then goes to the window's
        corner, so that nothing in its middle is drawn as pointed at."""
        b = 16 if n > 0 else 8
        for _ in range(abs(n)):
            self.c.pointer(x, y + BAR, b)
            self.c.pointer(x, y + BAR, 0)
        self.c.pointer(W - 1, H - 1 + BAR, 0)
        self.settle()

    def close(self):
        if self.sock is not None:
            self.sock.close()
        self.p.kill()
        self.p.wait()
        self.err.close()


HOME, END, PAGE_DOWN, ENTER = 0xff50, 0xff57, 0xff56, 0xff0d


# ---- Hognose's own layout ----

class Laid:
    """The page as `boxdump` lays it out: every element's box, what a point hits, the paint."""
    def __init__(self, html, images):
        self.html, self.images = html, images
        out = self.run(f'boxes {W} {H}').decode().splitlines()
        self.height = int(out[0].split()[2]) // 64
        self.most = max(0, self.height - H)
        self.tags, self.rects, self.parents = [], [], []
        for l in out[1:]:
            p = l.split()
            self.tags.append(p[1])
            self.rects.append(None if p[2] == '-' else tuple(int(v) / 64 for v in p[2:6]))
            self.parents.append(int(p[-1]))

    def run(self, command):
        r = subprocess.run([T.BOXDUMP], input=T.boxdump_input(self.html, command, self.images), capture_output=True, timeout=300)
        if r.returncode != 0:
            raise RuntimeError(f'boxdump {command.split()[0]} failed')
        return r.stdout

    def paint(self, scroll):
        import numpy as np
        out = self.run(f'paint {W} {H} {scroll}')
        rgb = np.frombuffer(out[-W * H * 3:], dtype=np.uint8).reshape(H, W, 3).astype(np.uint32)
        return rgb[..., 0] << 16 | rgb[..., 1] << 8 | rgb[..., 2]

    def within(self, i, n):
        while i >= 0:
            if i == n:
                return True
            i = self.parents[i]
        return False

    def place(self, n):
        """Where element `n` is clicked, in page pixels, and None; or its middle and what covers
        it there. The boxes under it are its children's too: a label's box may be empty."""
        x, y, w, h = self.rects[n]
        tries = [(0.5, 0.5)] + [(u, v) for v in (0.5, 0.25, 0.75, 0.1, 0.9) for u in (0.5, 0.25, 0.75, 0.1, 0.9)]
        points = [(int(x + w * u), int(y + h * v)) for u, v in tries]
        hits = [int(v) for v in self.run(f'hit {W} {H} ' + ' '.join(f'{a} {b}' for a, b in points)).split()]
        for p, k in zip(points, hits):
            if p[0] >= 0 and p[1] >= 0 and p[0] < W and self.within(k, n):
                return p, None
        return points[0], hits[0]


def alike(a, b):
    """Which pixels of two frames are within PIXEL in each channel."""
    import numpy as np
    ok = np.ones(a.shape, dtype=bool)
    for s in (16, 8, 0):
        ok &= np.abs((a >> s & 255).astype(int) - (b >> s & 255).astype(int)) <= PIXEL
    return ok


def png(path, frame=None):
    """Saves a frame as a PNG, or without one reads one."""
    import numpy as np
    from PIL import Image
    if frame is None:
        a = np.asarray(Image.open(path).convert('RGB')).astype(np.uint32)
        return a[..., 0] << 16 | a[..., 1] << 8 | a[..., 2]
    Image.fromarray(np.stack([frame >> 16 & 255, frame >> 8 & 255, frame & 255], -1).astype(np.uint8)).save(path)


class Fail(Exception):
    """The action, or the scrolling, doesn't do what it should."""


def compare(got, want, over=''):
    """Raises a Fail if request `got` isn't `want`, Chromium's. `over`: what covers the element."""
    g, w = urllib.parse.urlsplit(got['url']), urllib.parse.urlsplit(want['url'])
    where = lambda u: (u.scheme, u.netloc.lower(), u.path or '/')
    if where(g) != where(w):
        raise Fail(f'it asked for {got["url"][:150]}, not {want["url"][:150]}' + over)
    if got['method'] != want['method']:
        raise Fail(f'it sent a {got["method"]}, not a {want["method"]}')
    for what, a, b in (('address', g.query, w.query), ('body', got['body'], want['body'])):
        a, b = (sorted(urllib.parse.parse_qsl(q, keep_blank_values=True)) for q in (a, b))
        missing, extra = [p for p in b if p not in a], [p for p in a if p not in b]
        if missing or extra:
            show = lambda ps: ', '.join(f'{k}={v}'[:80] for k, v in ps) or 'none'
            raise Fail(f'the {what}\'s parameters differ: missing {show(missing)}; not Chromium\'s {show(extra)}')


# ---- The checks ----

def scroll_to(w, laid, x, y):
    """Brings page point (x, y) into the window by the wheel, if it isn't in it; gives the scroll."""
    if 0 <= y < H:
        return 0
    steps = max(0, y - H // 2) // STEP
    w.wheel(steps)
    return min(steps * STEP, laid.most)


def request_of(w, web):
    """The first request after the action, once what it brought is shown. (A click that goes
    anywhere starts the load at once, but on a busy machine the request may come later than five
    still frames: it is waited for as long as Chromium's is, 3 s.)"""
    w.settle()
    until = time.time() + 3
    while not web.asked and time.time() < until:
        time.sleep(0.06)
    if web.asked:
        w.settle()
    return web.asked[0] if web.asked else None


def arrived(w):
    if (w.page()[H // 4:3 * H // 4] == GREEN).mean() < 0.99:
        raise Fail('the request was right, but the page that came back is not shown')


def act(w, web, laid, action, want, teeth):
    """Does the site's action. Raises a Fail with the reason if it isn't as Chromium's; else says
    what happened."""
    n = want['index']
    if len(laid.tags) != len(want['tags']) or laid.tags[n] != want['tags'][n]:
        # The trees differ: the same element is taken to be the one as far among those of its tag.
        k = want['tags'][:n].count(want['tags'][n])
        same = [i for i, t in enumerate(laid.tags) if t == want['tags'][n]]
        if k >= len(same):
            raise Fail('the element is not in hognose\'s tree')
        n = same[k]
    if laid.rects[n] is None:
        raise Fail('hognose gives the element no box: it isn\'t shown')
    (x, y), cover = laid.place(n)
    if 'aside' in teeth:
        x, y, cover = W - 2, H - 2, None
    over = '' if cover is None else f' (<{laid.tags[cover]}>, element {cover}, covers it)'
    s = scroll_to(w, laid, x, y)
    if not (0 <= x < W and 0 <= y - s < H):
        raise Fail(f'the element is out of the window\'s reach, at {x}, {y}')
    y -= s
    kind = action['kind']
    was = w.page()
    web.acting = True
    if kind == 'menu':
        w.c.pointer(x, y + BAR, 0)
        if action['by'] != 'hover':
            w.c.click(x, y + BAR)
        w.settle()
        now = w.page()
        before, after = png(want['before']), png(want['after'])
        px, py, pw, ph = want['panel']
        box = (slice(max(0, int(py)), min(H, int(py + ph))), slice(max(0, int(px)), min(W, int(px + pw))))
        changed = ~alike(before[box], after[box])
        if changed.sum() < 500:
            raise RuntimeError('Chromium\'s menu changes nothing on the screen')
        moved = (~alike(was[box], now[box]) & changed).sum() / changed.sum()
        good = (alike(now[box], after[box]) & changed).sum() / changed.sum()
        if moved < 0.05:
            raise Fail('nothing opens' + over)
        if good < OPENED:
            raise Fail(f'what opens isn\'t Chromium\'s menu: {good:.0%} of its pixels agree' + over)
        note = f'the menu opens ({good:.0%} of its pixels as Chromium\'s)'
        if want.get('item') and want['item']['request']:
            u, v = (int(k) for k in want['item']['point'])
            for k in range(1, 13):
                w.c.pointer(x + (u - x) * k // 12, y + (v - y) * k // 12 + BAR, 0)
            w.c.click(u, v + BAR)
            got = request_of(w, web)
            if got is None:
                raise Fail(f'{note}, but a click on its item at {u}, {v} asks for nothing')
            compare(got, want['item']['request'])
            arrived(w)
            note += ', and its item opens its page'
        return note
    w.c.pointer(x, y + BAR, 0)
    w.c.click(x, y + BAR)
    if kind in ('search', 'form'):
        w.settle()
        was = w.page()
        for c in TEXT:
            w.c.tap(ord(c))
        w.settle()
        rx, ry, rw, rh = laid.rects[n]
        box = (slice(max(0, int(ry - s)), min(H, int(ry - s + rh))), slice(max(0, int(rx)), min(W, int(rx + rw))))
        if web.asked:
            raise Fail(f'the click or the typing asked for {web.asked[0]["url"][:150]}' + over)
        if want.get('typed') and (was[box] != w.page()[box]).sum() < 20:
            raise Fail('what is typed does not show in the field' + over)
        w.c.tap(ENTER)
    got = request_of(w, web)
    if got is None:
        what = 'Enter sends nothing' if kind in ('search', 'form') else 'the click asks for nothing'
        raise Fail(what + over)
    compare(got, want['request'], over)
    arrived(w)
    return f'{got["method"]} {got["url"][:160]}'


def scroll(w, laid, want, teeth):
    """Scrolls the page to its end and back. As `act`."""
    top = w.page()
    chrome = want['scroll']

    def expect(what, s, last):
        """The window shows the page at offset `s`, not still at `last`."""
        now, right = w.page(), laid.paint(s)
        share = alike(now, right).mean()
        if share < SAME:
            still = alike(now, top if last == 0 else laid.paint(last)).mean() >= SAME
            raise Fail(f'{what}: ' + (f'the page stays at {last}' if still and s != last else
                       f'{share:.1%} of the window is as the page is at {s}'))
        if s != last and (now == before).all() and not (right == laid.paint(last)).all():
            raise Fail(f'{what}: the window does not change')
        return now
    before = None
    expect('at the top', 0, 0)
    if chrome['moves'] == 'none' and laid.most > 0:
        raise Fail(f'it scrolls {laid.most} px, where Chromium\'s page does not scroll')
    if chrome['moves'] == 'box' and laid.most == 0:
        raise Fail(f'the page\'s own scrolling box (<{want["tags"][chrome["box"]]}>, element {chrome["box"]}, {chrome["most"]:.0f} px) does not scroll')
    if chrome['moves'] == 'page' and laid.most == 0:
        raise Fail(f'it does not scroll, where Chromium\'s page has {chrome["most"]:.0f} px more')
    go = 'still' not in teeth
    before = top
    if go:
        w.wheel(3)
    a = min(3 * STEP, laid.most)
    before = expect('three steps of the wheel', a, 0)
    if laid.most == 0:
        return 'nothing to scroll, in either'
    if go:
        w.key(PAGE_DOWN)
    b = min(a + H - STEP // 2, laid.most)
    before = expect('Page Down', b, a)
    if go:
        w.key(END)
    expect('End', laid.most, b)
    last = chrome['last']
    if last >= 0 and len(laid.tags) == len(want['tags']):
        r = laid.rects[last]
        if r is None or r[1] + r[3] > laid.most + H + 1 or r[1] + r[3] <= laid.most:
            at = 'nowhere' if r is None else f'at {r[1]:.0f}'
            raise Fail(f'End does not show Chromium\'s last element (<{laid.tags[last]}>, element {last}: it is {at}, the window at {laid.most})')
    w.key(HOME)
    if not alike(w.page(), top).mean() >= SAME:
        raise Fail('Home does not bring the first frame back')
    more = laid.most - chrome['most']
    return f'{laid.most} px, to the end' + (f' ({abs(more):.0f} px {"more" if more > 0 else "less"} than Chromium)' if abs(more) >= 1 else '')


def chromium(domain, html, images, action, folder):
    """What Chromium makes of the site's action (tests/top100_actions_chromium.js)."""
    page = os.path.join(folder, domain + '.html')
    open(page, 'w', encoding='utf-8').write(re.sub(r'\sloading=("lazy"|\'lazy\'|lazy\b)', '', html, flags=re.I))
    files = {}
    for k, (src, data) in enumerate(images):
        files[os.path.basename(src)] = os.path.join(folder, f'{domain}-{k}')
        open(files[os.path.basename(src)], 'wb').write(data)
    case = os.path.join(folder, domain + '.json')
    json.dump({'width': W, 'height': H, 'text': TEXT, 'out': folder,
               'cases': [{'domain': domain, 'page': page, 'images': files, 'action': action}]}, open(case, 'w'))
    r = subprocess.run(['node', CHROMIUM, case], capture_output=True, text=True, timeout=300)
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError('Chromium failed: ' + r.stderr.strip()[-200:])
    want = json.loads(r.stdout)
    if 'error' in want:
        raise RuntimeError('Chromium: ' + want['error'])
    kind = action['kind']
    if kind == 'none':
        return want
    if want['index'] < 0:
        raise RuntimeError(f'no element is {action["element"]}')
    if kind == 'menu':
        if not want['panel']:
            raise RuntimeError('the menu does not open in Chromium')
    elif not want['request']:
        raise RuntimeError('the action asks for nothing in Chromium')
    return want


def site(domain, action, a, certificates, folder, breaks=None):
    """The site's row: {domain, kind, action, scroll, ...}, each of the two `pass`, `FAIL` or
    `none`, with a note. `breaks`, for --teeth: what is done to the page or the hand, for hognose
    alone."""
    t = time.time()
    row = {'domain': domain, 'kind': action['kind'], 'action': 'none', 'action_note': action.get('scripts', ''),
           'scroll': 'FAIL', 'scroll_note': ''}
    teeth, change = breaks or ((), None)
    w = web = None
    try:
        (html, images), _ = top100.snapshot(domain, False)
        want = chromium(domain, html, images, action, folder)
        laid = Laid(html, images)
        served = change(html) if change else html
        if change and served == html:
            raise RuntimeError('the break changed nothing')
        web = Web(domain, served, images, certificates)
        w = Window(os.path.join(a.bin, 'gui/gui'), web, web.home, certificates.roots)
        w.settle()
        if a.show:
            png(os.path.join(a.show, domain + '-top.png'), w.page())
        try:
            row['scroll_note'], row['scroll'] = scroll(w, laid, want, teeth), 'pass'
        except Fail as e:
            row['scroll_note'] = str(e)
            if a.show:
                png(os.path.join(a.show, domain + '-scroll.png'), w.page())
            w.key(HOME)
        if action['kind'] != 'none':
            row['action'] = 'FAIL'
            try:
                row['action_note'], row['action'] = act(w, web, laid, action, want, teeth), 'pass'
            except Fail as e:
                row['action_note'] = str(e)
            if a.show:
                png(os.path.join(a.show, domain + '-action.png'), w.page())
    except Exception as e:
        # The gui gone or stuck is a FAIL; so is anything else that stops the check.
        row['scroll' if row['action'] == 'none' and not row['scroll_note'] else 'action'] = 'FAIL'
        row['error'] = f'{type(e).__name__}: {e}'[:300]
        if row['action'] == 'none' and action['kind'] != 'none':
            row['action'], row['action_note'] = 'FAIL', 'not reached'
    finally:
        if w:
            w.close()
        if web:
            web.close()
    row['seconds'] = round(time.time() - t, 1)
    return row


# ---- Breaking things, to see the checks fail ----

def swap(a, b):
    return lambda html: re.sub(a, b, html)


TEETH = [
    ('the pointer beside the search box', 'en.wikipedia.org', ('aside',), None, 'action'),
    ('the form\'s action altered', 'en.wikipedia.org', (), swap(r'action="/w/index.php"', 'action="/w/other.php"'), 'action'),
    ('the search field renamed', 'en.wikipedia.org', (), swap(r'name="search"', 'name="find"'), 'action'),
    ('a hidden field dropped', 'www.google.com', (), swap(r'name="?gbv"?', ''), 'action'),
    ('the search field disabled', 'www.google.com', (), swap(r'<input class="lst"', '<input disabled class="lst"'), 'action'),
    ('the form posting', 'en.wikipedia.org', (), swap(r'action="/w/index.php"', 'action="/w/index.php" method="post"'), 'action'),
    ('the link\'s address altered', 't.me', (), swap(r'href="/android"', 'href="/androids"'), 'action'),
    ('the pointer beside the link', 't.me', ('aside',), None, 'action'),
    ('the menu\'s :hover rules dropped', 'mozilla.org', (), swap(r':hover', ':empty'), 'action'),
    ('the pointer beside the menu', 'mozilla.org', ('aside',), None, 'action'),
    ('no scrolling', 't.me', ('still',), None, 'scroll'),
    ('a page cut short', 'www.blogger.com', (), swap(r'(?s)Get a domain.*', ''), 'scroll'),
]


def teeth(actions, a, certificates, folder):
    good, sound = 0, {}
    for name, domain, flags, change, part in TEETH:
        # A breakage shows nothing on a site that fails without it.
        if domain not in sound:
            sound[domain] = site(domain, actions[domain], a, certificates, folder)
        if sound[domain][part] != 'pass':
            print(f'NO USE  {name} ({domain}): it fails unbroken too: {sound[domain][part + "_note"]}', flush=True)
            continue
        row = site(domain, actions[domain], a, certificates, folder, (flags, change))
        caught = row[part] == 'FAIL' and 'error' not in row
        good += caught
        print(f"{'caught' if caught else 'MISSED'}  {name} ({domain}): {row['error'] if 'error' in row else row[part + '_note']}", flush=True)
    print(f'{good} of {len(TEETH)} breakages caught')
    sys.exit(0 if good == len(TEETH) else 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('-k')
    ap.add_argument('--report', default=os.path.join(ROOT, 'TOP100_ACTIONS.md'))
    ap.add_argument('--results', default=os.path.join(ROOT, 'TOP100_ACTIONS.json'))
    ap.add_argument('--jobs', type=int, default=3)
    ap.add_argument('--bin', default=os.path.join(ROOT, 'bazel-bin'))
    ap.add_argument('--show')
    ap.add_argument('--teeth', action='store_true')
    a = ap.parse_args()
    a.bin = os.path.abspath(a.bin)
    T.BOXDUMP = os.path.join(a.bin, 'boxdump/boxdump')
    for b in ('gui/gui', 'boxdump/boxdump'):
        if not os.path.exists(os.path.join(a.bin, b)):
            sys.exit(f'no {b} in {a.bin}: bazel build -c opt //gui //boxdump')
    if 'NODE_PATH' not in os.environ:
        r = subprocess.run(['npm', 'root', '-g'], capture_output=True, text=True)
        os.environ['NODE_PATH'] = r.stdout.strip()
    alone()
    top100.ready(a.k)
    if a.show:
        os.makedirs(a.show, exist_ok=True)
    actions = json.load(open(ACTIONS))
    folder = tempfile.mkdtemp()
    start = time.time()
    try:
        certificates = Certificates(folder)
        if a.teeth:
            teeth(actions, a, certificates, folder)
        sites = [(s['rank'], s['domain']) for s in json.load(open(top100.LIST)) if not a.k or a.k in s['domain']]
        snapped = [(r, d) for r, d in sites if os.path.exists(os.path.join(top100.CACHE, d, 'page.html'))]
        rows = []

        def one(item):
            rank, d = item
            if d not in actions:
                row = {'domain': d, 'kind': '', 'action': 'FAIL', 'action_note': 'tests/top100_actions.json has no action for it', 'scroll': 'FAIL', 'scroll_note': '', 'seconds': 0}
            else:
                row = site(d, actions[d], a, certificates, folder)
            for f in os.listdir(folder):
                if f.startswith((d + '.', d + '-')):
                    os.unlink(os.path.join(folder, f))
            row['rank'] = rank
            print(f"{rank:3} {d:24} {row['kind']:7} action {row['action']:4}  scroll {row['scroll']:4} {row['seconds']:6.1f}s  "
                  + (row.get('error') or '; '.join(row[k + '_note'] for k in ('action', 'scroll') if row[k] == 'FAIL')), flush=True)
            return row
        with concurrent.futures.ThreadPoolExecutor(a.jobs) as pool:
            rows = list(pool.map(one, snapped))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    did = [r for r in rows if r['action'] != 'none']
    acted = sum(r['action'] == 'pass' for r in did)
    scrolled = sum(r['scroll'] == 'pass' for r in rows)
    both = sum(r['scroll'] == 'pass' and r['action'] != 'FAIL' for r in rows)
    took = time.time() - start
    # With -k, the other sites' results stay as they were.
    results = json.load(open(a.results)) if a.k and os.path.exists(a.results) else {}
    results.update({r['domain']: {k: r[k] for k in ('kind', 'action', 'action_note', 'scroll', 'scroll_note')} for r in rows})
    with open(a.results, 'w') as f:
        json.dump(results, f, indent=1, ensure_ascii=False)
    cell = lambda s: s.replace('|', '\\|').replace('\n', ' ')
    with open(a.report, 'w') as f:
        f.write('# Moz top 100: does the main action work?\n\n')
        f.write('From snapshots (`tools/top100_actions.py`), scripts out: each site\'s main action, or the best that needs '
                'no script, done in hognose\'s window with the pointer and the keys, and what came of it compared with '
                'Chromium\'s on the same snapshot.\n\n')
        f.write(f'**{acted} of {len(did)} actions work; {scrolled} of {len(rows)} pages scroll as they should; {both} of {len(rows)} sites have no failure.** '
                f'{len(rows) - len(did)} pages have nothing to act on without their scripts; {len(sites) - len(rows)} sites have no snapshot. ({took:.0f} s)\n\n')
        f.write('| Rank | Site | Visitors come to | Action | Works | What happened | Scrolls | |\n|---|---|---|---|---|---|---|---|\n')
        for r in rows:
            c = actions.get(r['domain'], {})
            note = r.get('error', '') + ' ' + r['action_note']
            if c.get('scripts') and r['action'] != 'none':
                note += f' (Without scripts: {c["scripts"]}.)'
            f.write(f"| {r['rank']} | {r['domain']} | {cell(c.get('main', ''))} | {r['kind']}: {cell(c.get('does', ''))} | "
                    f"{ {'pass': 'yes', 'FAIL': 'no', 'none': ''}[r['action']] } | {cell(note.strip())} | "
                    f"{'yes' if r['scroll'] == 'pass' else 'no'} | {cell(r['scroll_note'])} |\n")
    print(f'{acted} of {len(did)} actions work, {scrolled} of {len(rows)} pages scroll, {both} sites have no failure, in {took:.0f} s; report in {a.report}')


if __name__ == '__main__':
    main()
