#!/usr/bin/env python3
"""translate.py MODULE.wasm OUT [--bytes N] [--only NAMES.txt] [--name NAME]: writes Rattle crates that run a module.

Each function `f` becomes `fF(u, m, c, d, a0, ...) -> Option<result>`, on the memory `m`, the rest of the machine `c`
(`wasm::native::Ctx`) and a depth `d` that each call lowers. `None` is a trap or a pause. Before a pause, each function
that was running keeps its frame in `c`, as the interpreter would have it: at a loop or a function's start with no fuel left,
below depth 0, or at a call that only the interpreter can do (`RETRY`). The interpreter goes on from those frames, so
fuel, host calls, waits and snapshots stay its own.

The crates are OUT/aot0, aot1, ... of about N bytes of Wasm each, and OUT/aot, whose `Translated` is a
`wasm::native::Native` for the interpreter; `--name` gives another name than aot. A function calls one of its own crate
or a crate below directly, and one above through `Up`, which `aot` implements. Their proofs need nothing by hand: a
`for` ends without a measure, a size is 8 times the depth and a little more, and a function ends, and never panics, if
the calls up at smaller depths do.

A function of over BIG bytes keeps its locals in a struct, and its parts are functions of their own (`hP`, for the
part at offset P), which say how they ended: 0 off their end, 1 by a return, or I + 2 by a branch to block I around
them. A proof's cost grows faster than its function. The big loops of those are parts too, which `gP` enters straight
from an interpreter's frame, so that a long loop doesn't stay in the interpreter after a pause.
"""
import argparse
import os
import re
import struct

from cost import costs
from exact import Exact
from reader import F32, F64, I32, I64, Module, big_loops, ends, f32_bits, f64_bits, leb, live, skip, sleb

# The crates that the written ones need, as a repository of Bazel's names those of this one.
OPS, EXACT, WASM = '@@//wasm/aot/ops:aot_ops', '@@//wasm/aot/exact:aot_exact', '@@//wasm'
WORD = {I32: 'u32', I64: 'u64', F32: 'u32', F64: 'u64'}
BIG, LOOP = 8000, 4000          # bytes: a function that is split, and a loop that can be entered
LARGE = 20000                   # bytes: a crate whose proof is given the memory of a large one
PART = (60, 4000)               # the fewest and the most bytes of a part
DEPTH = 600                     # calls: the interpreter goes on with deeper ones
ARMS = 100                      # of a match; larger ones are split, since their proofs are slow

# What each instruction does: its operands' type, its result's (BOOL for a comparison) and its helper in ops/src/lib.rt.
BOOL = 'bool'
BINARY, UNARY, CONVERT, LOAD, STORE = {}, {}, {}, {}, {}
for k, n in enumerate('eq ne lt_s lt_u gt_s gt_u le_s le_u ge_s ge_u'.split()):
    BINARY[0x46 + k], BINARY[0x51 + k] = (BOOL, 'i32_' + n), (BOOL, 'i64_' + n)
for k, n in enumerate('eq ne lt gt le ge'.split()):
    BINARY[0x5b + k], BINARY[0x61 + k] = (BOOL, 'f32_' + n), (BOOL, 'f64_' + n)
for k, n in enumerate('add sub mul div_s div_u rem_s rem_u and or xor shl shr_s shr_u rotl rotr'.split()):
    BINARY[0x6a + k], BINARY[0x7c + k] = (I32, 'i32_' + n), (I64, 'i64_' + n)
for k, n in enumerate('add sub mul div min max copysign'.split()):
    BINARY[0x92 + k], BINARY[0xa0 + k] = (F32, 'f32_' + n), (F64, 'f64_' + n)
DIVIDES = {0x6d, 0x6e, 0x6f, 0x70, 0x7f, 0x80, 0x81, 0x82}
for op, t, n in [
        (0xa7, I32, 'wrap'), (0xac, I64, 'ext_s'), (0xad, I64, 'ext_u'), (0xbc, I32, 'same32'), (0xbe, F32, 'same32'),
        (0xbd, I64, 'same64'), (0xbf, F64, 'same64'), (0xc0, I32, 'i32_ext8'), (0xc1, I32, 'i32_ext16'),
        (0xc4, I64, 'i64_ext32'), (0x67, I32, 'i32_clz'), (0x68, I32, 'i32_ctz'), (0x79, I64, 'i64_clz'),
        (0x7a, I64, 'i64_ctz'), (0x99, F64, 'f64_abs'), (0x9a, F64, 'f64_neg'), (0xb7, F64, 'f64_from_i32'),
        (0xb8, F64, 'f64_from_u32'), (0xb9, F64, 'f64_from_i64')]:
    UNARY[op] = (t, n)
# These go through the interpreter's own `num::unary`, which may trap.
for t, codes in [(I32, [0x69, 0xa8, 0xa9, 0xaa, 0xab]), (I64, [0x7b, 0xae, 0xaf, 0xb0, 0xb1, 0xc2, 0xc3]),
                 (F32, [*range(0x8b, 0x92), 0xb2, 0xb3, 0xb4, 0xb5, 0xb6]), (F64, [*range(0x9b, 0xa0), 0xba, 0xbb])]:
    for op in codes:
        CONVERT[op] = t
for k, (t, n) in enumerate([(I32, 'ld32'), (I64, 'ld64'), (F32, 'ld32'), (F64, 'ld64'), (I32, 'ld8s'), (I32, 'ld8'),
                            (I32, 'ld16s'), (I32, 'ld16'), (I64, 'ld8s64'), (I64, 'ld8u64'), (I64, 'ld16s64'),
                            (I64, 'ld16u64'), (I64, 'ld32s64'), (I64, 'ld32u64')]):
    LOAD[0x28 + k] = (t, n)
for k, n in enumerate('st32 st64 st32 st64 st8 st16 st8w st16w st32w'.split()):
    STORE[0x36 + k] = n


class Untranslated(Exception):
    """The interpreter runs the function instead."""


class Value:
    """An operand: an expression without effects. `local` is the local that it reads, if it is one."""
    def __init__(self, text, type_, is_bool=False, local=None):
        self.text, self.type, self.is_bool, self.local = text, type_, is_bool, local

    def word(self):
        return 'o::flag(%s)' % self.text if self.is_bool else self.text

    def test(self):
        return self.text if self.is_bool else '%s != 0' % self.text

    def wide(self):
        return self.word() + ('' if self.type in (I64, F64) else ' as u64')


def number(n, t):
    """A constant. A large one names its type, since Rattle reads it as an `i32` where nothing else does."""
    return Value(str(n) + (WORD[t] if n >= 2 ** 31 else ''), t)


def narrowed(text, t):
    return 'num::lo(%s)' % text if t in (I32, F32) else text


# In a function that is proved to compute what its Wasm does, a load that extends is two steps.
EXTENDING = {'ld8s': ('ld8', 'i32_ext8'), 'ld16s': ('ld16', 'i32_ext16'), 'ld8s64': ('ld8', 'i64_ext8'), 'ld8u64': ('ld8', 'ext_u'),
             'ld16s64': ('ld16', 'i64_ext16'), 'ld16u64': ('ld16', 'ext_u'), 'ld32s64': ('ld32', 'ext_s'), 'ld32u64': ('ld32', 'ext_u')}


def signature(name, params, result, claims=()):
    """The head of a function that may call up. Its clauses are the same for all of them (`SPECS`), but for `claims`."""
    return ('pub fn %s<U: Up>(u: &U, m: &mut [u8], c: &mut Ctx, d: u32%s) -> Option<%s>\n'
            '    total_if { specs.Below U-Up this-call u d }\n    panics_only_if { specs.Panics U-Up this-call u d }\n%s{'
            % (name, ''.join(', ' + p for p in params), result, ''.join('    %s\n' % x for x in claims)))


def plain(params, results):
    """The type of the one result, if there is one. Only numbers, and at most one result, are translated."""
    if len(results) > 1 or any(t not in WORD for t in [*params, *results]):
        raise Untranslated('references, or more than one result')
    return results[0] if results else None


class Frame:
    """A block, loop, if or function around the current instruction; `dead` if it can't be reached."""
    def __init__(self, kind, at, height, result, label):
        self.kind, self.at, self.height, self.result, self.label = kind, at, height, result, label
        self.used = False


class Part:
    """A stretch of a big function that is a function of its own."""
    def __init__(self, at, end, base, leaf):
        self.at, self.end, self.base, self.leaf = at, end, base, leaf
        self.exits, self.dead, self.value = set(), False, None


class Function:
    """Writes function `f`, or with `entry` the way into its loop there."""
    def __init__(self, crates, f, entry=None):
        self.crates, self.f, self.entry, self.m = crates, f, entry, crates.m
        self.b = self.m.b
        locals_, self.p, self.end = self.m.body(f)
        self.params, results = self.m.type(f)
        self.locals = self.params + locals_
        self.result = plain(self.locals, results)
        self.big = self.end - self.p > BIG
        self.live = {} if self.big or len(self.locals) > 64 else live(self.b, self.p, self.end)
        self.close, self.cost = ends(self.b, self.p, self.end), costs(self.b, self.p, self.end)
        self.loops = crates.loops.get(f, {})
        self.chain = self.loops[entry] if entry is not None else []
        self.top = self.out = []
        self.stack, self.frames, self.parts, self.saved = [], [], [], []
        self.dead, self.temps, self.labels = False, 1000000 if entry is not None else 0, 0

    # ---- Text

    def write(self, line):
        self.out.append('    ' + line)

    def let(self, text, t, is_bool=False):
        self.temps += 1
        self.write('let t%d%s = %s;' % (self.temps, '' if is_bool else ': ' + WORD[t], text))
        return Value('t%d' % self.temps, t, is_bool)

    def let_or(self, pattern, text, t, otherwise):
        self.temps += 1
        self.write('let %s(t%d) = %s else { %s; return None; };' % (pattern, self.temps, text, otherwise))
        return Value('t%d' % self.temps, t)

    def local(self, i):
        return 'l.l%d' % i if self.big else 'l%d' % i

    def settle(self, i=None):
        """Copies the operands that read local `i`, or any, before it may change."""
        for k, v in enumerate(self.stack):
            if v.local is not None and i in (None, v.local):
                self.stack[k] = self.let(v.text, v.type)

    def result_type(self):
        return WORD[self.result] if self.result is not None else '()'

    # ---- Pauses

    def spill(self, at, after=None, args=0):
        """Keeps the frame, to go on at `at`: or after a call at `at` that began, without its `args` operands."""
        operands = [v.wide() for v in self.stack]
        where = '%d' % at if after is None else '%d, %d, %d' % (at, after, args)
        if self.big:
            return 's%s%d(c, %s, l, &[%s])' % ('' if after is None else 'c', self.f, where, ', '.join(operands))
        bits = self.live.get(at, -1)
        kept = [Value(self.local(i), t).wide() for i, t in enumerate(self.locals) if bits >> i & 1]
        name = 'spill' if after is None else 'spill_call'
        if bits == -1:
            return 'o::%s(c, %d, %s, &[%s])' % (name, self.f, where, ', '.join(kept + operands))
        return 'o::%s_live(c, %d, %s, %d, %d, &[%s])' % (
            name, self.f, where, len(self.locals), bits, ', '.join(kept + operands))

    # ---- Branches

    def answer(self, value=None):
        return 'Some(%s)' % ('()' if self.result is None else value or self.stack[-1].word())

    def branch(self, i, from_part=False):
        """Goes to the block, loop or function `self.frames[i]`. A part's caller has the value in `l.ret`."""
        x = self.frames[i]
        carries = x.result is not None and x.kind != 'loop'
        if self.parts and i < self.parts[-1].base:
            self.parts[-1].exits.add(i)
            put = 'l.ret = %s; ' % self.stack[-1].wide() if carries and not from_part else ''
            return put + 'return Some(%d);' % (i + 1)
        value = None
        if carries:
            value = narrowed('l.ret', x.result) if from_part else self.stack[-1].word()
        if x.kind == 'function':
            return 'return %s;' % self.answer(value)
        if x.kind == 'loop':
            return "continue 'b%s;" % x.label
        x.used = True
        return ('r%s = %s; ' % (x.label, value) if carries else '') + "break 'b%s;" % x.label

    def unreached(self):
        # A loop takes fuel each time around, and there is less than the times it may go around.
        self.write('c.why = o::RETRY;')
        self.write('return None;')
        self.dead = True

    # ---- Parts

    def part_here(self):
        """The part of a big function that starts here, if one does: a big loop, or what is left of a block."""
        inside = self.parts[-1] if self.parts else None
        if not self.big or self.dead or self.stack or len(self.frames) < 2 or (inside and (inside.leaf or inside.at == self.p)):
            return None
        if self.p in self.loops and self.entry in (None, self.p):
            return Part(self.p, self.close[self.p] + 1, len(self.frames), False)
        x = self.frames[-1]
        if x.kind not in ('block', 'loop') or self.b[self.p] == 0x0b:
            return None
        end = self.close[x.at]
        if not PART[0] <= end - self.p <= PART[1] or (self.entry is not None and self.p <= self.entry < end):
            return None
        return Part(self.p, end, len(self.frames), True)

    def open_part(self, part):
        self.saved.append(self.out)
        self.out = []
        self.crates.levels['h%d' % part.at] = len(self.parts)
        self.parts.append(part)
        self.write('if d == 0 { c.why = o::RETRY; return None; }')

    def close_part(self):
        part = self.parts.pop()
        part.dead = self.dead
        if not self.dead:
            if self.stack:
                v = self.stack.pop()
                part.value = v.type
                self.write('l.ret = %s;' % v.wide())
            self.write('Some(0)')
        self.stack.clear()
        self.crates.add(self.f, 'h%d' % part.at, ['l: &mut L%d' % self.f], 'u32', self.out)
        self.out = self.saved.pop()
        self.crates.parts[part.at] = part
        self.dead = False
        self.call_part(part)

    def call_part(self, part):
        self.write('let Some(e%d) = h%d(u, m, c, d, l) else { return None; };' % (part.at, part.at))
        for i in sorted(part.exits):
            self.write('if e%d == %d { %s }' % (part.at, i + 1, self.branch(i, True)))
        self.p = part.end
        if part.dead:
            self.unreached()
        elif part.value is not None:
            self.stack.append(self.let(narrowed('l.ret', part.value), part.value))

    # ---- The whole

    def start(self):
        """The locals, and the check of depth and fuel."""
        types = enumerate(self.locals)
        if self.entry is not None:
            self.write('if v.len() < %d || d == 0 { c.why = o::RETRY; return None; }' % len(self.locals))
            self.write('let mut entering = true;')
            values = [narrowed('v[%d]' % i, t) for i, t in types]
        else:
            values = ['a%d' % i if i < len(self.params) else '0' for i, _ in types]
        if self.big:
            self.write('let mut ls = L%d { %s, ret: 0 };' % (self.f, ', '.join('l%d: %s' % x for x in enumerate(values))))
            self.write('let l = &mut ls;')
        else:
            for i, t in enumerate(self.locals):
                self.write('let mut l%d: %s = %s;' % (i, WORD[t], values[i]))
        if self.entry is None:
            self.write('if d == 0 || !o::tick(c, %d) { %s; return None; }' % (self.cost[self.p], self.spill(self.p)))
        self.frames.append(Frame('function', None, 0, self.result, None))

    def translate(self):
        self.start()
        mark, looped, passed = len(self.top), False, 0    # what runs before the entry's loop is skipped
        while True:
            if self.parts and self.p == self.parts[-1].end:
                self.close_part()
                continue
            here = passed < len(self.chain) and self.p == self.chain[passed]
            if here:
                if self.stack or self.dead:
                    raise Untranslated('a loop entered with operands')
                if looped:
                    self.top.insert(mark, '    if !entering {')
                    self.write('}')
                else:
                    del self.top[mark:]
                passed += 1
                looped = looped or self.b[self.p] == 3
                if self.p == self.entry:
                    self.write('entering = false;')
            part = self.part_here()
            if part:
                if part.at in self.crates.parts:
                    self.call_part(self.crates.parts[part.at])
                else:
                    self.open_part(part)
                continue
            if self.dead and self.b[self.p] not in (2, 3, 4, 5, 0x0b):
                self.p = skip(self.b, self.p)
                continue
            if not self.instruction():
                break
            if here:
                mark = len(self.top)
        if self.entry is not None:
            self.crates.add(self.f, 'g%d' % self.entry, ['v: &[u64]'], self.result_type(), self.top)
        else:
            params = ['a%d: %s' % (i, WORD[t]) for i, t in enumerate(self.params)]
            self.crates.add(self.f, 'f%d' % self.f, params, self.result_type(), self.top)

    def open_block(self, at, op):
        t = self.b[at + 1]
        if t != 0x40 and t not in WORD:
            raise Untranslated('a block of a function type')
        t = None if t == 0x40 else t
        if self.dead:
            self.frames.append(Frame('dead', at, len(self.stack), t, None))
            return
        test = self.stack.pop().test() if op == 4 else None
        self.settle()
        self.labels += 1
        x = Frame({2: 'block', 3: 'loop', 4: 'if'}[op], at, len(self.stack), t, self.labels)
        if t is not None:
            self.write('let mut r%d: %s = 0;' % (x.label, WORD[t]))
        if op == 3:
            self.write("'b%d: for _ in 0..u64::MAX {" % x.label)
            # On the way to the loop that is entered, this one's turn has begun, and a frame can't say that it goes on there.
            tick = 'o::tick(c, %d)' % self.cost[at]
            if at in self.chain and at != self.entry:
                tick = '(entering || %s)' % tick
            self.write('if !%s { %s; return None; }' % (tick, self.spill(at)))
        else:
            self.write("'b%d: {%s" % (x.label, ' if %s {' % test if op == 4 else ''))
        self.frames.append(x)

    def keep_result(self, x):
        if not self.dead and x.result is not None:
            self.write('r%s = %s;' % (x.label, self.stack[-1].word()))

    def close_block(self):
        """Whether the function goes on."""
        x = self.frames.pop()
        if x.kind == 'function':
            if not self.dead:
                self.write(self.answer())
            return False
        if x.kind == 'dead':
            return True
        self.keep_result(x)
        falls = not self.dead
        if x.kind == 'loop':
            if falls:
                self.write("break 'b%d;" % x.label)
            self.write('}')
            self.dead = False
            if not falls:
                self.unreached()
        else:
            self.write('}' if x.kind == 'block' else '} }')
            self.dead = not (falls or x.used or x.kind == 'if' or getattr(x, 'then_falls', False))
        del self.stack[x.height:]
        if x.result is not None and not self.dead:
            self.stack.append(self.let('r%d' % x.label, x.result))
        return True

    def table(self, p):
        n, p = leb(self.b, p)
        targets = []
        for _ in range(n + 1):
            t, p = leb(self.b, p)
            targets.append(len(self.frames) - 1 - t)
        index, arms = self.stack.pop(), {}
        for k, t in enumerate(targets[:-1]):
            if t != targets[-1]:
                arms.setdefault(t, []).append(k)
        self.write('match %s {' % index.word())
        for t, ks in arms.items():
            self.write('    %s => { %s }' % (' | '.join(map(str, ks)), self.branch(t)))
        self.write('    _ => { %s } }' % self.branch(targets[-1]))
        self.dead = True
        return p

    def call(self, at, op):
        k, p = leb(self.b, at + 1)
        if op == 0x11:
            table, p = leb(self.b, p)
            if table != 0 or self.m.table is None:
                raise Untranslated('a table that may change')
        params, results = self.m.types[k] if op == 0x11 else self.m.type(k)
        t = plain(params, results)
        count = len(params) + (op == 0x11)
        spill = self.spill(at, p, count)
        index = self.stack.pop().word() if op == 0x11 else None
        args = self.stack[len(self.stack) - len(params):]
        del self.stack[len(self.stack) - len(params):]
        if op == 0x11:
            self.crates.indirect.add((self.crates.of[self.f], k))
            text, wide = 'icall%d(u, m, c, d - 1, %s)' % (k, ', '.join([index] + [v.word() for v in args])), False
        else:
            text, wide = self.crates.call(self.crates.of[self.f], k, 'd - 1', [v.word() for v in args], [v.wide() for v in args])
        if text is None:
            self.write('{ c.why = o::RETRY; %s; return None; }' % spill)
            self.dead = True
        elif t is None:
            self.write('if %s.is_none() { %s; return None; }' % (text, spill))
        else:
            v = self.let_or('Some', text, t, spill)
            self.stack.append(self.let(narrowed(v.text, t), t) if wide and t in (I32, F32) else v)
        return p

    def instruction(self):
        """Writes the instruction at `self.p`. Whether the function goes on after it."""
        b, at, op, st = self.b, self.p, self.b[self.p], self.stack
        self.p = p = skip(b, at)
        trap = 'o::trap(c, o::%s)'
        if op == 0:
            self.write('{ %s; return None; }' % (trap % 'UNREACHABLE'))
            self.dead = True
        elif op == 1:
            pass
        elif op in (2, 3, 4):
            self.open_block(at, op)
        elif op == 5:
            x = self.frames[-1]
            if x.kind != 'dead':
                self.keep_result(x)
                x.kind, x.then_falls = 'else', not self.dead
                del st[x.height:]
                self.dead = False
                self.write('} else {')
        elif op == 0x0b:
            return self.close_block()
        elif op == 0x0c:
            self.write(self.branch(len(self.frames) - 1 - leb(b, at + 1)[0]))
            self.dead = True
        elif op == 0x0d:
            test = st.pop().test()
            self.write('if %s { %s }' % (test, self.branch(len(self.frames) - 1 - leb(b, at + 1)[0])))
        elif op == 0x0e:
            self.table(at + 1)
        elif op == 0x0f:
            self.write(self.branch(0))
            self.dead = True
        elif op in (0x10, 0x11):
            self.call(at, op)
        elif op == 0x1a:
            st.pop()
        elif op in (0x1b, 0x1c):
            test, y, x = st.pop(), st.pop(), st.pop()
            st.append(self.let('if %s { %s } else { %s }' % (test.test(), x.word(), y.word()), x.type))
        elif 0x20 <= op <= 0x22:
            i = leb(b, at + 1)[0]
            if op != 0x20:
                v = st.pop()
                self.settle(i)
                self.write('%s = %s;' % (self.local(i), v.word()))
            if op != 0x21:
                st.append(Value(self.local(i), self.locals[i], local=i))
        elif op in (0x23, 0x24):
            g = leb(b, at + 1)[0]
            if g > 1 or self.m.globals[g][0] != I32:
                raise Untranslated('a global other than the first two i32s')
            if op == 0x23:
                st.append(self.let('c.g%d' % g, I32))
            else:
                self.write('c.g%d = %s;' % (g, st.pop().word()))
        elif op in LOAD:
            off = leb(b, leb(b, at + 1)[1])[0]
            t, name = LOAD[op]
            name, then = EXTENDING.get(name, (name, None)) if self.f in self.crates.exact.functions else (name, None)
            v = self.let_or('Some', 'o::%s(m, %s, %d)' % (name, st.pop().word(), off), t, trap % 'OOB')
            st.append(self.let('o::%s(%s)' % (then, v.text), t) if then else v)
        elif op in STORE:
            off = leb(b, leb(b, at + 1)[1])[0]
            v, a = st.pop(), st.pop()
            self.write('if !o::%s(m, %s, %d, %s) { %s; return None; }' % (STORE[op], a.word(), off, v.word(), trap % 'OOB'))
        elif op == 0x3f:
            st.append(self.let('o::pages(m)', I32))
        elif op == 0x41:
            st.append(number(sleb(b, at + 1)[0] % 2 ** 32, I32))
        elif op == 0x42:
            st.append(number(sleb(b, at + 1)[0] % 2 ** 64, I64))
        elif op == 0x43:
            st.append(number(f32_bits(b, at + 1), F32))
        elif op == 0x44:
            st.append(number(f64_bits(b, at + 1), F64))
        elif op in (0x45, 0x50):
            v = st.pop()
            st.append(self.let('!' + v.text if v.is_bool else '%s == 0' % v.text, I32, True))
        elif op in BINARY:
            t, name = BINARY[op]
            y, x = st.pop(), st.pop()
            text = 'o::%s(%s, %s)' % (name, x.word(), y.word())
            st.append(self.let_or('Ok', text, t, 'o::trap_binary(c, %d, %s, %s)' % (op, x.wide(), y.wide())) if op in DIVIDES
                      else self.let(text, I32 if t == BOOL else t, t == BOOL))
        elif op in UNARY:
            t, name = UNARY[op]
            st.append(self.let('o::%s(%s)' % (name, st.pop().word()), t))
        elif op in CONVERT:
            t = CONVERT[op]
            x = st.pop().wide()
            v = self.let_or('Ok', 'num::unary(%d, %s)' % (op, x), t, 'o::trap_unary(c, %d, %s)' % (op, x))
            st.append(self.let(narrowed(v.text, t), t) if t in (I32, F32) else v)
        elif op == 0xfc and leb(b, at + 1)[0] < 8:
            sub = leb(b, at + 1)[0]
            t, x = I32 if sub < 4 else I64, st.pop().wide()
            v = self.let_or('Ok', 'num::unary(%d, %s)' % (0x100 + sub, x), t, 'o::trap_unary(c, %d, %s)' % (0x100 + sub, x))
            st.append(self.let(narrowed(v.text, t), t) if t == I32 else v)
        elif op == 0xfc and leb(b, at + 1)[0] in (10, 11):
            n, x, to = st.pop(), st.pop(), st.pop()
            name = 'copy' if leb(b, at + 1)[0] == 10 else 'fill'
            self.write('if !o::%s(m, %s, %s, %s) { %s; return None; }' % (name, to.word(), x.word(), n.word(), trap % 'OOB'))
        else:
            raise Untranslated('memory.grow' if op == 0x40 else 'instruction %#x' % op)
        return True


HEAD = ('from RattleGenerated.Prelude use ThisTarget\nmod %s ⦃this_target : ThisTarget⦄ where\n\n')
PROOFS = HEAD % 'proofs' + 'pub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n'
SPECS = HEAD % 'specs' + '''from Rattle.aot_ops.contracts use Up-Members
from RattleDescriptions.Calls use ThisCall, panic
from RattleGenerated.Prelude use ℕ, ◌<◌
from RattleOwnership.References use RefValue

mod _ {𝓁} {U : Type 0} (up : Up-Members {𝓁} U) (this : ThisCall) (u : RefValue U) (d : ℕ) where
  -- Every call up at a smaller depth than `d` ends.
  abbrev pub Below : Type 𝓁
  Below = (m : _) (c : _) (e f : ℕ) (a : _) → e < d → up.up-total_if this u m c e f a

  -- Not every call up at a smaller depth is free of panics.
  abbrev pub Panics : Type 𝓁
  Panics = ((m : _) (c : _) (e f : ℕ) (a : _) → e < d → up.up-allows this u m c e f a panic → ⊥) → ⊥
'''
# In front of what the functions compute, as their Wasm has it (`exact.py`).
EXACTLY = '''from RattleGenerated.Prelude use List, [], ◌∷◌
from Rattle.aot_exact.specs use %s

'''
# The one place that calls up: in a large function the prover may not find that a call at `d - 1` is one below `d`.
UP = '#[inline(always)]\n' + signature('up', ['f: u32', 'a: &[u64]'], 'u64') + '''
    if d == 0 { c.why = o::RETRY; return None; }
    u.up(m, c, d - 1, f, a)
}

'''
TOP = '''//! Runs the functions of a Wasm module that `wasm/aot/translate.py` has translated.
#![targets("x86_64-linux")]
#![total]

use aot_ops::{self as o, Ctx, Up};
use wasm::native::Native;

/// The translated functions, for the interpreter to call. It also answers each crate's calls up.
#[derive(Clone, Copy, Drop)]
pub struct Translated;

/// `wasm::native::sum` of the module.
const SUM: u64 = %d;

/// The crate that has each function, or 255.
const CRATE: [u8; %d] = [%s];

/// How many calls deep native code goes before it leaves the rest to the interpreter.
const DEPTH: u32 = %d;

/// The loops that `resume` can enter.
const LOOPS: [u32; %d] = [%s];

impl Up for Translated {
    fn up(&self, m: &mut [u8], c: &mut Ctx, d: u32, f: u32, a: &[u64]) -> Option<u64> {
        if d == 0 { c.why = o::RETRY; return None; }
        call(m, c, d - 1, f, a)
    }
}

impl Native for Translated {
    fn of(&self) -> u64 { SUM }

    fn has(&self, f: u32) -> bool { (f as usize) < CRATE.len() && CRATE[f as usize] != 255 }

    fn loops(&self) -> &'static [u32] { &LOOPS }

    fn run(&self, m: &mut [u8], c: &mut Ctx, f: u32, a: &[u64]) -> Option<u64> { call(m, c, DEPTH, f, a) }

    fn resume(&self, m: &mut [u8], c: &mut Ctx, at: u32, v: &[u64]) -> Option<u64> {
        match at {
%s            _ => { c.why = o::RETRY; None }
        }
    }
}

/// Calls function `f`, at most `d` calls deep.
fn call(m: &mut [u8], c: &mut Ctx, d: u32, f: u32, a: &[u64]) -> Option<u64> {
    if f as usize >= CRATE.len() { c.why = o::RETRY; return None; }
    match CRATE[f as usize] {
%s        _ => { c.why = o::RETRY; None }
    }
}
'''
STRUCT = '''#[derive(Clone, Copy)]
pub struct L{f} {{ {fields}, pub ret: u64 }}
fn s{f}(c: &mut Ctx, at: u32, l: &L{f}, v: &[u64]) {{ o::spill_all(c, {f}, at, &[{words}], v); }}
fn sc{f}(c: &mut Ctx, at: u32, after: u32, n: usize, l: &L{f}, v: &[u64]) {{
    if c.why == o::TRAP {{ return; }}
    if c.why == o::RETRY {{ s{f}(c, at, l, v); return; }}
    if n <= v.len() {{ s{f}(c, after, l, &v[..v.len() - n]); }}
}}
'''


class Crates:
    """Which crate each function is in, and what is written of each."""
    def __init__(self, m, fs, bytes_, prefix):
        self.m, self.of, self.prefix, self.exact = m, {}, prefix, Exact(m, fs)
        self.order(fs, bytes_)
        self.loops = {f: big_loops(m.b, *m.body(f)[1:], LOOP) for f in fs if m.size(f) > BIG}
        self.parts, self.levels, self.indirect = {}, {}, set()
        self.text = [[] for _ in range(self.count)]
        self.entries = []

    def order(self, fs, bytes_):
        """Fills the crates with callees first, so that few calls go up."""
        seen, done = set(fs), []
        waiting = {f for f in fs}
        for root in fs:
            if root not in waiting:
                continue
            waiting.discard(root)
            path = [(root, iter(self.callees(root)))]
            while path:
                f, rest = path[-1]
                k = next((k for k in rest if k in waiting), None)
                if k is None:
                    done.append(f)
                    path.pop()
                else:
                    waiting.discard(k)
                    path.append((k, iter(self.callees(k))))
        # Those that are proved to compute what their Wasm does have the first crate, since they call only each other.
        exact = self.exact.functions
        crate = size = 0
        for f in sorted(done, key=lambda f: f not in exact):
            if size and size + self.m.size(f) > bytes_ or f not in exact and crate == 0 and exact:
                crate, size = crate + 1, 0
            self.of[f] = crate
            size += self.m.size(f)
        self.count = crate + 1

    def callees(self, f):
        _, p, end = self.m.body(f)
        found = []
        while p < end:
            if self.m.b[p] == 0x10:
                found.append(leb(self.m.b, p + 1)[0])
            p = skip(self.m.b, p)
        return found

    def add(self, f, name, params, result, lines):
        if f in self.exact.functions:
            lines = [re.sub(r'\bo::(?=\w+\()', 'x::', line) for line in lines]
            self.text[self.of[f]].append((name, signature(name, params, result, self.exact.claims(f)) + '\n' + '\n'.join(lines) + '\n}\n'))
            return
        self.text[self.of[f]].append((name, signature(name, params, result) + '\n' + '\n'.join(lines) + '\n}\n'))

    def call(self, crate, k, depth, args, wide):
        """A call of function `k` from `crate`, and whether its result is a word. No text if it isn't translated."""
        to = self.of.get(k)
        if to is None:
            return None, False
        if to > crate:
            assert depth == 'd - 1'         # as `up` has it
            return 'up(u, m, c, d, %d, &[%s])' % (k, ', '.join(wide)), True
        return '%sf%d(%s)' % ('' if to == crate else '%s%d::' % (self.prefix, to), k, ', '.join(['u', 'm', 'c', depth] + args)), False

    def as_word(self, f, text, wide=False):
        """The same call, with its result as a word."""
        results = self.m.type(f)[1]
        value = 'r' if results and (wide or results[0] in (I64, F64)) else 'r as u64' if results else '0'
        return 'match %s { Some(r) => Some(%s), None => None }' % (text, value)

    def translate(self):
        for f in sorted(self.of):
            Function(self, f).translate()
            for at in self.loops.get(f, ()):
                try:
                    Function(self, f, at).translate()
                    self.entries.append((f, at))
                except Untranslated:
                    pass
        for crate, k in sorted(self.indirect):
            self.indirect_call(crate, k)
        for crate in range(self.count):
            self.ways_in(crate)

    def indirect_call(self, crate, k):
        """Calls what the table holds at `i`, if its type is `k`."""
        params, results = self.m.types[k]
        t = results[0] if results else None
        name, args = 'icall%d' % k, ['a%d' % i for i in range(len(params))]
        wide = [Value(a, p).wide() for a, p in zip(args, params)]
        at = {}
        for i, f in sorted(self.m.table.items()):
            if self.m.type(f) == (params, results) and f in self.of:
                at.setdefault(f, []).append(i)
        lines = ['    if d == 0 { c.why = o::RETRY; return None; }']
        arms = list(at.items())
        for n in range(0, len(arms), ARMS):
            lines.append('    match i {')
            for f, where in arms[n:n + ARMS]:
                text, is_word = self.call(crate, f, 'd' if self.of[f] <= crate else 'd - 1', args, wide)
                if is_word and t is None:
                    text = 'if %s.is_some() { Some(()) } else { None }' % text
                elif is_word and t in (I32, F32):
                    text = 'match %s { Some(r) => Some(num::lo(r)), None => None }' % text
                lines.append('        %s => return %s,' % (' | '.join(map(str, where)), text))
            lines += ['        _ => {}', '    }']
        lines += ['    c.why = o::RETRY;', '    None']
        head = signature(name, ['i: u32'] + ['%s: %s' % (a, WORD[p]) for a, p in zip(args, params)], WORD.get(t, '()'))
        self.text[crate].append((name, head + '\n' + '\n'.join(lines) + '\n}\n'))

    def ways_in(self, crate):
        """`enter`, which calls function `f` of the crate, and `resume`, which goes on in a big loop."""
        def one(name, params, key, arms):
            lines = ['    if d == 0 { c.why = o::RETRY; return None; }', '    match %s {' % key]
            lines += ['        %d => { %s }' % x for x in arms] + ['        _ => { c.why = o::RETRY; None }', '    }']
            self.text[crate].append((name, signature(name, params, 'u64') + '\n' + '\n'.join(lines) + '\n}\n'))
        fs = [f for f in sorted(self.of) if self.of[f] == crate]
        last = [(fs[min(n + ARMS, len(fs)) - 1], n // ARMS) for n in range(0, len(fs), ARMS)]
        for n in range(0, len(fs), ARMS):
            arms = []
            for f in fs[n:n + ARMS]:
                params = self.m.type(f)[0]
                args = [narrowed('a[%d]' % i, t) for i, t in enumerate(params)]
                check = 'if a.len() < %d { c.why = o::RETRY; return None; } ' % len(params) if params else ''
                arms.append((f, check + self.as_word(f, self.call(crate, f, 'd - 1', args, [])[0])))
            one('enter%d' % (n // ARMS), ['f: u32', 'a: &[u64]'], 'f', arms)
        lines = ['    if f <= %d { return enter%d(u, m, c, d, f, a); }' % x for x in last] + ['    c.why = o::RETRY;', '    None']
        self.text[crate].append(('enter', signature('enter', ['f: u32', 'a: &[u64]'], 'u64') + '\n' + '\n'.join(lines) + '\n}\n'))
        one('resume', ['at: u32', 'v: &[u64]'], 'at',
            [(at, self.as_word(f, 'g%d(u, m, c, d - 1, v)' % at)) for f, at in self.entries if self.of[f] == crate])

    # ---- The files

    def recursive(self, crate):
        """The functions that can reach themselves within the crate: only those have a size."""
        calls = {n: set(re.findall(r'(?<![:\w])((?:f|g|h|icall|enter)\d+)\(u, m, c', t)) for n, t in self.text[crate]}
        found = []
        for name in calls:
            seen, todo = set(), list(calls[name])
            while todo:
                x = todo.pop()
                if x not in seen:
                    seen.add(x)
                    todo += calls.get(x, ())
            if name in seen:
                found.append(name)
        return sorted(found)

    def sizes(self, crate):
        text = dict(self.text[crate])
        names = self.recursive(crate)
        if not names:
            return None
        lines = ['from RattleGenerated.Prelude use ℕ, ◌+◌, ◌*◌',
                 'from Rattle.%s%d.crate.given use %s' % (self.prefix, crate, ', '.join(n + '-size-type' for n in names))]
        for n in names:
            more = 7 if n[:5] == 'icall' else 5 - self.levels[n] if n[0] == 'h' else 6
            params = text[n][:text[n].index(' -> ')].count(': ') - 5
            lines.append('\nabbrev pub %s-size {𝓁} : %s-size-type {𝓁}\n%s-size _ _ _ _ _ d%s = 8 * d + %d'
                         % (n, n, n, ' _' * params, more))
        return HEAD % 'invariants' + '\n'.join(lines) + '\n'

    def top(self):
        crate_of = [str(self.of.get(f, 255)) for f in range(len(self.m.funcs))]
        loops = sorted((at, self.of[f]) for f, at in self.entries)
        def arms(by, call):
            return ''.join('        %s => %s%d::%s,\n' % (k, self.prefix, c, call) for k, c in by)
        return TOP % (sum_of(self.m.b), len(crate_of), ', '.join(crate_of), DEPTH, len(loops), ', '.join(str(at) for at, _ in loops),
                      arms(loops, 'resume(&Translated, m, c, DEPTH, at, v)').replace('        ', '            '),
                      arms([(k, k) for k in range(self.count)], 'enter(&Translated, m, c, d, f, a)'))

    def crate_text(self, k):
        """The Rattle code of crate `k`."""
        body = ('//! Written by `wasm/aot/translate.py`.\n#![targets("x86_64-linux")]\n#![total]\n\n'
                'use aot_ops::{self as o, Ctx, Up};\nuse wasm::num;\n\n')
        mine = [f for f in sorted(self.of) if self.of[f] == k]
        if any(f in self.exact.functions for f in mine):
            body = body.replace('use wasm::num;\n', 'use aot_exact as x;\nuse wasm::num;\n\n'
                                'ghost { from Rattle.aot_exact.specs use returned, trap, trapped };\n')
        for f in mine:
            if self.m.size(f) > BIG:
                types = self.m.type(f)[0] + self.m.body(f)[0]
                body += STRUCT.format(f=f, fields=', '.join('pub l%d: %s' % (i, WORD[t]) for i, t in enumerate(types)),
                                      words=', '.join(Value('l.l%d' % i, t).wide() for i, t in enumerate(types))) + '\n'
        if any(' up(u, ' in t for _, t in self.text[k]):
            body += UP
        # A module's names are whatever it says.
        named = {'f%d' % f: '// %s\n' % self.m.names[f] for f in mine if re.fullmatch(r'[\w.$-]+', self.m.names.get(f, ''))}
        return body + '\n'.join(named.get(n, '') + t for n, t in self.text[k])

    def write(self, out):
        def crate(name, deps, files, large=False):
            for path, text in files.items():
                if text is not None:
                    os.makedirs(os.path.dirname('%s/%s/%s' % (out, name, path)), exist_ok=True)
                    with open('%s/%s/%s' % (out, name, path), 'w') as f:
                        f.write(text)
            with open('%s/%s/BUILD.bazel' % (out, name), 'w') as f:
                f.write('load("@rattle//bazel:rules.bzl", "rattle_library")\n\nrattle_library(\n    name = "%s",\n%s'
                        '    deps = [\n%s        "@rattle//library/std",\n    ],\n)\n'
                        % (name, '    large = True,\n' if large else '', ''.join('        "%s",\n' % d for d in deps)))
        below = []
        for k in range(self.count):
            exact, specs = sorted(f for f in self.exact.functions if self.of[f] == k), SPECS
            if exact:
                text = '\n'.join(self.exact.text(f) for f in self.exact.in_order(exact))
                specs = SPECS.replace('\nmod _', '\n' + EXACTLY % ', '.join(self.exact.names(text)) + 'mod _', 1) + '\n' + text
            crate('%s%d' % (self.prefix, k), [OPS] + ([EXACT] if exact else []) + below + [WASM],
                  {'src/lib.rt': self.crate_text(k), 'specs/Lib.antt': specs, 'proofs/Lib.antt': PROOFS, 'proofs/Invariants.antt': self.sizes(k)},
                  sum(self.m.size(f) for f in self.of if self.of[f] == k) > LARGE)
            below.append('//%s%d' % (self.prefix, k))
        crate(self.prefix, [OPS] + below + [WASM], {
            'src/lib.rt': self.top(), 'proofs/Lib.antt': PROOFS,
            'proofs/Invariants.antt': HEAD % 'invariants' + 'from RattleGenerated.Prelude use ℕ, ◌+◌, ◌*◌\n'
            'from Rattle.' + self.prefix + '.crate.given use call-size-type, impl-Up-for-Translated-up-size-type\n\n'
            'abbrev pub impl-Up-for-Translated-up-size {𝓁} : impl-Up-for-Translated-up-size-type {𝓁}\n'
            'impl-Up-for-Translated-up-size _ _ _ d _ _ = 8 * d + 6\n\n'
            'abbrev pub call-size {𝓁} : call-size-type {𝓁}\ncall-size _ _ d _ _ = 8 * d + 7\n'})


def translated(m, fs, bytes_, prefix='aot'):
    """The crates for functions `fs`, without those that can't be translated, which are told."""
    fs = list(fs)
    while True:
        crates, bad = Crates(m, fs, bytes_, prefix), {}
        for f in fs:
            try:
                Function(crates, f).translate()
            except Untranslated as e:
                bad[f] = e
        if not bad:
            break
        for f, e in bad.items():
            print('left to the interpreter: %s (%s)' % (m.names.get(f, f), e))
            fs.remove(f)
    crates = Crates(m, fs, bytes_, prefix)
    crates.translate()
    return crates


def sum_of(b):
    """`wasm::native::sum`."""
    h, n = 0xcbf29ce484222325, len(b) // 8 * 8
    for w in [*struct.unpack('<%dQ' % (n // 8), b[:n]), *b[n:]]:
        h = (h ^ w) * 0x9e3779b97f4a7c15 % 2 ** 64
        h ^= h >> 32
    return h ^ len(b)


def main():
    a = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    a.add_argument('module')
    a.add_argument('out')
    a.add_argument('--bytes', type=int, default=110000)
    a.add_argument('--only')
    a.add_argument('--name', default='aot')
    a = a.parse_args()
    with open(a.module, 'rb') as f:
        m = Module(f.read())
    fs = range(m.imported, len(m.funcs))
    if a.only:
        with open(a.only) as f:
            names = set(f.read().split())
        fs = [f for f in fs if m.names.get(f) in names]
    crates = translated(m, fs, a.bytes, a.name)
    crates.write(a.out)
    for k in range(crates.count):
        mine = [f for f in crates.of if crates.of[f] == k]
        text = ''.join(t for _, t in crates.text[k])
        print('%s%d: %d functions, %d bytes of Wasm, %d lines, %d calls up' % (
            a.name, k, len(mine), sum(map(m.size, mine)), text.count('\n'), text.count(' up(u, ')))


if __name__ == '__main__':
    main()
