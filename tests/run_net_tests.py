#!/usr/bin/env python3
"""End-to-end tests of `browse` over HTTP: a server on loopback answers each path with a raw,
hand-written response, and the test checks what `browse --width 60` prints and its exit status.
A second server keeps connections open, and counts them, for the tests of connection reuse.

Usage: run_net_tests.py [BINARY] [-v]
"""
import brotli, gzip, os, socket, subprocess, sys, threading, zlib

def chunked(*parts, trailer=b""):
    out = b""
    for p in parts:
        out += b"%x\r\n" % len(p) + p + b"\r\n"
    return out + b"0\r\n" + trailer + b"\r\n"

def resp(body, headers=b"Content-Type: text/html\r\n", status=b"200 OK"):
    return b"HTTP/1.1 " + status + b"\r\n" + headers + b"\r\n" + body

PORT = 0  # set once the server listens
ROUTES = {
    "/plain": resp(b"<p>Hello, world.", b"Content-Type: text/html\r\nContent-Length: 16\r\n"),
    "/chunked": resp(chunked(b"<p>One ", b"two ", b"three."), b"Content-Type: text/html\r\nTransfer-Encoding: chunked\r\n"),
    "/chunked-ext": resp(b"5;name=value\r\n<p>Ab\r\n3\r\ncd.\r\n0\r\nX-Trailer: 1\r\n\r\n", b"Transfer-Encoding: chunked\r\n"),
    "/chunked-upper": resp(b"A\r\n<p>0123456\r\n0\r\n\r\n", b"Transfer-Encoding: gzip, Chunked\r\n"),
    "/length-extra": resp(b"<p>Short.EXTRA BYTES", b"Content-Length: 9\r\n"),
    "/length-short": resp(b"<p>Cut", b"Content-Length: 100\r\n"),
    "/length-list": resp(b"<p>Same.", b"Content-Length: 8, 8\r\n"),
    "/length-conflict": resp(b"<p>Which?", b"Content-Length: 9\r\nContent-Length: 4\r\n"),
    "/length-bad": resp(b"<p>x", b"Content-Length: 4x\r\n"),
    "/no-length": resp(b"<p>Until close."),
    "/lf-only": b"HTTP/1.0 200 OK\nContent-Type: text/html\n\n<p>Bare LF.",
    "/folded": resp(b"<p>Folded.", b"Content-Type: text/html;\r\n  charset=utf-8\r\n"),
    "/continue": b"HTTP/1.1 100 Continue\r\n\r\nHTTP/1.1 103 Early Hints\r\nLink: </x>\r\n\r\n" + resp(b"<p>After interim."),
    "/redirect": resp(b"", b"Location: /plain\r\nContent-Length: 0\r\n", b"301 Moved"),
    "/redirect-rel": resp(b"", b"Location: plain\r\n", b"302 Found"),
    "/loop": resp(b"", b"Location: /loop\r\n", b"302 Found"),
    "/redirect-nolocation": resp(b"<p>No location.", b"", b"302 Found"),
    "/not-found": resp(b"<p>Gone.", b"", b"404 Not Found"),
    "/cp1252": resp(b"<p>caf\xe9 \x93quoted\x94 \x80"),
    "/latin1": resp(b"<p>na\xefve", b"Content-Type: text/html; charset=ISO-8859-1\r\n"),
    "/meta": resp(b"<meta charset=windows-1252><p>\xe0 la", b"Content-Type: text/html\r\n"),
    "/bad-utf8": resp(b"<p>a\xff\xc3b\xe2\x82", b"Content-Type: text/html; charset=utf-8\r\n"),
    "/bom": resp(b"\xef\xbb\xbf<p>BOM\xc3\xa9", b"Content-Type: text/html; charset=windows-1252\r\n"),
    "/text": resp(b"<b>not bold</b> & raw", b"Content-Type: text/plain\r\n"),
    "/image": resp(b"\x89PNG\r\n", b"Content-Type: image/png\r\n"),
    "/garbage": b"SSH-2.0-OpenSSH\r\n",
    "/empty": b"",
    "/headers-unended": b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n",
    "/chunk-bad": resp(b"zz\r\n<p>\r\n0\r\n\r\n", b"Transfer-Encoding: chunked\r\n"),
    "/chunk-cut": resp(b"10\r\n<p>Partial", b"Transfer-Encoding: chunked\r\n"),
    "/no-content": resp(b"<p>ignored", b"", b"204 No Content"),
    "/links": resp(b'<base href="/sub/dir/"><p><a href="a">A</a> <a href="../b?x#y">B</a> <a href="//other.example/c">C</a> <a href="mailto:me@example.com">D</a>'),
    "/css": resp(b'<link rel=stylesheet href="/style.css"><link rel="alternate stylesheet" href="/alt.css"><p class=u>Upper</p><p class=h>hidden</p>'),
    "/style.css": resp(b".u { text-transform: uppercase } .h { display: none }", b"Content-Type: text/css\r\n"),
    "/alt.css": resp(b".u { display: none }", b"Content-Type: text/css\r\n"),
    "/gzip": resp(gzip.compress(b"<p>Squeezed " + b"<!-- very -->" * 50 + b"small."), b"Content-Type: text/html\r\nContent-Encoding: gzip\r\n"),
    "/x-gzip": resp(gzip.compress(b"<p>Old name."), b"Content-Encoding: X-Gzip\r\n"),
    "/deflate": resp(zlib.compress(b"<p>Deflated."), b"Content-Encoding: deflate\r\n"),
    "/deflate-raw": resp(zlib.compress(b"<p>Raw deflate.")[2:-4], b"Content-Encoding: deflate\r\n"),
    "/gzip-chunked": resp(chunked(*[gzip.compress(b"<p>Chunks of gzip.")[i:i + 7] for i in range(0, 40, 7)]),
                          b"Content-Encoding: gzip\r\nTransfer-Encoding: chunked\r\n"),
    "/gzip-twice": resp(gzip.compress(zlib.compress(b"<p>Two codings.")), b"Content-Encoding: deflate, gzip\r\n"),
    "/identity": resp(b"<p>Plain.", b"Content-Encoding: identity\r\n"),
    "/gzip-bad": resp(gzip.compress(b"<p>x")[:-3] + b"zzz", b"Content-Encoding: gzip\r\n"),
    "/brotli": resp(brotli.compress(b"<p>Brotli " + b"<!-- squeezed -->" * 50 + b"body."), b"Content-Type: text/html\r\nContent-Encoding: br\r\n"),
    "/brotli-bad": resp(b"\x1b\x03\x00", b"Content-Encoding: br\r\n"),
    "/brotli-gzip": resp(gzip.compress(brotli.compress(b"<p>Brotli, then gzip.")), b"Content-Encoding: br, gzip\r\n"),
    "/brotli-chunked": resp(chunked(*[brotli.compress(b"<p>Chunks of brotli.")[i:i + 5] for i in range(0, 40, 5)]),
                            b"Content-Encoding: BR\r\nTransfer-Encoding: chunked\r\n"),
    "/gzip-empty": resp(b"", b"Content-Encoding: gzip\r\n", b"204 No Content"),
}

CASES = [
    ("/plain", 0, "Hello, world."),
    ("/chunked", 0, "One two three."),
    ("/chunked-ext", 0, "Abcd."),
    ("/chunked-upper", 0, "0123456"),
    ("/length-extra", 0, "Short."),
    ("/length-short", 0, "Cut"),
    ("/length-list", 0, "Same."),
    ("/length-conflict", 1, None),
    ("/length-bad", 1, None),
    ("/no-length", 0, "Until close."),
    ("/lf-only", 0, "Bare LF."),
    ("/folded", 0, "Folded."),
    ("/continue", 0, "After interim."),
    ("/redirect", 0, "Hello, world."),
    ("/redirect-rel", 0, "Hello, world."),
    ("/redirect-abs", 0, "One two three."),
    ("/loop", 1, None),
    ("/redirect-nolocation", 0, "No location."),
    ("/not-found", 0, "Gone."),
    ("/cp1252", 0, "café “quoted” €"),
    ("/latin1", 0, "naïve"),
    ("/meta", 0, "à la"),
    ("/bad-utf8", 0, "a\ufffd\ufffdb\ufffd"),
    ("/bom", 0, "BOMé"),
    ("/text", 0, "<b>not bold</b> & raw"),
    ("/image", 0, "(Not shown: image/png)"),
    ("/garbage", 1, None),
    ("/empty", 1, None),
    ("/headers-unended", 1, None),
    ("/chunk-bad", 1, None),
    ("/chunk-cut", 0, "Partial"),
    ("/no-content", 0, ""),
    ("/links", 0, "A[1] B[2] C[3] D[4]\n\nReferences\n\n   1. http://127.0.0.1:{port}/sub/dir/a\n   2. http://127.0.0.1:{port}/sub/b?x#y\n   3. http://other.example/c\n   4. mailto:me@example.com"),
    ("/css", 0, "UPPER"),
    ("/gzip", 0, "Squeezed small."),
    ("/x-gzip", 0, "Old name."),
    ("/deflate", 0, "Deflated."),
    ("/deflate-raw", 0, "Raw deflate."),
    ("/gzip-chunked", 0, "Chunks of gzip."),
    ("/gzip-twice", 0, "Two codings."),
    ("/identity", 0, "Plain."),
    ("/gzip-bad", 1, None),
    ("/brotli", 0, "Brotli body."),
    ("/brotli-bad", 1, None),
    ("/brotli-gzip", 0, "Brotli, then gzip."),
    ("/brotli-chunked", 0, "Chunks of brotli."),
    ("/gzip-empty", 0, ""),
]

def serve(listener):
    while True:
        conn, _ = listener.accept()
        threading.Thread(target=answer, args=(conn,), daemon=True).start()

def answer(conn):
    with conn:
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = conn.recv(4096)
            if not chunk:
                return
            data += chunk
        path = data.split(b" ")[1].decode()
        r = ROUTES.get(path, resp(b"<p>No route.", b"", b"404 Not Found"))
        conn.sendall(r)

KEEP_ROUTES = {
    "/page": resp(b'<link rel=stylesheet href="/s.css"><p class=u>kept', b"Content-Length: 50\r\n"),
    "/s.css": resp(b".u { text-transform: uppercase }", b"Content-Type: text/css\r\nContent-Length: 32\r\n"),
    "/hop": resp(b"", b"Location: /page\r\nContent-Length: 0\r\n", b"302 Found"),
    "/chunked-page": resp(chunked(b'<link rel=stylesheet href="/s.css">', b"<p class=u>chunks"), b"Transfer-Encoding: chunked\r\n"),
}

class Keep:
    """A server that answers any number of requests on a connection, and counts connections. With
    `drop`, it closes each connection after its first response, without saying so."""
    def __init__(self, drop=False):
        self.drop = drop
        self.connections = 0
        self.requests = 0
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(16)
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()
    def serve(self):
        while True:
            conn, _ = self.listener.accept()
            self.connections += 1
            threading.Thread(target=self.answer, args=(conn,), daemon=True).start()
    def answer(self, conn):
        with conn:
            data = b""
            while True:
                while b"\r\n\r\n" not in data:
                    chunk = conn.recv(4096)
                    if not chunk:
                        return
                    data += chunk
                head, data = data.split(b"\r\n\r\n", 1)
                self.requests += 1
                path = head.split(b" ")[1].decode()
                conn.sendall(KEEP_ROUTES.get(path, resp(b"<p>No route.", b"Content-Length: 12\r\n", b"404 Not Found")))
                if self.drop:
                    # Wait for the next request, then close without answering it, as a server
                    # does whose idle timeout ran out just as the request came.
                    if conn.recv(4096):
                        self.requests += 1
                    return

# (path, server option, output, connections, requests)
KEEP_CASES = [
    ("/page", False, "KEPT", 1, 2),
    ("/hop", False, "KEPT", 1, 3),
    ("/chunked-page", False, "CHUNKS", 1, 2),
    ("/page", True, "KEPT", 2, 3),
]

def keep_cases(binary, verbose):
    passed = 0
    for path, drop, want, connections, requests in KEEP_CASES:
        k = Keep(drop)
        try:
            p = subprocess.run([binary, "--width", "60", f"http://127.0.0.1:{k.port}{path}"], capture_output=True, timeout=10)
        except subprocess.TimeoutExpired:
            # Waiting for the server to close a connection it keeps open.
            print(f"FAIL keep-alive {path}: timed out")
            continue
        got = p.stdout.decode("utf-8", "replace").strip("\n")
        ok = p.returncode == 0 and got == want and k.connections == connections and k.requests == requests
        passed += ok
        if not ok or verbose:
            print(f"{'ok  ' if ok else 'FAIL'} keep-alive {path}{' (dropped)' if drop else ''}: "
                  f"{k.connections} connections (want {connections}), {k.requests} requests (want {requests})")
            if not ok:
                print(f"    got  {got!r}\n    want {want!r}\n    stderr {p.stderr.decode(errors='replace').strip()!r}")
    return passed

# The environment without proxy settings, so the cases above go direct whatever the machine's.
PROXY_VARS = ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "no_proxy", "NO_PROXY")
CLEAN = {k: v for k, v in os.environ.items() if k not in PROXY_VARS}

class Proxy:
    """A CONNECT proxy on loopback: it logs each tunnel's target and pipes the bytes, or answers
    every CONNECT with `refuse` (a status line) if that is set."""
    def __init__(self, refuse=None):
        self.refuse, self.log = refuse, []
        self.s = socket.socket()
        self.s.bind(("127.0.0.1", 0))
        self.s.listen(16)
        self.port = self.s.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()
    def serve(self):
        while True:
            c, _ = self.s.accept()
            threading.Thread(target=self.tunnel, args=(c,), daemon=True).start()
    def tunnel(self, c):
        head = b""
        while b"\r\n\r\n" not in head:
            b = c.recv(1)
            if not b:
                return
            head += b
        line = head.split(b"\r\n")[0].split()
        self.log.append(line[1].decode())
        if self.refuse or line[0] != b"CONNECT":
            c.sendall(b"HTTP/1.1 " + (self.refuse or b"405 No") + b"\r\nContent-Length: 0\r\n\r\n")
            c.close()
            return
        host, port = line[1].decode().rsplit(":", 1)
        u = socket.create_connection((host, int(port)))
        c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
        def pipe(a, b):
            try:
                while True:
                    d = a.recv(65536)
                    if not d:
                        break
                    b.sendall(d)
            except OSError:
                pass
            for x in (a, b):
                try:
                    x.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        threading.Thread(target=pipe, args=(c, u), daemon=True).start()
        pipe(u, c)

def proxy_cases(binary, verbose):
    """Through a proxy: `http_proxy` sends the request through a CONNECT tunnel; `no_proxy`
    (an exact host, a range, `*`) goes direct; a proxy's refusal is reported with its status;
    `https_proxy` alone leaves `http:` direct."""
    url = f"http://127.0.0.1:{PORT}/plain"
    good, bad = Proxy(), Proxy(refuse=b"403 Forbidden")
    cases = [
        ("through the proxy", {"http_proxy": f"http://127.0.0.1:{good.port}"}, good, [f"127.0.0.1:{PORT}"], 0, "Hello, world."),
        ("upper-case name, no scheme", {"HTTP_PROXY": f"127.0.0.1:{good.port}/"}, good, [f"127.0.0.1:{PORT}"], 0, "Hello, world."),
        ("no_proxy host", {"http_proxy": f"http://127.0.0.1:{good.port}", "no_proxy": "example.com, 127.0.0.1"}, good, [], 0, "Hello, world."),
        ("no_proxy range", {"http_proxy": f"http://127.0.0.1:{good.port}", "NO_PROXY": "10.0.0.0/8,127.0.0.0/8"}, good, [], 0, "Hello, world."),
        ("no_proxy star", {"http_proxy": f"http://127.0.0.1:{good.port}", "no_proxy": "*"}, good, [], 0, "Hello, world."),
        ("https_proxy only", {"https_proxy": f"http://127.0.0.1:{good.port}"}, good, [], 0, "Hello, world."),
        ("refused", {"http_proxy": f"http://127.0.0.1:{bad.port}"}, bad, [f"127.0.0.1:{PORT}"], 1, None),
    ]
    passed = 0
    for name, extra, proxy, tunnels, status, want in cases:
        proxy.log.clear()
        p = subprocess.run([binary, "--width", "60", url], capture_output=True, timeout=30, env={**CLEAN, **extra})
        got = p.stdout.decode("utf-8", "replace").strip("\n")
        err = p.stderr.decode("utf-8", "replace")
        ok = p.returncode == status and proxy.log == tunnels and (want is None or got == want)
        if status and "proxy refused the connection (403)" not in err:
            ok = False
        passed += ok
        if not ok or verbose:
            print(f"{'ok  ' if ok else 'FAIL'} proxy: {name}: exit {p.returncode}, tunnels {proxy.log}")
            if not ok:
                print(f"    got {got!r} stderr {err.strip()!r}")
    return passed, len(cases)

def main():
    global PORT
    args = [a for a in sys.argv[1:] if a != "-v"]
    verbose = "-v" in sys.argv
    binary = args[0] if args else "bazel-bin/browse/browse"
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(16)
    PORT = listener.getsockname()[1]
    # Routes whose headers need the port.
    ROUTES["/redirect-abs"] = resp(b"", b"Location: http://127.0.0.1:%d/chunked\r\n" % PORT, b"307 Temporary")
    threading.Thread(target=serve, args=(listener,), daemon=True).start()
    passed = 0
    for path, status, want in CASES:
        p = subprocess.run([binary, "--width", "60", f"http://127.0.0.1:{PORT}{path}"], capture_output=True, timeout=30, env=CLEAN)
        got = p.stdout.decode("utf-8", "replace").strip("\n")
        ok = p.returncode == status and (want is None or got == want.format(port=PORT))
        passed += ok
        if not ok or verbose:
            print(f"{'ok  ' if ok else 'FAIL'} {path}: exit {p.returncode} (want {status})")
            if not ok:
                print(f"    got  {got!r}\n    want {want!r}\n    stderr {p.stderr.decode(errors='replace').strip()!r}")
    passed += keep_cases(binary, verbose)
    got, more = proxy_cases(binary, verbose)
    passed += got
    total = len(CASES) + len(KEEP_CASES) + more
    print(f"{passed}/{total} network tests passed")
    sys.exit(0 if passed == total else 1)

main()
