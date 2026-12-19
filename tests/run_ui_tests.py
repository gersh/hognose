#!/usr/bin/env python3
"""Tests of the pager: scripted sessions of `browse --interactive --plain` against a small site
served on loopback, at LINES=8 COLUMNS=60 (7 page lines a screen). Each case gives the commands
and what the screens must show; the last check runs it in a pseudo-terminal.

Usage: run_ui_tests.py [BINARY] [-v]
"""
import http.server, os, pty, re, select, struct, subprocess, sys, threading, time

SITE = {
    "/index.html": b"<title>Home</title><h1>Home</h1><p>Go to <a href='a.html'>A</a>, <a href='b.html#x'>B</a>"
                   b" or <a href='#end'>end</a><a href='e.html'> </a><a href='e.html'><img alt=''></a>."
                   b" <a href='#nowhere'>nowhere</a>.<p>" + b" ".join(b"filler%d" % i for i in range(120)) +
                   b"<p id=end>The END marker.",
    "/a.html": b"<title>Page A</title><p>This is A. <a href='/b.html'>to B</a> <a href='missing.html'>broken</a>"
               b" <a href='http://127.0.0.1:1/'>refused</a>",
    "/b.html": b"<title>Page B</title><p>This is B.<p>" + b" ".join(b"bfill%d" % i for i in range(80)) +
              b"<h2 id=x>Section X</h2><p>" + b" ".join(b"after%d" % i for i in range(80)),
    "/ctl.html": b"<title>Bad\x1b]0;x\x07 title</title><p>text\x1b[31m red?",
}

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = SITE.get(self.path.split("?")[0])
        self.send_response(200 if body is not None else 404)
        self.send_header("Content-Type", "text/html")
        body = body if body is not None else b"<title>Not found</title><p>nothing here"
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass

def statuses(out):
    return re.findall(r"^-- (.*?) -- (\S+) -- \? help >", out, re.M)

def session(binary, port, commands, start="/index.html"):
    env = dict(os.environ, LINES="8", COLUMNS="60")
    env.pop("HOGNOSE_HELPER", None)
    p = subprocess.run([binary, "--interactive", "--plain", f"http://127.0.0.1:{port}{start}"],
                       input="".join(c + "\n" for c in commands).encode(), capture_output=True, env=env, timeout=60)
    return p.returncode, p.stdout.decode("utf-8", "replace")

def cases(port):
    u = f"http://127.0.0.1:{port}"
    return [
        ("first screen and title", ["q"], lambda o: statuses(o)[0][0] == "Home" and "Go to A[1], B[2] or end[3] . nowhere[4]." in o),
        ("empty links get no number", ["l", "q"], lambda o: f"   4. {u}/index.html#nowhere" in o and "e.html" not in o),
        ("Enter pages down, to the end", [""] * 12 + ["q"], lambda o: "The END marker." in o and statuses(o)[-1][1] == "end"
            and any("end of page" in s[0] for s in statuses(o))),
        ("b at the top says so", ["b", "q"], lambda o: "(top of page)" in statuses(o)[1][0]),
        ("e then t", ["e", "t", "q"], lambda o: statuses(o)[1][1] == "end" and statuses(o)[2][1] != "end" and "Home" in o.split("-- Home")[-2]),
        ("follow a link, back, forward", ["1", "u", "f", "q"],
            lambda o: [s[0] for s in statuses(o)] == ["Home", "Page A", "Home", "Page A"]),
        ("a fragment link opens its page at the fragment", ["2", "q"],
            lambda o: statuses(o)[1][0] == "Page B" and o.split("#x ...\n")[1].startswith("Section X")),
        ("a same-page fragment jumps without loading", ["3", "q"],
            lambda o: statuses(o)[1][0] == "Home" and "The END marker." in o.split("-- Home")[1] and "loading" not in o),
        ("back after a same-page jump returns to the top", ["3", "u", "q"],
            lambda o: statuses(o)[2][1] == statuses(o)[0][1] and "Go to A" in o.split("-- Home")[2]),
        ("a missing fragment shows the top and says so", ["4", "q"], lambda o: "no such #fragment" in statuses(o)[1][0]),
        ("a fragment in the first URL", [], lambda o: o.lstrip().startswith("Section X"), "/b.html#x"),
        ("following drops the forward history", ["1", "u", "2", "f", "q"],
            lambda o: [s[0] for s in statuses(o)][-1] == "(no later page)"),
        ("no link 0 or 99", ["0", "99", "q"], lambda o: "(no link 0)" in o and "(no link 99)" in o),
        ("u on the first page", ["u", "q"], lambda o: "(no earlier page)" in o),
        ("a 404 is shown with its status", ["1", "2", "q"], lambda o: statuses(o)[2][0] == "[status 404] Not found"),
        ("a refused connection keeps the page", ["1", "3", "q"],
            lambda o: "could not load: could not connect" in statuses(o)[2][0] and "This is A." in o.split("could not load")[0][-400:]),
        ("g with a relative URL", ["g b.html", "q"], lambda o: statuses(o)[1][0] == "Page B"),
        ("g with a path", ["g /a.html", "q"], lambda o: statuses(o)[1][0] == "Page A"),
        ("g with a full URL", [f"g {u}/b.html", "q"], lambda o: statuses(o)[1][0] == "Page B"),
        ("g alone", ["g", "q"], lambda o: "g needs a URL" in o),
        ("find, find again, not found", ["/filler100", "n", "/nothing-like-this", "q"],
            lambda o: "filler100" in o.split("-- Home")[1] and "not found" in statuses(o)[2][0] and "not found" in statuses(o)[3][0]),
        ("find ignores case", ["/end MARKER", "q"], lambda o: "The END marker." in o.split("-- Home")[1]),
        ("n with nothing to find", ["n", "q"], lambda o: "nothing to find yet" in o),
        ("l jumps to the links", ["l", "q"], lambda o: f"   1. {u}/a.html" in o.split("-- Home")[1]),
        ("= shows the URL", ["=", "q"], lambda o: statuses(o)[1][0] == f"{u}/index.html"),
        ("r reloads in place", ["", "r", "q"], lambda o: statuses(o)[2][0] == "Home" and statuses(o)[2][1] == statuses(o)[1][1]),
        ("? shows the help, Enter returns", ["?", "", "q"], lambda o: "Commands (type one, then Enter):" in o and statuses(o)[-1][0] == "Home"),
        ("an unknown command", ["xyzzy", "q"], lambda o: "unknown command" in o),
        ("the end of input quits", ["1"], lambda o: statuses(o)[-1][0] == "Page A"),
        ("a first page that fails is an error page", [], lambda o: "Could not load" in o and "could not connect" in o, "BAD"),
        ("control characters never reach the terminal", ["q"],
            lambda o: "\x1b" not in o and "\x07" not in o and statuses(o)[0][0].startswith("Bad"), "/ctl.html"),
    ]

def pty_check(binary, port):
    """Runs the pager in a pseudo-terminal of 10 by 50: it must clear, fit, and quit."""
    pid, fd = pty.fork()
    if pid == 0:
        env = dict(os.environ)
        env.pop("HOGNOSE_HELPER", None)
        os.execve(binary, [binary, f"http://127.0.0.1:{port}/index.html"], env)
    import fcntl, termios
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 10, 50, 0, 0))
    def drain(t=1.5):
        out, end = b"", time.time() + t
        while time.time() < end:
            r, _, _ = select.select([fd], [], [], 0.1)
            if r:
                try:
                    out += os.read(fd, 65536)
                except OSError:
                    break
        return out
    first = drain()
    os.write(fd, b"q\n")
    drain(0.5)
    _, status = os.waitpid(pid, 0)
    text = re.sub(rb"\x1b\[[0-9;]*[mHJ]", b"", first).decode("utf-8", "replace")
    rows = text.split("\r\n")
    escapes = set(re.findall(rb"\x1b\[[0-9;]*[A-Za-z]", first))
    allowed = {b"\x1b[H", b"\x1b[2J", b"\x1b[0m", b"\x1b[0;1m", b"\x1b[0;4m", b"\x1b[0;4;36m"}
    return (first.startswith(b"\x1b[H\x1b[2J") and len(rows) == 10 and all(len(r) <= 50 for r in rows)
            and escapes <= allowed and os.WEXITSTATUS(status) == 0)

def main():
    args = [a for a in sys.argv[1:] if a != "-v"]
    verbose = "-v" in sys.argv
    binary = os.path.abspath(args[0] if args else "bazel-bin/browse/browse")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    passed = total = 0
    for case in cases(port):
        name, commands, check = case[:3]
        start = case[3] if len(case) > 3 else "/index.html"
        if start == "BAD":
            env = dict(os.environ, LINES="8", COLUMNS="60")
            p = subprocess.run([binary, "--interactive", "--plain", "http://127.0.0.1:1/"], input=b"q\n",
                               capture_output=True, env=env, timeout=60)
            code, out = p.returncode, p.stdout.decode("utf-8", "replace")
        else:
            code, out = session(binary, port, commands, start)
        try:
            ok = code == 0 and bool(check(out))
        except Exception as e:  # an index past the statuses, say
            ok = False
        total += 1
        passed += ok
        if not ok or verbose:
            print(f"{'ok  ' if ok else 'FAIL'} {name}")
            if not ok:
                print("    statuses:", statuses(out))
    ok = pty_check(binary, port)
    total += 1
    passed += ok
    if not ok or verbose:
        print(f"{'ok  ' if ok else 'FAIL'} in a pseudo-terminal: clears, fits 10 x 50, only its own escapes, quits")
    print(f"{passed}/{total} pager tests passed")
    sys.exit(0 if passed == total else 1)

main()
