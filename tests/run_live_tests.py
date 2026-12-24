#!/usr/bin/env python3
"""Tests of live pages (W5): scripted sessions of `browse --js --interactive --plain` against a
small site served on loopback. The pages' scripts run in the page engine while the pager runs:
clicks, typing, forms (GET and POST), fetch and XMLHttpRequest, timers, and navigation from
scripts. Then a page runs in a pseudo-terminal, to see a timer redraw the screen while the pager
waits for a command, and `localStorage` is checked to last between runs.

Usage: run_live_tests.py [BINARY] [ENGINE] [-v]
"""
import http.server, os, pty, re, select, subprocess, sys, threading, time, urllib.parse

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
    "/broken.html": b"""<title>Broken</title><p id=p>before<script>p.textContent = 'set'; undefinedFunction();</script>""",
}

class Handler(http.server.BaseHTTPRequestHandler):
    def reply(self, body, ctype="text/html"):
        self.send_response(200 if body is not None else 404)
        self.send_header("Content-Type", ctype)
        body = body if body is not None else b"<title>Not found</title><p>nothing here"
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path == "/echo":
            q = urllib.parse.parse_qsl(query, keep_blank_values=True)
            self.reply(b"<title>Echo GET</title><p>" + " ".join(f"{k}={v}" for k, v in q).encode())
        elif path == "/api/items":
            n = int(urllib.parse.parse_qs(query).get("n", ["0"])[0])
            self.reply(("[" + ",".join(f'"item {i}"' for i in range(1, n + 1)) + "]").encode(), "application/json")
        else:
            self.reply(SITE.get(path))
    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(n).decode()
        ctype = self.headers.get("Content-Type", "")
        if self.path == "/echo":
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

def session(binary, engine, port, start, commands, rows=24):
    env = dict(os.environ, LINES=str(rows), COLUMNS="80")
    t = time.time()
    p = subprocess.run([binary, "--js", "--engine", engine, "--interactive", "--plain", f"http://127.0.0.1:{port}{start}"],
                       input="".join(c + "\n" for c in commands).encode(), capture_output=True, env=env, timeout=120)
    return p.returncode, p.stdout.decode("utf-8", "replace"), time.time() - t

def cases():
    return [
        ("buttons are numbered, and a click runs the handler", "/counter.html", ["1", "1", "q"],
            lambda o: "Count: 0 [More][1] reset[2]" in o and "Count: 2" in screens(o)[2]),
        ("an element with a click listener is numbered", "/counter.html", ["1", "2", "q"],
            lambda o: "Count: 1" in screens(o)[1] and "Count: 0" in screens(o)[2]),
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
