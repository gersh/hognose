#!/usr/bin/env python3
"""End-to-end tests of images in `browse --dump --ansi`: a loopback server answers with pages and
images made here, and each case checks the cells `browse` draws: their size, and their colors read
back from the 24-bit SGR sequences.

Usage: run_image_page_tests.py [BINARY] [-v]
"""
import io, os, re, subprocess, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
BINARY = os.path.join(HERE, "..", "bazel-bin", "browse", "browse")


def png(im):
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def jpeg(im):
    b = io.BytesIO()
    im.save(b, "JPEG", quality=95)
    return b.getvalue()


def gif(im):
    b = io.BytesIO()
    im.save(b, "GIF")
    return b.getvalue()


def halves(w, h, top, bottom):
    im = Image.new("RGB", (w, h), top)
    im.paste(bottom, (0, h // 2, w, h))
    return im


FILES = {
    "/red.png": png(Image.new("RGB", (80, 32), (255, 0, 0))),
    "/blue.jpg": jpeg(Image.new("RGB", (64, 64), (0, 0, 255))),
    "/green.gif": gif(Image.new("RGB", (40, 40), (0, 255, 0))),
    "/split.png": png(halves(32, 32, (255, 255, 0), (0, 255, 255))),
    "/clear.png": png(Image.new("RGBA", (64, 32), (255, 0, 0, 0))),
    "/big.png": png(Image.new("RGB", (4000, 1000), (10, 20, 30))),
    "/tall.png": png(Image.new("RGB", (100, 4000), (200, 100, 50))),
    "/tiny.png": png(Image.new("RGB", (16, 16), (1, 2, 3))),
    "/bad.png": b"\x89PNG\r\n\x1a\nnot really",
}
# Five images of 4096 × 4096 (64 MiB of pixels each): a page keeps 256 MiB of pixels at most
# (loader::pictures::MAX_BYTES), so the fifth is kept empty: its box, two rows of cells each,
# stays blank.
for k in range(1, 6):
    FILES["/huge%d.png" % k] = png(Image.new("RGB", (4096, 4096), (40 * k, 0, 0)))

# More images than are fetched at a time (32), each of its own colour.
MANY = 70
for k in range(MANY):
    FILES["/many%d.png" % k] = png(Image.new("RGB", (80, 32), (3 * k, 255 - 3 * k, 90)))

PAGES = {
    "/solid": '<p>A <img src="red.png" alt="red"> B',
    "/jpeg": '<img src="blue.jpg">',
    "/gif": '<img src="green.gif">',
    "/split": '<img src="split.png">',
    "/clear": '<p>x<img src="clear.png" alt="clear">y',
    "/sized": '<img src="red.png" width="160">',
    "/height-only": '<img src="red.png" height="64">',
    "/big": '<img src="big.png">',
    "/tall": '<img src="tall.png">',
    "/tiny": '<p>An <img src="tiny.png" alt="icon"> icon.',
    "/small-attr": '<p>An <img src="red.png" width="16" height="16" alt="small"> icon.',
    "/bad": '<p><img src="bad.png" alt="broken">',
    "/missing": '<p><img src="nowhere.png" alt="missing">',
    "/linked": '<a href="/solid"><img src="red.png" alt=""></a>',
    "/hidden": '<p><img src="red.png" alt="hid" style="display:none">shown',
    "/relative": '<base href="/sub/"><img src="../red.png" alt="rel">',
    "/budget": "".join('<p><img src="huge%d.png" alt="huge%d" width="80" height="32">' % (k, k) for k in range(1, 6)),
    "/many": "".join('<p><img src="many%d.png" alt="many%d">' % (k, k) for k in range(MANY)),
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path in FILES:
            body, kind = FILES[path], "image/png"
        elif path in PAGES:
            body, kind = ("<!doctype html><title>t</title>" + PAGES[path]).encode(), "text/html"
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def cells(out):
    """The picture lines of `out`: each a list of (top, bottom) colors, None for none."""
    rows = []
    for line in out.split("\n"):
        if "\u2580" not in line and "\u2584" not in line:
            continue
        row = []
        fg = bg = None
        for tok in re.findall(r"\x1b\[[0-9;]*m|.", line):
            if tok.startswith("\x1b"):
                p = [int(v) for v in tok[2:-1].split(";") if v]
                fg = bg = None
                i = 0
                while i < len(p):
                    if p[i] in (38, 48) and i + 4 < len(p) and p[i + 1] == 2:
                        if p[i] == 38:
                            fg = tuple(p[i + 2:i + 5])
                        else:
                            bg = tuple(p[i + 2:i + 5])
                        i += 5
                    else:
                        i += 1
            elif tok == "\u2580":
                row.append((fg, bg))
            elif tok == "\u2584":
                row.append((None, fg))
            elif tok == " " and row:
                row.append((None, None))
        rows.append(row)
    return rows


def near(c, want, tol=6):
    return c is not None and all(abs(a - b) <= tol for a, b in zip(c, want))


def solid(rows, w, half_rows, color):
    """`rows` are `w` cells wide and `half_rows` half rows tall, all `color` (an odd last half
    row leaves the last line's lower halves empty)."""
    lines = (half_rows + 1) // 2
    if len(rows) != lines or any(len(r) != w for r in rows):
        return f"size {len(rows[0]) if rows else 0}x{len(rows)}, want {w}x{lines}"
    for y, r in enumerate(rows):
        for top, bottom in r:
            if not near(top, color):
                return f"cell {top}, want {color}"
            if (2 * y + 1 < half_rows and not near(bottom, color)) or (2 * y + 1 >= half_rows and bottom is not None):
                return f"lower cell {bottom}"
    return None


def many(rows):
    """Each of the `MANY` pictures is there, two lines of its own colour."""
    if len(rows) != 2 * MANY:
        return f"{len(rows)} lines of pictures, want {2 * MANY}"
    for k in range(MANY):
        bad = solid(rows[2 * k:2 * k + 2], 10, 4, (3 * k, 255 - 3 * k, 90))
        if bad:
            return f"picture {k}: {bad}"
    return None


def text(out):
    return re.sub(r"\x1b\[[0-9;]*m", "", out)


CASES = [
    # 80x32 pixels at 8 a column and 8 a half row: 10 columns, 4 half rows.
    ("/solid", lambda o: solid(cells(o), 10, 4, (255, 0, 0)) or (None if "A" in text(o) and "B" in text(o) and "[red]" not in text(o) else "text around")),
    ("/jpeg", lambda o: solid(cells(o), 8, 8, (0, 0, 255))),
    ("/gif", lambda o: solid(cells(o), 5, 5, (0, 255, 0))),
    # The upper 16 rows yellow, the lower cyan: a line of each.
    ("/split", lambda o: None if cells(o) == [[((255, 255, 0), (255, 255, 0))] * 4, [((0, 255, 255), (0, 255, 255))] * 4] else f"split {cells(o)}"),
    ("/clear", lambda o: None if cells(o) == [] and "[clear]" not in text(o) else f"clear {cells(o)} {text(o)!r}"),
    ("/sized", lambda o: solid(cells(o), 20, 8, (255, 0, 0))),
    ("/height-only", lambda o: solid(cells(o), 20, 8, (255, 0, 0))),
    # 4000x1000 is 500x125 cells; at 60 columns, 125 * 60 / 500 = 15 half rows: 8 lines.
    ("/big", lambda o: solid(cells(o), 60, 15, (10, 20, 30))),
    # 100x4000 is 13x500 cells; at most 40 lines: 80 half rows, 13 * 80 / 500 = 2 columns.
    ("/tall", lambda o: solid(cells(o), 2, 80, (200, 100, 50))),
    ("/tiny", lambda o: None if cells(o) == [] and "[icon]" in text(o) else "tiny drawn"),
    ("/small-attr", lambda o: None if cells(o) == [] and "[small]" in text(o) else "small drawn"),
    ("/bad", lambda o: None if cells(o) == [] and "[broken]" in text(o) else "bad drawn"),
    ("/missing", lambda o: None if cells(o) == [] and "[missing]" in text(o) else "missing drawn"),
    ("/linked", lambda o: solid(cells(o), 10, 4, (255, 0, 0))),
    ("/budget", lambda o: None if text(o).count("\u2580" * 10) == 8 else f"budget {text(o)!r}"),
    ("/many", lambda o: many(cells(o))),
    ("/hidden", lambda o: None if cells(o) == [] and "shown" in text(o) else "hidden drawn"),
    ("/relative", lambda o: solid(cells(o), 10, 4, (255, 0, 0))),
]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    binary = args[0] if args else BINARY
    verbose = "-v" in sys.argv
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    passed = 0
    for path, check in CASES:
        url = f"http://127.0.0.1:{port}{path}"
        p = subprocess.run([binary, "--dump", "--ansi", "--width", "60", url], capture_output=True, timeout=60)
        out = p.stdout.decode("utf-8", "replace")
        problem = check(out) if p.returncode == 0 else f"exit {p.returncode}"
        # Without --ansi, no picture is drawn.
        if problem is None:
            q = subprocess.run([binary, "--dump", "--width", "60", url], capture_output=True, timeout=60)
            if "\u2580" in q.stdout.decode("utf-8", "replace") or "\x1b" in q.stdout.decode("utf-8", "replace"):
                problem = "drawn without --ansi"
        if problem is None:
            passed += 1
            if verbose:
                print(f"ok    {path}")
        else:
            print(f"FAIL  {path}: {problem}")
            if verbose:
                print(out)
    server.shutdown()
    print(f"{passed}/{len(CASES)} image page tests passed")
    sys.exit(0 if passed == len(CASES) else 1)


if __name__ == "__main__":
    main()
