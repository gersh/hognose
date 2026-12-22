#!/usr/bin/env python3
"""Tests of the HTTP cache (`cache`, used by `net`), against a loopback server.

  python3 tests/run_cache_tests.py [BINARY] [-v]

Each case runs a pager session that visits pages with `g`. The server logs every request with its
`If-None-Match` and `If-Modified-Since`, and each 200 body says how many it has sent for that path
(`v1`, `v2`...). A case checks which requests went out, with which validators, and which version
each visit showed: a stored one, or a new one.
"""
import http.server, os, re, subprocess, sys, threading

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LONG_AGO = "Mon, 01 Jan 2024 00:00:00 GMT"
PAST = "Thu, 01 Jan 2015 00:00:00 GMT"
FUTURE = "Fri, 01 Jan 2100 00:00:00 GMT"

# path → (status, headers for a 200, what to do with a conditional request)
#   on_conditional: None (answer 200 as usual), or the headers of a 304 to send instead
ROUTES = {
    "/max-age": (200, [("Cache-Control", "max-age=60")], None),
    "/no-store": (200, [("Cache-Control", "no-store, max-age=60")], None),
    "/etag": (200, [("Cache-Control", "no-cache"), ("ETag", '"e1"')], []),
    "/etag-fresh-after": (200, [("Cache-Control", "no-cache"), ("ETag", '"e1"')], [("Cache-Control", "max-age=60")]),
    "/modified": (200, [("Cache-Control", "max-age=0"), ("Last-Modified", LONG_AGO)], []),
    "/etag-changed": (200, [("Cache-Control", "no-cache"), ("ETag", '"e1"')], None),
    "/expired": (200, [("Expires", PAST)], None),
    "/expires": (200, [("Expires", FUTURE)], None),
    "/heuristic": (200, [("Last-Modified", LONG_AGO)], None),
    "/plain": (200, [], None),
    "/vary-cookie": (200, [("Cache-Control", "max-age=60"), ("Vary", "Cookie")], None),
    "/vary-encoding": (200, [("Cache-Control", "max-age=60"), ("Vary", "Accept-Encoding")], None),
    "/missing": (404, [("Cache-Control", "max-age=60")], None),
    "/error": (500, [("Cache-Control", "max-age=60")], None),
    "/aged": (200, [("Cache-Control", "max-age=60"), ("Age", "100")], None),
    "/bad-max-age": (200, [("Cache-Control", "max-age=soon")], None),
    "/pragma": (200, [("Pragma", "no-cache"), ("ETag", '"p"')], []),
    "/moved": (301, [("Cache-Control", "max-age=60"), ("Location", "/target")], None),
    "/target": (200, [("Cache-Control", "no-store")], None),
    "/other": (200, [("Cache-Control", "no-store")], None),
}


class Server:
    def __init__(self):
        self.log = []
        self.sent = {}
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                path = self.path.split("?")[0]
                inm, ims = self.headers.get("If-None-Match"), self.headers.get("If-Modified-Since")
                outer.log.append((path, inm, ims))
                status, headers, on_conditional = ROUTES.get(path, (404, [], None))
                if (inm or ims) and on_conditional is not None:
                    self.send_response(304)
                    for k, v in on_conditional:
                        self.send_header(k, v)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                n = outer.sent.get(path, 0) + 1
                outer.sent[path] = n
                body = f"<title>{path[1:]}</title><p>{path[1:]} v{n}".encode()
                self.send_response(status)
                self.send_header("Content-Type", "text/html")
                for k, v in headers:
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.http.server_port
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


def visit_twice(path, via="/other"):
    return [f"g {path}", f"g {via}", f"g {path}"]


def requests(log, path):
    return [(i, m) for p, i, m in log if p == path]


# (name, commands, check(log, versions shown in order))
CASES = [
    ("max-age: the revisit is stored", visit_twice("/max-age"),
        lambda log, shown: len(requests(log, "/max-age")) == 1 and shown == ["max-age v1", "other v2", "max-age v1"]),
    ("no-store is never stored", visit_twice("/no-store"),
        lambda log, shown: len(requests(log, "/no-store")) == 2 and shown[2] == "no-store v2"),
    ("no-cache with an ETag revalidates, and a 304 shows the stored page", visit_twice("/etag"),
        lambda log, shown: requests(log, "/etag") == [(None, None), ('"e1"', None)] and shown[2] == "etag v1"),
    ("a 304's headers make the entry fresh again", visit_twice("/etag-fresh-after") + ["g /other", "g /etag-fresh-after"],
        lambda log, shown: len(requests(log, "/etag-fresh-after")) == 2 and shown[4] == "etag-fresh-after v1"),
    ("max-age=0 with Last-Modified revalidates with If-Modified-Since", visit_twice("/modified"),
        lambda log, shown: requests(log, "/modified") == [(None, None), (None, LONG_AGO)] and shown[2] == "modified v1"),
    ("a 200 answer to revalidation replaces the entry", visit_twice("/etag-changed"),
        lambda log, shown: requests(log, "/etag-changed")[1] == ('"e1"', None) and shown[2] == "etag-changed v2"),
    ("Expires in the past, no validator: not stored", visit_twice("/expired"),
        lambda log, shown: len(requests(log, "/expired")) == 2 and shown[2] == "expired v2"),
    ("Expires in the future: stored", visit_twice("/expires"),
        lambda log, shown: len(requests(log, "/expires")) == 1 and shown[2] == "expires v1"),
    ("Last-Modified alone: fresh for a tenth of its age", visit_twice("/heuristic"),
        lambda log, shown: len(requests(log, "/heuristic")) == 1),
    ("nothing to go by: not stored", visit_twice("/plain"),
        lambda log, shown: len(requests(log, "/plain")) == 2),
    ("Vary: Cookie is not stored", visit_twice("/vary-cookie"),
        lambda log, shown: len(requests(log, "/vary-cookie")) == 2),
    ("Vary: Accept-Encoding is stored", visit_twice("/vary-encoding"),
        lambda log, shown: len(requests(log, "/vary-encoding")) == 1),
    ("a 404 with max-age is stored", visit_twice("/missing"),
        lambda log, shown: len(requests(log, "/missing")) == 1),
    ("a 500 is not stored", visit_twice("/error"),
        lambda log, shown: len(requests(log, "/error")) == 2),
    ("Age past max-age: already stale", visit_twice("/aged"),
        lambda log, shown: len(requests(log, "/aged")) == 2),
    ("a malformed max-age is stale", visit_twice("/bad-max-age"),
        lambda log, shown: len(requests(log, "/bad-max-age")) == 2),
    ("Pragma: no-cache revalidates", visit_twice("/pragma"),
        lambda log, shown: requests(log, "/pragma") == [(None, None), ('"p"', None)] and shown[2] == "pragma v1"),
    ("a stored redirect is followed without asking", visit_twice("/moved"),
        lambda log, shown: len(requests(log, "/moved")) == 1 and len(requests(log, "/target")) == 2 and shown[2] == "target v2"),
    ("the fragment is not part of the key", ["g /max-age#top", "g /other", "g /max-age"],
        lambda log, shown: len(requests(log, "/max-age")) == 1),
]


def main():
    args = [a for a in sys.argv[1:] if a != "-v"]
    verbose = "-v" in sys.argv
    binary = args[0] if args else os.path.join(ROOT, "bazel-bin", "browse", "browse")
    passed = 0
    for name, commands, check in CASES:
        s = Server()
        base = f"http://127.0.0.1:{s.port}"
        env = dict(os.environ, LINES="24", COLUMNS="80")
        p = subprocess.run([binary, "--interactive", "--plain", f"{base}/other"],
                           input="".join(c + "\n" for c in commands + ["q"]).encode(),
                           capture_output=True, env=env, timeout=60)
        out = p.stdout.decode("utf-8", "replace")
        # The versions on the screens after each command (the first screen is the start page).
        shown = re.findall(r"^([a-z-]+ v\d+)", out, re.M)[1:]
        s.log[:] = s.log[1:]  # the start page's request
        try:
            ok = p.returncode == 0 and check(s.log, shown)
        except IndexError:
            ok = False
        passed += ok
        if not ok or verbose:
            print(f"{'ok  ' if ok else 'FAIL'} {name}")
            if not ok:
                print(f"    requests {s.log}\n    shown {shown}\n    stderr {p.stderr.decode(errors='replace').strip()[:300]!r}")
        s.http.shutdown()
    print(f"{passed}/{len(CASES)} cache tests passed")
    sys.exit(0 if passed == len(CASES) else 1)


main()
