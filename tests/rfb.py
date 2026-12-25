"""A small RFB (VNC) client, written from RFC 6143, for testing Hognose's server: the handshake
(3.3, 3.7 and 3.8, with no security or VNC Authentication), the client's messages, and the Raw,
CopyRect, ZRLE and DesktopSize encodings. Pixels are kept as values in the client's own format.

`Client(read, write)` works over any pair of functions: `read(n)` returns exactly n bytes (or
raises EOFError), `write(b)` sends. `socket_client(host, port)` makes one over TCP.
"""

import socket
import struct
import warnings
import zlib

RAW, COPY_RECT, ZRLE, DESKTOP_SIZE = 0, 1, 16, -223
EXTENDED_DESKTOP_SIZE = -308

NATIVE = dict(bpp=32, depth=24, big=False, rmax=255, gmax=255, bmax=255, rs=16, gs=8, bs=0)


def des_response(password, challenge):
    """VNC Authentication's answer: the challenge DES-encrypted under the bit-reversed password."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from cryptography.hazmat.decrepit.ciphers.algorithms import TripleDES
        from cryptography.hazmat.primitives.ciphers import Cipher, modes
        key = bytes(int(f"{b:08b}"[::-1], 2) for b in (password + bytes(8))[:8])
        e = Cipher(TripleDES(key), modes.ECB()).encryptor()
        return e.update(challenge) + e.finalize()


def value(fmt, rgb):
    """The pixel value of 0xRRGGBB in a format, as the server computes it."""
    def ch(c, m, s):
        v = (c * m + 127) // 255
        return v << s if s < 64 else 0
    v = ch((rgb >> 16) & 255, fmt["rmax"], fmt["rs"]) | ch((rgb >> 8) & 255, fmt["gmax"], fmt["gs"]) \
        | ch(rgb & 255, fmt["bmax"], fmt["bs"])
    return v & ((1 << fmt["bpp"]) - 1)


def to_rgb(fmt, v):
    """A pixel value back to 0xRRGGBB (exact when each max is 255)."""
    def ch(m, s):
        c = (v >> s) & m if m else 0
        return (c * 255 + m // 2) // m if m else 0
    return (ch(fmt["rmax"], fmt["rs"]) << 16) | (ch(fmt["gmax"], fmt["gs"]) << 8) | ch(fmt["bmax"], fmt["bs"])


def pack_format(f):
    return struct.pack(">BBBBHHHBBBxxx", f["bpp"], f["depth"], int(f["big"]), 1,
                       f["rmax"], f["gmax"], f["bmax"], f["rs"], f["gs"], f["bs"])


def unpack_format(b):
    bpp, depth, big, tc, rmax, gmax, bmax, rs, gs, bs = struct.unpack(">BBBBHHHBBBxxx", b)
    return dict(bpp=bpp, depth=depth, big=bool(big), rmax=rmax, gmax=gmax, bmax=bmax, rs=rs, gs=gs, bs=bs)


class Refused(Exception):
    pass


class Client:
    def __init__(self, read, write):
        self.read, self.write = read, write
        self.fmt = None
        self.width = self.height = 0
        self.name = b""
        self.fb = []
        self.z = zlib.decompressobj()
        self.cuts, self.bells, self.updates, self.sizes = [], 0, 0, []

    # The handshake.
    def handshake(self, password=None, version=b"RFB 003.008\n", shared=1):
        server = self.read(12)
        assert server.startswith(b"RFB "), server
        self.write(version)
        minor = int(version[8:11])
        if minor < 7:
            (kind,) = struct.unpack(">I", self.read(4))
            if kind == 0:
                raise Refused(self.read(struct.unpack(">I", self.read(4))[0]))
        else:
            n = self.read(1)[0]
            if n == 0:
                raise Refused(self.read(struct.unpack(">I", self.read(4))[0]))
            types = list(self.read(n))
            kind = 2 if 2 in types else types[0]
            self.write(bytes([kind]))
        self.security = kind
        if kind == 2:
            challenge = self.read(16)
            self.write(des_response(password or b"", challenge))
        if kind == 2 or minor >= 8:
            (result,) = struct.unpack(">I", self.read(4))
            if result != 0:
                reason = self.read(struct.unpack(">I", self.read(4))[0]) if minor >= 8 else b""
                raise Refused(reason)
        self.write(bytes([shared]))
        self.width, self.height = struct.unpack(">HH", self.read(4))
        self.fmt = unpack_format(self.read(16))
        self.name = self.read(struct.unpack(">I", self.read(4))[0])
        self.fb = [0] * (self.width * self.height)

    # Messages to the server.
    def set_format(self, fmt):
        self.write(b"\x00\x00\x00\x00" + pack_format(fmt))
        self.fmt = dict(fmt)

    def set_desktop_size(self, w, h):
        """SetDesktopSize: asks for a framebuffer w × h, one screen."""
        self.write(struct.pack(">BxHHBx", 251, w, h, 1) + struct.pack(">IHHHHI", 0, 0, 0, w, h, 0))

    def set_encodings(self, encs):
        self.write(struct.pack(">BxH", 2, len(encs)) + b"".join(struct.pack(">i", e) for e in encs))

    def request(self, incremental=False, x=0, y=0, w=None, h=None):
        w = self.width if w is None else w
        h = self.height if h is None else h
        self.write(struct.pack(">BBHHHH", 3, int(incremental), x, y, w, h))

    def key(self, sym, down=True):
        self.write(struct.pack(">BBxxI", 4, int(down), sym))

    def tap(self, sym):
        self.key(sym, True)
        self.key(sym, False)

    def pointer(self, x, y, buttons=0):
        self.write(struct.pack(">BBHH", 5, buttons, x, y))

    def click(self, x, y):
        self.pointer(x, y, 1)
        self.pointer(x, y, 0)

    def cut(self, text):
        self.write(struct.pack(">BxxxI", 6, len(text)) + text)

    # Messages from the server.
    def message(self):
        """Reads one server message: returns ('update', rects), ('bell',) or ('cut', text)."""
        kind = self.read(1)[0]
        if kind == 0:
            self.read(1)
            (n,) = struct.unpack(">H", self.read(2))
            rects = [self.rect() for _ in range(n)]
            self.updates += 1
            return ("update", rects)
        if kind == 2:
            self.bells += 1
            return ("bell",)
        if kind == 3:
            self.read(3)
            text = self.read(struct.unpack(">I", self.read(4))[0])
            self.cuts.append(text)
            return ("cut", text)
        raise ValueError(f"unknown server message {kind}")

    def bytes_per_pixel(self):
        return self.fmt["bpp"] // 8

    def pixel(self, b):
        return int.from_bytes(b, "big" if self.fmt["big"] else "little")

    def cpixel_size(self):
        f = self.fmt
        if f["bpp"] == 32 and f["depth"] <= 24:
            m = value(f, 0xFFFFFF)
            if m < (1 << 24):
                return 3, "low"
            if m & 0xFF == 0:
                return 3, "high"
        return self.bytes_per_pixel(), None

    def cpixel(self, data, i):
        n, which = self.cpixel_size()
        b = data[i:i + n]
        if len(b) < n:
            raise ValueError("cut short")
        v = int.from_bytes(b, "big" if self.fmt["big"] else "little")
        if which == "high":
            v <<= 8
        return v, i + n

    def put(self, x, y, v):
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise ValueError(f"pixel outside the framebuffer: {x},{y}")
        self.fb[y * self.width + x] = v

    def rect(self):
        x, y, w, h, enc = struct.unpack(">HHHHi", self.read(12))
        if enc == DESKTOP_SIZE:
            self.width, self.height = w, h
            self.fb = [0] * (w * h)
            return (x, y, w, h, enc)
        if enc == EXTENDED_DESKTOP_SIZE:
            # x is the reason, y the status; then the screens.
            n = self.read(4)[0]
            screens = [struct.unpack(">IHHHHI", self.read(16)) for _ in range(n)]
            if y == 0:
                self.width, self.height = w, h
                self.fb = [0] * (w * h)
            self.sizes.append((x, y, w, h, screens))
            return (x, y, w, h, enc)
        if x + w > self.width or y + h > self.height:
            raise ValueError(f"rectangle outside the framebuffer: {(x, y, w, h)}")
        if enc == RAW:
            bpp = self.bytes_per_pixel()
            data = self.read(w * h * bpp)
            for j in range(h):
                for i in range(w):
                    k = (j * w + i) * bpp
                    self.put(x + i, y + j, self.pixel(data[k:k + bpp]))
        elif enc == COPY_RECT:
            sx, sy = struct.unpack(">HH", self.read(4))
            if sx + w > self.width or sy + h > self.height:
                raise ValueError("copy source outside the framebuffer")
            src = [self.fb[(sy + j) * self.width + sx + i] for j in range(h) for i in range(w)]
            for j in range(h):
                for i in range(w):
                    self.put(x + i, y + j, src[j * w + i])
        elif enc == ZRLE:
            (n,) = struct.unpack(">I", self.read(4))
            data = self.z.decompress(self.read(n))
            self.zrle(data, x, y, w, h)
        else:
            raise ValueError(f"unexpected encoding {enc}")
        return (x, y, w, h, enc)

    def zrle(self, data, x0, y0, w, h):
        i = 0
        for ty in range(0, h, 64):
            th = min(64, h - ty)
            for tx in range(0, w, 64):
                tw = min(64, w - tx)
                sub = data[i]
                i += 1
                px = []
                if sub == 0:
                    for _ in range(tw * th):
                        v, i = self.cpixel(data, i)
                        px.append(v)
                elif sub == 1:
                    v, i = self.cpixel(data, i)
                    px = [v] * (tw * th)
                elif 2 <= sub <= 16:
                    pal = []
                    for _ in range(sub):
                        v, i = self.cpixel(data, i)
                        pal.append(v)
                    bits = 1 if sub == 2 else 2 if sub <= 4 else 4
                    for _ in range(th):
                        row, acc, have = [], 0, 0
                        while len(row) < tw:
                            if have == 0:
                                acc, have = data[i], 8
                                i += 1
                            have -= bits
                            row.append(pal[(acc >> have) & ((1 << bits) - 1)])
                        px += row
                elif sub == 128 or sub >= 130:
                    pal = []
                    if sub >= 130:
                        for _ in range(sub - 128):
                            v, i = self.cpixel(data, i)
                            pal.append(v)
                    while len(px) < tw * th:
                        if sub == 128:
                            v, i = self.cpixel(data, i)
                            run = True
                        else:
                            b = data[i]
                            i += 1
                            v, run = pal[b & 127], b & 128
                        n = 1
                        if run:
                            n = 1
                            while True:
                                b = data[i]
                                i += 1
                                n += b
                                if b != 255:
                                    break
                        px += [v] * n
                    if len(px) != tw * th:
                        raise ValueError("run past the tile")
                else:
                    raise ValueError(f"bad subencoding {sub}")
                for j in range(th):
                    for k in range(tw):
                        self.put(x0 + tx + k, y0 + ty + j, px[j * tw + k])
        if i != len(data):
            raise ValueError(f"{len(data) - i} bytes left over in ZRLE data")


def buffer_reader(data):
    """A read function over bytes."""
    pos = [0]

    def read(n):
        if pos[0] + n > len(data):
            raise EOFError(f"wanted {n} bytes at {pos[0]}, have {len(data) - pos[0]}")
        b = data[pos[0]:pos[0] + n]
        pos[0] += n
        return b
    read.left = lambda: len(data) - pos[0]
    return read


def socket_client(host, port, timeout=30):
    s = socket.create_connection((host, port), timeout=timeout)

    def read(n):
        out = b""
        while len(out) < n:
            b = s.recv(n - len(out))
            if not b:
                raise EOFError("connection closed")
            out += b
        return out
    c = Client(read, s.sendall)
    c.sock = s
    return c
