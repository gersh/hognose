"""Which functions `translate.py` claims to compute what their Wasm does, and what that is.

`Exact` picks the functions without loops, floats, divisions, jump tables and memory's own instructions, whose calls are
all to functions picked too. `spec` writes what one computes as a term of wasm/aot/exact/specs/Lib.antt: its instructions one
by one as the module has them. So the claim rests on that file, on this one, and not on `translate.py`.
"""
import re

from reader import I32, I64, leb, skip, sleb

BINARY = {}
for k, n in enumerate('eq ne lt-s lt-u gt-s gt-u le-s le-u ge-s ge-u'.split()):
    BINARY[0x46 + k], BINARY[0x51 + k] = 'i32-' + n, 'i64-' + n
for op, n in zip([0, 1, 2, 7, 8, 9, 10, 11, 12], 'add sub mul and or xor shl shr-s shr-u'.split()):
    BINARY[0x6a + op], BINARY[0x7c + op] = 'i32-' + n, 'i64-' + n
UNARY = {0x45: 'i32-eqz', 0x50: 'i64-eqz', 0xa7: 'i32-wrap', 0xac: 'i64-extend-s', 0xad: 'i64-extend-u',
         0xc0: 'i32-extend8-s', 0xc1: 'i32-extend16-s', 0xc4: 'i64-extend32-s'}
LOAD = {0x28: ('load-op', 4), 0x29: ('load-op', 8), 0x2c: ('load32-s', 1), 0x2d: ('load-op', 1), 0x2e: ('load32-s', 2),
        0x2f: ('load-op', 2), 0x30: ('load64-s', 1), 0x31: ('load-op', 1), 0x32: ('load64-s', 2), 0x33: ('load-op', 2),
        0x34: ('load64-s', 4), 0x35: ('load-op', 4)}
STORE = {0x36: 4, 0x37: 8, 0x3a: 1, 0x3b: 2, 0x3c: 1, 0x3d: 2, 0x3e: 4}
LOCAL = {0x20: 'local-get', 0x21: 'local-set', 0x22: 'local-tee', 0x23: 'global-get', 0x24: 'global-set'}
PLAIN = {0: 'unreachable', 1: 'nop', 0x0f: 'return', 0x1a: 'drop-op', 0x1b: 'select-op'}
KNOWN = {2, 4, 5, 0x0b, 0x0c, 0x0d, 0x10, 0x41, 0x42, *BINARY, *UNARY, *LOAD, *STORE, *LOCAL, *PLAIN}
LONGEST = 400                   # bytes: the proof of a longer function may need more than there is


class Exact:
    def __init__(self, m, fs):
        self.m = m
        found = {f: self.callees(f) for f in fs}
        found = {f: calls for f, calls in found.items() if calls is not None}
        while True:
            fewer = {f: calls for f, calls in found.items() if calls <= found.keys() and not self.reaches(found, f)}
            if len(fewer) == len(found):
                break
            found = fewer
        self.functions = set(found)

    def callees(self, f):
        """The functions that `f` calls, or None if it has an instruction that specs/Lib.antt doesn't know."""
        locals_, p, end = self.m.body(f)
        params, results = self.m.type(f)
        if end - p > LONGEST or len(results) > 1 or any(t not in (I32, I64) for t in [*locals_, *params, *results]):
            return None
        calls = set()
        while p < end:
            op = self.m.b[p]
            if op not in KNOWN or op in (0x23, 0x24) and leb(self.m.b, p + 1)[0] > 1:
                return None
            if op == 0x10:
                calls.add(leb(self.m.b, p + 1)[0])
            p = skip(self.m.b, p)
        return calls

    @staticmethod
    def reaches(calls, f):
        """Whether `f` can call itself again."""
        seen, todo = set(), list(calls[f])
        while todo:
            k = todo.pop()
            if k not in seen:
                seen.add(k)
                todo += calls.get(k, ())
        return f in seen

    def in_order(self, fs):
        """The functions with callees first."""
        out = []
        def visit(f):
            if f not in out:
                for k in sorted(self.callees(f)):
                    visit(k)
                out.append(f)
        for f in fs:
            visit(f)
        return out

    def code(self, p):
        """The instructions from `p` to the end of their block, and what is after that and its last byte."""
        b, out = self.m.b, []
        while b[p] not in (5, 0x0b):
            op, after = b[p], skip(b, p)
            if op in (2, 4):
                results = 0 if b[p + 1] == 0x40 else 1
                body, after, last = self.code(after)
                if op == 4:
                    other = 'end'
                    if last == 5:
                        other, after, _ = self.code(after)
                    out.append('if-op %d (%s) (%s)' % (results, body, other))
                else:
                    out.append('block %d (%s)' % (results, body))
            elif op in (0x0c, 0x0d):
                out.append('%s %d' % ('br' if op == 0x0c else 'br-if', leb(b, p + 1)[0]))
            elif op == 0x10:
                k = leb(b, p + 1)[0]
                out.append('call-op %d f%d' % (len(self.m.type(k)[0]), k))
            elif op in (0x41, 0x42):
                out.append('const %d' % (sleb(b, p + 1)[0] % (2 ** 32 if op == 0x41 else 2 ** 64)))
            elif op in LOAD:
                out.append('%s %d %d' % (*LOAD[op], leb(b, leb(b, p + 1)[1])[0]))
            elif op in STORE:
                out.append('store-op %d %d' % (STORE[op], leb(b, leb(b, p + 1)[1])[0]))
            elif op in LOCAL:
                out.append('%s %d' % (LOCAL[op], leb(b, p + 1)[0]))
            else:
                out.append(PLAIN.get(op) or ('unary-op ' + UNARY[op] if op in UNARY else 'binary-op ' + BINARY[op]))
            p = after
        return ' ('.join(out + ['end']) + ')' * len(out), p + 1, b[p]

    def spec(self, f):
        """What `f` computes from its operands (the last one first), memory and the globals."""
        locals_, p, _ = self.m.body(f)
        params, results = self.m.type(f)
        names = ['a%d' % i for i in range(len(params))]
        locals_ = names + ['0'] * len(locals_)
        lines = ['abbrev pub f%d : (operands memory globals : List ℕ) → Outcome' % f,
                 'f%d %s m g = run %d code%d %s m g' % (f, '(%s ∷ _)' % ' ∷ '.join(names[::-1]) if names else '_',
                                                        len(results), f, '[ %s ]' % ', '.join(locals_) if locals_ else '[]')]
        if names:
            lines.append('f%d _ _ _ = invalid' % f)
        return '\n'.join(lines) + '\n'

    def text(self, f):
        code = self.code(self.m.body(f)[1])[0]
        lines, line = [], ' '
        for word in code.split(' '):
            if len(line) + len(word) > 110:
                lines.append(line)
                line = '   '
            line += ' ' + word
        return 'abbrev pub code%d : Code\ncode%d =\n   %s\n\n%s' % (f, f, '\n'.join(lines + [line]).lstrip(), self.spec(f))

    @staticmethod
    def names(text):
        """What `text` needs of wasm/aot/exact/specs/Lib.antt."""
        return sorted({w for w in re.findall(r'[A-Za-z][\w-]*', text) if not re.fullmatch(r'code\d+|[af]\d+|[mg]|List|abbrev|pub|operands|memory|globals', w)})

    def claims(self, f):
        """The clauses of `f`'s Rattle function: what its answer says, and that a trap is one."""
        params, results = self.m.type(f)
        before = 'specs.f%d %s m.old [ c.old.g0, c.old.g1 ]' % (
            f, '[ %s ]' % ', '.join('a%d' % i for i in reversed(range(len(params)))) if params else '[]')
        return ['ensures computed { (r : _) → result ≡ Some r → %s ≡ returned %s m.new [ c.new.g0, c.new.g1 ] }' % (
                    before, '[ r ]' if results else '[]'),
                'ensures ended { result ≡ None → c.new.why ≡ trap → %s ≡ trapped m.new [ c.new.g0, c.new.g1 ] }' % before]
