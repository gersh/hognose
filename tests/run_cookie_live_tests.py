#!/usr/bin/env python3
"""Tests of cookies in the browser: `browse` (dumps, and scripted sessions of the pager with
`--js`) against a small site served on loopback, checking what the server receives.

Covers: a login flow (a POST form whose response sets a cookie and redirects, then pages that
see it), cookies stored on a redirect and sent on its next hop, HttpOnly cookies hidden from
`document.cookie`, scripts writing `document.cookie`, `fetch` sending cookies, a Secure cookie
refused over http, Path scoping, `--cookies FILE` keeping persistent cookies (and only those)
from one run to the next, expiry by Max-Age=0, and SameSite on a navigation from another site
(127.0.0.1 and localhost are different sites) and on a page's parts from another site, however
the page names them: through a `<base href>`, an `@import` in the other site's sheet, a web font,
or after a page that didn't load.

And in the window (`gui`), SameSite in frames: a request from a frame, for a frame in it, by a link
in it, is same-site only if it is with every document around the frame.

Usage: run_cookie_live_tests.py [BINARY] [ENGINE] [-v]
"""
import http.server, os, re, shutil, socket, struct, subprocess, sys, tempfile, threading, time, urllib.parse, zlib
import rfb, snapshot

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')

PAGES = {
    "/login.html": b"""<title>Log in</title>
<form action=/login method=post><input name=user><input type=password name=pass><input type=submit value=Login></form>""",
    "/js.html": b"""<title>JS</title><p id=saw>-</p><p id=wrote>-</p>
<script>
document.getElementById('saw').textContent = 'js sees [' + document.cookie + ']';
document.cookie = 'fromjs=1; path=/';
document.cookie = '__Host-x=1; path=/';
document.cookie = 'bad=1; HttpOnly';
document.getElementById('wrote').textContent = 'after [' + document.cookie + ']';
</script>""",
    "/fetch.html": b"""<title>Fetch</title><p><button id=go>Go</button> <span id=out>-</span>
<script>
go.addEventListener('click', async () => {
  const r = await fetch('/whoami');
  document.getElementById('out').textContent = await r.text();
});
</script>""",
}

# The Cookie header of each request for a page's part (`/part/NAME`), in order, by name.
SEEN = {}

def png(w, h):
    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\0" + b"\x40" * 3 * w) * h)) + chunk(b"IEND", b""))

class Handler(http.server.BaseHTTPRequestHandler):
    def reply(self, status, body, headers=(), kind=None):
        self.send_response(status)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Type", kind or "text/html" if kind or not body.startswith(b"cookie=") else "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def cookie(self):
        return self.headers.get("Cookie", "")

    def do_GET(self):
        path, _, query = self.path.partition("?")
        q = urllib.parse.parse_qs(query)
        if path == "/set":
            # Set-Cookie headers from `h`, then a redirect to `to` or a page.
            headers = [("Set-Cookie", h) for h in q.get("h", [])]
            if "to" in q:
                self.reply(302, b"", headers + [("Location", q["to"][0])])
            else:
                self.reply(200, b"<title>Set</title><p>set", headers)
        elif path.endswith("/show"):
            self.reply(200, b"<title>Show</title><p>server sees [" + self.cookie().encode() + b"]")
        elif path == "/whoami":
            self.reply(200, b"cookie=" + self.cookie().encode())
        elif path == "/account":
            if "session=s3cret" in self.cookie():
                self.reply(200, b"<title>Account</title><p>Welcome back, logged in.<p id=js>-</p>"
                                b"<script>document.getElementById('js').textContent = 'js sees [' + document.cookie + ']';</script>")
            else:
                self.reply(200, b"<title>Account</title><p>Not logged in.")
        elif path == "/links.html":
            # Links to the other site, with this port.
            port = self.server.server_address[1]
            self.reply(200, f"<title>Links</title><p><a href=http://localhost:{port}/show>there</a>".encode())
        elif path.startswith("/part/"):
            # A part of a page: a style sheet (one that imports another for `outer`), or an image.
            name = path[len("/part/"):]
            SEEN.setdefault(name, []).append(self.cookie())
            if name.startswith("image"):
                self.reply(200, png(8, 8), kind="image/png")
            elif name.startswith("outer"):
                self.reply(200, b"@import 'in" + name[len("outer"):].encode() + b"'; p { color: red }", kind="text/css")
            else:
                self.reply(200, b"p { color: blue }", kind="text/css")
        elif path.startswith("/doc/"):
            # A document: its page is `html`.
            SEEN.setdefault(path[len("/doc/"):], []).append(self.cookie())
            self.reply(200, b"<!DOCTYPE html><style>body { margin: 0 }</style>" + q["html"][0].encode())
        elif path == "/parts.html":
            # A page whose parts are at localhost: `how` says in what way.
            self.reply(200, parts(q["how"][0], self.server.server_address[1]))
        elif path in PAGES:
            self.reply(200, PAGES[path])
        else:
            self.reply(404, b"<title>Not found</title>")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        body = urllib.parse.parse_qs(self.rfile.read(n).decode())
        if self.path == "/login" and body.get("user") == ["ann"] and body.get("pass") == ["pw"]:
            self.reply(303, b"", [("Set-Cookie", "session=s3cret; HttpOnly; Path=/"),
                                  ("Set-Cookie", "theme=dark; Path=/; Max-Age=3600"),
                                  ("Location", "/account")])
        else:
            self.reply(200, b"<title>Login failed</title>")

    def log_message(self, *a):
        pass

def q(*headers, to=None):
    parts = [("h", h) for h in headers] + ([("to", to)] if to else [])
    return "/set?" + urllib.parse.urlencode(parts)

def parts(how, port):
    there = f"http://localhost:{port}"
    if how == "base":
        return f"""<title>Base</title><base href={there}/part/><link rel=stylesheet href=one>
<p>text<img src=image width=40 height=40><img src=image2 width=40 height=40>""".encode()
    if how == "base2":
        return f"""<title>Base</title><base href={there}/part/><link rel=stylesheet href=two><link rel=stylesheet href=three><p>text""".encode()
    if how == "script":
        return f"""<title>Base</title><base href={there}/part/><script src=script></script><p>text""".encode()
    if how == "import":
        return f"""<title>Import</title><link rel=stylesheet href={there}/part/outer1><p>text""".encode()
    if how == "back":
        return f"""<title>Back</title><p><a href=http://localhost:1/>dead</a> <button id=go>Go</button>
<script>go.addEventListener('click', () => {{
  const l = document.createElement('link');
  l.rel = 'stylesheet';
  l.href = '{there}/part/late';
  document.body.append(l);
}});</script>""".encode()

def statuses(out):
    return re.findall(r"^-- (.*?) -- (\S+) -- \? help >", out, re.M)

def run(binary, engine, args, commands=None):
    env = dict(os.environ, LINES="24", COLUMNS="80")
    if commands is None:
        argv = [binary, "--dump"] + args
        stdin = b""
    else:
        argv = [binary, "--js", "--engine", engine, "--interactive", "--plain"] + args
        stdin = "".join(c + "\n" for c in commands).encode()
    p = subprocess.run(argv, input=stdin, capture_output=True, env=env, timeout=120)
    return p.returncode, p.stdout.decode("utf-8", "replace")

def in_frames(jar, port):
    """(name, page, whether to click its middle, {part: the cookies its request has}) for each case.
    Both sites have a cookie of each kind."""
    a, b = f"http://127.0.0.1:{port}", f"http://localhost:{port}"
    every, lax, none = "st=1; lx=1; df=1", "lx=1; df=1", ""
    doc = lambda site, name, html: f"{site}/doc/{name}?" + urllib.parse.urlencode({"html": html})
    frame = lambda src: f"<iframe src='{src}' style='display:block; border:0; width:300px; height:150px'></iframe>"
    image = lambda site, name: f"<img src={site}/part/image-{name}>"
    sheet = lambda site, name: f"<link rel=stylesheet href={site}/part/{name}>"
    link = lambda url, more="": f"<a href='{url}' {more} style='display:block; height:150px'>go</a>"
    yield ("a frame of the page's own site, and its parts", b, frame(doc(b, "own", sheet(b, "own-s") + image(b, "own") + "x")), False,
           {"own": every, "own-s": every, "image-own": every})
    yield ("a frame of another site, and its parts from its own", a, frame(doc(b, "other", sheet(b, "other-s") + image(b, "other") + "x")), False,
           {"other": none, "other-s": none, "image-other": none})
    yield ("a frame in a frame of another site's page", a, frame(doc(b, "mid", frame(doc(b, "deep", image(b, "deep"))))), False,
           {"mid": none, "deep": none, "image-deep": none})
    yield ("a frame of the page's site in a frame of another", b, frame(doc(a, "mid2", frame(doc(b, "back", image(b, "back"))))), False,
           {"mid2": none, "back": none, "image-back": none})
    yield ("a frame in a frame, all of one site", b, frame(doc(b, "mid3", frame(doc(b, "deep3", image(b, "deep3"))))), False,
           {"mid3": every, "deep3": every, "image-deep3": every})
    yield ("a link in a frame, all of one site", b, frame(doc(b, "from1", link(doc(b, "to1", "x")))), True, {"from1": every, "to1": every})
    yield ("a link in a frame of another site back to the page's", b, frame(doc(a, "from2", link(doc(b, "to2", "x")))), True,
           {"from2": none, "to2": none})
    yield ("a link in a frame of another site to its own", a, frame(doc(b, "from3", link(doc(b, "to3", "x")))), True,
           {"from3": none, "to3": none})
    yield ("a link to the window in a frame of another site: a navigation from there", a,
           frame(doc(b, "from4", link(doc(b, "to4", "x"), "target=_top"))), True, {"from4": none, "to4": lax})
    yield ("a link to the window in a frame, all of one site", b, frame(doc(b, "from5", link(doc(b, "to5", "x"), "target=_top"))), True,
           {"from5": every, "to5": every})

def window(jar, url, click, names):
    """Loads `url` in the window, clicks in its frame if asked, and waits for the parts `names`."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    at = s.getsockname()[1]
    s.close()
    p = subprocess.Popen([os.path.join(ROOT, "bazel-bin", "gui", "gui"), "--listen", f"127.0.0.1:{at}", "--size", "640x400", "--cookies", jar, url],
                         cwd=ROOT, stderr=subprocess.PIPE)
    try:
        while True:
            line = p.stderr.readline()
            if b"listening" in line or not line:
                break
        c = rfb.socket_client("127.0.0.1", at, timeout=20)
        c.handshake(None)
        c.set_encodings([0])
        end = time.time() + 20
        clicked = 0
        c.sock.settimeout(0.3)
        while time.time() < end and not all(n in SEEN for n in names):
            c.request(True)
            try:
                c.message()
            except (TimeoutError, OSError):
                pass
            if click and names[0] in SEEN and time.time() - clicked > 1.5:
                c.click(100, 100)
                clicked = time.time()
        c.sock.close()
    finally:
        p.kill()
        p.wait()

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    verbose = "-v" in sys.argv
    binary = args[0] if args else os.path.join(ROOT, "bazel-bin", "browse", "browse")
    engine = args[1] if len(args) > 1 else os.path.join(ROOT, "jsdom", "engine", "engine.wasm")
    snapshot.make(engine)  # pages start from the engine saved after its prelude
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    tmp = tempfile.mkdtemp()
    jar = os.path.join(tmp, "cookies.txt")

    def steps():
        """(name, [(args, commands)], check on the outputs, or on the outputs and the file)"""
        yield ("a login: the POST's cookie, the redirect, then pages that see it",
               [([f"{base}/login.html"], ["1 ann", "2 pw", "3", "q"])],
               lambda o: statuses(o[0])[0][0] == "Log in" and statuses(o[0])[-1][0] == "Account" and "Welcome back" in o[0])
        yield ("an HttpOnly cookie is sent but hidden from document.cookie",
               [([f"{base}/login.html"], ["1 ann", "2 pw", "3", "q"])],
               lambda o: "js sees [theme=dark]" in o[0])
        yield ("a cookie set on a redirect is sent on the next hop",
               [([base + q("hop=1", to="/show")], None)],
               lambda o: "server sees [hop=1]" in o[0])
        yield ("document.cookie writes; __Host- without Secure and HttpOnly from a script are refused",
               [([base + q("a=1", to="/js.html")], ["q"])],
               lambda o: "js sees [a=1]" in o[0] and "after [a=1; fromjs=1]" in o[0])
        yield ("fetch from a script sends the page's cookies",
               [([base + q("f=2", to="/fetch.html")], ["1", "q"])],
               lambda o: "cookie=f=2" in o[0])
        yield ("a Secure cookie is refused over http",
               [([base + q("s=1; Secure", "plain=1", to="/show")], None)],
               lambda o: "server sees [plain=1]" in o[0])
        yield ("Path scopes a cookie",
               [([base + q("p=1; Path=/app", "r=1", to="/show")], None),
                ([base + q("p=1; Path=/app", "r=1", to="/app/show")], None)],
               lambda o: "server sees [r=1]" in o[0] and "server sees [p=1; r=1]" in o[1])
        yield ("longer paths first, then older",
               [([base + q("x=root; Path=/", "x=app; Path=/app", to="/app/show")], None)],
               lambda o: "server sees [x=app; x=root]" in o[0])
        yield ("--cookies keeps persistent cookies, not session ones, across runs",
               [(["--cookies", jar, base + q("keep=1; Max-Age=3600", "gone=1", to="/show")], None),
                (["--cookies", jar, f"{base}/show"], None)],
               lambda o: "server sees [keep=1; gone=1]" in o[0] and "server sees [keep=1]" in o[1]
                   and open(jar).read().startswith("# hognose cookies 1\n"))
        yield ("Max-Age=0 deletes, and the file is updated",
               [(["--cookies", jar, base + q("keep=; Max-Age=0", to="/show")], None),
                (["--cookies", jar, f"{base}/show"], None)],
               lambda o: "server sees []" in o[0] and "server sees []" in o[1] and "keep" not in open(jar).read())
        yield ("SameSite on a link from another site: Strict held back, Lax and the default sent",
               [(["--cookies", jar, f"http://localhost:{port}" + q("st=1; SameSite=Strict; Max-Age=60", "lx=1; SameSite=Lax; Max-Age=60",
                                                                  "df=1; Max-Age=60", to="/show")], None),
                (["--cookies", jar, f"{base}/links.html"], ["1", "q"]),
                (["--cookies", jar, f"http://localhost:{port}/show"], None)],
               lambda o: "server sees [st=1; lx=1; df=1]" in o[0] and "server sees [lx=1; df=1]" in o[1]
                   and "server sees [st=1; lx=1; df=1]" in o[2])

        # A page's parts at localhost, which has cookies of each kind (SameSite=None needs
        # Secure, so none here goes to another site's page). `names` are the parts asked for.
        def part(name, how, names, options=[], commands=None):
            for host, sent in (("127.0.0.1", ""), ("localhost", "st=1; lx=1; df=1")):
                def check(o, sent=sent, names=names):
                    seen = {n: SEEN.pop(n, None) for n in names}
                    if any(v != [sent] for v in seen.values()) and verbose:
                        print("the server saw", seen)
                    return all(v == [sent] for v in seen.values())
                yield (f"{name}, from " + ("another site: no cookies" if sent == "" else "the same site: all cookies"),
                       [(["--cookies", jar] + options + [f"http://{host}:{port}/parts.html?how={how}"], commands)], check)
        yield from part("<base href>, a sheet and images", "base", ["one", "image", "image2"], ["--ansi"])
        yield from part("<base href>, two sheets", "base2", ["two", "three"])
        yield from part("<base href>, a script", "script", ["script"], [], ["q"])
        yield from part("@import in a sheet", "import", ["outer1", "in1"])
        yield from part("a sheet added after a link that didn't load", "back", ["late"], [], ["1", "b", "2", "q"])

    failed = total = 0
    for name, runs, check in steps():
        total += 1
        t = time.time()
        outs, codes = [], []
        for a, commands in runs:
            code, out = run(binary, engine, a, commands)
            codes.append(code)
            outs.append(out)
        try:
            ok = all(c == 0 for c in codes) and check(outs)
        except Exception:
            ok = False
        failed += not ok
        print(f"{'pass' if ok else 'FAIL'}  {name}  ({time.time() - t:.1f}s)")
        if not ok and verbose:
            for o in outs:
                print(o)
    frames = os.path.join(tmp, "frames.txt")
    for host in ("127.0.0.1", "localhost"):
        run(binary, engine, ["--cookies", frames, f"http://{host}:{port}" + q("st=1; SameSite=Strict; Max-Age=3600",
            "lx=1; SameSite=Lax; Max-Age=3600", "df=1; Max-Age=3600", to="/show")])
    for name, site, html, click, want in in_frames(frames, port):
        total += 1
        t = time.time()
        SEEN.clear()
        # (The window writes its cookies back to the file it is given.)
        own = shutil.copy(frames, os.path.join(tmp, "window.txt"))
        window(own, f"{site}/doc/top?" + urllib.parse.urlencode({"html": html}), click, list(want))
        ok = all(set(SEEN.get(n, [])) == {v} for n, v in want.items())
        failed += not ok
        print(f"{'pass' if ok else 'FAIL'}  {name}  ({time.time() - t:.1f}s)")
        if not ok:
            print("      the server saw", {n: SEEN.get(n) for n in want}, "for", want)
    print(f"{total - failed}/{total} cookie tests passed")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
