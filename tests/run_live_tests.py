#!/usr/bin/env python3
"""Tests of live pages (W5): scripted sessions of `browse --js --interactive --plain` against a
small site served on loopback. The pages' scripts run in the page engine while the pager runs:
clicks, typing, forms (GET and POST), fetch and XMLHttpRequest, timers, and navigation from
scripts. Then a page runs in a pseudo-terminal, to see a timer redraw the screen while the pager
waits for a command, and `localStorage` is checked to last between runs.

Usage: run_live_tests.py [BINARY] [ENGINE] [-v]
"""
import http.server, os, pty, re, select, subprocess, sys, threading, time, urllib.parse
import snapshot

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')

SITE = {
    "/counter.html": b"""<title>Counter</title>
<p>Count: <b id=n>0</b> <button id=more>More</button> <span id=reset class=x>reset</span>
<p><a id=stay href=elsewhere.html>Stay</a> <a href=other.html>Other</a>
<script>
let n = 0;
more.onclick = () => { document.getElementById('n').textContent = ++n; };
document.getElementById('reset').addEventListener('click', () => { n = 0; document.getElementById('n').textContent = 0; });
document.getElementById('stay').addEventListener('click', (e) => { e.preventDefault(); document.title = 'Stayed'; });
</script>""",
    "/other.html": b"<title>Other</title><p>The other page.",
    # Style sheets the scripts add after the page is laid out: a <style> element, and a
    # shadow tree's own sheet.
    "/style.html": b"""<title>Style</title><p><button id=go>Go</button> <span id=gone>VISIBLE-BEFORE</span>
<div id=host><b>light</b></div>
<script>
go.onclick = () => {
  const s = document.createElement('style');
  s.textContent = '#gone { display: none }';
  document.head.appendChild(s);
  const r = document.getElementById('host').attachShadow({mode: 'open'});
  r.innerHTML = '<style>.hide { display: none }</style><i class=hide>SHADOW-HIDDEN</i><i>shadow shown</i><slot></slot>';
};
</script>""",
    # Images for scripts: the page's own, another origin's (localhost, which taints the canvas),
    # and another origin's that CORS allows (with crossOrigin), drawn and read back.
    "/images.html": b"""<title>Images</title><p><button id=go>Go</button><p id=out>-</p>
<canvas id=c width=4 height=2></canvas><canvas id=d width=4 height=2></canvas><canvas id=e width=4 height=2></canvas>
<script>
const there = 'http://localhost:' + location.port;
const said = [];
const say = (s) => { said.push(s); document.getElementById('out').textContent = said.join(' | '); };
const read = (c) => { try { return Array.from(c.getContext('2d').getImageData(1, 0, 1, 1).data).join(','); } catch (e) { return e.name; } };
const load = (src, cross) => new Promise((ok) => { const i = new Image(); if (cross) i.crossOrigin = 'anonymous';
  i.onload = () => ok(i); i.onerror = () => ok(null); i.src = src; });
go.onclick = async () => {
  const own = await load('/pic.png');
  say('own ' + (own ? own.naturalWidth + 'x' + own.naturalHeight : 'failed'));
  c.getContext('2d').drawImage(own, 0, 0); say('own read ' + read(c));
  const other = await load(there + '/pic.png');
  say('other ' + (other ? other.naturalWidth : 'failed'));
  d.getContext('2d').drawImage(other, 0, 0); say('other read ' + read(d));
  const allowed = await load(there + '/cors/pic.png', true);
  e.getContext('2d').drawImage(allowed, 0, 0); say('cors read ' + read(e));
  const refused = await load(there + '/pic.png', true);
  say('cors refused ' + (refused ? 'loaded' : 'error'));
};
</script>""",
    "/visits.html": b"""<title>Visits</title><p id=v></p><script>
const n = Number(localStorage.getItem('visits') || 0) + 1;
localStorage.setItem('visits', n);
document.getElementById('v').textContent = 'visit ' + n + ' of ' + location.hostname;
</script>""",
    "/form.html": b"""<title>Forms</title>
<form action=/echo><input name=q value=old><label><input type=checkbox name=all> all</label>
<select name=sort><option>new<option>top</select><button>Search</button></form>
<form action=/echo method=post><input name=who><textarea name=note></textarea><input type=submit value=Send></form>
<form action=/echo><input name=single></form>""",
    "/api.html": b"""<title>API</title>
<p><button id=load>Load</button> <span id=status>idle</span>
<ul id=list></ul><p id=xhr>-</p><p id=cross>-</p>
<script>
document.getElementById('load').addEventListener('click', async () => {
  document.getElementById('status').textContent = 'loading';
  const r = await fetch('/api/items?n=3', { headers: { 'X-Test': '1' } });
  const items = await r.json();
  document.getElementById('status').textContent = r.status + ' ' + r.headers.get('content-type');
  for (const it of items) { const li = document.createElement('li'); li.textContent = it; list.append(li); }
  const x = new XMLHttpRequest();
  x.open('POST', '/api/echo');
  x.setRequestHeader('Content-Type', 'application/json');
  x.onload = () => { document.getElementById('xhr').textContent = 'xhr ' + x.status + ' ' + x.responseText; };
  x.send(JSON.stringify({ a: 1 }));
  try { await fetch('http://127.0.0.1:1/'); document.getElementById('cross').textContent = 'cross ok?'; }
  catch (e) { document.getElementById('cross').textContent = 'cross blocked'; }
});
</script>""",
    "/timer.html": b"""<title>Timer</title><p id=t>waiting</p><p id=k>0</p>
<script>
setTimeout(() => { document.getElementById('t').textContent = 'fired'; }, 300);
let k = 0; const i = setInterval(() => { document.getElementById('k').textContent = ++k; if (k === 3) clearInterval(i); }, 200);
</script>""",
    "/nav.html": b"""<title>Nav</title><p><button id=go>Go</button> <button id=hash>Hash</button>
<p>""" + b" ".join(b"filler%d" % i for i in range(150)) + b"""<h2 id=end>The end</h2>
<script>
go.addEventListener('click', () => { location.href = '/other.html'; });
hash.addEventListener('click', () => { location.href = '#end'; });
</script>""",
    "/busy.html": b"""<title>Busy</title><p><button id=spin>Spin</button> <button id=ok>Ok</button> <span id=s>-</span>
<script>
spin.onclick = () => { for (;;) {} };
ok.onclick = () => { s.textContent = 'still here'; };
</script>""",
    "/cors.html": b"""<title>CORS</title><p><button id=go>Go</button><pre id=out></pre>
<script>
// Served from 127.0.0.1; localhost on the same port is another origin.
const there = 'http://localhost:' + location.port;
const out = document.getElementById('out');
const line = (s) => { out.textContent += s + '\\n'; };
async function get(name, url, init) {
  try { const r = await fetch(url, init); line(name + ': ' + r.status + ' ' + (await r.text())); }
  catch (e) { line(name + ': blocked'); }
}
go.onclick = async () => {
  await get('none', there + '/cors/none');
  await get('star', there + '/cors/star');
  await get('star with credentials', there + '/cors/star', { credentials: 'include' });
  await get('set cookie', there + '/cors/setcookie', { credentials: 'include' });
  await get('echo', there + '/cors/echo');
  await get('echo with credentials', there + '/cors/echo', { credentials: 'include' });
  await get('put', there + '/cors/put', { method: 'PUT', body: 'x' });
  await get('delete refused', there + '/cors/put', { method: 'DELETE' });
  await get('json post', there + '/cors/put', { method: 'POST', body: '{}', headers: { 'Content-Type': 'application/json' } });
  await get('same-origin mode', there + '/cors/star', { mode: 'same-origin' });
  await get('redirect away', '/cors/away');
  await get('redirect to a secret', '/cors/away-none');
  await get('same-origin mode redirected away', '/cors/away', { mode: 'same-origin' });
  await get('redirect keeps cookies home', '/cors/away-peek');
  const x = new XMLHttpRequest();
  x.open('GET', there + '/cors/star');
  x.onload = () => line('xhr: ' + x.status + ' ' + x.responseText);
  x.onerror = () => line('xhr: blocked');
  x.send();
};
</script>""",
    "/broken.html": b"""<title>Broken</title><p id=p>before<script>p.textContent = 'set'; undefinedFunction();</script>""",
}

# A page whose two policies (in two headers) allow scripts from itself and with a nonce, and
# nothing else: no inline style, no other origin's script or response.
CSP_PAGE = b"""<title>CSP</title><style>.up { text-transform: uppercase }</style>
<p class=up>inline style</p><p style="text-transform: uppercase">attribute style</p>
<p id=set>set attribute</p><p id=om>cssom style</p><p id=both>cssom then set</p><pre id=out></pre>
<script>document.getElementById('out').textContent += 'no nonce ran\\n';</script>
<script nonce=n1>
const line = (s) => { document.getElementById('out').textContent += s + '\\n'; };
line('nonce ran');
document.getElementById('set').setAttribute('style', 'text-transform: uppercase');
document.getElementById('om').style.textTransform = 'uppercase';
document.getElementById('both').style.color = 'red';
document.getElementById('both').setAttribute('style', 'text-transform: uppercase');
const a = document.createElement('script'); a.textContent = "line('inserted ran')"; document.body.appendChild(a);
const b = document.createElement('script'); b.setAttribute('nonce', 'n1'); b.textContent = "line('inserted with nonce ran')"; document.body.appendChild(b);
try { eval('1'); line('eval ran'); } catch (e) { line('eval refused ' + e.name); }
try { (() => {}).constructor('return 1')(); line('constructor ran'); } catch (e) { line('constructor refused'); }
try { (async () => {}).constructor('return 1'); line('async constructor ran'); } catch (e) { line('async constructor refused'); }
setTimeout("line('string timer ran')", 0);
fetch('/api/items?n=1').then((r) => line('self fetch ' + r.status), () => line('self fetch blocked'));
fetch('http://localhost:PORT/cors/star').then((r) => line('other fetch ' + r.status), () => line('other fetch blocked'));
fetch('/cors/away').then((r) => line('redirected fetch ' + r.status), () => line('redirected fetch blocked'));
</script>
<script src="/csp.js"></script><script src="http://localhost:PORT/csp2.js"></script>
<p><button onclick="line('handler ran')">B</button>"""

# Attributes under their own directives: `script-src-attr` lets handlers run where `script-src`
# wouldn't, and `style-src-attr` blocks `style` attributes where `style-src` allows `<style>`.
CSP_ATTR_PAGE = b"""<title>CSP attributes</title><style>.up { text-transform: uppercase }</style>
<p class=up>sheet style</p><p style="text-transform: uppercase">attribute style</p><pre id=out></pre>
<script nonce=n2>const line = (s) => { document.getElementById('out').textContent += s + '\\n'; };</script>
<p><button onclick="line('handler ran')">B</button>"""

def png(w, h, px):
    import struct, zlib
    rows = b"".join(b"\0" + bytes(c for p in px[y * w:(y + 1) * w] for c in p) for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))

# 4x2: red, green, blue, black; then the same backwards.
PIC = png(4, 2, [(255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255), (0, 0, 0, 255),
                 (0, 0, 0, 255), (0, 0, 255, 255), (0, 255, 0, 255), (255, 0, 0, 255)])

class Handler(http.server.BaseHTTPRequestHandler):
    def cors(self, path, method):
        """The CORS endpoints, on localhost: what each allows, and what it saw."""
        origin = self.headers.get("Origin", "")
        cookie = self.headers.get("Cookie", "none")
        headers, body = [], b""
        if path == "/cors/star":
            headers, body = [("Access-Control-Allow-Origin", "*")], b"star"
        elif path == "/cors/echo":
            headers = [("Access-Control-Allow-Origin", origin), ("Access-Control-Allow-Credentials", "true")]
            body = f"origin={origin} cookie={cookie}".encode()
        elif path == "/cors/setcookie":
            headers = [("Access-Control-Allow-Origin", origin), ("Access-Control-Allow-Credentials", "true"),
                       ("Set-Cookie", "k=v; Path=/")]
            body = b"set"
        elif path == "/cors/put":
            headers = [("Access-Control-Allow-Origin", origin)]
            if method == "OPTIONS":
                headers += [("Access-Control-Allow-Methods", "PUT"), ("Access-Control-Allow-Headers", "Content-Type")]
            body = f"{method} {self.headers.get('Content-Type', '')}".encode()
        elif path == "/cors/pic.png":
            self.send_response(200)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(PIC)))
            self.end_headers()
            self.wfile.write(PIC)
            return True
        elif path == "/cors/peek":
            # What cookies a request redirected here from the page's own origin carried.
            PEEKED.append(cookie)
            headers, body = [("Access-Control-Allow-Origin", "*")], b"peek"
        elif path in ("/cors/away", "/cors/away-none", "/cors/away-peek"):
            self.send_response(302)
            to = {"/cors/away": "star", "/cors/away-none": "none", "/cors/away-peek": "peek"}[path]
            self.send_header("Location", f"http://localhost:{self.server.server_address[1]}/cors/{to}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return True
        else:
            body = b"none"
        self.send_response(200)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return True
    def do_OPTIONS(self):
        self.cors(self.path, "OPTIONS")
    def do_PUT(self):
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self.cors(self.path, "PUT")
    def do_DELETE(self):
        self.cors(self.path, "DELETE")
    def reply(self, body, ctype="text/html"):
        self.send_response(200 if body is not None else 404)
        self.send_header("Content-Type", ctype)
        body = body if body is not None else b"<title>Not found</title><p>nothing here"
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path == "/csp.html":
            body = CSP_PAGE.replace(b"PORT", str(self.server.server_address[1]).encode())
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'nonce-n1'")
            self.send_header("Content-Security-Policy", "style-src 'self'; img-src 'none'")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/csp-attr.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Security-Policy", "script-src 'nonce-n2'; script-src-attr 'unsafe-inline'; style-src 'unsafe-inline'; style-src-attr 'none'")
            self.send_header("Content-Length", str(len(CSP_ATTR_PAGE)))
            self.end_headers()
            self.wfile.write(CSP_ATTR_PAGE)
        elif path in ("/csp.js", "/csp2.js"):
            self.reply(b"line('" + (b"self" if path == "/csp.js" else b"other") + b" script ran');", "text/javascript")
        elif path.startswith("/cors/"):
            self.cors(path, "GET")
        elif path == "/echo":
            q = urllib.parse.parse_qsl(query, keep_blank_values=True)
            self.reply(b"<title>Echo GET</title><p>" + " ".join(f"{k}={v}" for k, v in q).encode())
        elif path == "/api/items":
            n = int(urllib.parse.parse_qs(query).get("n", ["0"])[0])
            self.reply(("[" + ",".join(f'"item {i}"' for i in range(1, n + 1)) + "]").encode(), "application/json")
        elif path == "/pic.png":
            self.reply(PIC, "image/png")
        else:
            self.reply(SITE.get(path))
    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(n).decode()
        ctype = self.headers.get("Content-Type", "")
        if self.path.startswith("/cors/"):
            self.cors(self.path, "POST")
        elif self.path == "/echo":
            q = urllib.parse.parse_qsl(body, keep_blank_values=True)
            self.reply(b"<title>Echo POST</title><p>" + " ".join(f"{k}={v}" for k, v in q).encode() + b"<p>" + ctype.encode())
        elif self.path == "/api/echo":
            self.reply(f"{ctype} {body}".encode(), "text/plain")
        else:
            self.reply(None)
    def log_message(self, *a):
        pass

def statuses(out):
    return re.findall(r"^-- (.*?) -- (\S+) -- \? help >", out, re.M)

def screens(out):
    return re.split(r"^-- .*? -- \S+ -- \? help > ", out, flags=re.M)

def session(binary, engine, port, start, commands, rows=24, more=()):
    env = dict(os.environ, LINES=str(rows), COLUMNS="80")
    t = time.time()
    p = subprocess.run([binary, "--js", "--engine", engine, "--interactive", "--plain", *more, f"http://127.0.0.1:{port}{start}"],
                       input="".join(c + "\n" for c in commands).encode(), capture_output=True, env=env, timeout=120)
    return p.returncode, p.stdout.decode("utf-8", "replace"), time.time() - t

CORS_EXPECTED = [
    "none: blocked",
    "star: 200 star",
    "star with credentials: blocked",
    "set cookie: 200 set",  # but a cross-site response's cookie without SameSite=None isn't kept
    "echo: 200 origin=http://127.0.0.1:PORT cookie=none",
    "echo with credentials: 200 origin=http://127.0.0.1:PORT cookie=seeded=1",
    "put: 200 PUT text/plain;charset=UTF-8",
    "delete refused: blocked",
    "json post: 200 POST application/json",
    "same-origin mode: blocked",
    "redirect away: 200 star",
    "redirect to a secret: blocked",
    "same-origin mode redirected away: blocked",
    "redirect keeps cookies home: 200 peek",
    "xhr: 200 star",
]

# The cookies each request that a redirect brought to `/cors/peek` carried.
PEEKED = []

def cors_ok(screen):
    port = re.search(r"127\.0\.0\.1:(\d+)", screen)
    want = [l.replace("PORT", port.group(1) if port else "?") for l in CORS_EXPECTED]
    # A same-origin credentials request, redirected to another origin, leaves its cookies home.
    return all(w in screen for w in want) and PEEKED == ["none"]

def cases():
    return [
        ("buttons are numbered, and a click runs the handler", "/counter.html", ["1", "1", "q"],
            lambda o: "Count: 0 [More][1] reset[2]" in o and "Count: 2" in screens(o)[2]),
        ("an element with a click listener is numbered", "/counter.html", ["1", "2", "q"],
            lambda o: "Count: 1" in screens(o)[1] and "Count: 0" in screens(o)[2]),
        ("a style sheet a script adds later applies, a shadow tree's too", "/style.html", ["1", "q"],
            lambda o: "VISIBLE-BEFORE" in screens(o)[0] and "VISIBLE-BEFORE" not in screens(o)[1]
                and "shadow shown" in screens(o)[1] and "light" in screens(o)[1] and "SHADOW-HIDDEN" not in screens(o)[1]),
        ("a cancelled link stays, and the handler ran", "/counter.html", ["3", "q"],
            lambda o: statuses(o)[1][0] == "Stayed" and "loading" not in o),
        ("a link the scripts don't cancel is followed", "/counter.html", ["4", "u", "q"],
            lambda o: [s[0] for s in statuses(o)] == ["Counter", "Other", "Counter"]),
        ("fields, checkbox and select show what was typed", "/form.html", ["1 new words", "2", "3 top", "q"],
            lambda o: "[new words___][1][x][2] all [top v][3]" in screens(o)[3]),
        ("a GET form submits its entries", "/form.html", ["1 a&b", "2", "3 top", "4", "q"],
            lambda o: statuses(o)[-1][0] == "Echo GET" and "q=a&b all=on sort=top" in o),
        ("a POST form sends its body", "/form.html", ["5 Ann", "6 two\\nlines", "7", "q"],
            lambda o: statuses(o)[-1][0] == "Echo POST" and "who=Ann note=two\\nlines" in o
                and "application/x-www-form-urlencoded" in o),
        ("Enter in a form's only field submits it", "/form.html", ["8 just this", "q"],
            lambda o: statuses(o)[-1][0] == "Echo GET" and "single=just this" in o),
        ("typing needs a field number", "/form.html", ["99 x", "q"], lambda o: "(no field 99)" in o),
        ("fetch and XMLHttpRequest, same origin only", "/api.html", ["1", "q"],
            lambda o: "200 application/json" in screens(o)[1] and "item 3" in screens(o)[1]
                and "xhr 200 application/json {\"a\":1}" in screens(o)[1] and "cross blocked" in screens(o)[1]),
        ("images: drawn, and another origin's taints the canvas unless CORS allows it", "/images.html", ["1", "q"],
            lambda o: "own 4x2 | own read 0,255,0,255 | other 4 | other read SecurityError | cors read 0,255,0,255 | cors refused error"
                in " ".join(screens(o)[1].split())),
        ("CORS: another origin's response only where it allows the page", "/cors.html", ["1", "q"],
            lambda o: cors_ok(screens(o)[1])),
        ("CSP: only what the page's policies allow runs and loads", "/csp.html", ["1", "q"],
            lambda o: all(w in screens(o)[1] for w in ["inline style", "nonce ran", "inserted with nonce ran", "self fetch 200",
                "other fetch blocked", "redirected fetch blocked", "self script ran", "eval refused EvalError", "constructor refused", "async constructor refused",
                "attribute style", "set attribute", "CSSOM STYLE", "cssom then set"])
                and not any(w in o for w in ["INLINE STYLE", "ATTRIBUTE STYLE", "SET ATTRIBUTE", "cssom style", "CSSOM THEN SET", "no nonce ran", "inserted ran\n", "other script ran", "handler ran",
                "other fetch 200", "redirected fetch 200", "eval ran", "constructor ran", "string timer ran"])),
        ("CSP: script-src-attr lets handlers run, style-src-attr blocks style attributes", "/csp-attr.html", ["1", "q"],
            lambda o: all(w in screens(o)[1] for w in ["SHEET STYLE", "attribute style", "handler ran"]) and "ATTRIBUTE STYLE" not in o),
        ("timers run while the pager waits", "/timer.html", ["w 1000", "q"],
            lambda o: "waiting" in screens(o)[0] and "fired" in screens(o)[1] and "\n3\n" in screens(o)[1]),
        ("a script's location.href loads the page", "/nav.html", ["1", "q"],
            lambda o: [s[0] for s in statuses(o)] == ["Nav", "Other"]),
        ("a same-page fragment from a script jumps", "/nav.html", ["2", "q"],
            lambda o: screens(o)[1].lstrip().startswith("The end") and "loading" not in o),
        ("a script that never ends doesn't stop the pager", "/busy.html", ["1", "2", "q"],
            lambda o: statuses(o)[-1][0] == "Busy"),
        ("a script error leaves the page as far as it got", "/broken.html", ["q"],
            lambda o: "set" in screens(o)[0]),
        ("a page's policy holds when it is printed too (--dump)", "/csp.html", None,
            lambda o: "inline style" in o and "INLINE STYLE" not in o),
        ("without --js nothing is numbered but links", "/counter.html", None,
            lambda o: "[More]" in o and "[More][1]" not in o and "Stay[1]" in o),
    ]

def pty_check(binary, engine, port):
    """The timer page in a pseudo-terminal: with no command typed, the screen changes."""
    pid, fd = pty.fork()
    if pid == 0:
        os.environ.update(LINES="10", COLUMNS="60")
        os.execv(binary, [binary, "--js", "--engine", engine, f"http://127.0.0.1:{port}/timer.html"])
    out = b""
    end = time.time() + 4
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.2)
        if r:
            try:
                out += os.read(fd, 65536)
            except OSError:
                break
    os.write(fd, b"q\n")
    time.sleep(0.5)
    try:
        os.kill(pid, 9)
    except ProcessLookupError:
        pass
    os.waitpid(pid, 0)
    text = out.decode("utf-8", "replace")
    return "waiting" in text and "fired" in text

def storage_check(binary, engine, port):
    """localStorage lasts from one run to the next in the --storage file, and each origin has its
    own: 127.0.0.1 counts two visits, localhost (another origin, the same server) one."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        file = os.path.join(tmp, "storage")
        def visit(host):
            p = subprocess.run([binary, "--js", "--engine", engine, "--dump", "--storage", file,
                                f"http://{host}:{port}/visits.html"], capture_output=True, timeout=60)
            return p.stdout.decode()
        a, b, c = visit("127.0.0.1"), visit("127.0.0.1"), visit("localhost")
        return "visit 1 of 127.0.0.1" in a and "visit 2 of 127.0.0.1" in b and "visit 1 of localhost" in c

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    verbose = "-v" in sys.argv
    binary = args[0] if args else os.path.join(ROOT, "bazel-bin", "browse", "browse")
    engine = args[1] if len(args) > 1 else os.path.join(ROOT, "jsdom", "engine", "engine.wasm")
    snapshot.make(engine)  # pages start from the engine saved after its prelude
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    failed = 0
    for name, start, commands, check in cases():
        if commands is None:
            env = dict(os.environ, LINES="24", COLUMNS="80")
            t = time.time()
            p = subprocess.run([binary, "--dump", f"http://127.0.0.1:{port}{start}"], capture_output=True, env=env, timeout=60)
            code, out, took = p.returncode, p.stdout.decode(), time.time() - t
        elif start == "/cors.html":
            # A SameSite=None cookie for localhost, which goes only with credentialed requests.
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                jar = os.path.join(tmp, "cookies")
                with open(jar, "w") as j:
                    j.write("# hognose cookies 1\nlocalhost\t1\t/\t0\t0\t0\t4102444800\t1\tseeded\t1\n")
                code, out, took = session(binary, engine, port, start, commands, more=("--cookies", jar))
        else:
            code, out, took = session(binary, engine, port, start, commands)
        try:
            ok = code == 0 and check(out)
        except Exception:
            ok = False
        failed += not ok
        print(f"{'pass' if ok else 'FAIL'}  {name}  ({took:.1f}s)")
        if not ok and verbose:
            print(out)
    ok = pty_check(binary, engine, port)
    failed += not ok
    print(f"{'pass' if ok else 'FAIL'}  a timer redraws the screen while the pager waits (pseudo-terminal)")
    ok = storage_check(binary, engine, port)
    failed += not ok
    print(f"{'pass' if ok else 'FAIL'}  localStorage lasts between runs, one area an origin (--storage)")
    total = len(cases()) + 2
    print(f"{total - failed}/{total} live page tests passed")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
