#!/usr/bin/env python3
"""Tests the `vnc` crate through `vncdump`, which plays an RFB server over a test pattern: every
protocol version and security type, pixel formats from 8 to 32 bits in both byte orders, the Raw,
CopyRect and ZRLE encodings, the client's events (echoed back), bytes arriving in chunks of every
size, and malformed input. The client is tests/rfb.py, written from RFC 6143; for ZRLE its zlib is
Python's. Usage: run_vnc_tests.py [--fuzz N]"""

import argparse
import os
import random
import struct
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
import rfb  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bazel-bin/vncdump/vncdump")
CHALLENGE = bytes(range(16))


def pattern(x, y, h):
    if y < h // 4:
        return 0x336699
    if x < 16:
        return 0xFFFFFF if (y // 3) % 2 == 0 else 0
    if x < 40:
        k = (x % 5 + y % 5) % 5
        return 0xCC0000 if k == 0 else 0x00CC00 if k == 1 else 0x202020
    r = ((x % 256) * 7 + (y % 256) * 3) % 256
    g = (x % 256) ^ (y % 256)
    b = ((x % 256) * (y % 256) // 16) % 256
    return (r << 16) | (g << 8) | b


def run(w, h, chunk, password, client):
    head = f"{w} {h} {chunk} {password.decode() if password else '-'}\n".encode()
    p = subprocess.run([BIN], input=head + client, capture_output=True, timeout=120)
    assert p.returncode == 0, p.stderr
    return p.stdout


def hello(version, password):
    """The client's handshake bytes."""
    minor = int(version[8:11])
    b = version
    if minor >= 7:
        b += bytes([2 if password else 1])
    if password:
        b += rfb.des_response(password, CHALLENGE)
    return b + b"\x01"


class Script:
    """Client messages, and what the server should answer, in order."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.out = b""
        self.expect = []   # ("update", incremental, rect, fmt) or ("cut", text)
        self.fmt = dict(rfb.NATIVE)
        self.encs = []

    def set_format(self, f):
        self.out += b"\x00\x00\x00\x00" + rfb.pack_format(f)
        self.fmt = dict(f)

    def set_encodings(self, encs):
        self.out += struct.pack(">BxH", 2, len(encs)) + b"".join(struct.pack(">i", e) for e in encs)
        self.encs = list(encs)

    def request(self, inc, x, y, w, h):
        self.out += struct.pack(">BBHHHH", 3, int(inc), x, y, w, h)
        self.expect.append(("update", inc, (x, y, w, h), dict(self.fmt), list(self.encs)))

    def key(self, down, sym):
        self.out += struct.pack(">BBxxI", 4, int(down), sym)
        self.expect.append(("cut", b"key %d %d" % (int(down), sym)))

    def pointer(self, b, x, y):
        self.out += struct.pack(">BBHH", 5, b, x, y)
        self.expect.append(("cut", b"pointer %d %d %d" % (b, x, y)))

    def resize(self, w, h, screens=1):
        """SetDesktopSize, with `screens` screens of 16 bytes each."""
        self.out += struct.pack(">BxHHBx", 251, w, h, screens) + b"".join(struct.pack(">IHHHHI", k, 0, 0, w, h, 0) for k in range(screens))
        self.expect.append(("cut", b"resize %d %d" % (w, h)))

    def cut(self, text, echo=True):
        self.out += struct.pack(">BxxxI", 6, len(text)) + text
        if echo:
            self.expect.append(("cut", b"cut " + text))


def check(version, password, script, chunk, label):
    """Runs a script and checks every answer; returns an error string or None."""
    w, h = script.w, script.h
    out = run(w, h, chunk, password, hello(version, password) + script.out)
    c = rfb.Client(rfb.buffer_reader(out), lambda b: None)
    try:
        c.handshake(password, version)
    except Exception as e:  # noqa: BLE001
        return f"{label}: handshake: {e!r}"
    if (c.width, c.height, c.name) != (w, h, b"vncdump") or c.fmt != rfb.NATIVE:
        return f"{label}: ServerInit {c.width}x{c.height} {c.name} {c.fmt}"
    model = [None] * (w * h)
    for n, e in enumerate(script.expect):
        try:
            if e[0] == "update":
                _, inc, (x, y, rw, rh), fmt, encs = e
                c.fmt = fmt
                kind, rects = c.message()
                if kind != "update":
                    return f"{label}: answer {n}: {kind}, not an update"
                copy = inc and rfb.COPY_RECT in encs
                want_enc = rfb.ZRLE if rfb.ZRLE in encs else rfb.RAW
                if len(rects) != (2 if copy else 1):
                    return f"{label}: answer {n}: {len(rects)} rectangles"
                if copy:
                    hw, hh = w // 2, h // 2
                    src = [model[j * w + i] for j in range(min(hh, h - hh)) for i in range(min(hw, w - hw))]
                    for j in range(min(hh, h - hh)):
                        for i in range(min(hw, w - hw)):
                            model[(hh + j) * w + hw + i] = src[j * min(hw, w - hw) + i]
                cx, cy = min(x, w), min(y, h)
                cw, ch = min(rw, w - cx), min(rh, h - cy)
                got = rects[-1]
                if got[:4] != (cx, cy, cw, ch):
                    return f"{label}: answer {n}: rectangle {got[:4]}, not {(cx, cy, cw, ch)}"
                if got[4] != (want_enc if cw and ch else rfb.RAW):
                    return f"{label}: answer {n}: encoding {got[4]}"
                for j in range(cy, cy + ch):
                    for i in range(cx, cx + cw):
                        model[j * w + i] = rfb.value(fmt, pattern(i, j, h))
                for k, v in enumerate(model):
                    if v is not None and c.fb[k] != v:
                        return f"{label}: answer {n}: pixel {k % w},{k // w} is {c.fb[k]:#x}, not {v:#x}"
            else:
                kind, text = c.message()
                if (kind, text) != e:
                    return f"{label}: answer {n}: {kind} {text[:40]!r}, not {e[1][:40]!r}"
        except Exception as ex:  # noqa: BLE001
            return f"{label}: answer {n}: {ex!r}"
    if c.read.left():
        return f"{label}: {c.read.left()} bytes left over"
    return None


FORMATS = {
    "native": rfb.NATIVE,
    "32 big-endian": dict(bpp=32, depth=24, big=True, rmax=255, gmax=255, bmax=255, rs=16, gs=8, bs=0),
    "32 bgr high": dict(bpp=32, depth=24, big=False, rmax=255, gmax=255, bmax=255, rs=8, gs=16, bs=24),
    "32 depth 32": dict(bpp=32, depth=32, big=True, rmax=255, gmax=255, bmax=255, rs=24, gs=16, bs=8),
    "32 10-bit": dict(bpp=32, depth=30, big=False, rmax=1023, gmax=1023, bmax=1023, rs=20, gs=10, bs=0),
    "16 565": dict(bpp=16, depth=16, big=False, rmax=31, gmax=63, bmax=31, rs=11, gs=5, bs=0),
    "16 565 big-endian": dict(bpp=16, depth=16, big=True, rmax=31, gmax=63, bmax=31, rs=11, gs=5, bs=0),
    "16 555": dict(bpp=16, depth=15, big=False, rmax=31, gmax=31, bmax=31, rs=10, gs=5, bs=0),
    "8 bgr233": dict(bpp=8, depth=8, big=False, rmax=7, gmax=7, bmax=3, rs=0, gs=3, bs=6),
}


def scripted(w, h, fmt, encs, seed):
    rng = random.Random(seed)
    s = Script(w, h)
    s.set_format(fmt)
    s.set_encodings(encs)
    s.request(False, 0, 0, w, h)
    for _ in range(6):
        r = rng.random()
        if r < 0.4:
            x, y = rng.randrange(w + 10), rng.randrange(h + 10)
            s.request(rng.random() < 0.5, x, y, rng.randrange(1, w + 80), rng.randrange(1, h + 80))
        elif r < 0.6:
            s.key(rng.random() < 0.5, rng.choice([0x61, 0xFF0D, 0xFF08, 0x10000E9, 0xFFFFFFFF]))
        elif r < 0.8:
            s.pointer(rng.randrange(256), rng.randrange(65536), rng.randrange(65536))
        elif r < 0.9:
            s.resize(rng.randrange(65536), rng.randrange(65536), rng.randrange(4))
        else:
            s.cut(bytes(rng.randrange(256) for _ in range(rng.randrange(40))))
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fuzz", type=int, default=300)
    args = ap.parse_args()
    fails, n = [], 0

    def t(err):
        nonlocal n
        n += 1
        if err:
            fails.append(err)

    # Handshakes: every version, with and without a password.
    for version in [b"RFB 003.003\n", b"RFB 003.007\n", b"RFB 003.008\n", b"RFB 003.889\n"]:
        for pw in [None, b"secret", b"longer than eight"]:
            s = Script(50, 30)
            s.request(False, 0, 0, 50, 30)
            t(check(version, pw, s, 1000, f"handshake {version[4:11]} {pw}"))
    # A wrong password is refused, with a reason in 3.8.
    for version in [b"RFB 003.003\n", b"RFB 003.008\n"]:
        out = run(20, 20, 64, b"right", version + (b"\x02" if version[10] == 56 else b"") + rfb.des_response(b"wrong", CHALLENGE) + b"\x01")
        c = rfb.Client(rfb.buffer_reader(out), lambda b: None)
        try:
            c.handshake(b"wrong", version)
            t(f"wrong password {version} accepted")
        except rfb.Refused as e:
            t(None if (e.args[0] == b"wrong password") == (version[10] == 56) else f"refusal reason {e.args}")
    # Asking for a security type not offered.
    out = run(20, 20, 64, None, b"RFB 003.008\n\x02")
    t(None if out == b"RFB 003.008\n\x01\x01\x00\x00\x00\x01\x00\x00\x00\x19security type not offered" else f"bad security type: {out!r}")
    # Not RFB at all, then a colour-map format, then an unknown message: the session closes.
    t(None if run(20, 20, 64, None, b"GET / HTTP/1.1\r\n\r\n") == b"RFB 003.008\n" else "non-RFB client")
    colormap = b"\x00\x00\x00\x00" + struct.pack(">BBBBHHHBBBxxx", 8, 8, 0, 0, 0, 0, 0, 0, 0, 0)
    out = run(20, 20, 64, None, hello(b"RFB 003.008\n", None) + colormap + struct.pack(">BBHHHH", 3, 0, 0, 0, 20, 20))
    t(None if out.endswith(b"vncdump") else "colour-map format not refused")
    out = run(20, 20, 64, None, hello(b"RFB 003.008\n", None) + b"\x09" + struct.pack(">BBHHHH", 3, 0, 0, 0, 20, 20))
    t(None if out.endswith(b"vncdump") else "unknown message not refused")

    # Formats × encodings × chunk sizes.
    for name, fmt in FORMATS.items():
        for encs in [[], [rfb.ZRLE], [rfb.ZRLE, rfb.COPY_RECT, rfb.RAW], [rfb.COPY_RECT]]:
            for chunk in [1, 7, 4096]:
                if chunk == 1 and name not in ("native", "16 565"):
                    continue
                s = scripted(150, 97, fmt, encs, hash((name, str(encs), chunk)) & 0xffff)
                t(check(b"RFB 003.008\n", None, s, chunk, f"{name} {encs} chunk {chunk}"))
    # A large screen in ZRLE (many tiles, stored blocks past 64 KiB).
    s = Script(700, 300)
    s.set_encodings([rfb.ZRLE])
    s.request(False, 0, 0, 700, 300)
    s.request(False, 13, 17, 333, 222)
    t(check(b"RFB 003.008\n", None, s, 65536, "large ZRLE"))
    # A long clipboard text is skipped, and the session goes on.
    s = Script(30, 30)
    s.cut(b"x" * 70000, echo=False)
    s.key(True, 0x41)
    s.cut(b"y" * 65536)
    s.request(False, 0, 0, 30, 30)
    for chunk in [1000, 100000]:
        t(check(b"RFB 003.008\n", None, s, chunk, f"long cut text, chunk {chunk}"))

    # Random scripts.
    rng = random.Random(7)
    for k in range(args.fuzz // 3):
        w, h = rng.randrange(1, 200), rng.randrange(1, 140)
        name = rng.choice(list(FORMATS))
        encs = rng.sample([rfb.ZRLE, rfb.COPY_RECT, rfb.RAW, rfb.DESKTOP_SIZE, 5, -239], rng.randrange(0, 4))
        s = scripted(w, h, FORMATS[name], encs, k)
        t(check(rng.choice([b"RFB 003.008\n", b"RFB 003.007\n", b"RFB 003.003\n"]), rng.choice([None, b"pw"]),
                s, rng.choice([1, 3, 64, 1 << 20]), f"random {k}: {w}x{h} {name} {encs}"))
    # Random bytes, after a good handshake and without one: the server must answer only with
    # well-formed messages (the parser below reads them all) and never crash.
    for k in range(args.fuzz):
        junk = bytes(rng.randrange(256) for _ in range(rng.randrange(1, 300)))
        if rng.random() < 0.5:
            junk = bytes([rng.choice([0, 2, 3, 4, 5, 6])]) + junk
        pre = hello(b"RFB 003.008\n", None) if k % 4 else b""
        out = run(40, 30, rng.choice([1, 5, 1000]), None, pre + junk)
        if pre:
            c = rfb.Client(rfb.buffer_reader(out), lambda b: None)
            try:
                c.handshake(None)
                while c.read.left():
                    c.message()
                t(None)
            except Exception as e:  # noqa: BLE001
                t(f"junk {k}: {e!r} on {junk[:24].hex()}")
        else:
            t(None if out.startswith(b"RFB 003.008\n") else f"junk {k} without handshake")

    for f in fails[:20]:
        print("FAIL", f)
    print(f"vnc: {n - len(fails)}/{n} passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
