"""What the translator reads of a Wasm module. The module is one that `wasmcheck` accepts, so little is checked here."""
import struct

I32, I64, F32, F64 = 0x7f, 0x7e, 0x7d, 0x7c


def leb(b, i):
    r = s = 0
    while True:
        x = b[i]
        i += 1
        r |= (x & 127) << s
        s += 7
        if x < 128:
            return r, i


def sleb(b, i):
    r = s = 0
    while True:
        x = b[i]
        i += 1
        r |= (x & 127) << s
        s += 7
        if x < 128:
            return (r - (1 << s) if x & 64 else r), i


class Module:
    def __init__(self, b):
        self.b = b
        self.types = []     # (parameter types, result types)
        self.funcs = []     # each function's type, the imported ones first
        self.imported = 0
        self.codes = []     # of each function of its own: its locals' types, and where its body starts and ends
        self.table = {}     # what table 0 holds, if nothing can change it: else None
        self.names = {}
        self.globals = []   # (type, whether it can change)
        i = 8
        while i < len(b):
            n, j = leb(b, i + 1)
            self.section(b[i], j, j + n)
            i = j + n
        if self.changes_tables():
            self.table = None

    def changes_tables(self):
        for _, p, end in self.codes:
            while p < end:
                if self.b[p] == 0x26 or self.b[p] == 0xfc and leb(self.b, p + 1)[0] in (12, 14, 15, 17):
                    return True
                p = skip(self.b, p)
        return False

    def type(self, f):
        return self.types[self.funcs[f]]

    def body(self, f):
        return self.codes[f - self.imported]

    def size(self, f):
        _, start, end = self.body(f)
        return end - start

    def section(self, kind, k, end):
        b = self.b
        if kind == 0:
            n, k = leb(b, k)
            if b[k:k + n] == b'name':
                self.name_section(k + n, end)
            return
        if kind not in (1, 2, 3, 6, 7, 9, 10):
            return
        count, k = leb(b, k)
        for _ in range(count):
            if kind == 1:
                n, k = leb(b, k + 1)
                params = list(b[k:k + n])
                n, k = leb(b, k + n)
                self.types.append((params, list(b[k:k + n])))
                k += n
            elif kind == 2:
                for _ in range(2):
                    n, k = leb(b, k)
                    k += n
                what, k = b[k], k + 1
                if what == 0:
                    t, k = leb(b, k)
                    self.funcs.append(t)
                    self.imported += 1
                elif what == 3:
                    self.globals.append((b[k], b[k + 1] == 1))
                    k += 2
                else:
                    if what == 1:                   # and others may change that table
                        self.table, k = None, k + 1
                    has_most, k = b[k] & 1, k + 1
                    for _ in range(1 + has_most):
                        k = leb(b, k)[1]
            elif kind == 3:
                t, k = leb(b, k)
                self.funcs.append(t)
            elif kind == 7:
                n, k = leb(b, k)
                if b[k + n] == 1:                   # what has the table could change it
                    self.table = None
                k = leb(b, k + n + 1)[1]
            elif kind == 6:
                self.globals.append((b[k], b[k + 1] == 1))
                k = skip(b, k + 2)
                while b[k] != 0x0b:
                    k = skip(b, k)
                k += 1
            elif kind == 9:
                if b[k] != 0 or b[k + 1] != 0x41:   # not an active segment of table 0 at a constant
                    self.table = None
                if self.table is None:
                    return
                at, k = sleb(b, k + 2)
                n, k = leb(b, k + 1)
                for q in range(n):
                    self.table[at + q], k = leb(b, k)
            else:
                n, k = leb(b, k)
                groups, q = leb(b, k)
                types = []
                for _ in range(groups):
                    a, q = leb(b, q)
                    types += [b[q]] * a
                    q += 1
                self.codes.append((types, q, k + n))
                k += n

    def name_section(self, k, end):
        b = self.b
        while k < end:
            kind = b[k]
            n, k = leb(b, k + 1)
            if kind == 1:
                count, q = leb(b, k)
                for _ in range(count):
                    f, q = leb(b, q)
                    a, q = leb(b, q)
                    self.names[f] = b[q:q + a].decode()
                    q += a
            k += n


def skip(b, p):
    """Where the instruction after the one at `p` starts."""
    op = b[p]
    p += 1
    if op in (2, 3, 4):
        return sleb(b, p)[1]
    if op in (0x0c, 0x0d, 0x10, 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0xd2):
        return leb(b, p)[1]
    if op == 0x0e:
        n, p = leb(b, p)
        for _ in range(n + 1):
            _, p = leb(b, p)
        return p
    if op == 0x11 or 0x28 <= op <= 0x3e:
        return leb(b, leb(b, p)[1])[1]
    if op == 0x1c:
        n, p = leb(b, p)
        return p + n
    if op in (0x3f, 0x40, 0xd0):
        return p + 1
    if op in (0x41, 0x42):
        return sleb(b, p)[1]
    if op == 0x43:
        return p + 4
    if op == 0x44:
        return p + 8
    if op == 0xfc:
        sub, p = leb(b, p)
        for _ in range(0 if sub < 8 else 2 if sub in (8, 10, 12, 14) else 1):
            _, p = leb(b, p)
    return p


def ends(b, p, end):
    """Where each block, loop and if that starts in `p..end` ends, by where it starts."""
    open_, found = [], {}
    while p < end:
        if b[p] in (2, 3, 4):
            open_.append(p)
        elif b[p] == 0x0b and open_:
            found[open_.pop()] = p
        p = skip(b, p)
    return found


def big_loops(b, p, end, size):
    """The loops of at least `size` bytes under no `if`, each with the blocks around it and itself."""
    open_, found = [], {}
    close = ends(b, p, end)
    while p < end:
        if b[p] in (2, 3, 4):
            open_.append(p)
            if b[p] == 3 and close[p] - p >= size and all(b[q] != 4 for q in open_):
                found[p] = list(open_)
        elif b[p] == 0x0b and open_:
            open_.pop()
        p = skip(b, p)
    return found


def live(b, p, end):
    """The locals that may still be read from each instruction on, as a set of bits, by where it starts."""
    code, close = [], ends(b, p, end)
    opener = {e: s for s, e in close.items()}
    while p < end:
        q = skip(b, p)
        code.append((p, b[p], q))
        p = q
    found, changed = {}, True
    while changed:                          # a loop's own set feeds back into its body
        changed, now, around = False, 0, []
        for at, op, _ in reversed(code):
            if op == 0x0b:
                now = now if at in opener else 0
                around.append([opener.get(at), now, None])
            elif op == 5:
                around[-1][2], now = now, around[-1][1]
            elif op in (2, 3, 4):
                _, after, other = around.pop()
                if op == 4:
                    now |= after if other is None else other
            elif op in (0x0c, 0x0d, 0x0e):
                n, q = leb(b, at + 1)
                targets = [n]
                if op == 0x0e:
                    targets = []
                    for _ in range(n + 1):
                        t, q = leb(b, q)
                        targets.append(t)
                now = now if op == 0x0d else 0
                for t in targets:
                    start, after, _ = around[-1 - t]
                    now |= found.get(start, 0) if start is not None and b[start] == 3 else after
            elif op in (0, 0x0f):
                now = 0
            elif op == 0x20:
                now |= 1 << leb(b, at + 1)[0]
            elif op in (0x21, 0x22):
                now &= ~(1 << leb(b, at + 1)[0])
            if found.get(at) != now:
                found[at], changed = now, True
    return found


def f32_bits(b, p):
    return struct.unpack('<I', b[p:p + 4])[0]


def f64_bits(b, p):
    return struct.unpack('<Q', b[p:p + 8])[0]
