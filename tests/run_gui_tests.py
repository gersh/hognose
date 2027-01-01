#!/usr/bin/env python3
"""Drives `gui`, the graphical browser, over VNC with the Python RFB client in rfb.py, against a
local site: clicks, typing, scrolling, the bar's buttons, live scripts and their timers.

    python3 tests/run_gui_tests.py [--show DIR] [-k NAME] [--vncdo PATH]

Each case connects (or keeps the connection), acts, asks for an incremental update and checks
the pixels it gets (pages paint known colours at known places) and what the site was asked
for. After every update the client's framebuffer, built from incremental updates (CopyRect
for scrolls, ZRLE or Raw for the rest), must equal a full update of the same moment: so the
damage the server finds and the copies it sends are checked on every step. With --show, each
step's frame is saved as a PNG.
"""
import argparse, http.server, os, struct, subprocess, sys, threading, time, urllib.parse, zlib
import snapshot

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rfb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUI = os.path.join(ROOT, 'bazel-bin/gui/gui')
ENGINE = os.path.join(ROOT, 'jsdom/engine/engine.wasm')
W, H, BAR = 640, 480, 36

RED, GREEN, BLUE, WHITE = 0xff0000, 0x00aa00, 0x0000ff, 0xffffff

def block(color, h=50, id=None):
    i = f" id={id}" if id else ''
    return f"<div{i} style='height:{h}px; background:{color}'></div>"

HUGE = []

def png(w, h, rgb):
    """A w × h PNG of one colour."""
    raw = b''.join(b'\0' + bytes(rgb) * w for _ in range(h))
    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))

STYLE = "<style>body{margin:0; font-family:'DejaVu Sans'} input,select,button,textarea{font-family:'DejaVu Sans'}</style>"
SITE = {
    # A canvas: a red square, a blue disc, and a click that paints the square green; and one
    # with text on it, in the window's fonts.
    '/canvas.html': STYLE + """<canvas id=c width=200 height=100 style='display:block'></canvas>
<canvas id=t width=200 height=60 style='display:block'></canvas>
<script>
const t = document.getElementById('t').getContext('2d');
t.font = 'bold 48px sans-serif'; t.fillText('IIII', 10, 50);
const x = document.getElementById('c').getContext('2d');
x.fillStyle = '#ff0000'; x.fillRect(0, 0, 100, 100);
x.fillStyle = '#0000ff'; x.beginPath(); x.arc(150, 50, 40, 0, 2 * Math.PI); x.fill();
document.getElementById('c').onclick = () => { x.fillStyle = '#00aa00'; x.fillRect(0, 0, 100, 100); };
</script>""",
    '/red.html': STYLE + block('#ff0000') + "<p><a id=go href=green.html style='font-size:30px'>green</a>",
    '/green.html': STYLE + block('#00aa00') + "<p><a href=red.html>red</a>",
    '/blue.html': STYLE + block('#0000ff'),
    '/long.html': STYLE + block('#ff0000', 400) + block('#00aa00', 400) + block('#0000ff', 400)
        + "<p><a href=#bottom style='font-size:30px'>down</a>" + block('#ffffff', 300) + "<h1 id=bottom>bottom</h1>" + block('#00aa00', 600),
    # The root as tall as the window, and the content running past it, as Wikipedia's skin has it.
    '/full.html': "<style>html, body {height: 100%} body {margin: 0}</style>" + block('#ff0000', 400) + block('#00aa00', 400)
        + block('#0000ff', 400),
    '/jump.html': STYLE + "<p><a href=#far style='font-size:30px'>far</a>" + block('#ffffff', 900) + block('#0000ff', 100, id='far')
        + block('#ffffff', 900),
    '/form.html': '<!DOCTYPE html>' + STYLE + """<form action=/echo>
<p><input name=q value=old style='width:300px; font-size:20px'>
<p><label><input type=checkbox name=all style='width:30px; height:30px'> all</label>
<p><select name=sort style='font-size:20px'><option>new<option>top<option>old</select>
<p><button style='font-size:20px'>Search</button></form>""",
    '/post.html': '<!DOCTYPE html>' + STYLE + """<form action=/echo method=post>
<p><input name=who style='width:300px; font-size:20px'>
<p><textarea name=note rows=3 cols=30></textarea>
<p><input type=submit value=Send style='font-size:20px'></form>""",
    '/before.html': STYLE + "<style>a.go::before{content:'GO GO GO'}</style>" + block('#ff0000')
        + "<p><a class=go href=green.html style='font-size:30px'></a>",
    '/live.html': STYLE + block('#ff0000', 50, id='box') + """<p><button id=b style='font-size:30px'>Blue</button>
<script>b.onclick = () => { document.getElementById('box').style.background = '#0000ff'; };</script>""",
    '/timer.html': STYLE + block('#ff0000', 50, id='box') + """<script>
setTimeout(() => { document.getElementById('box').style.background = '#00aa00'; }, 1500);</script>""",
    '/fetch.html': STYLE + block('#ff0000', 50, id='box') + """<p><button id=b style='font-size:30px'>Load</button>
<script>b.onclick = async () => { const r = await fetch('/color'); const c = await r.text();
document.getElementById('box').style.background = c; };</script>""",
    '/keys.html': STYLE + block('#ff0000', 50, id='box') + """<p><input id=i style='font-size:20px'>
<script>i.addEventListener('input', () => { if (i.value === 'go') document.getElementById('box').style.background = '#00aa00'; });</script>""",
    '/navigate.html': STYLE + """<p><button id=b style='font-size:30px'>Away</button>
<script>b.onclick = () => { location.href = '/blue.html'; };</script>""",
    '/image.html': STYLE + "<img src=/square.png width=80 height=40>",
    '/noscript.html': STYLE + "<body><noscript>" + block('#ff0000', 50) + "</noscript>" + block('#0000ff', 50),
    '/positioned.html': STYLE + "<div style='position:relative; height:100px'>" + block('#ff0000', 100)
        + "<div style='position:absolute; left:0; top:0; width:200px; height:50px; background:#0000ff'></div></div>",
    '/boxes.html': STYLE + block('#ff0000', 50, id='a')
        + "<div id=b style='height:50px; margin:20px; padding:10px; border:5px solid #000000; background:#0000ff'></div>",
    '/zoom.html': STYLE + "<a href=/blue.html style='display:block; margin-left:200px; width:100px; height:100px; background:#ff0000'></a>",
    '/select.html': STYLE + "<p style='font-size:40px; margin:0'>hello wide world</p><p style='font-size:40px; margin:0'>second line</p>",
    '/titled.html': "<title>A  titled\tpage</title>" + STYLE + block('#00aa00'),
    '/scriptedform.html': STYLE + "<form action=/echo><input name=q style='width:300px; height:30px; font-size:20px; padding:0'></form><script src=/slow.js></script>",
    '/scripted.html': STYLE + block('#ff0000') + "<script src=/slow.js></script>",
    # A field at the top of a long page: typing into it draws its text, without laying out the
    # page again.
    '/longfield.html': STYLE + "<input style='width:300px; height:30px; font-size:20px; border:1px solid #000; padding:0'>" + ''.join(f'<p>Paragraph {i} of a long page, with some words in it.' for i in range(5000)),
    '/backdrop.html': STYLE + "<div style='width:120px;height:60px;background:url(/square.png)'></div><p>after",
    '/backdropscript.html': STYLE + "<div style='width:120px;height:60px;background:url(/square.png)'></div><script>document.title = 'x'</script>",
    '/thin.html': STYLE + "<img src=/thin.png width=140 height=11 style='display:block'><p>after",
    '/ahead.html': STYLE + block('#ff0000') + "<img src=/later/a.png width=60 height=40 style='display:block'><p>after",
    '/six.html': STYLE + ''.join(f"<img src=/late/{k}.png width=40 height=30 style='display:block;margin-left:{20 + 50 * k}px'>" for k in range(6)),
    # A page for both schemes, as example.com is written, and one that is dark for everyone.
    '/schemes.html': "<!DOCTYPE html><html><head><style>html { color-scheme: light dark; background: light-dark(#eee, #222) }</style></head><body><p>Both</body></html>",
    '/dark.html': "<!DOCTYPE html><meta name=color-scheme content=dark><p>Dark",
    '/downloads.html': STYLE + "<p><a href=/files/data.bin style='font-size:30px'>data</a><p><a href=/report style='font-size:30px'>report</a>",
    '/find.html': STYLE + block('#ff0000', 300) + "<p style='font-size:40px; margin:0'>a needle here</p>"
        + block('#ffffff', 1200) + "<p style='font-size:40px; margin:0'>Needle again</p>" + block('#ffffff', 600),
}
FILES = {'/square.png': (png(8, 4, (0, 0xaa, 0)), 'image/png'), '/color': (b'#00aa00', 'text/plain'),
         '/files/data.bin': (bytes(range(256)) * 4, 'application/octet-stream'),
         '/report': (b'col\n1\n', 'text/csv', "attachment; filename*=UTF-8''r%C3%A9port%20..%2F2026.csv; filename=\"fallback.csv\"")}

def woff(ttf):
    """A WOFF 1.0 file of the TrueType font `ttf`, each table compressed (W3C WOFF 1.0 §5)."""
    import struct, zlib
    flavor, n = struct.unpack('>IH', ttf[:6])
    entries = [struct.unpack('>4sIII', ttf[12 + 16 * k:28 + 16 * k]) for k in range(n)]
    head = 44 + 20 * n
    data, dirs = b'', b''
    for tag, check, off, length in entries:
        raw = ttf[off:off + length]
        z = zlib.compress(raw)
        body = z if len(z) < len(raw) else raw
        dirs += struct.pack('>4sIIII', tag, head + len(data), len(body), length, check)
        data += body + b'\0' * (-len(body) % 4)
    total = 12 + 16 * n + sum(l + (-l % 4) for _, _, _, l in entries)
    return struct.pack('>4sIIHHIHHIIIII', b'wOFF', flavor, head + len(data), n, 0, total, 1, 0, 0, 0, 0, 0, 0) + dirs + data

def woff2_of(ttf):
    """A WOFF2 file of the TrueType font `ttf`, written by fontTools."""
    import io
    from fontTools.ttLib import woff2
    out = io.BytesIO()
    woff2.compress(io.BytesIO(ttf), out)
    return out.getvalue()

SERIF = open(os.path.join(ROOT, 'third_party/freefont/FreeSerif.ttf'), 'rb').read()
FONTS = {'/fonts/free.woff': woff(SERIF), '/fonts/free.ttf': SERIF, '/fonts/free.woff2': woff2_of(SERIF)}
FACE = "<style>@font-face {font-family: 'Web Face'; src: url(%s) format('%s')} p {font: 40px 'Web Face', sans-serif; margin: 0}</style>"
TEXT = "<p>Wag Wag Wag</p>"
SITE['/webfont.html'] = STYLE + FACE % ('/fonts/free.woff', 'woff') + TEXT
SITE['/webttf.html'] = STYLE + FACE % ('/fonts/free.ttf', 'truetype') + TEXT
SITE['/webwoff2.html'] = STYLE + FACE % ('/fonts/free.woff2', 'woff2') + TEXT
SITE['/webwoff2-bare.html'] = STYLE + FACE.replace(" format('%s')", "") % '/fonts/free.woff2' + TEXT
SITE['/nofont.html'] = STYLE + "<style>p {font: 40px 'Web Face', sans-serif; margin: 0}</style>" + TEXT
# The linked sheet's URL is relative to the sheet: from the page, ../fonts/ would miss.
SITE['/deep/er/sheet.html'] = STYLE + "<link rel=stylesheet href=/css/site.css>" + TEXT
SITE['/css/site.css'] = "@font-face {font-family: 'Web Face'; src: url(../fonts/free.woff)} p {font: 40px 'Web Face', sans-serif; margin: 0}"
# From another origin (localhost, not 127.0.0.1): used only if CORS allows it.
SITE['/crossfont.html'] = STYLE + FACE % ('http://localhost:PORT/fonts/free.woff', 'woff') + TEXT
SITE['/basefont.html'] = STYLE + '<base href=http://localhost:PORT/>' + FACE % ('/fonts/free.woff', 'woff') + TEXT
SITE['/corsfont.html'] = STYLE + FACE % ('http://localhost:PORT/cors/free.woff', 'woff') + TEXT

class Handler(http.server.BaseHTTPRequestHandler):
    log = []
    def reply(self, body, ctype='text/html', disposition=None):
        self.send_response(200 if body is not None else 404)
        self.send_header('Content-Type', ctype)
        if disposition:
            self.send_header('Content-Disposition', disposition)
        body = body if body is not None else b'<p>not found'
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        Handler.log.append(('GET', self.path, ''))
        path, _, query = self.path.partition('?')
        if path == '/slow.html':
            time.sleep(SLOW)
            self.reply(f"{STYLE}{block('#00aa00')}<p>slow".encode())
        elif path == '/slow.js':
            time.sleep(2.5)
            self.reply(b"var d = document.createElement('div'); d.style.cssText = 'height:50px; background:#00aa00'; document.body.appendChild(d);", 'text/javascript')
        elif path == '/thin.png':
            self.reply(png(8, 4, (0, 0xaa, 0)), 'image/png')
        elif path.startswith('/later/'):
            time.sleep(2.5)
            self.reply(png(8, 4, (0, 0xaa, 0)), 'image/png')
        elif path.startswith('/late/'):
            # Each picture takes a while: fetched one at a time, six take six times as long.
            time.sleep(0.8)
            Handler.log.append(('LATE', path, time.time()))
            self.reply(png(8, 4, (0, 0xaa, 0)), 'image/png')
        elif path in FONTS or path == '/cors/free.woff':
            body = FONTS.get(path, FONTS['/fonts/free.woff'])
            self.send_response(200)
            self.send_header('Content-Type', 'font/woff')
            if path.startswith('/cors/'):
                self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == '/huge.png':
            self.reply(HUGE[0] if HUGE else HUGE.append(png(4096, 4096, (0, 0xaa, 0))) or HUGE[0], 'image/png')
        elif path == '/framed/sheet.css':
            self.reply(b'body { background: #0000ff }', 'text/css')
        elif path.startswith('/framed/'):
            # A frame's document, red unless it may be shown, with the headers that say so.
            name = path[len('/framed/'):]
            if name == 'slow.html':
                time.sleep(2.5)
            color = {'ok.html': '#0000ff', 'same.html': '#00aa00', 'slow.html': '#00aa00'}.get(name, '#ff0000')
            body = f"<body style='margin:0;background:{color}'>".encode()
            # Frames with a style sheet and with an image of their own (green).
            backdrop = b"<style>body { margin: 0; background: url(/square.png) 0 0 / 100% 100% }</style><body>"
            picture = b"<body style='margin:0'><img src=/square.png style='display:block; width:200px; height:50px'>"
            body = {'styled.html': b"<link rel=stylesheet href=sheet.css><body style='margin:0'>",
                    'picture.html': picture, 'noimages.html': picture,
                    'backdrop.html': backdrop, 'nobackdrop.html': backdrop,
                    # Text in a web font of the frame's own, and without one.
                    'font.html': (STYLE + FACE % ('/fonts/free.woff', 'woff') + TEXT).encode(),
                    'nofonts.html': (STYLE + FACE % ('/fonts/free.woff', 'woff') + TEXT).encode(),
                    'plainfont.html': (STYLE + "<style>p {font: 40px 'Web Face', sans-serif; margin: 0}</style>" + TEXT).encode(),
                    # One 4096 × 4096 image five times and as the background: 384 MiB of pixels
                    # to copy, past the budget.
                    'many.html': b"<style>body { margin: 0; display: flex; background: url(/huge.png) }</style><body>"
                        + b"<img src=/huge.png style='width:30px; height:50px'>" * 5,
                    }.get(name, body)
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            if name == 'deny.html':
                self.send_header('X-Frame-Options', 'DENY')
            if name == 'same.html':
                self.send_header('X-Frame-Options', 'SAMEORIGIN')
            if name == 'nofonts.html':
                self.send_header('Content-Security-Policy', "font-src 'none'")
            if name in ('noimages.html', 'nobackdrop.html'):
                # Its own policy, not the page's, decides its images.
                self.send_header('Content-Security-Policy', "img-src 'none'")
            if name == 'none.html':
                self.send_header('Content-Security-Policy', "frame-ancestors 'none'")
            if name == 'ancestors.html':
                # frame-ancestors wins over X-Frame-Options, either way.
                self.send_header('X-Frame-Options', 'SAMEORIGIN')
                self.send_header('Content-Security-Policy', "frame-ancestors 'self'")
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path.startswith('/nest/'):
            # Frames in frames (case_nested_frames and after): each document with its headers.
            name = path[len('/nest/'):]
            if name not in NEST:
                self.reply(None)
                return
            body, headers = NEST[name]
            body = body.replace('PORT', str(self.server.server_address[1])).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == '/css/site.css':
            self.reply(SITE[path].encode(), 'text/css')
        elif path == '/echo':
            self.reply(f"{STYLE}{block('#0000ff')}<p>{query}".encode())
        elif path in FILES:
            self.reply(*FILES[path])
        else:
            page = SITE.get(path)
            if page:
                page = page.replace('PORT', str(self.server.server_address[1]))
            self.reply(page.encode() if page else None)
    def do_POST(self):
        n = int(self.headers.get('Content-Length', '0'))
        body = self.rfile.read(n).decode()
        Handler.log.append(('POST', self.path, body))
        self.reply(f"{STYLE}{block('#00aa00')}<p>posted".encode())
    def log_message(self, *a):
        pass

class Gui:
    """A running gui, and a client of it."""
    def __init__(self, url, args=(), env=None, port=None):
        self.port = port or free_port()
        cmd = [GUI, '--listen', f'127.0.0.1:{self.port}', '--size', f'{W}x{H}', *args]
        if url:
            cmd.append(url)
        self.p = subprocess.Popen(cmd, cwd=ROOT, stderr=subprocess.PIPE, env=env)
        line = b''
        for _ in range(50):
            line = self.p.stderr.readline()
            if b'listening' in line or not line:
                break
        if b'listening' not in line:
            raise RuntimeError(f'gui did not start: {line!r}')
        self.c = None
    def connect(self, password=None, encodings=(16, 1, 0), fmt=None):
        self.c = rfb.socket_client('127.0.0.1', self.port, timeout=20)
        self.c.handshake(password)
        if fmt:
            self.c.set_format(fmt)
        self.c.set_encodings(list(encodings))
        self.c.request(False)
        self.c.message()
        return self.c
    def close(self):
        if self.c:
            self.c.sock.close()
        self.p.kill()
        self.p.wait()

def free_port():
    import socket
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p

SHOW = None
# How long without an update counts as settled, in seconds.
SETTLE = 0.4
# How long /slow.html takes, in seconds.
SLOW = 2.5
STEP = [0]

def update(c, name=''):
    """Asks for what changed, and checks that it adds up to the full frame. Returns the update's
    encodings."""
    c.request(True)
    kind, rects = c.message()
    assert kind == 'update', kind
    # Pages load in the background: take updates until none comes for a moment, so the page
    # that was going to load is in.
    while True:
        c.request(True)
        c.sock.settimeout(SETTLE)
        try:
            kind, more = c.message()
        except (TimeoutError, OSError):
            break
        finally:
            c.sock.settimeout(20)
        assert kind == 'update', kind
        rects = rects + more
    built = list(c.fb)
    c.request(False)
    c.message()
    if c.fb != built:
        bad = sum(1 for a, b in zip(c.fb, built) if a != b)
        raise AssertionError(f'the incremental frame differs from the full one in {bad} pixels')
    if SHOW:
        from PIL import Image
        im = Image.new('RGB', (c.width, c.height))
        im.putdata([((q >> 16) & 255, (q >> 8) & 255, q & 255) for q in (rfb.to_rgb(c.fmt, v) for v in c.fb)])
        STEP[0] += 1
        im.save(os.path.join(SHOW, f'{STEP[0]:03d}-{name}.png'))
    return [r[4] if isinstance(r, tuple) and len(r) > 4 else r for r in rects]

def at(c, x, y):
    return rfb.to_rgb(c.fmt, c.fb[y * c.width + x])

def near(a, b, tol=8):
    return all(abs(((a >> s) & 255) - ((b >> s) & 255)) <= tol for s in (0, 8, 16))

def expect(c, x, y, color, what):
    got = at(c, x, y)
    assert near(got, color), f'{what}: pixel {x},{y} is #{got:06x}, not #{color:06x}'

def no_update(c, wait=0.6):
    """Asks for an update and checks that none comes: nothing changed."""
    c.request(True)
    c.sock.settimeout(wait)
    try:
        m = c.message()
    except (TimeoutError, OSError):
        c.sock.settimeout(20)
        return
    raise AssertionError(f'an update came though nothing changed: {m[0]}')

def requested(path_start, method='GET'):
    return [l for l in Handler.log if l[0] == method and l[1].startswith(path_start)]

# The cases. Each gets the site's base URL and returns nothing, or raises.

def case_first_frame(base):
    g = Gui(base + '/red.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        assert (c.width, c.height) == (W, H)
        assert c.name == b'Hognose'
        expect(c, 2, 2, 0xf1f3f4, 'the bar')
        expect(c, 100, BAR + 20, RED, 'the red block')
        update_none = no_update(c)
    finally:
        g.close()

def case_link_back_forward_reload(base):
    g = Gui(base + '/red.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        c.click(30, BAR + 50 + 16 + 15)
        update(c, 'green')
        expect(c, 100, BAR + 20, GREEN, 'after the link')
        assert requested('/green.html'), 'the link was not fetched'
        c.click(18, 18)
        update(c, 'back')
        expect(c, 100, BAR + 20, RED, 'after back')
        c.click(50, 18)
        update(c, 'forward')
        expect(c, 100, BAR + 20, GREEN, 'after forward')
        before = len(requested('/green.html'))
        c.click(82, 18)
        time.sleep(0.2)
        assert len(requested('/green.html')) == before + 1, 'reload did not fetch again'
        # Alt+Left is back too.
        c.key(0xffe9, True); c.tap(0xff51); c.key(0xffe9, False)
        update(c, 'alt-left')
        expect(c, 100, BAR + 20, RED, 'after Alt+Left')
    finally:
        g.close()

def case_still_link(base):
    """Without scripts, a link is followed by the browser itself."""
    g = Gui(base + '/red.html', ['--no-js'])
    try:
        c = g.connect()
        c.click(30, BAR + 50 + 16 + 15)
        update(c, 'green')
        expect(c, 100, BAR + 20, GREEN, 'after the link')
    finally:
        g.close()

def case_generated_link(base):
    """Clicking a link's ::before text follows the link, with scripts and without (the text is
    a stand-in node that only the drawn copy of the document has)."""
    for args in (['--no-js'], ['--engine', ENGINE]):
        g = Gui(base + '/before.html', args)
        try:
            c = g.connect()
            expect(c, 100, BAR + 20, RED, 'before the click')
            c.click(30, BAR + 50 + 16 + 15)
            update(c, 'green')
            expect(c, 100, BAR + 20, GREEN, 'after the click (%s)' % args[0])
        finally:
            g.close()

def case_scroll(base):
    g = Gui(base + '/long.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        expect(c, 100, BAR + 10, RED, 'the top')
        for _ in range(9):
            c.pointer(300, 300, 16); c.pointer(300, 300, 0)
        kinds = update(c, 'wheel')
        assert 1 in kinds, f'no CopyRect for a scroll: {kinds}'
        expect(c, 100, BAR + 10, GREEN, 'after the wheel (432 px)')
        c.tap(0xff56)  # Page Down
        update(c, 'pagedown')
        expect(c, 100, BAR + 10, BLUE, 'after Page Down')
        c.tap(0xff50)  # Home
        update(c, 'home')
        expect(c, 100, BAR + 10, RED, 'after Home')
        c.tap(0xff57)  # End
        update(c, 'end')
        expect(c, 100, H - 5, GREEN, 'after End')
        no_update(c)
        c.tap(0xff54)  # Down at the bottom: nothing moves
        no_update(c)
    finally:
        g.close()

def case_scroll_past_root(base):
    # html and body are 100% tall, so the root box is the window's height; the page must still
    # scroll to the content below it, as browsers scroll the root's overflow.
    g = Gui(base + '/full.html', ['--no-js'])
    try:
        c = g.connect()
        expect(c, 100, BAR + 10, RED, 'the top')
        for _ in range(9):
            c.pointer(300, 300, 16); c.pointer(300, 300, 0)
        update(c, 'wheel')
        expect(c, 100, BAR + 10, GREEN, 'after the wheel (432 px)')
        c.tap(0xff57)  # End
        update(c, 'end')
        expect(c, 100, H - 5, BLUE, 'after End')
    finally:
        g.close()

def case_fragment(base):
    g = Gui(base + '/jump.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        before = len(requested('/jump.html'))
        c.click(20, BAR + 16 + 15)
        update(c, 'fragment')
        expect(c, 100, BAR + 10, BLUE, 'after the fragment link')
        assert len(requested('/jump.html')) == before, 'a fragment link fetched the page again'
    finally:
        g.close()

def case_form_get(base):
    g = Gui(base + '/form.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        y = BAR + 20 + 14
        c.click(100, y)
        for _ in range(3):
            c.tap(0xff08)
        for ch in b'new words':
            c.tap(ch)
        update(c, 'typed')
        c.click(15, BAR + 70 + 15)   # the checkbox
        update(c, 'checked')
        c.click(30, BAR + 70 + 50 + 14)   # the select: its list opens
        update(c, 'list')
        c.click(30, BAR + 70 + 50 + 30 + 20 + 10)   # its second option
        update(c, 'picked')
        c.click(40, 210)   # Search
        update(c, 'sent')
        got = requested('/echo?')
        assert got, 'the form was not sent'
        q = urllib.parse.parse_qs(got[-1][1].partition('?')[2])
        assert q == {'q': ['new words'], 'all': ['on'], 'sort': ['top']}, q
        expect(c, 100, BAR + 20, BLUE, 'the result')
    finally:
        g.close()

def case_enter_submits(base):
    g = Gui(base + '/form.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        c.click(100, BAR + 20 + 14)
        c.tap(ord('x'))
        c.tap(0xff0d)
        update(c, 'entered')
        got = requested('/echo?')
        assert got and 'q=oldx' in got[-1][1], got[-1:]
    finally:
        g.close()

def case_form_post(base):
    g = Gui(base + '/post.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        c.click(100, BAR + 20 + 14)
        for ch in b'me':
            c.tap(ch)
        c.tap(0xff09)   # Tab: the textarea
        for k in [ord('a'), 0xff0d, ord('b')]:
            c.tap(k)
        update(c, 'typed')
        c.tap(0xff09)   # Tab: Send; Enter clicks it
        c.tap(0xff0d)
        update(c, 'posted')
        got = requested('/echo', 'POST')
        assert got, 'nothing was posted'
        assert urllib.parse.parse_qs(got[-1][2]) == {'who': ['me'], 'note': ['a\r\nb']}, got[-1]
        expect(c, 100, BAR + 20, GREEN, 'the result')
    finally:
        g.close()

def case_schemes(base):
    for page, color in [('/schemes.html', 0xeeeeee), ('/dark.html', 0x121212)]:
        g = Gui(base + page)
        try:
            expect(g.connect(), W // 2, H // 2, color, page)
        finally:
            g.close()

def case_live_click(base):
    g = Gui(base + '/live.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        expect(c, 100, BAR + 20, RED, 'before the click')
        c.click(40, BAR + 50 + 16 + 18)
        update(c, 'clicked')
        expect(c, 100, BAR + 20, BLUE, 'after the click')
    finally:
        g.close()

def case_timer(base):
    """A timer fires with no input: the update the client asked for comes when it does."""
    g = Gui(base + '/timer.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        # The timer counts from the load, so it has not fired yet: the update has to wait for it.
        expect(c, 100, BAR + 20, RED, 'before the timer')
        start = time.time()
        update(c, 'timer')
        took = time.time() - start
        expect(c, 100, BAR + 20, GREEN, 'after the timer')
        assert took < 5, f'the timer took {took:.1f}s'
    finally:
        g.close()

def case_fetch(base):
    g = Gui(base + '/fetch.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        c.click(40, BAR + 50 + 16 + 18)
        update(c, 'fetched')
        expect(c, 100, BAR + 20, GREEN, 'after the fetch')
        assert requested('/color')
    finally:
        g.close()

def case_input_event(base):
    g = Gui(base + '/keys.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        c.click(60, BAR + 50 + 16 + 14)
        c.tap(ord('g'))
        update(c, 'g')
        expect(c, 100, BAR + 20, RED, 'after g')
        c.tap(ord('o'))
        update(c, 'go')
        expect(c, 100, BAR + 20, GREEN, 'after go: the input event ran')
    finally:
        g.close()

def case_script_navigates(base):
    g = Gui(base + '/navigate.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        c.click(40, BAR + 16 + 18)
        update(c, 'away')
        expect(c, 100, BAR + 20, BLUE, 'after the script navigated')
        c.click(18, 18)
        update(c, 'back')
        assert not near(at(c, 100, BAR + 20), BLUE), 'back did not leave the page'
    finally:
        g.close()

def case_address_bar(base):
    g = Gui(None, ['--engine', ENGINE])
    try:
        c = g.connect()
        c.click(300, 18)
        for ch in (base + '/green.html').encode():
            c.tap(ch)
        update(c, 'typing')
        c.tap(0xff0d)
        update(c, 'went')
        expect(c, 100, BAR + 20, GREEN, 'the typed address')
        # Ctrl+L, a few keys, Escape: the address is the page's again, and nothing is fetched.
        before = len(Handler.log)
        c.key(0xffe3, True); c.tap(ord('l')); c.key(0xffe3, False)
        for ch in b'nowhere':
            c.tap(ch)
        update(c, 'ctrl-l')
        c.tap(0xff1b)
        update(c, 'escape')
        assert len(Handler.log) == before
        # The address again, from the keyboard: a host and path without the scheme.
        c.key(0xffe3, True); c.tap(ord('l')); c.key(0xffe3, False)
        for ch in (base.replace('http://', '') + '/blue.html').encode():
            c.tap(ch)
        c.tap(0xff0d)
        update(c, 'no-scheme')
        expect(c, 100, BAR + 20, BLUE, 'a host and path')
    finally:
        g.close()

def text_pixels(page, base):
    """The pixels of the text of `page` (a line at the top), as the gui draws them."""
    g = Gui(base + page, ['--engine', ENGINE])
    try:
        c = g.connect()
        time.sleep(0.5)
        return tuple(at(c, x, y) for y in range(BAR, BAR + 50, 2) for x in range(0, 400, 2))
    finally:
        g.close()

def case_web_fonts(base):
    """`@font-face` fonts draw the text: WOFF and WOFF2 as the TrueType file they hold; a linked sheet's
    font URL relative to the sheet; another origin's font only with CORS."""
    fallback = text_pixels('/nofont.html', base)
    w = text_pixels('/webfont.html', base)
    assert w != fallback, 'the WOFF web font draws the text'
    assert text_pixels('/webttf.html', base) == w, 'the TrueType file draws it the same'
    assert text_pixels('/webwoff2.html', base) == w, 'the WOFF2 file draws it the same'
    assert text_pixels('/webwoff2-bare.html', base) == w, 'a .woff2 URL without format() is read too'
    assert text_pixels('/deep/er/sheet.html', base) == w, "a linked sheet's font, relative to the sheet"
    assert text_pixels('/crossfont.html', base) == fallback, "another origin's font without CORS isn't used"
    assert text_pixels('/basefont.html', base) == fallback, "nor when <base href> names the font's origin"
    assert text_pixels('/corsfont.html', base) == w, "another origin's font with Access-Control-Allow-Origin is"

def case_image(base):
    g = Gui(base + '/image.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        expect(c, 40, BAR + 20, GREEN, 'the image')
        assert requested('/square.png')
    finally:
        g.close()

def case_backdrop(base):
    """A background image on a page with nothing else to fetch, with scripts and without."""
    for page in '/backdrop.html', '/backdropscript.html':
        g = Gui(base + page, ['--engine', ENGINE])
        try:
            c = g.connect()
            expect(c, 40, BAR + 20, GREEN, f'the background of {page}')
        finally:
            g.close()

def case_canvas(base):
    """What a script draws on a canvas is painted, and painted again when it draws more."""
    g = Gui(base + '/canvas.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        expect(c, 20, BAR + 20, RED, 'the square')
        expect(c, 150, BAR + 50, BLUE, 'the disc')
        expect(c, 150, BAR + 5, WHITE, 'outside the disc')
        expect(c, 300, BAR + 50, WHITE, 'past the canvas')
        # The text canvas, below: black strokes of the Is, white beside them.
        row = [at(c, x, BAR + 100 + 30) for x in range(0, 200)]
        dark = sum(1 for v in row if near(v, 0x000000))
        assert 20 <= dark <= 120, f'the text on the canvas: {dark} dark pixels across it'
        c.click(20, BAR + 20)
        update(c, 'drawn again')
        expect(c, 20, BAR + 20, GREEN, 'after the click')
        expect(c, 150, BAR + 50, BLUE, 'the disc, kept')
    finally:
        g.close()

def case_error_page(base):
    g = Gui('http://127.0.0.1:1/', ['--engine', ENGINE])
    try:
        c = g.connect()
        expect(c, 2, 2, 0xf1f3f4, 'the bar')
        c.click(300, 18)
        for ch in (base + '/red.html').encode():
            c.tap(ch)
        c.tap(0xff0d)
        update(c, 'recovered')
        expect(c, 100, BAR + 20, RED, 'a page after the error')
    finally:
        g.close()

def case_formats(base):
    """16-bit and 8-bit colour, big-endian, Raw only: the same picture."""
    g = Gui(base + '/live.html', ['--engine', ENGINE])
    try:
        for fmt, enc in [(dict(bpp=16, depth=16, big=1, true=1, rmax=31, gmax=63, bmax=31, rs=11, gs=5, bs=0), (0,)),
                         (dict(bpp=8, depth=8, big=0, true=1, rmax=7, gmax=7, bmax=3, rs=0, gs=3, bs=6), (16, 0)),
                         (dict(bpp=32, depth=24, big=1, true=1, rmax=255, gmax=255, bmax=255, rs=0, gs=8, bs=16), (1, 0))]:
            c = g.connect(fmt=None, encodings=enc)
            c.set_format(fmt)
            c.fmt = fmt
            c.request(False)
            c.message()
            expect(c, 100, BAR + 20, RED, f'{fmt["bpp"]}-bit')
            c.sock.close()
    finally:
        g.close()

def case_clients_in_turn(base):
    """The window outlives a client: the next one sees the page the last one left."""
    g = Gui(base + '/red.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        c.click(30, BAR + 50 + 16 + 15)
        update(c, 'green')
        c.sock.close()
        c = g.connect()
        expect(c, 100, BAR + 20, GREEN, 'the second client')
        # A client that sends junk is dropped; the next is served.
        c.sock.sendall(bytes([99]) * 20)
        time.sleep(0.2)
        c.sock.close()
        c = g.connect()
        expect(c, 100, BAR + 20, GREEN, 'after a client sent junk')
    finally:
        g.close()

def case_password(base):
    env = dict(os.environ, HOGNOSE_VNC_PASSWORD='sesame')
    g = Gui(base + '/red.html', ['--engine', ENGINE], env=env)
    try:
        try:
            g.connect(password=b'wrong')
            raise AssertionError('a wrong password was let in')
        except rfb.Refused:
            pass
        c = g.connect(password=b'sesame')
        assert c.security == 2
        expect(c, 100, BAR + 20, RED, 'with the password')
    finally:
        g.close()

VNCDO = None

def case_vncdotool(base):
    """Another client, vncdotool (--vncdo PATH): it connects, clicks a link and captures."""
    if not VNCDO:
        print('      (skipped: no --vncdo)')
        return
    import tempfile
    from PIL import Image
    g = Gui(base + '/red.html', ['--engine', ENGINE])
    try:
        out = os.path.join(tempfile.mkdtemp(), 'shot.png')
        subprocess.run([VNCDO, '-s', f'127.0.0.1::{g.port}', 'move', '30', str(BAR + 50 + 16 + 15), 'click', '1',
                        'pause', '0.5', 'capture', out], check=True, timeout=60)
        im = Image.open(out).convert('RGB')
        assert im.size == (W, H), im.size
        px = im.getpixel((100, BAR + 20))
        assert near((px[0] << 16) | (px[1] << 8) | px[2], GREEN), f'vncdotool saw {px} after the link'
    finally:
        g.close()


def blend(d, rgb, a):
    """`rgb` over `d` at alpha `a`, as raster::blend mixes them."""
    out = 0
    for sh in (16, 8, 0):
        s_, d_ = (rgb >> sh) & 255, (d >> sh) & 255
        out |= ((s_ * a + d_ * (255 - a) + 127) // 255) << sh
    return out

CONTENT, PADDING, MARGIN = (0x6fa8dc, 0xa8), (0x93c47d, 0x8c), (0xf6b26b, 0xa8)

def ctrl(c, ch, shift=False):
    c.key(0xffe3, True)
    if shift:
        c.key(0xffe1, True)
    c.tap(ord(ch))
    if shift:
        c.key(0xffe1, False)
    c.key(0xffe3, False)

LIT_ORANGE, LIT_YELLOW = 0xffbd7e, 0xfff580

def lit(c, color):
    """Whether any pixel of the page shows the highlight colour `color`."""
    return any(near(at(c, x, y), color, 10) for y in range(BAR, H, 3) for x in range(0, W, 3))

def case_find(base):
    """Ctrl+F, then typing: the first match is lit orange and scrolled into view; Enter goes to
    the next (below), Shift+Enter back; Escape closes the field and the highlights go."""
    g = Gui(base + '/find.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        expect(c, 100, BAR + 10, RED, 'the top')
        ctrl(c, 'f')
        for ch in 'needle':
            c.tap(ord(ch))
        update(c, 'find')
        assert lit(c, LIT_ORANGE), 'the current match is not lit orange'
        first = c.fb[:]
        c.tap(0xff0d)  # Enter: the next match, far below
        update(c, 'next')
        assert lit(c, LIT_ORANGE), 'the second match is not lit'
        assert not near(at(c, 100, BAR + 10), RED), 'the page did not scroll to the second match'
        c.key(0xffe1, True); c.tap(0xff0d); c.key(0xffe1, False)  # Shift+Enter: back to the first
        update(c, 'previous')
        expect(c, 100, BAR + 10, RED, 'back at the first match, near the top')
        c.tap(0xff1b)  # Escape
        update(c, 'close')
        assert not lit(c, LIT_ORANGE), 'a highlight is left after Escape'
    finally:
        g.close()

def case_zoom(base):
    """Ctrl+= zooms in a step at a time, to 200%: the page is laid out at half the width and
    drawn twice the size, and a click lands on what is drawn under it. Ctrl+0 resets, Ctrl+-
    zooms out."""
    g = Gui(base + '/zoom.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        expect(c, 250, BAR + 50, RED, 'the block at 100%')
        expect(c, 350, BAR + 50, WHITE, 'beside the block at 100%')
        for _ in range(6):  # 110, 125, 150, 175, 200, 250
            ctrl(c, '=')
        update(c, 'zoom 250%')
        expect(c, 600, BAR + 200, RED, 'the block at 250% (x 500-750, 250 tall)')
        ctrl(c, '-')
        update(c, 'zoom 200%')
        expect(c, 450, BAR + 150, RED, 'the block at 200% (x 400-600, 200 tall)')
        expect(c, 350, BAR + 50, WHITE, 'left of the block at 200%')
        ctrl(c, '0')
        update(c, 'zoom 100%')
        expect(c, 450, BAR + 50, WHITE, 'beside the block, back at 100%')
        expect(c, 250, BAR + 50, RED, 'the block, back at 100%')
        for _ in range(4):
            ctrl(c, '=')
        update(c, 'zoom 175%')
        c.pointer(500, BAR + 100, 1); c.pointer(500, BAR + 100, 0)  # outside the block at 100%
        update(c, 'click')
        expect(c, 100, BAR + 10, BLUE, 'the link followed by a click on it zoomed')
    finally:
        g.close()

LIT_SELECTION = 0xa5cbff

def copied(c):
    """Takes server messages until a ServerCutText comes; its text."""
    c.sock.settimeout(5)
    while True:
        m = c.message()
        if m[0] == 'cut':
            return m[1]

def case_select(base):
    """A drag across text selects it, lit blue, to the character under the pointer; Ctrl+C
    puts it on the viewer's clipboard; Ctrl+A selects the page; a click clears it."""
    from PIL import ImageFont
    face = ImageFont.truetype(os.path.join(ROOT, 'third_party/dejavu/DejaVuSans.ttf'), 40)
    g = Gui(base + '/select.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        y = BAR + 25
        c.pointer(1, y, 1); c.pointer(100, y, 1)
        update(c, 'part of a drag')
        c.pointer(300, y, 1); c.pointer(W - 5, y, 1); c.pointer(W - 5, y, 0)
        update(c, 'drag')
        assert lit(c, LIT_SELECTION), 'the selection is not lit'
        ctrl(c, 'c')
        got = copied(c)
        assert got == b'hello wide world', f'copied {got!r}'
        # To just past the middle of the "d" of "wide".
        x = int(face.getlength('hello wid')) - 4
        c.pointer(1, y, 1); c.pointer(x, y, 1); c.pointer(x, y, 0)
        update(c, 'drag to a character')
        ctrl(c, 'c')
        got = copied(c)
        assert got == b'hello wid', f'copied {got!r}'
        ctrl(c, 'a')
        update(c, 'select all')
        ctrl(c, 'c')
        got = copied(c)
        assert got == b'hello wide world\nsecond line', f'copied {got!r}'
        c.pointer(300, H - 20, 1); c.pointer(300, H - 20, 0)
        update(c, 'click')
        assert not lit(c, LIT_SELECTION), 'the selection is still lit after a click'
    finally:
        g.close()

STRIP = 28

def case_tabs(base):
    """A middle click on a link opens it in a tab behind; the strip appears and the page moves
    down under it. Ctrl+Tab and a click on the strip switch tabs; Ctrl+T opens one with the
    address ready; Ctrl+1 goes to the first; Ctrl+W closes, and with one tab left the strip goes."""
    g = Gui(base + '/zoom.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        expect(c, 250, BAR + 50, RED, 'the link block, one tab')
        c.pointer(250, BAR + 50, 2); c.pointer(250, BAR + 50, 0)  # middle click
        update(c, 'opened behind')
        expect(c, 250, BAR + STRIP + 50, RED, 'the page, under the strip')
        c.key(0xffe3, True); c.tap(0xff09); c.key(0xffe3, False)  # Ctrl+Tab
        update(c, 'second tab')
        expect(c, 100, BAR + STRIP + 10, BLUE, 'the link loaded in the second tab')
        c.pointer(100, BAR + 14, 1); c.pointer(100, BAR + 14, 0)  # the first tab on the strip
        update(c, 'first tab')
        expect(c, 250, BAR + STRIP + 50, RED, 'back on the first tab')
        ctrl(c, 't')
        for ch in (base.replace('http://', '') + '/green.html').encode():
            c.tap(ch)
        c.tap(0xff0d)
        update(c, 'new tab')
        expect(c, 100, BAR + STRIP + 10, GREEN, 'the new tab, its address typed')
        ctrl(c, '1')
        update(c, 'ctrl-1')
        expect(c, 250, BAR + STRIP + 50, RED, 'Ctrl+1: the first tab')
        ctrl(c, 'w')
        update(c, 'closed')
        expect(c, 100, BAR + STRIP + 10, GREEN, 'the next tab after closing the first (the new one, opened after it)')
        ctrl(c, 'w')
        update(c, 'closed again')
        expect(c, 100, BAR + 10, BLUE, 'one tab left, no strip')
    finally:
        g.close()

def case_bookmarks(base):
    """Ctrl+D bookmarks the page (its address and title go to the --bookmarks file), and again
    takes it away; Ctrl+Shift+O shows the bookmarks as links, which go where they say; the file
    is read back by the next run."""
    import tempfile
    d = tempfile.mkdtemp()
    path = os.path.join(d, 'bookmarks.txt')
    g = Gui(base + '/titled.html', ['--engine', ENGINE, '--bookmarks', path])
    try:
        c = g.connect()
        ctrl(c, 'd')
        update(c, 'bookmarked')
        want = base + '/titled.html\tA titled page\n'
        got = open(path).read()
        assert got == want, f'the file has {got!r}'
        ctrl(c, 'd')
        update(c, 'unbookmarked')
        got = open(path).read()
        assert got == '', f'after a second Ctrl+D the file has {got!r}'
        ctrl(c, 'd')
        update(c, 'bookmarked again')
        ctrl(c, 'o', shift=True)
        update(c, 'the bookmarks page')
        expect(c, 30, BAR + 20, WHITE, 'the bookmarks page, not the green page')
    finally:
        g.close()
    g = Gui(None, ['--engine', ENGINE, '--bookmarks', path])
    try:
        c = g.connect()
        ctrl(c, 'o', shift=True)
        update(c, 'the bookmarks page, read back')
        # The first link, below the heading: "A titled page".
        found = None
        for y in range(BAR + 40, BAR + 140):
            if any(near(at(c, x, y), 0x0000ee, 60) for x in range(16, 120)):
                found = y
                break
        assert found, 'no link on the bookmarks page'
        c.pointer(30, found + 3, 1); c.pointer(30, found + 3, 0)
        update(c, 'followed')
        expect(c, 100, BAR + 10, GREEN, 'the bookmarked page, from its link')
    finally:
        g.close()

def case_downloads(base):
    """A link to a type the window can't show saves the file in --downloads DIR and shows where;
    one with Content-Disposition: attachment is saved under its filename* (made safe: no path
    separators), and the same file again gets a numbered name."""
    import tempfile
    d = tempfile.mkdtemp()
    g = Gui(base + '/downloads.html', ['--engine', ENGINE, '--downloads', d])
    try:
        c = g.connect()
        c.pointer(20, BAR + 30, 1); c.pointer(20, BAR + 30, 0)
        update(c, 'downloaded')
        got = open(os.path.join(d, 'data.bin'), 'rb').read()
        assert got == bytes(range(256)) * 4, 'data.bin was not saved byte for byte'
        c.key(0xffe9, True); c.tap(0xff51); c.key(0xffe9, False)  # Alt+Left: back
        update(c, 'back')
        c.pointer(20, BAR + 80, 1); c.pointer(20, BAR + 80, 0)
        update(c, 'report')
        names = sorted(os.listdir(d))
        assert names == ['data.bin', 'r\u00e9port .._2026.csv'], f'the folder has {names}'
        c.key(0xffe9, True); c.tap(0xff51); c.key(0xffe9, False)
        update(c, 'back again')
        c.pointer(20, BAR + 80, 1); c.pointer(20, BAR + 80, 0)
        update(c, 'report again')
        names = sorted(os.listdir(d))
        assert 'r\u00e9port .._2026 (1).csv' in names, f'the second copy is not numbered: {names}'
    finally:
        g.close()

def case_resize(base):
    """A client that takes ExtendedDesktopSize is told the server takes SetDesktopSize; asking
    for a size gets it (kept within 200 × 100 and 4096 × 4096), told with reason 1, and the page
    is laid out again across the new width."""
    g = Gui(base + '/long.html', ['--engine', ENGINE])
    try:
        c = g.connect(encodings=(16, 1, 0, -308))
        assert c.sizes and c.sizes[0][:4] == (0, 0, W, H), f'no announcement: {c.sizes}'
        expect(c, 100, BAR + 10, RED, 'before')
        c.set_desktop_size(800, 520)
        update(c, 'resized')
        assert (c.width, c.height) == (800, 520), f'the framebuffer is {c.width}x{c.height}'
        assert c.sizes[-1][:4] == (1, 0, 800, 520), f'told {c.sizes[-1][:4]}'
        expect(c, 790, BAR + 10, RED, 'the block across the wider window')
        c.tap(0xff57)  # End: the bottom of the page at the new height
        update(c, 'end')
        expect(c, 100, 515, GREEN, 'the last block at the bottom of the taller window')
        c.set_desktop_size(50, 50)
        update(c, 'too small')
        assert (c.width, c.height) == (200, 100), f'not kept to the least size: {c.width}x{c.height}'
    finally:
        g.close()

def case_parallel(base):
    """A page's images are fetched together: six that each take 0.8 s to come arrive within
    about one such wait of each other, not one after another, and are all drawn."""
    Handler.log.clear()
    g = Gui(base + '/six.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        # The pictures may already be in the first frame: ask for whole frames until they are.
        until = time.time() + 15
        while time.time() < until and not near(at(c, 40, BAR + 8 + 15), GREEN):
            time.sleep(0.2)
            c.request(False)
            c.message()
        for k in range(6):
            expect(c, 20 + 50 * k + 20, BAR + 8 + 30 * k + 15, GREEN, f'picture {k}')
        times = [t for (kind, _, t) in Handler.log if kind == 'LATE']
        assert len(times) == 6, f'{len(times)} pictures were fetched'
        spread = max(times) - min(times)
        assert spread < 1.2, f'the pictures came over {spread:.1f} s: one at a time'
    finally:
        g.close()

SITE['/undefined.html'] = STYLE + "<style>x-box { display: block; height: 50px; background: #00aa00 } x-box:not(:defined) { background: #ff0000 }</style><x-box></x-box>"
SITE['/defined.html'] = SITE['/undefined.html'] + "<script>customElements.define('x-box', class extends HTMLElement {});</script>"

def case_defined(base):
    """A custom element is `:defined` where scripts ran, and not on a page without any."""
    g = Gui(base + '/undefined.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        expect(c, 50, BAR + 20, RED, 'no script defined it')
        go_to(c, base + '/defined.html')
        for _ in range(100):
            c.request(False)
            c.message()
            if near(at(c, 50, BAR + 20), GREEN):
                break
            time.sleep(0.1)
        expect(c, 50, BAR + 20, GREEN, 'the script defined it')
    finally:
        g.close()

SITE['/slowmenu.html'] = STYLE + """<style>
#m { height: 30px; background: #0000ff }
#p { position: absolute; left: 0; top: 50px; width: 200px; height: 60px; background: #ff0000; opacity: 0; visibility: hidden; transition: opacity .15s, visibility 0s .15s }
#m:hover #p, #p:hover { opacity: 1; visibility: visible; transition-delay: 0s }
#p a { display: block; height: 60px }
</style><div id=m><div id=p><a href="/green.html">item</a></div></div><div style="height: 100px"></div>""" + '<p>Some <b>words</b> of a long page, <i>laid out</i> again.</p>' * 4000

def case_slow_menu(base):
    """A menu that fades once the pointer leaves it is still there as the pointer comes to it
    over a gap, though each step lays out a page that takes longer than the fading."""
    g = Gui(base + '/slowmenu.html')
    try:
        c = g.connect()
        c.pointer(300, BAR + 10, 0)
        for _ in range(40):
            c.request(False)
            c.message()
            if near(at(c, 150, BAR + 80), RED):
                break
            time.sleep(0.05)
        expect(c, 150, BAR + 80, RED, 'the menu open')
        c.pointer(150, BAR + 40, 0)   # the gap
        c.pointer(150, BAR + 80, 0)
        c.click(150, BAR + 80)
        for _ in range(100):
            c.request(False)
            c.message()
            if near(at(c, 100, BAR + 20), GREEN):
                break
            time.sleep(0.05)
        expect(c, 100, BAR + 20, GREEN, "the menu's item was followed")
    finally:
        g.close()

def case_before_scripts(base):
    """A page shows as parsed while its scripts are on their way and run, then as they leave it:
    the red block shows while the script that adds a green block takes 2.5 s to come."""
    g = Gui(base + '/blue.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        go_to(c, base + '/scripted.html')
        start = time.time()
        first = None
        green = False
        while time.time() - start < 15:
            c.request(False)
            c.message()
            red = near(at(c, 50, BAR + 10), RED)
            green = near(at(c, 50, BAR + 60), GREEN)
            if red and first is None:
                first = time.time() - start
                assert not green, 'the script had run when the page first showed'
            if green:
                break
            time.sleep(0.1)
        assert first is not None and first < 1.5, f'the page showed only after {first} s'
        assert green, "the script's block never showed"
    finally:
        g.close()

def case_typing(base):
    """Text typed into a field is drawn in it, on a long page, without laying the page out again
    (the gui says when it does, with HOGNOSE_TRACE_LAYOUT)."""
    env = dict(os.environ, HOGNOSE_TRACE_LAYOUT='1')
    g = Gui(base + '/longfield.html', [], env=env)
    try:
        c = g.connect()
        c.click(150, BAR + 8 + 15)
        update(c, 'focused')
        os.set_blocking(g.p.stderr.fileno(), False)
        g.p.stderr.read()   # what it said until now
        def ink():
            return sum(1 for x in range(5, 290) for y in range(BAR + 12, BAR + 36) if (at(c, x, y) & 0xffffff) < 0x404040)
        before = ink()
        took = 0.0
        for ch in b'WWWW':
            start = time.time()
            c.tap(ch)
            c.request(True)
            c.message()   # the first update after the key
            took = max(took, time.time() - start)
        c.request(False)
        c.message()
        after = ink()
        print(f'  {took:.2f} s a key', file=sys.stderr)
        assert after > before + 100, f'the typed text was not drawn ({before} then {after} dark pixels)'
        said = g.p.stderr.read() or b''
        laid = said.count(b'gui: laid out')
        assert laid == 0, f'the page was laid out {laid} times as it was typed into'
    finally:
        g.close()

def case_typed_before_scripts(base):
    """What is typed into a page shown before its scripts ran is kept when they have: it shows,
    and the form sends it."""
    g = Gui(base + '/blue.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        go_to(c, base + '/scriptedform.html')
        start = time.time()
        while time.time() - start < 2 and near(at(c, 100, BAR + 15), BLUE):
            c.request(False); c.message()
            time.sleep(0.05)
        assert time.time() - start < 2, 'the page as parsed did not show'
        c.click(150, BAR + 15)
        for ch in b'early':
            c.tap(ch)
        c.request(False); c.message()
        assert not near(at(c, 50, BAR + 60), GREEN), 'the script had already run'
        while time.time() - start < 15 and not near(at(c, 50, BAR + 60), GREEN):
            c.request(False); c.message()
            time.sleep(0.1)
        assert near(at(c, 50, BAR + 60), GREEN), "the script's block never showed"
        ink = sum(1 for x in range(5, 290) for y in range(BAR + 5, BAR + 30) if (at(c, x, y) & 0xffffff) < 0x404040)
        assert ink > 100, f'the typed text is gone ({ink} dark pixels)'
        c.tap(0xff0d)   # Enter: the form is sent
        deadline = time.time() + 10
        while time.time() < deadline and not requested('/echo?'):
            c.request(False); c.message()
            time.sleep(0.1)
        got = requested('/echo?')
        assert got, 'the form was not sent'
        q = urllib.parse.parse_qs(got[-1][1].partition('?')[2])
        assert q == {'q': ['early']}, q
    finally:
        g.close()

def case_thin(base):
    """An image only 11 px tall (as Wikipedia's tagline is) is fetched and drawn: the window
    leaves out only images too small to see, not the ones the text browser leaves to alt text."""
    g = Gui(base + '/thin.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        assert near(at(c, 70, BAR + 5), GREEN), f'no image where the thin one goes: {at(c, 70, BAR + 5):06x}'
    finally:
        g.close()

def case_ahead(base):
    """A page is drawn before its pictures come: its text and boxes show while a picture that
    takes 2.5 s is on its way, and the picture shows when it comes."""
    for args in (['--engine', ENGINE], []):
        # The first page loads before the window listens: go to this one from another.
        g = Gui(base + '/blue.html', args)
        try:
            c = g.connect()
            go_to(c, base + '/ahead.html')
            start = time.time()
            first = None
            while time.time() - start < 10:
                c.request(False)
                c.message()
                red = near(at(c, 50, BAR + 10), RED)
                green = near(at(c, 30, BAR + 78), GREEN)
                if red and first is None:
                    first = time.time() - start
                    assert not green, f'the picture was there with the page: nothing went ahead ({args})'
                if green:
                    break
                time.sleep(0.1)
            assert first is not None and first < 1.5, f'the page showed only after {first} s ({args})'
            assert green, f'the picture never showed ({args})'
        finally:
            g.close()

def case_noscript(base):
    """With scripts, <noscript> shows nothing; without them, its content."""
    g = Gui(base + '/noscript.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        expect(c, 100, BAR + 20, BLUE, 'the block after the noscript, with scripts')
    finally:
        g.close()
    g = Gui(base + '/noscript.html', ['--no-js'])
    try:
        c = g.connect()
        expect(c, 100, BAR + 20, RED, 'the noscript content, without scripts')
        expect(c, 100, BAR + 70, BLUE, 'the block after it')
    finally:
        g.close()

def case_positioned(base):
    """An absolutely positioned box is drawn over the block in flow beneath it."""
    g = Gui(base + '/positioned.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        expect(c, 100, BAR + 20, BLUE, 'the absolute box, on top')
        expect(c, 100, BAR + 80, RED, 'the block below it')
        expect(c, 300, BAR + 20, RED, 'the block beside it')
    finally:
        g.close()

def case_view_source(base):
    """Ctrl+U shows the page's source, fetched again, as a page; back returns; a typed
    view-source: address does the same."""
    g = Gui(base + '/red.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        before = len(requested('/red.html'))
        ctrl(c, 'u')
        update(c, 'source')
        assert len(requested('/red.html')) == before + 1, 'the source was not fetched'
        expect(c, 600, BAR + 200, WHITE, 'the source page')
        assert not near(at(c, 100, BAR + 20), RED), 'the source page shows the page'
        # The first line's `<style>` tag is in the tags' purple, somewhere in its first 300 pixels.
        purple = [x for x in range(30, 300) for y in range(BAR + 8, BAR + 22) if near(at(c, x, y), 0x881280, 40)]
        assert purple, 'no tag coloured on the first line'
        c.click(18, 18)
        update(c, 'back')
        expect(c, 100, BAR + 20, RED, 'back from the source')
        c.key(0xffe3, True); c.tap(ord('l')); c.key(0xffe3, False)
        for ch in ('view-source:' + base + '/green.html').encode():
            c.tap(ch)
        c.tap(0xff0d)
        update(c, 'typed')
        expect(c, 600, BAR + 200, WHITE, 'the typed view-source: address')
        assert not near(at(c, 100, BAR + 20), GREEN), 'the typed view-source: address shows the page'
        assert requested('/green.html'), 'the typed address was not fetched'
        # Reload fetches it again and shows the source again: once it is in, the same frame.
        before = len(requested('/green.html'))
        shown = list(c.fb)
        c.click(82, 18)
        time.sleep(0.3)
        assert len(requested('/green.html')) == before + 1, 'reload did not fetch again'
        update(c, 'reloaded source')
        assert c.fb == shown, 'the reloaded source looks different'
        no_update(c)
    finally:
        g.close()

def case_inspector(base):
    """F12 opens the inspector on the body; the pointer picks an element, which is highlighted
    as Chrome does (margin, border, padding, content); a click pins it; Up goes to its parent;
    Escape closes the panel."""
    g = Gui(base + '/boxes.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        expect(c, 100, BAR + 20, RED, 'before')
        c.tap(0xffc9)
        update(c, 'inspector')
        expect(c, 100, BAR + 20, blend(RED, *CONTENT), 'the body, highlighted')
        expect(c, 4, H - 6, 0xf8f9fa, 'the panel')
        top = H - max(120, H * 2 // 5)
        expect(c, 300, top - 2, WHITE, 'the page above the panel')
        # Over #b: its margin, padding and content.
        c.pointer(300, BAR + 120)
        update(c, 'hover-b')
        expect(c, 10, BAR + 100, blend(WHITE, *MARGIN), "#b's margin")
        expect(c, 300, BAR + 80, blend(BLUE, *PADDING), "#b's padding")
        expect(c, 300, BAR + 110, blend(BLUE, *CONTENT), "#b's content")
        expect(c, 100, BAR + 20, RED, '#a, not highlighted')
        # A click pins #b: moving away keeps it.
        c.click(300, BAR + 120)
        c.pointer(100, BAR + 20)
        update(c, 'pinned')
        expect(c, 300, BAR + 110, blend(BLUE, *CONTENT), '#b, pinned')
        # Left: its sibling #a.
        c.tap(0xff51)
        update(c, 'left')
        expect(c, 100, BAR + 20, blend(RED, *CONTENT), '#a, by Left')
        expect(c, 300, BAR + 110, BLUE, '#b, no longer')
        c.tap(0xff1b)
        update(c, 'closed')
        expect(c, 100, BAR + 20, RED, 'closed')
        expect(c, 4, H - 6, WHITE, 'no panel')
    finally:
        g.close()

def go_to(c, url):
    """Types `url` into the address bar and presses Enter."""
    c.click(300, 18)
    c.key(0xffe3, True); c.tap(ord('a')); c.key(0xffe3, False)
    for ch in url.encode():
        c.tap(ch)
    c.tap(0xff0d)

def strip_shown(c):
    """Whether the loading strip is along the bar's lower edge."""
    return any(near(at(c, x, BAR - 2), 0x1a73e8, 24) for x in range(0, c.width, 4))

SITE['/svgurl.html'] = ("<!DOCTYPE html><style>body{margin:0} .g{fill:url(#g)}</style>"
    "<svg width=400 height=200><defs><linearGradient id=g><stop offset=0 stop-color='#00aa00'/>"
    "<stop offset=1 stop-color='#00aa00'/></linearGradient></defs>"
    "<rect class=g width=400 height=200 fill='#ff0000'/></svg>")

SITE['/svgimage.html'] = ("<!DOCTYPE html><style>body{margin:0}</style>"
    "<svg width=400 height=200><rect width=400 height=200 fill='#ff0000'/>"
    "<image href='/square.png' width=400 height=200 preserveAspectRatio='none'/></svg>")

WEBP = 'data:image/webp;base64,UklGRhwAAABXRUJQVlA4TA8AAAAvB8AAAAdQ1Yj+ByKi/wEA'

SITE['/webp.html'] = ("<!DOCTYPE html><style>body{margin:0} div{width:100px;height:40px;background:red url(" + WEBP + ")}</style>"
    "<div></div><img src=" + WEBP + " width=100 height=40 style='display:block'>")

def case_webp(base):
    """A WebP file is drawn, behind a box and as an <img>."""
    g = Gui(base + '/webp.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        expect(c, 50, BAR + 20, GREEN, 'the background')
        expect(c, 50, BAR + 60, GREEN, 'the image')
    finally:
        g.close()

def case_svg_image(base):
    """An SVG <image> is fetched and drawn, stretched over the red behind it."""
    g = Gui(base + '/svgimage.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        # The picture may come after the first frame.
        for _ in range(20):
            if near(at(c, 100, BAR + 20), GREEN):
                break
            c.request(True)
            c.message()
            time.sleep(0.1)
        expect(c, 100, BAR + 20, GREEN, 'the image')
        assert len(requested('/square.png')) > 0, 'the image was never fetched'
    finally:
        g.close()

def case_svg_paint_url(base):
    """The page's CSS fill: url(#g) draws the gradient, and #g isn't fetched as an image (it
    would ask for the page again)."""
    before = len(requested('/svgurl.html'))
    g = Gui(base + '/svgurl.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        expect(c, 100, BAR + 20, GREEN, 'the gradient fill')
        # Background images are fetched after the first frame.
        time.sleep(1.5)
        assert len(requested('/svgurl.html')) - before == 1, 'the page was fetched again for #g'
    finally:
        g.close()

def case_background_load(base):
    """A slow page loads while the window goes on: frames come, the page shown stays, the strip
    runs, and the page comes in when it is ready."""
    g = Gui(base + '/red.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        t = time.time()
        go_to(c, base + '/slow.html')
        time.sleep(0.3)
        c.request(True)
        c.message()
        assert time.time() - t < SLOW - 1, 'the window waited for the page'
        expect(c, 100, BAR + 20, RED, 'while the slow page loads')
        assert strip_shown(c), 'no loading strip'
        # The keyboard works meanwhile: Ctrl+L selects the address.
        c.key(0xffe3, True); c.tap(ord('l')); c.key(0xffe3, False)
        c.tap(0xff1b)
        update(c, 'slow page')
        assert time.time() - t >= SLOW, 'the slow page came too soon'
        expect(c, 100, BAR + 20, GREEN, 'the slow page')
        assert not strip_shown(c), 'the strip stayed'
    finally:
        g.close()

def case_stop_load(base):
    """Escape stops a load: the page shown stays, and what comes back later is dropped. Then
    links work again, over the fetcher the loading thread gave back."""
    g = Gui(base + '/red.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        go_to(c, base + '/slow.html')
        time.sleep(0.3)
        c.tap(0xff1b)
        # The window looks as it did before the address was typed, which is what the client has.
        no_update(c)
        expect(c, 100, BAR + 20, RED, 'after Escape')
        assert not strip_shown(c), 'the strip stayed after Escape'
        time.sleep(SLOW)
        no_update(c)
        expect(c, 100, BAR + 20, RED, 'after the stopped page came back')
        c.click(30, BAR + 50 + 16 + 15)
        update(c, 'green')
        expect(c, 100, BAR + 20, GREEN, 'a link after the stop')
    finally:
        g.close()

def case_go_while_loading(base):
    """A new address while a page loads wins: the slow page is dropped when it comes."""
    g = Gui(base + '/red.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        go_to(c, base + '/slow.html')
        time.sleep(0.3)
        go_to(c, base + '/blue.html')
        update(c, 'blue')
        expect(c, 100, BAR + 20, 0x0000ff, 'the second address')
        assert requested('/blue.html'), 'the second address was not fetched'
    finally:
        g.close()

def frame(attr):
    return f"<iframe {attr} style='display:block; border:0; width:200px; height:50px'></iframe>"

SITE['/frames.html'] = (STYLE + frame("srcdoc=\"<body style='margin:0;background:#00aa00'>\"")
    + frame("src=/framed/ok.html") + frame("src=/framed/deny.html") + frame("src=/framed/none.html")
    + frame("src=/framed/same.html") + frame("src=http://localhost:PORT/framed/same.html")
    + frame("src=http://localhost:PORT/framed/ancestors.html"))

def case_frames(base):
    """Frames show their documents: a srcdoc, a src, and not one that refuses this page (by
    X-Frame-Options DENY, frame-ancestors 'none', SAMEORIGIN from another origin, or
    frame-ancestors 'self' from another origin despite its X-Frame-Options), with scripts on
    and off."""
    for flags in (['--engine', ENGINE], []):
        g = Gui(base + '/frames.html', flags)
        try:
            c = g.connect()
            expect(c, 100, BAR + 25, GREEN, 'the srcdoc frame')
            expect(c, 100, BAR + 75, BLUE, 'the frame from its src')
            expect(c, 100, BAR + 125, WHITE, 'a frame of a document with X-Frame-Options: DENY')
            expect(c, 100, BAR + 175, WHITE, "a frame of a document with frame-ancestors 'none'")
            expect(c, 100, BAR + 225, GREEN, 'a frame of a same-origin SAMEORIGIN document')
            expect(c, 100, BAR + 275, WHITE, 'a frame of another origin\'s SAMEORIGIN document')
            expect(c, 100, BAR + 325, WHITE, "another origin's frame-ancestors 'self'")
            assert requested('/framed/ok.html')
        finally:
            g.close()

SITE['/slowframe.html'] = (STYLE + block('#ff0000', id='b') + frame("src=/framed/slow.html")
    + "<script>document.getElementById('b').style.background = '#0000ff'</script>")

def case_slow_frame(base):
    """A frame whose document takes 2.5 s doesn't hold its page back: without scripts the page
    shows first, and with them the page as its scripts leave it (blue) shows first; the
    frame's document comes after."""
    for args, color in ((['--no-js'], RED), (['--engine', ENGINE], BLUE)):
        g = Gui(None, args)
        try:
            c = g.connect()
            go_to(c, base + '/slowframe.html')
            seen = green = False
            for _ in range(150):
                c.request(False)
                c.message()
                green = near(at(c, 100, BAR + 75), GREEN)
                if near(at(c, 100, BAR + 25), color) and not seen:
                    seen = True
                    assert not green, f'the page waited for its frame ({args})'
                if green:
                    break
                time.sleep(0.05)
            assert seen, f'the page never showed ({args})'
            assert green, f'the frame never showed ({args})'
        finally:
            g.close()

SITE['/frameparts.html'] = (STYLE + frame("src=/framed/styled.html") + frame("src=/framed/picture.html")
    + frame("src=/framed/noimages.html") + frame("src=/framed/backdrop.html")
    + frame("src=/framed/nobackdrop.html") + "<div id=late></div>"
    + "<script>setTimeout(() => { const i = document.createElement('img'); i.src = '/thin.png';"
    + " i.style = 'display:block; width:200px; height:50px'; late.append(i); }, 1500)</script>")

def case_frame_parts(base):
    """A frame's own style sheet, image and background image are drawn; an image or background
    its own policy refuses isn't,
    and that policy doesn't become the page's: an image the page's script adds afterwards
    shows."""
    for args in (['--no-js'], ['--engine', ENGINE]):
        g = Gui(base + '/frameparts.html', args)
        try:
            c = g.connect()
            want = [BLUE, GREEN, WHITE, GREEN, WHITE] + ([] if args == ['--no-js'] else [GREEN])
            got = []
            for _ in range(100):
                c.request(False)
                c.message()
                got = [at(c, 100, BAR + 25 + 50 * k) for k in range(len(want))]
                if all(near(x, w) for x, w in zip(got, want)):
                    break
                time.sleep(0.1)
            assert all(near(x, w) for x, w in zip(got, want)), f'{args}: {[hex(x) for x in got]}, not {[hex(w) for w in want]}'
        finally:
            g.close()

SITE['/framefonts.html'] = STYLE + ''.join(
    f"<iframe src=/framed/{n} style='display:block; border:0; width:400px; height:50px'></iframe>"
    for n in ('font.html', 'plainfont.html', 'nofonts.html'))

def case_frame_fonts(base):
    """A frame's own `@font-face` font draws its text; one its own `font-src 'none'` refuses
    doesn't."""
    g = Gui(base + '/framefonts.html', ['--no-js'])
    try:
        c = g.connect()
        time.sleep(1.0)
        c.request(False)
        c.message()
        rows = [tuple(at(c, x, y) for y in range(BAR + 50 * k, BAR + 50 * k + 50, 2) for x in range(0, 400, 2)) for k in range(3)]
        web, plain, refused = rows
        assert len(set(plain)) > 1, 'the frames drew their text'
        assert web != plain, "the frame's web font draws its text"
        assert refused == plain, "a font the frame's policy refuses isn't used"
    finally:
        g.close()

SITE['/framebudget.html'] = STYLE + frame("src=/framed/many.html")

def case_frame_budget(base):
    """Frames' images are bounded together, as a page's are: one 4096 × 4096 image used five
    times and as the background is 384 MiB of pixels, so the first four show, and neither the
    fifth nor the background does."""
    g = Gui(base + '/framebudget.html', ['--no-js'])
    try:
        c = g.connect()
        want = [GREEN] * 4 + [WHITE, WHITE]
        got = []
        for _ in range(150):
            c.request(False)
            c.message()
            got = [at(c, 15 + 30 * k, BAR + 25) for k in range(5)] + [at(c, 180, BAR + 25)]
            if all(near(x, w) for x, w in zip(got, want)):
                break
            time.sleep(0.1)
        assert all(near(x, w) for x, w in zip(got, want)), f'{[hex(x) for x in got]}, not {[hex(w) for w in want]}'
    finally:
        g.close()

# Frames in frames. A holder is a frame's document that shows its own background (red unless
# said) right of x 100 and a frame 100 px wide at its left; a leaf is green. In a page's frame
# (frame(): 200 × 50 at x 0), x 150 is the frame's own document and x 50 the one in it.
def inner(attr, w=100, h=50):
    return f"<iframe {attr} style='display:block; border:0; width:{w}px; height:{h}px'></iframe>"

def holder(attr, w=100, color='#ff0000'):
    return f"<body style='margin:0; background:{color}'>" + inner(attr, w)

LEAF = "<body style='margin:0; background:#00aa00'>"
NEST = {
    'leaf.html': (LEAF, {}),
    'unseen.html': (LEAF, {}),
    # src in src, srcdoc in src.
    'a.html': (holder('src=leaf.html'), {}),
    'srcdoc.html': (holder("srcdoc=\"<body style='margin:0; background:#0000ff'>\""), {}),
    # Its own policy, not the page's (which has none), decides its frames.
    'nosrc.html': (holder('src=unseen.html'), {'Content-Security-Policy': "frame-src 'none'"}),
    # Served from localhost, framing a document of localhost that wants every document it is
    # in to be of its origin: the page (127.0.0.1) isn't.
    'outer.html': (holder('src=self.html'), {}),
    'outer-same.html': (holder('src=sameorigin.html'), {}),
    'outer-ok.html': (holder('src=leaf.html'), {}),
    'self.html': (LEAF, {'Content-Security-Policy': "frame-ancestors 'self'"}),
    'sameorigin.html': (LEAF, {'X-Frame-Options': 'SAMEORIGIN'}),
    # 127.0.0.1 all the way down: self.html may show here.
    'home.html': (holder('src=self.html'), {}),
    # Four levels, each frame narrower than its parent: red, blue, green, yellow.
    'd1.html': (holder('src=d2.html', 150, '#ff0000'), {}),
    'd2.html': (holder('src=d3.html', 100, '#0000ff'), {}),
    'd3.html': (holder('src=d4.html', 50, '#00aa00'), {}),
    'd4.html': ("<body style='margin:0; background:#ffff00'>", {}),
    # Frames itself four times: unbounded, 4^k documents on level k.
    'loop.html': ("<body style='margin:0; background:#00aa00'>" + inner('src=loop.html', 200) * 4, {}),
}

SITE['/nested.html'] = (STYLE + frame("src=/nest/a.html") + frame("src=/nest/srcdoc.html")
    + frame("srcdoc=\"<body style='margin:0; background:#ff0000'>" + inner('src=/nest/leaf.html') + "\"")
    + frame("src=/nest/nosrc.html")
    + frame("src=http://localhost:PORT/nest/outer.html") + frame("src=http://localhost:PORT/nest/outer-same.html")
    + frame("src=http://localhost:PORT/nest/outer-ok.html") + frame("src=/nest/home.html"))

def case_nested_frames(base):
    """Frames in frames are drawn: src in src, srcdoc in src, src in srcdoc. Not one that the
    frame's own policy refuses (frame-src 'none'), nor one that refuses a document it would be
    in other than its parent: frame-ancestors 'self' or X-Frame-Options: SAMEORIGIN, served from
    the origin of its parent but not of the page. With scripts on and off."""
    # Row k: (what x 50 shows, what x 150 shows, what).
    want = [(GREEN, RED, 'src in src'), (BLUE, RED, 'srcdoc in src'), (GREEN, RED, 'src in srcdoc'),
            (RED, RED, "a frame its parent's frame-src 'none' refuses"),
            (RED, RED, "frame-ancestors 'self' under a page of another origin"),
            (RED, RED, 'SAMEORIGIN under a page of another origin'),
            (GREEN, RED, 'a frame of another origin in a frame of it'),
            (GREEN, RED, "frame-ancestors 'self' with every document of its origin")]
    for args in (['--no-js'], ['--engine', ENGINE]):
        Handler.log.clear()
        g = Gui(base + '/nested.html', args)
        try:
            c = g.connect()
            got = []
            for _ in range(100):
                c.request(False)
                c.message()
                got = [(at(c, 50, BAR + 25 + 50 * k), at(c, 150, BAR + 25 + 50 * k)) for k in range(len(want))]
                if all(near(a, w[0]) and near(b, w[1]) for (a, b), w in zip(got, want)):
                    break
                time.sleep(0.1)
            for k, ((a, b), (wa, wb, what)) in enumerate(zip(got, want)):
                assert near(b, wb), f'{args}: {what}: its parent shows #{b:06x}, not #{wb:06x}'
                assert near(a, wa), f'{args}: {what}: #{a:06x}, not #{wa:06x}'
            assert not requested('/nest/unseen.html'), f"{args}: a frame its parent's policy refuses was fetched"
            assert requested('/nest/sameorigin.html'), f'{args}: the SAMEORIGIN grandchild was not fetched'
        finally:
            g.close()

SITE['/deepframes.html'] = STYLE + frame("src=/nest/d1.html")

def case_frame_depth(base):
    """Three levels of frames are drawn under the page, and no fourth is fetched or drawn:
    the third level's green shows where the fourth's yellow would be."""
    Handler.log.clear()
    g = Gui(base + '/deepframes.html', ['--no-js'])
    try:
        c = g.connect()
        want = [(175, RED), (125, BLUE), (75, GREEN), (25, GREEN)]
        got = []
        for _ in range(100):
            c.request(False)
            c.message()
            got = [at(c, x, BAR + 25) for x, _ in want]
            if all(near(a, w) for a, (_, w) in zip(got, want)):
                break
            time.sleep(0.1)
        assert all(near(a, w) for a, (_, w) in zip(got, want)), f'{[hex(a) for a in got]}, not {[hex(w) for _, w in want]}'
        assert requested('/nest/d3.html'), 'the third level was not fetched'
        assert not requested('/nest/d4.html'), 'a fourth level was fetched'
    finally:
        g.close()

SITE['/frameloop.html'] = STYLE + frame("src=/nest/loop.html")

def case_frame_loop(base):
    """A document that frames itself four times: the page is drawn once its frames are in,
    and at most MAX_FRAMES (16) of them were asked for: 1, then 4, then 11 of the 16 on the
    third level."""
    Handler.log.clear()
    g = Gui(base + '/frameloop.html', ['--no-js'])
    try:
        c = g.connect()
        drawn = False
        for _ in range(150):
            c.request(False)
            c.message()
            if near(at(c, 100, BAR + 25), GREEN):
                drawn = True
                break
            time.sleep(0.1)
        assert drawn, 'the frames never came: the loop did not end'
        n = len(requested('/nest/loop.html'))
        assert n <= 16, f'{n} frames fetched, past MAX_FRAMES'
        assert n > 5, f'only {n} frames fetched: the third level was not'
    finally:
        g.close()

# Fifteen srcdoc frames and a holder 25 px tall: the holder is the sixteenth frame drawn, so the
# leaf in it would be the seventeenth.
SITE['/framebudget2.html'] = (STYLE + inner("srcdoc=\"<body style='margin:0; background:#0000ff'>\"", 200, 25) * 15
    + inner('src=/nest/a.html', 200, 25))

def case_frame_budget_nested(base):
    """MAX_FRAMES counts the frames in frames with the page's: with sixteen frames on the page,
    the last one's own frame isn't drawn (its leaf was fetched; only drawing refuses it), while
    that last frame is."""
    g = Gui(base + '/framebudget2.html', ['--no-js'])
    try:
        c = g.connect()
        y = BAR + 15 * 25 + 12
        want = [((100, BAR + 14 * 25 + 12), BLUE), ((150, y), RED), ((50, y), RED)]
        got = []
        for _ in range(100):
            c.request(False)
            c.message()
            got = [at(c, x, yy) for (x, yy), _ in want]
            if all(near(a, w) for a, (_, w) in zip(got, want)):
                break
            time.sleep(0.1)
        assert near(got[0], BLUE), f'the fifteenth srcdoc frame: #{got[0]:06x}'
        assert near(got[1], RED), f'the sixteenth frame: #{got[1]:06x}, not red'
        assert near(got[2], RED), f'the frame in the sixteenth: #{got[2]:06x}, not red (past MAX_FRAMES)'
    finally:
        g.close()

# Planted bugs each assertion above catches:
# case_nested_frames
#   'src in src' x 50 green:
#   - draw doesn't call frames for its own document (or calls it with depth 0): red;
#   - frames gives draw the wrong `within` (e.g. `within` instead of within + [node]), or
#     is_at compares only `node`/only the length: source_of finds no Page, red;
#   - fetch_frames doesn't descend (no `descend`, or page_of drops `inner`): leaf never fetched;
#   - page_of builds the Page with `path: vec![n]` (the last node only): not found at [a, n].
#   'srcdoc in src' x 50 blue: draw recursing only for fetched frames (source_of's srcdoc
#     branch skipped below the page).
#   'src in srcdoc' x 50 green: sources_in still skipping `srcdoc` frames (the old
#     `attribute(n, b"srcdoc").is_some() → continue`), or recursing with `within` not extended by
#     the srcdoc frame's node (path [m] instead of [n, m]: the page's frame lookup would find it).
#   any x 150 not red (white): the parent not drawn, e.g. a page-level lookup (source_of with
#     `&[]`) that no longer matches path.len() == 1 Pages, or draw returning None when its frames
#     fail.
#   frame-src 'none' (x 50 red, unseen.html not requested): sources_in called after
#     page_of restores the page's policy (or before adopting the frame's), so the page's policy
#     (none: everything allowed) decides.
#   frame-ancestors 'self' under another origin (red): may_frame_in checking only the last
#     ancestor (the old may_frame(got, parent)), or `ruled` returning true on the first pass.
#   SAMEORIGIN under another origin (red; sameorigin.html requested, so it is refused, not
#     skipped): the X-Frame-Options branch comparing only the parent's origin.
#   the two controls (green): may_frame_in refusing every cross-origin chain, putting the framed
#     document's own URL among the ancestors wrongly, or comparing 'self' with the parent's
#     origin instead of the framed document's.
# case_frame_depth
#   x 125 blue: draw not recursing at all (red). x 75 green: only two levels (MAX_DEPTH 2, or
#   frames(depth - 2)): blue. x 25 green: a fourth level drawn (`depth > 0` in draw, MAX_DEPTH 4):
#   yellow. d4 not requested: descend/sources_in one level too deep (depth computed from
#   path.len() off by one, or `depth > 0` in page_of/sources_in). d3 requested: one level short.
# case_frame_loop
#   drawn at all: descend looping until a level is empty, with no MAX_DEPTH bound and no shared
#   count (never ends). n <= 16: the count of fetches kept per level or per document instead of
#   across descend (1 + 4 + 16 = 21), or sources_in's cap not applied. n > 5: the third level
#   not fetched (page_of passing depth - 1 twice, or `depth > 2`).
# case_frame_budget_nested
#   the leaf not drawn (x 50 red): `left` not shared (a fresh MAX_FRAMES for each document's
#   frames, or the old `out.len() >= MAX_FRAMES` per document): green. The sixteenth frame drawn
#   (x 150 red): a frame taking its turn after its own frames (leaf takes the last slot, the
#   holder none: white), or a failed draw not giving its turn back earlier on the page.

YELLOW = 0xffff00

def link_frame(src, name=None):
    """A frame 400 × 50 at x 100: its left half (x 100 to 300) not a link, its right half
    (300 to 500) a red link, as `link_doc` lays them out."""
    n = f" name={name}" if name else ''
    return (f"<iframe src={src}{n} style='display:block; border:0; margin-left:100px;"
            f" width:400px; height:50px'></iframe>")

def link_doc(href, target=None, head=''):
    t = f" target={target}" if target else ''
    return (f"{head}<body style='margin:0'><a href={href}{t} style='display:block;"
            f" margin-left:200px; width:200px; height:50px; background:#ff0000'></a>")

# Relative links: against the frame's URL they are /linkframe/next.html (green); against the
# page's, /next.html (not found: white).
SITE['/linkframe/self.html'] = link_doc('next.html')
SITE['/linkframe/top.html'] = link_doc('/blue.html', '_top')
SITE['/linkframe/based.html'] = link_doc('/blue.html', head='<head><base target=_parent></head>')
SITE['/linkframe/deny.html'] = link_doc('/framed/deny.html')
SITE['/linkframe/named.html'] = link_doc('next.html', 'inner')
SITE['/linkframe/next.html'] = "<body style='margin:0; background:#00aa00'>"
SITE['/framelinks.html'] = (STYLE + block('#ffff00', 20) + link_frame('/linkframe/self.html')
    + link_frame('/linkframe/top.html') + link_frame('/linkframe/based.html')
    + link_frame('/linkframe/deny.html') + link_frame('/linkframe/named.html', 'inner'))

# Frame k is at y BAR + 20 + 50k to BAR + 70 + 50k; its middle row, its link's middle, and a
# point in its left half (no link).
def row(k):
    return BAR + 45 + 50 * k
LINK_X, PLAIN_X = 400, 200

def frames_drawn(c):
    """Waits until the page and its five frames are drawn: the yellow strip, each frame's red
    link, and white to the left of it."""
    want = [((50, BAR + 10), YELLOW)] + [((LINK_X, row(k)), RED) for k in range(5)] + [((PLAIN_X, row(0)), WHITE)]
    for _ in range(100):
        c.request(False)
        c.message()
        if all(near(at(c, x, y), w) for (x, y), w in want):
            return
        time.sleep(0.1)
    got = [hex(at(c, x, y)) for (x, y), _ in want]
    raise AssertionError(f'the frames were not drawn: {got}')

def frame_click(base, args, k, x=LINK_X):
    """A gui on /framelinks.html with its frames drawn, after a click at x in frame k, and how
    many times the page itself had been asked for before it."""
    g = Gui(base + '/framelinks.html', args)
    c = g.connect()
    frames_drawn(c)
    pages = len(requested('/framelinks.html'))
    c.click(x, row(k))
    update(c, f'frame-{k}')
    return g, c, pages

# Links in frames in frames. Each page frame (link_frame: 400 × 50 at x 100) shows a blue
# document with a frame 300 px wide at its x 100 (window x 200 to 500), whose document, from
# /nest/in/, has a red link right of its x 100 (window x 300 to 500) as `link_doc` lays it out,
# and no background of its own: the blue shows through it, and through one not drawn.
def outer_doc(src):
    return ("<body style='margin:0; background:#0000ff'><iframe src=" + src
            + " style='display:block; border:0; margin-left:100px; width:300px; height:50px'></iframe>")

NEST.update({
    'o-self.html': (outer_doc('in/self.html'), {}),
    'o-parent.html': (outer_doc('in/parent.html'), {}),
    'o-top.html': (outer_doc('in/top.html'), {}),
    # Its own policy lets frames in it load only from its origin: the link's document is of
    # another (localhost), which the page's policy (none) would let in.
    'o-policy.html': (outer_doc('in/policy.html'), {'Content-Security-Policy': "frame-src 'self'"}),
    # Served from localhost, as is the link's document, which is SAMEORIGIN: the page isn't.
    'o-same.html': (outer_doc('in/same.html'), {}),
    # Against the inner frame's URL, next.html is /nest/in/next.html (green); against the outer
    # frame's, /nest/next.html (not found: white).
    'in/self.html': (link_doc('next.html'), {}),
    'in/parent.html': (link_doc('/nest/in/next.html', '_parent'), {}),
    'in/top.html': (link_doc('/blue.html', '_top'), {}),
    'in/policy.html': (link_doc('http://localhost:PORT/nest/in/next.html'), {}),
    'in/same.html': (link_doc('sameorigin.html'), {}),
    'in/sameorigin.html': (LEAF, {'X-Frame-Options': 'SAMEORIGIN'}),
    'in/next.html': (LEAF, {}),
})
SITE['/nestlinks.html'] = (STYLE + block('#ffff00', 20) + link_frame('/nest/o-self.html')
    + link_frame('/nest/o-parent.html') + link_frame('/nest/o-top.html') + link_frame('/nest/o-policy.html')
    + link_frame('http://localhost:PORT/nest/o-same.html'))

def nested_click(base, args, k):
    """A gui on /nestlinks.html with its frames and theirs drawn, after a click on the link in
    the frame in frame k."""
    g = Gui(base + '/nestlinks.html', args)
    c = g.connect()
    want = [((50, BAR + 10), YELLOW)] + [((LINK_X, row(j)), RED) for j in range(5)] \
        + [((150, row(j)), BLUE) for j in range(5)] + [((250, row(0)), BLUE)]
    for _ in range(100):
        c.request(False)
        c.message()
        if all(near(at(c, x, y), w) for (x, y), w in want):
            break
        time.sleep(0.1)
    else:
        g.close()
        raise AssertionError(f'{args}: the frames in frames were not drawn: {[hex(at(c, x, y)) for (x, y), _ in want]}')
    try:
        c.click(LINK_X, row(k))
        update(c, f'nested-{k}')
    except BaseException:
        g.close()
        raise
    return g, c

def case_nested_frame_links(base):
    """A link in a frame in a frame: with no target it goes in that frame, resolved against its
    URL, and the frame it is in and the page stay; `_parent` sends the frame it is in; `_top`
    the window; a document the outer frame's own policy refuses (frame-src 'self') isn't
    fetched, and one that is SAMEORIGIN, under a page of another origin, isn't drawn. With
    scripts and without."""
    for args in (['--no-js'], ['--engine', ENGINE]):
        Handler.log.clear()
        g, c = nested_click(base, args, 0)
        try:
            assert requested('/nest/in/next.html'), f"{args}: the link wasn't resolved against its frame's URL"
            expect(c, LINK_X, row(0), GREEN, f'{args}: the inner frame after its link')
            expect(c, 250, row(0), GREEN, f'{args}: the whole inner frame after its link')
            expect(c, 150, row(0), BLUE, f'{args}: the outer frame after a link in its frame')
            expect(c, 50, BAR + 10, YELLOW, f'{args}: the page after a link in a frame in a frame')
            expect(c, LINK_X, row(1), RED, f'{args}: the next frame after a link in the first')
        finally:
            g.close()
        g, c = nested_click(base, args, 1)
        try:
            expect(c, 150, row(1), GREEN, f'{args}: the outer frame after a link with _parent')
            expect(c, LINK_X, row(1), GREEN, f'{args}: the whole outer frame after _parent')
            expect(c, 50, BAR + 10, YELLOW, f'{args}: the page after _parent from a frame in a frame')
        finally:
            g.close()
        g, c = nested_click(base, args, 2)
        try:
            expect(c, 50, BAR + 10, BLUE, f'{args}: the window after _top from a frame in a frame')
        finally:
            g.close()
        Handler.log.clear()
        g, c = nested_click(base, args, 3)
        try:
            assert not requested('/nest/in/next.html'), f"{args}: a document the outer frame's policy refuses was fetched"
            expect(c, LINK_X, row(3), BLUE, f"{args}: a frame whose new document its parent's policy refuses")
            expect(c, 150, row(3), BLUE, f'{args}: the outer frame after a refused link')
        finally:
            g.close()
        Handler.log.clear()
        g, c = nested_click(base, args, 4)
        try:
            assert requested('/nest/in/sameorigin.html'), f'{args}: the SAMEORIGIN document was not fetched'
            expect(c, LINK_X, row(4), BLUE, f'{args}: a SAMEORIGIN document under a page of another origin')
        finally:
            g.close()

def case_frame_links(base):
    """A link in a frame: with no target, it goes in the frame, resolved against the frame's URL,
    and the page stays; a click beside it does nothing; `target=_top` and `<base target=_parent>`
    send the window; the frame's own name keeps it in the frame; a document that refuses to be
    framed leaves the frame empty; a middle click opens a frame's link in a tab behind. With
    scripts and without."""
    for args in (['--no-js'], ['--engine', ENGINE]):
        Handler.log.clear()
        # Beside the link, then on it.
        g = Gui(base + '/framelinks.html', args)
        try:
            c = g.connect()
            frames_drawn(c)
            pages = len(requested('/framelinks.html'))
            c.click(PLAIN_X, row(0))
            # Nothing should change, so no update may come: wait, then take a full frame.
            time.sleep(0.5)
            c.request(False)
            c.message()
            assert not requested('/linkframe/next.html'), f'{args}: a click beside the link followed it'
            assert not requested('/next.html'), f'{args}: a click beside the link followed it'
            expect(c, LINK_X, row(0), RED, f'{args}: the frame after a click beside its link')
            c.click(LINK_X, row(0))
            update(c, 'in-frame')
            assert requested('/linkframe/next.html'), f"{args}: the link wasn't resolved against the frame's URL"
            expect(c, LINK_X, row(0), GREEN, f'{args}: the frame after its link')
            expect(c, PLAIN_X, row(0), GREEN, f'{args}: the whole frame after its link')
            expect(c, 50, BAR + 10, YELLOW, f'{args}: the page after a link in its frame')
            expect(c, LINK_X, row(1), RED, f'{args}: the next frame after a link in the first')
            expect(c, LINK_X, row(4), RED, f'{args}: the last frame after a link in the first')
            assert len(requested('/framelinks.html')) == pages, f'{args}: the page was loaded again'
        finally:
            g.close()
        # target=_top, and <base target=_parent>: the window goes to /blue.html.
        for k, what in ((1, 'target=_top'), (2, '<base target=_parent>')):
            g, c, pages = frame_click(base, args, k)
            try:
                expect(c, 50, BAR + 10, BLUE, f'{args}: the window after a link with {what}')
                expect(c, LINK_X, BAR + 100, WHITE, f'{args}: the frames are gone after {what}')
            finally:
                g.close()
        # A document that refuses to be framed: fetched, and not drawn.
        g, c, pages = frame_click(base, args, 3)
        try:
            assert requested('/framed/deny.html'), f'{args}: the refused document was not fetched'
            expect(c, LINK_X, row(3), WHITE, f'{args}: a frame whose new document refuses it')
            expect(c, 50, BAR + 10, YELLOW, f'{args}: the page after a refused frame link')
        finally:
            g.close()
        # target=inner in the frame named inner: the frame goes.
        g, c, pages = frame_click(base, args, 4)
        try:
            expect(c, LINK_X, row(4), GREEN, f"{args}: the frame after a link to its own name")
            expect(c, 50, BAR + 10, YELLOW, f"{args}: the page after a link to its frame's name")
            expect(c, LINK_X, row(0), RED, f"{args}: another frame after a link to the named one")
        finally:
            g.close()
        # A middle click on a frame's link opens it in a tab behind, resolved as the frame's.
        Handler.log.clear()
        g = Gui(base + '/framelinks.html', args)
        try:
            c = g.connect()
            frames_drawn(c)
            c.pointer(LINK_X, row(0), 2); c.pointer(LINK_X, row(0), 0)
            update(c, 'opened behind')
            expect(c, 50, BAR + STRIP + 10, YELLOW, f'{args}: the page, under the strip')
            expect(c, LINK_X, row(0) + STRIP, RED, f'{args}: the frame stays after a middle click')
            c.key(0xffe3, True); c.tap(0xff09); c.key(0xffe3, False)  # Ctrl+Tab
            update(c, 'second tab')
            expect(c, 100, BAR + STRIP + 10, GREEN, f"{args}: the frame's link in the tab behind")
        finally:
            g.close()

# The planted bugs each assertion catches:
#
# 'a click beside the link followed it' / 'the frame after a click beside its link':
#   - frame_at doesn't subtract the frame's left edge (cx): x 200 becomes 200 px in the frame
#     document, on the link;
#   - link_in_frame doesn't hit-test, and takes the document's first <a href>;
#   - to_frame scales by the wrong ratio (e.g. by w / cw without the 64, or doubled).
# "the link wasn't resolved against the frame's URL":
#   - the link resolved against the page's base URL (/next.html, not /linkframe/next.html);
#   - Page.url never set in page_of (link_in_frame then returns None: nothing requested);
#   - frame_at doesn't subtract the frame's top (cy): for frame 0 the error is only the 20 px
#     strip, but see row(4) below;
#   - the input.rt patch missing, or placed after the hit test (with scripts, the page's
#     scripts get a click on the <iframe> and nothing goes).
# 'the frame after its link' / 'the whole frame after its link' (GREEN):
#   - follow doesn't replace the node's entry in b.page.frames (or pushes a second one that
#     source_of never picks), or doesn't call arrange: the old red link stays;
#   - follow navigates the window instead (chooses_frame wrong for an empty target): the yellow
#     strip check fails too.
# 'the page after a link in its frame' / 'the page was loaded again':
#   - follow calls go() for a frame target; or navigate_frame is given the page's URL.
# 'the next frame' / 'the last frame after a link in the first':
#   - the new document stored under the wrong node (e.g. frames[0] overwritten whatever the
#     node), or every frame replaced.
# 'the window after a link with target=_top':
#   - chooses_frame treats every target as the frame, or compares `_top` case-sensitively
#     against a list that misses it;
#   - link_in_frame reads target from the iframe element (a.dom) instead of the frame's <a>.
# 'the window after a link with <base target=_parent>':
#   - base_target not consulted (no target → frame), or looked up in the page's DOM.
# 'the frames are gone': the window really navigated (not just the frame showing blue.html).
# 'the refused document was not fetched' / 'a frame whose new document refuses it' (WHITE):
#   - navigate_frame skips may_frame, or skips the X-Frame-Options check: red shows;
#   - navigate_frame returns the old page (or follow keeps it) on refusal: the red link stays;
#   - navigate_frame refuses without fetching (e.g. a policy check against the wrong page).
# "the frame after a link to its own name" / "another frame after a link to the named one":
#   - chooses_frame ignores the frame's name (window goes: yellow check fails);
#   - link_in_frame takes the name of another frame, or follow replaces the wrong frame;
#   - frame_at ignores the vertical offset (cy): a click at row(4) is 200 px into frame 4's
#     document, outside it: nothing happens.

MAGENTA, CYAN = 0xff00ff, 0x00ffff
WHEEL = 48  # gui's STEP: a wheel step, in pixels

# Frame A's document: red 50 px, a green link 50 px, blue 1000 px: 1100 px in a 50 px view, so
# it scrolls 0 to 1050. Frame B's: blue, 30 px of content in a 50 px view: it can't scroll.
SITE['/scrollframe/tall.html'] = ("<body style='margin:0'><div style='height:50px; background:#ff0000'></div>"
    "<a href=next.html style='display:block; height:50px; background:#00aa00'></a>"
    "<div style='height:1000px; background:#0000ff'></div>")
SITE['/scrollframe/short.html'] = "<body style='margin:0; background:#0000ff'><div style='height:30px'></div>"
# Where A's link goes: magenta 50 px over cyan, so a kept offset of 48 would show cyan at the top.
SITE['/scrollframe/next.html'] = ("<body style='margin:0'><div style='height:50px; background:#ff00ff'></div>"
    "<div style='height:1000px; background:#00ffff'></div>")
# A yellow strip (page y 0 to 20), A (20 to 70), B (70 to 120), then 2000 px of yellow that a
# click turns cyan (with scripts), which lays the page out again.
SITE['/framescroll.html'] = (STYLE + block('#ffff00', 20)
    + "<iframe src=/scrollframe/tall.html style='display:block; border:0; width:400px; height:50px'></iframe>"
    + "<iframe src=/scrollframe/short.html style='display:block; border:0; width:400px; height:50px'></iframe>"
    + "<div id=below style='height:2000px; background:#ffff00'></div>"
    + "<script>document.getElementById('below').onclick = () => {"
    + " document.getElementById('below').style.background = '#00ffff'; };</script>")

# Frame A alone, on a page whose script makes it 500 px tall when the page is clicked.
SITE['/framegrow.html'] = (STYLE + block('#ffff00', 20)
    + "<iframe id=a src=/scrollframe/tall.html style='display:block; border:0; width:400px; height:50px'></iframe>"
    + "<div style='height:2000px; background:#ffff00'></div>"
    + "<script>document.body.onclick = () => { document.getElementById('a').style.height = '500px'; };</script>")

A_TOP = BAR + 20   # frame A's top in the window, page unscrolled
FX = 200           # inside both frames (0 to 400)
BESIDE = 450       # right of the frames: the page itself

def a_row(r):
    """The window y of row r of frame A's view, page unscrolled."""
    return A_TOP + r

def wheel(c, x, y, button, n=1):
    for _ in range(n):
        c.pointer(x, y, button); c.pointer(x, y, 0)

def scroll_frames_drawn(c):
    want = [((BESIDE, BAR + 10), YELLOW), ((FX, a_row(25)), RED), ((FX, BAR + 95), BLUE), ((FX, BAR + 200), YELLOW)]
    for _ in range(100):
        c.request(False)
        c.message()
        if all(near(at(c, x, y), w) for (x, y), w in want):
            return
        time.sleep(0.1)
    raise AssertionError(f'the frames were not drawn: {[hex(at(c, x, y)) for (x, y), _ in want]}')

def case_frame_scroll(base):
    """The wheel over a frame scrolls its document by a step, and not the page; it stops at the
    document's end (nothing below it shows); then the next step scrolls the page (chaining); over
    a frame no taller than its document the wheel scrolls the page; up again, it stops at the
    top; the page laid out again keeps the frame's offset; a click in a scrolled frame hits what
    is drawn there, and the frame's new document starts at its top. With scripts and without."""
    for args in (['--no-js'], ['--engine', ENGINE]):
        Handler.log.clear()
        g = Gui(base + '/framescroll.html', args)
        try:
            c = g.connect()
            scroll_frames_drawn(c)
            # One step down over A: A shows its document from 48 px down; the page stays.
            wheel(c, FX, a_row(25), 16)
            update(c, 'frame-step')
            expect(c, FX, a_row(0), RED, f'{args}: row 0 of A after a step (document row 48)')
            expect(c, FX, a_row(10), GREEN, f'{args}: row 10 of A after a step (document row 58)')
            expect(c, FX, a_row(45), GREEN, f'{args}: row 45 of A after a step (document row 93)')
            expect(c, BESIDE, BAR + 18, YELLOW, f'{args}: the page after a step over A')
            expect(c, FX, BAR + 95, BLUE, f'{args}: frame B after a step over A')
            # 21 more: 22 × 48 = 1056 > 1050, so the last one stops A at its end, and the page
            # still stays (the frame took the whole step).
            wheel(c, FX, a_row(25), 16, 21)
            update(c, 'frame-end')
            expect(c, FX, a_row(0), BLUE, f'{args}: row 0 of A at its end (document row 1050)')
            expect(c, FX, a_row(49), BLUE, f'{args}: row 49 of A at its end (document row 1099)')
            expect(c, BESIDE, BAR + 18, YELLOW, f'{args}: the page when A reaches its end')
            # One more: A can't move, so the page goes down 48: B is now at BAR + 22 to 72 and
            # yellow below it.
            wheel(c, FX, a_row(25), 16)
            update(c, 'chained')
            expect(c, FX, BAR + 100, YELLOW, f'{args}: the page after a step past A\'s end (page y 148)')
            expect(c, FX, BAR + 50, BLUE, f'{args}: frame B, moved up with the page')
            expect(c, FX, BAR + 10, BLUE, f'{args}: A still at its end after the page moved')
            # Over B, whose document is no taller than it: the page goes down 48 more.
            wheel(c, FX, BAR + 50, 16)
            update(c, 'short-frame')
            expect(c, FX, BAR + 50, YELLOW, f'{args}: the page after a step over a short frame (page y 146)')
            expect(c, FX, BAR + 10, BLUE, f'{args}: frame B, moved up again')
            # Home: the page at its top. A is still at its end.
            c.tap(0xff50)
            update(c, 'home')
            expect(c, BESIDE, BAR + 10, YELLOW, f'{args}: the page after Home')
            expect(c, FX, a_row(0), BLUE, f'{args}: A kept its offset while the page scrolled')
            # 22 steps up over A: 1050 − 22 × 48 < 0, so it stops at its top.
            wheel(c, FX, a_row(25), 8, 22)
            update(c, 'frame-top')
            expect(c, FX, a_row(0), RED, f'{args}: row 0 of A back at its top')
            expect(c, FX, a_row(49), RED, f'{args}: row 49 of A back at its top')
            expect(c, BESIDE, BAR + 18, YELLOW, f'{args}: the page after steps up over A')
            # One step down again, for the click.
            wheel(c, FX, a_row(25), 16)
            update(c, 'frame-step-again')
            expect(c, FX, a_row(10), GREEN, f'{args}: A one step down again')
            if args != ['--no-js']:
                # The page's script changes it: it is laid out again, and A keeps its offset.
                c.click(FX, BAR + 300)
                update(c, 'relaid')
                expect(c, FX, BAR + 300, CYAN, f'{args}: the page after its script changed it')
                expect(c, FX, a_row(0), RED, f'{args}: row 0 of A after the page was laid out again')
                expect(c, FX, a_row(10), GREEN, f'{args}: row 10 of A after the page was laid out again')
            # A click at row 25 of A is document row 73: the green link (row 25 is red, no link).
            c.click(FX, a_row(25))
            update(c, 'link')
            assert requested('/scrollframe/next.html'), f'{args}: a click in a scrolled frame missed the link drawn there'
            expect(c, FX, a_row(0), MAGENTA, f"{args}: A's new document at its top (row 0)")
            expect(c, FX, a_row(25), MAGENTA, f"{args}: A's new document at its top (row 25)")
            expect(c, BESIDE, BAR + 10, YELLOW, f'{args}: the page after a link in a scrolled frame')
        finally:
            g.close()
    # A frame scrolled to its end, then made taller by the page's script: its offset is past
    # the new end, and it is drawn from the new end (nothing below its document shows).
    g = Gui(base + '/framegrow.html', ['--engine', ENGINE])
    try:
        c = g.connect()
        expect(c, FX, a_row(25), RED, 'the growing frame drawn')
        wheel(c, FX, a_row(25), 16, 22)
        update(c, 'grow-end')
        expect(c, FX, a_row(49), BLUE, 'the growing frame at its end')
        c.click(BESIDE, a_row(25))
        update(c, 'grown')
        expect(c, FX, a_row(100), BLUE, 'the grown frame at row 100 (document row 700)')
        expect(c, FX, a_row(250), BLUE, 'the grown frame at row 250 (document row 850)')
    finally:
        g.close()

# The planted bugs each assertion catches:
#
# 'row 0 / row 10 / row 45 of A after a step':
#   - input.rt unchanged (the wheel ignores frames): A still red at rows 10 and 45;
#   - wheel stores the offset but doesn't redraw (no redraw, or redraw replaces another
#     bitmap, e.g. the first one of the node instead of the last, or draws at scroll 0);
#   - the offset in the wrong unit: × 64 (3072, clamped to 1050: blue) or ÷ 64 (0: red);
#   - draw ignores `scroll` on either canvas: this document has no background of its own, so
#     it is painted over black and over white; with only `dark` at the offset, row 10 is green
#     on one and red on the other, which reads as transparent (white), not green;
#   - frames reports (node, view, tall) swapped: chain sees a document no taller than its
#     view, and the page scrolls instead (the page checks below fail too);
#   - draw applies the offset upward (paints at −48: clamped to 0 by `offset`, red), or
#     `offset` returns `top` whenever scroll > 0.
# 'the page after a step over A' / 'frame B after a step over A':
#   - chain returns (to, d) when the frame moved (both scroll: the strip edge at page y 18
#     moves to 66, white, and B moves);
#   - input.rt calls scroll_by(b, ±STEP) as well as wheel.
# 'row 0 / row 49 of A at its end':
#   - offset/chain don't clamp to tall − view (offset 1056: row 49 is document row 1105,
#     past the document: transparent, white shows);
#   - the document's height taken from the content (layout boxes) rather than
#     layout.height, or a stale height from before the frame's document came: the end is
#     wrong either way.
# 'the page when A reaches its end':
#   - a partial step passes the rest to the page (step 22 moves A by 42 and the page by 6:
#     the strip's edge at page y 18 then 24 is white) — the contract says the frame takes
#     the whole step;
#   - chain compares the unclamped target (now + d) with top and passes d on whenever it
#     overshoots.
# "the page after a step past A's end" / 'frame B, moved up with the page':
#   - no chaining: chain returns (now, 0) when the frame can't move (the page never scrolls
#     from over a frame);
#   - wheel returns 0 when sizes() finds the frame but chain passes d.
# 'A still at its end after the page moved':
#   - wheel stores `to` even when the page took the step, with a stale value (e.g. now + d
#     unclamped), or frame_scroll is cleared by scroll_by/clamp.
# 'the page after a step over a short frame':
#   - chain/offset treat tall ≤ view as scrollable (top computed as tall − view without the
#     max with 0: a negative top that `now` is clamped to, so to != now and the frame
#     "absorbs" the step);
#   - wheel returns 0 whenever frame_at finds a frame, scrollable or not.
# 'A kept its offset while the page scrolled':
#   - Page.frame_scroll reset by scroll_by/clamp, or offsets kept on Arranged (lost if
#     something re-arranged), or Home routed through wheel.
# 'row 0 / row 49 of A back at its top' / 'the page after steps up over A':
#   - the up direction not handled (chain only moves for d > 0): A stays blue, and the page
#     (already at 0) shows nothing; or negative offsets not clamped at 0 (row 0 white).
# 'the page after its script changed it' / 'row 0 / row 10 of A after the page was laid out
#   again' (scripts only):
#   - arrange_once passes &[] (or a fresh Vec) as the frames' scrolls: A redrawn at 0 (red
#     at row 10);
#   - Page::frame_scroll stored on Arranged and rebuilt empty with it;
#   - the heights not recorded on the new Arranged (frame_sizes: Vec::new()): the next
#     click's frame_at adds 0 and misses the link (caught by the link assertion below).
# 'a click in a scrolled frame missed the link drawn there':
#   - framelink::frame_at not patched (document row 25: red, no link: nothing requested);
#   - the offset added in CSS pixels instead of 1/64 (row 25 + 48/64: still red);
#   - the offset subtracted, or added to fx.
# "A's new document at its top" (MAGENTA at rows 0 and 25):
#   - follow doesn't forget the frame's offset: next.html (1050 px of room) drawn at 48:
#     rows 2..49 cyan.
# 'the page after a link in a scrolled frame':
#   - the window navigated instead of the frame (e.g. frame_at returning None for the
#     shifted point, so the click went to the page's <iframe>), or the page scroll left over
#     from the chained steps (Home not reaching scroll_by).
#
# Every update() also checks that the incremental frame equals a full one, so a frame redraw
# that main.rt's damage tracking missed (e.g. a CopyRect sent for a frame-only change) fails.

SITE['/hover.html'] = STYLE + """<style>
#h { height: 50px; background: #ff0000 } #h:hover { background: #00aa00 }
#p { height: 100px; padding-left: 200px; background: #ff0000 } #p:hover { background: #0000ff }
#k { height: 50px; width: 100px; background: #ffffff }
#a { height: 50px; background: #ff0000 } #a:active { background: #0000ff }
</style><div id=h></div><div id=p><div id=k></div></div><div id=a></div>"""

# Layout of /focus.html (the form has 10px of padding; every child is a block, no margin,
# border or padding; the .s blocks are 100px wide at x 10..110):
#   #one  y  10..40   a field          .s  y  40..70   green while #one:focus
#   #two  y  70..100  a field          .s  y 100..130  green while #two:focus
#   #c    y 130..160  a checkbox (x 10..40)
#   label y 160..190  green while #c:checked
#   #v    y 190..220  green while #c:focus-visible
# The form's own background (seen at x 400) is white, blue while :focus-within.
SITE['/focus.html'] = STYLE + """<style>
form { display: block; margin: 0; padding: 10px; background: #ffffff }
form:focus-within { background: #0000ff }
form > * { display: block; margin: 0; border: 0; padding: 0 }
input { width: 300px; height: 30px }
#c { width: 30px; height: 30px }
.s { width: 100px; height: 30px; background: #ff0000 }
#one:focus + .s, #two:focus + .s, #c:checked + .s, #c:focus-visible ~ #v { background: #00aa00 }
</style><form><input id=one><div class=s></div><input id=two><div class=s></div>
<input type=checkbox id=c><label for=c class=s></label><div class=s id=v></div></form>"""

def case_hover_active(base):
    """:hover follows the pointer, on the element under it and on its ancestors, and comes off
    when the pointer leaves; :active holds while the primary button is down on the element. With
    scripts and without."""
    for args in (['--no-js'], ['--engine', ENGINE]):
        g = Gui(base + '/hover.html', args)
        what = args[0]
        try:
            c = g.connect()
            expect(c, 100, BAR + 25, RED, 'nothing hovered yet (%s)' % what)
            c.pointer(100, BAR + 25)
            update(c, 'hover')
            expect(c, 100, BAR + 25, GREEN, ':hover under the pointer (%s)' % what)
            expect(c, 50, BAR + 125, RED, 'only what is under the pointer is hovered (%s)' % what)
            c.pointer(400, BAR + 350)
            update(c, 'left')
            expect(c, 100, BAR + 25, RED, ':hover off once the pointer left (%s)' % what)
            c.pointer(250, BAR + 75)     # over the child #k
            update(c, 'child')
            expect(c, 50, BAR + 125, BLUE, "the parent's :hover over its child (%s)" % what)
            expect(c, 250, BAR + 75, WHITE, 'the child keeps its own background (%s)' % what)
            expect(c, 100, BAR + 25, RED, 'a sibling is not hovered (%s)' % what)
            # Onto the parent itself: the chain changed, what is drawn did not.
            c.pointer(50, BAR + 125)
            no_update(c)
            c.pointer(100, BAR + 175)    # over #a, no button
            update(c, 'over a')
            expect(c, 100, BAR + 175, RED, 'not :active without the button (%s)' % what)
            expect(c, 50, BAR + 125, RED, "the parent's :hover off (%s)" % what)
            c.pointer(100, BAR + 175, 1)
            update(c, 'pressed')
            expect(c, 100, BAR + 175, BLUE, ':active while the button is held (%s)' % what)
            c.pointer(100, BAR + 175, 0)
            update(c, 'released')
            expect(c, 100, BAR + 175, RED, ':active off once released (%s)' % what)
        finally:
            g.close()

def layouts(path, moves):
    """How many times gui lays out `path` (without scripts) when the pointer makes `moves`."""
    env = dict(os.environ, HOGNOSE_TRACE_LAYOUT='1')
    g = Gui(path, ['--no-js'], env=env)
    try:
        c = g.connect()
        time.sleep(0.5)
        for x, y in moves:
            c.pointer(x, y)
        # Moves may change nothing on the screen: let them be handled, then take a full frame.
        time.sleep(0.5)
        c.request(False)
        c.message()
    finally:
        g.close()
    return g.p.stderr.read().count(b'gui: laid out')

def case_hover_layouts(base):
    """A pointer move lays the page out again only when the element under it changes, and only
    on a page whose style sheets name :hover."""
    within = [(20 + 10 * k, BAR + 120 + k % 3) for k in range(20)]    # all in #p's own part
    across = [(100, BAR + 25), (50, BAR + 125)] * 3                   # #h, #p, #h, #p, ...
    still = layouts(base + '/hover.html', [])
    assert layouts(base + '/hover.html', within) == still + 1, 'moves within one element laid it out again'
    assert layouts(base + '/hover.html', across) == still + len(across), 'a change of element was not laid out once'
    plain = layouts(base + '/red.html', [])
    assert layouts(base + '/red.html', across + within) == plain, 'a page without :hover was laid out on pointer moves'

def case_focus_checked(base):
    """:focus on a field clicked and on one Tab moved to, :focus-within on their form,
    :focus-visible on a checkbox the keyboard focused but not on one clicked, and :checked as
    Space and clicks toggle it. With scripts and without."""
    for args in (['--no-js'], ['--engine', ENGINE]):
        g = Gui(base + '/focus.html', args)
        what = args[0]
        try:
            c = g.connect()
            expect(c, 50, BAR + 55, RED, 'nothing focused (%s)' % what)
            expect(c, 400, BAR + 55, WHITE, 'the form, nothing focused within (%s)' % what)
            expect(c, 50, BAR + 175, RED, 'the label, unchecked (%s)' % what)
            c.click(100, BAR + 25)       # the first field
            update(c, 'focus one')
            expect(c, 50, BAR + 55, GREEN, ':focus on the clicked field (%s)' % what)
            expect(c, 50, BAR + 115, RED, 'the other field is not focused (%s)' % what)
            expect(c, 400, BAR + 55, BLUE, ':focus-within on the form (%s)' % what)
            c.tap(0xff09)                # Tab: the second field
            update(c, 'tab')
            expect(c, 50, BAR + 55, RED, ':focus off the field Tab left (%s)' % what)
            expect(c, 50, BAR + 115, GREEN, ':focus on the field Tab moved to (%s)' % what)
            expect(c, 400, BAR + 55, BLUE, ':focus-within still (%s)' % what)
            expect(c, 50, BAR + 205, RED, 'no :focus-visible on the checkbox yet (%s)' % what)
            c.tap(0xff09)                # Tab: the checkbox
            update(c, 'tab to box')
            expect(c, 50, BAR + 205, GREEN, ':focus-visible on a checkbox the keyboard focused (%s)' % what)
            expect(c, 50, BAR + 115, RED, ':focus off the second field (%s)' % what)
            c.tap(0x20)                  # Space checks it
            update(c, 'space')
            expect(c, 50, BAR + 175, GREEN, ':checked after Space (%s)' % what)
            c.click(25, BAR + 145)       # a click unchecks it, and focuses it by the pointer
            update(c, 'clicked box')
            expect(c, 50, BAR + 175, RED, ':checked off after a click (%s)' % what)
            expect(c, 50, BAR + 205, RED, 'no :focus-visible on a checkbox the pointer focused (%s)' % what)
            c.click(25, BAR + 145)
            update(c, 'clicked again')
            expect(c, 50, BAR + 175, GREEN, ':checked after a click (%s)' % what)
            c.click(400, BAR + 350)      # below the form: the focus goes
            update(c, 'blur')
            expect(c, 400, BAR + 55, WHITE, ':focus-within off (%s)' % what)
            expect(c, 50, BAR + 175, GREEN, 'the check stays (%s)' % what)
        finally:
            g.close()

# Planted bugs, and the assertion that catches each:
#
# case_hover_active
#   - `track` never lays out again (restyled always false), or `uses` misses `:hover`
#     (e.g. scanning for b":hover" after the split, which drops the colon)
#       -> ':hover under the pointer'
#   - `Pseudo::Hover` still mapped to Some(None) / matches_pseudo arm returns false
#       -> ':hover under the pointer'
#   - `mark` marks every element, or `chain` starts at the root, or the hit test's page_node
#     is skipped so a text node is marked -> 'only what is under the pointer is hovered' /
#     'a sibling is not hovered' / ':hover under the pointer'
#   - hover never cleared when the pointer leaves the element (element_under keeps the old
#     node on a miss, or `clear` is not run so the previous layout's marks survive -- they don't
#     since each arrange copies the page's DOM, but a cached drawn DOM would)
#       -> ':hover off once the pointer left'
#   - `chain` marks only the element, not its ancestors -> "the parent's :hover over its child"
#   - `chain` marks descendants instead / the child takes the parent's rule
#       -> 'the child keeps its own background'
#   - a no-op re-layout on a chain change that differs (e.g. zoom or scroll reset by arrange)
#       -> no_update after moving onto the parent
#   - active set from hover whatever the buttons (`pressed & 1` test dropped)
#       -> 'not :active without the button'
#   - active not set on press (USES_ACTIVE missing from `restyled`, or `pressed` computed
#     after `b.buttons = buttons`) -> ':active while the button is held'
#   - active not cleared on release (`buttons & 1 == 0` branch dropped)
#       -> ':active off once released'
#
# case_hover_layouts (the performance strategy)
#   - re-laying out on every move (restyled ignores whether hover changed)
#       -> 'moves within one element laid it out again'
#   - comparing the hit node rather than its element (text vs element flip-flop), or laying out
#     twice per change -> 'a change of element was not laid out once'
#   - ignoring `uses` (laying out on hover changes for every page)
#       -> 'a page without :hover was laid out on pointer moves'
#
# case_focus_checked
#   - `:focus` not marked (USES_FOCUS bit unset because "focus" is tested case-sensitively
#     against e.g. ":FOCUS", or FOCUS mark missing) -> ':focus on the clicked field'
#   - focus marked on the hovered element instead of `p.focus` -> 'the other field is not focused'
#   - `:focus-within` chain not marked, or marked on the focused element only
#       -> ':focus-within on the form'
#   - next_control not re-arranging / stale marks -> ':focus off the field Tab left',
#     ':focus on the field Tab moved to'
#   - `keyboard` flag never set by Tab -> ':focus-visible on a checkbox the keyboard focused'
#   - `:focus-visible` marked on any focus (no rule) or `keyboard` not reset by a press
#       -> 'no :focus-visible on a checkbox the pointer focused'
#   - `:focus-visible` marked before focus moves (on the field) -> 'no :focus-visible on the
#     checkbox yet'
#   - `:checked` taken from the markup only (ignoring `controls`/typed), or fixed_controls still
#     only repainting a live page's check (--engine) -> ':checked after Space', ':checked off
#     after a click'
#   - set_checked inverted (c.checked == 1 read as on) -> ':checked off after a click'
#   - blur not clearing WITHIN (marks not cleared each arrange) -> ':focus-within off'
#   - checks lost on blur (controls passed to `mark` from the wrong place) -> 'the check stays'

CASES = [(n[5:], f) for n, f in sorted(globals().items()) if n.startswith('case_')]

def main():
    snapshot.make(ENGINE)  # pages start from the engine saved after its prelude
    global SHOW
    ap = argparse.ArgumentParser()
    ap.add_argument('--show')
    ap.add_argument('-k')
    ap.add_argument('--vncdo', help='vncdotool\'s vncdo, for a case with another client')
    a = ap.parse_args()
    global VNCDO
    VNCDO = a.vncdo
    if a.show:
        SHOW = a.show
        os.makedirs(SHOW, exist_ok=True)
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_address[1]}'
    passed = 0
    run = [(n, f) for n, f in CASES if not a.k or a.k in n]
    for name, f in run:
        t = time.time()
        try:
            f(base)
            passed += 1
            print(f'pass  {name}  ({time.time() - t:.1f}s)')
        except Exception as e:
            print(f'FAIL  {name}: {type(e).__name__}: {e}')
    print(f'{passed}/{len(run)} GUI session tests passed')
    sys.exit(0 if passed == len(run) else 1)

if __name__ == '__main__':
    main()
