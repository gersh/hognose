#!/usr/bin/env python3
"""End-to-end tests of `browse` over HTTP: a server on loopback answers each path with a raw,
hand-written response, and the test checks what `browse --width 60` prints and its exit status.

Usage: run_net_tests.py [BINARY] [-v]
"""
import socket, subprocess, sys, threading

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
        p = subprocess.run([binary, "--width", "60", f"http://127.0.0.1:{PORT}{path}"], capture_output=True, timeout=30)
        got = p.stdout.decode("utf-8", "replace").strip("\n")
        ok = p.returncode == status and (want is None or got == want.format(port=PORT))
        passed += ok
        if not ok or verbose:
            print(f"{'ok  ' if ok else 'FAIL'} {path}: exit {p.returncode} (want {status})")
            if not ok:
                print(f"    got  {got!r}\n    want {want!r}\n    stderr {p.stderr.decode(errors='replace').strip()!r}")
    print(f"{passed}/{len(CASES)} network tests passed")
    sys.exit(0 if passed == len(CASES) else 1)

main()
