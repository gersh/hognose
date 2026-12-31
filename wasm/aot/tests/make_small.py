#!/usr/bin/env python3
"""make_small.py: writes small.wasm, the module of the translator's tests, beside this file.

It has a function for each instruction that is translated (named after its opcode), one for each kind of control and of
pause, and functions of random structured code, one of them large enough to be split in parts. Needs `wasm-tools`. The
module is kept in the repository, so that a build needs neither this script nor that tool.
"""
import os
import random
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from reader import F32, F64, I32, I64
import translate as t

NAME = {I32: 'i32', I64: 'i64', F32: 'f32', F64: 'f64'}
MEMORY = 'load load load load load8_s load8_u load16_s load16_u load8_s load8_u load16_s load16_u load32_s load32_u'.split()
STORES = 'store store store store store8 store16 store8 store16 store32'.split()
STORE_TYPE = [I32, I64, F32, F64, I32, I32, I64, I64, I64]
INT = 'clz ctz popcnt add sub mul div_s div_u rem_s rem_u and or xor shl shr_s shr_u rotl rotr'.split()
FLOAT = 'abs neg ceil floor trunc nearest sqrt add sub mul div min max copysign'.split()
MIXED = '''i32.wrap_i64 i32.trunc_f32_s i32.trunc_f32_u i32.trunc_f64_s i32.trunc_f64_u i64.extend_i32_s i64.extend_i32_u
 i64.trunc_f32_s i64.trunc_f32_u i64.trunc_f64_s i64.trunc_f64_u f32.convert_i32_s f32.convert_i32_u f32.convert_i64_s
 f32.convert_i64_u f32.demote_f64 f64.convert_i32_s f64.convert_i32_u f64.convert_i64_s f64.convert_i64_u
 f64.promote_f32 i32.reinterpret_f32 i64.reinterpret_f64 f32.reinterpret_i32 f64.reinterpret_i64 i32.extend8_s
 i32.extend16_s i64.extend8_s i64.extend16_s i64.extend32_s'''.split()
SHORT = {'i32': I32, 'i64': I64, 'f32': F32, 'f64': F64}


def numeric():
    """Each numeric instruction's name, its operands' types and its result's, by opcode."""
    ops = {0x45: ('i32.eqz', [I32], I32), 0x50: ('i64.eqz', [I64], I32)}
    ints = 'eq ne lt_s lt_u gt_s gt_u le_s le_u ge_s ge_u'.split()
    for k, n in enumerate(ints):
        ops[0x46 + k], ops[0x51 + k] = ('i32.' + n, [I32] * 2, I32), ('i64.' + n, [I64] * 2, I32)
    for k, n in enumerate('eq ne lt gt le ge'.split()):
        ops[0x5b + k], ops[0x61 + k] = ('f32.' + n, [F32] * 2, I32), ('f64.' + n, [F64] * 2, I32)
    for k, n in enumerate(INT):
        for start, ty in ((0x67, I32), (0x79, I64)):
            ops[start + k] = (NAME[ty] + '.' + n, [ty] * (1 if k < 3 else 2), ty)
    for k, n in enumerate(FLOAT):
        for start, ty in ((0x8b, F32), (0x99, F64)):
            ops[start + k] = (NAME[ty] + '.' + n, [ty] * (1 if k < 7 else 2), ty)
    for k, n in enumerate(MIXED):
        parts = n.replace('.', '_').split('_')
        from_ = next((SHORT[p] for p in parts[1:] if p in SHORT), SHORT[parts[0]])
        ops[0xa7 + k] = (n, [from_], SHORT[parts[0]])
    return ops


def plain_functions():
    for op, (name, params, result) in sorted(numeric().items()):
        gets = ' '.join('(local.get %d)' % i for i in range(len(params)))
        yield '(func (export "n%x") (param %s) (result %s) (%s %s))' % (
            op, ' '.join(NAME[p] for p in params), NAME[result], name, gets)
    for k, n in enumerate(MEMORY):
        ty = NAME[t.LOAD[0x28 + k][0]]
        yield '(func (export "m%x") (param i32) (result %s) (%s.%s offset=%d (local.get 0)))' % (0x28 + k, ty, ty, n, 3 * k)
    for k, n in enumerate(STORES):
        ty = NAME[STORE_TYPE[k]]
        yield '(func (export "m%x") (param i32 %s) (%s.%s offset=%d (local.get 0) (local.get 1)))' % (0x36 + k, ty, ty, n, 5 * k)


CONTROL = r'''
(func $sum (export "sum") (param $n i32) (result i64) (local $s i64)
  (loop $l (if (local.get $n) (then
    (local.set $s (i64.add (local.get $s) (i64.extend_i32_u (local.get $n))))
    (local.set $n (i32.sub (local.get $n) (i32.const 1)))
    (br $l))))
  (local.get $s))
(func (export "nested") (param $n i32) (param $m i32) (result i32) (local $i i32) (local $j i32) (local $s i32)
  (block $out (result i32)
    (loop $a
      (drop (br_if $out (local.get $s) (i32.ge_u (local.get $i) (local.get $n))))
      (local.set $j (i32.const 0))
      (block $b (loop $c
        (br_if $b (i32.ge_u (local.get $j) (local.get $m)))
        (local.set $s (i32.add (i32.mul (local.get $s) (i32.const 7)) (i32.xor (local.get $i) (local.get $j))))
        (local.set $j (i32.add (local.get $j) (i32.const 1)))
        (br_if $a (i32.and (i32.gt_u (local.get $s) (i32.const 0xf0000000))
          (local.tee $i (i32.add (local.get $i) (i32.const 0)))))
        (br $c)))
      (local.set $i (i32.add (local.get $i) (i32.const 1)))
      (br $a))
    (unreachable)))
(func (export "table") (param $i i32) (result i32)
  (block $d (result i32) (block $c (result i32) (block $b (result i32) (block $a (result i32)
    (br_table $a $b $c $a $d $c $b (i32.const 100) (local.get $i)))
    (return (i32.add (i32.const 1000))))
    (i32.add (i32.const 5)))
    (i32.mul (i32.const 3))))
(func (export "ifs") (param $x i32) (param $y f64) (result f64) (local $z f64)
  (if (result f64) (i32.lt_s (local.get $x) (i32.const 0))
    (then (if (i32.eq (local.get $x) (i32.const -1)) (then (return (f64.neg (local.get $y)))))
      (f64.add (local.get $y) (f64.const 0.5)))
    (else (block $b (result f64)
      (if (i32.gt_u (local.get $x) (i32.const 10)) (then (br $b (f64.const 2.5))) (else (local.set $z (local.get $y))))
      (f64.mul (local.get $z) (f64.convert_i32_s (local.get $x)))))))
(func $fib (export "fib") (param $n i32) (result i32)
  (if (result i32) (i32.lt_u (local.get $n) (i32.const 2)) (then (local.get $n))
    (else (i32.add (call $fib (i32.sub (local.get $n) (i32.const 1))) (call $fib (i32.sub (local.get $n) (i32.const 2)))))))
(func $even (export "even") (param $n i32) (result i32)
  (if (result i32) (local.get $n) (then (call $odd (i32.sub (local.get $n) (i32.const 1)))) (else (i32.const 1))))
(func $odd (param $n i32) (result i32)
  (if (result i32) (local.get $n) (then (call $even (i32.sub (local.get $n) (i32.const 1)))) (else (i32.const 0))))
(func $deep (export "deep") (param $n i64) (result i64) (local $m i64)
  (local.set $m (i64.mul (local.get $n) (i64.const 3)))
  (if (result i64) (i64.eqz (local.get $n)) (then (i64.const 11))
    (else (i64.add (local.get $m) (call $deep (i64.sub (local.get $n) (i64.const 1)))))))
(func $endless (export "endless") (param $n i32) (result i32)
  (i32.add (call $endless (i32.add (local.get $n) (i32.const 1))) (i32.const 1)))
(func (export "hosts") (param $n i32) (result i32) (local $s i32)
  (loop $l (result i32)
    (local.set $s (i32.add (i32.mul (local.get $s) (i32.const 3))
      (i32.sub (call $h (i32.add (local.get $n) (local.get $s))) (local.get $n))))
    (call $say (local.get $s))
    (local.set $n (i32.sub (local.get $n) (i32.const 1)))
    (br_if $l (i32.gt_s (local.get $n) (i32.const 0)))
    (local.get $s)))
(func $under (export "under") (param $n i32) (param $x f32) (result f32)
  (if (result f32) (local.get $n)
    (then (f32.add (call $under (i32.sub (local.get $n) (i32.const 1)) (f32.mul (local.get $x) (f32.const 1.5)))
      (f32.convert_i32_u (i32.rem_u (call $h (local.get $n)) (i32.const 1000)))))
    (else (f32.convert_i32_s (i32.shr_s (call $h (i32.trunc_sat_f32_s (local.get $x))) (i32.const 8))))))
;; The host, now and then. And the large function again, from below it, as often as the budget at 20000 allows.
(func $ask (param $x i32) (result i32)
  (if (result i32) (i32.eq (i32.and (local.get $x) (i32.const 31)) (i32.const 5))
    (then (i32.add (call $h (local.get $x)) (i32.const 1))) (else (i32.mul (local.get $x) (i32.const 3)))))
(func $again (param $x i32) (result i32) (local $left i32)
  (local.set $left (i32.load (i32.const 20000)))
  (if (result i32) (i32.gt_s (local.get $left) (i32.const 0))
    (then (i32.store (i32.const 20000) (i32.sub (local.get $left) (i32.const 1)))
      (i32.xor (call $big (local.get $x) (local.get $left)) (i32.const 0x55)))
    (else (local.get $x))))
(func (export "budget") (param i32) (i32.store (i32.const 20000) (local.get 0)))
(func $t0 (param i32) (result i32) (i32.add (local.get 0) (i32.const 1)))
(func $t1 (param i32) (result i32) (i32.mul (call $h (local.get 0)) (i32.const 5)))
(func $t2 (param i64) (result i64) (i64.add (local.get 0) (i64.const 1)))
(func $t3 (param i32) (global.set $g1 (local.get 0)))
(func (export "indirect") (param $i i32) (param $x i32) (result i32)
  (i32.sub (local.get $x) (call_indirect (type $one) (i32.add (local.get $x) (i32.const 7)) (local.get $i))))
(func (export "indirect64") (param $i i32) (param $x i64) (result i64)
  (call_indirect (type $one64) (local.get $x) (local.get $i)))
(func (export "indirect0") (param $i i32) (param $x i32)
  (call_indirect (type $none) (local.get $x) (local.get $i)))
(func $grow (param $n i32) (result i32) (memory.grow (local.get $n)))
(func (export "grown") (param $n i32) (result i32) (local $was i32)
  (local.set $was (call $grow (local.get $n)))
  (if (i32.eq (local.get $was) (i32.const -1)) (then (return (i32.const -1))))
  (i32.store (i32.mul (local.get $was) (i32.const 65536)) (local.get $n))
  (i32.add (i32.mul (memory.size) (i32.const 1000)) (i32.load (i32.mul (local.get $was) (i32.const 65536)))))
(func (export "copy") (param i32 i32 i32) (memory.copy (local.get 0) (local.get 1) (local.get 2)))
(func (export "fill") (param i32 i32 i32) (memory.fill (local.get 0) (local.get 1) (local.get 2)))
(func (export "select") (param i64 i64 i32) (result i64) (select (local.get 0) (local.get 1) (local.get 2)))
(func (export "typed") (param f64 f64 i32) (result f64) (select (result f64) (local.get 0) (local.get 1) (local.get 2)))
(func (export "tee") (param $a i32) (param $b i32) (result i32)
  (i32.add (local.get $a) (i32.mul (local.tee $a (i32.add (local.get $a) (local.get $b))) (local.get $a))))
(func (export "tees") (param $a i32) (param $b i32) (result i32) (local $n i32)
  (local.set $n (i32.const 2))
  (loop $l (local.set $b (i32.sub (local.get $a) (i32.mul (local.tee $a (i32.add (local.get $a) (local.get $b))) (local.get $b))))
    (br_if $l (local.tee $n (i32.sub (local.get $n) (i32.const 1)))))
  (local.get $b))
;; These three are proved to compute what they say, as exact.py claims: branches, both ways of an `if`, and calls.
(func $clamp (export "clamp") (param $x i32) (param $most i32) (result i32)
  (block $b (br_if $b (i32.le_u (local.get $x) (local.get $most))) (local.set $x (local.get $most))) (local.get $x))
(func $larger (export "larger") (param $a i64) (param $b i64) (result i64)
  (block $b (result i64)
    (if (result i64) (i64.lt_s (local.get $a) (local.get $b)) (then (br $b (local.get $b))) (else (local.get $a)))))
(func (export "kept") (param $at i32) (param $x i32) (param $most i32) (result i64)
  (i32.store offset=8 (local.get $at) (call $clamp (local.get $x) (local.get $most)))
  (if (i32.eqz (local.get $x)) (then (return (i64.const -1))))
  (call $larger (i64.load32_u offset=8 (local.get $at)) (i64.extend_i32_s (i32.load8_s offset=8 (local.get $at)))))
(func (export "globals") (param i32) (result i32)
  (global.set $g0 (i32.sub (global.get $g0) (local.get 0)))
  (global.set $g1 (call $h (global.get $g0)))
  (i32.xor (global.get $g0) (global.get $g1)))
(func (export "dead") (param i32) (result i32)
  (block $b (br_if $b (local.get 0)) (return (i32.const 7)) (drop (i32.add (i32.const 1))) (loop (br 0)) (unreachable))
  (local.get 0) (nop) (i32.const 9) (drop))
(func (export "saturate") (param f64) (result i32) (i32.trunc_sat_f64_s (local.get 0)))
(func (export "saturate64") (param f32) (result i64) (i64.trunc_sat_f32_u (local.get 0)))
(func (export "unreachable") (param i32) (if (local.get 0) (then (unreachable))))
'''


class Random:
    """A function of random structured code that always ends."""
    def __init__(self, seed, statements, depth):
        self.r, self.depth, self.loops, self.labels = random.Random(seed), depth, 0, []
        self.types = [I32] * 6 + [I64] * 3 + [F64] * 2
        self.body = [self.statement(0) for _ in range(statements)]

    def local(self, ty):
        return self.r.choice([i for i, x in enumerate(self.types) if x == ty])

    def expr(self, ty, n=0):
        r = self.r
        if n > 3 or r.random() < 0.25:
            if r.random() < 0.7:
                return '(local.get %d)' % self.local(ty)
            return '(%s.const %d)' % (NAME[ty], r.choice([0, 1, 2, -1, 8, 255, 65535, r.randrange(-2 ** 31, 2 ** 31)]))
        k = r.random()
        if ty == I32 and k < 0.15:
            return '(i32.wrap_i64 %s)' % self.expr(I64, n + 1)
        if ty == I32 and k < 0.3:
            op = r.choice(['i32.eq', 'i32.lt_s', 'i32.gt_u', 'i32.ge_s', 'i32.ne'])
            return '(%s %s %s)' % (op, self.expr(I32, n + 1), self.expr(I32, n + 1))
        if ty == I32 and k < 0.38:
            return '(i32.load offset=%d (i32.and %s (i32.const 0x3ffc)))' % (r.randrange(64), self.expr(I32, n + 1))
        if ty == I32 and k < 0.42:
            return '(call $%s %s)' % (r.choice(['ask', 'ask', 'again']), self.expr(I32, n + 1))
        if ty == I32 and k < 0.46:
            return '(if (result i32) %s (then %s) (else %s))' % tuple(self.expr(I32, n + 1) for _ in range(3))
        if ty == I32 and k < 0.5:
            return '(f64.lt %s %s)' % (self.expr(F64, n + 1), self.expr(F64, n + 1))
        if ty == I64 and k < 0.2:
            return '(i64.extend_i32_s %s)' % self.expr(I32, n + 1)
        if ty == F64 and k < 0.3:
            return '(f64.convert_i32_s %s)' % self.expr(I32, n + 1)
        if ty == F64:
            return '(f64.%s %s %s)' % (r.choice(['add', 'sub', 'mul']), self.expr(F64, n + 1), self.expr(F64, n + 1))
        op = r.choice('add sub mul and or xor shl shr_s shr_u rotl'.split())
        return '(%s.%s %s %s)' % (NAME[ty], op, self.expr(ty, n + 1), self.expr(ty, n + 1))

    def some(self, depth):
        return ' '.join(self.statement(depth) for _ in range(self.r.randrange(1, 5)))

    def statement(self, depth):
        r, k = self.r, self.r.random()
        if depth >= self.depth or k < 0.45:
            ty = r.choice([I32, I32, I32, I64, F64])
            return '\n(local.set %d %s)' % (self.local(ty), self.expr(ty))
        if k < 0.52:
            return '\n(i32.store offset=%d (i32.and %s (i32.const 0x3ffc)) %s)' % (r.randrange(64), self.expr(I32), self.expr(I32))
        if k < 0.56:
            return '\n(global.set $g1 %s)' % self.expr(I32)
        if k < 0.6 and self.labels:
            return '\n(br_if %s %s)' % (r.choice(self.labels), self.expr(I32))
        if k < 0.62 and depth:
            return '\n(if (i32.eq %s (i32.const 77)) (then (return %s)))' % (self.expr(I32), self.expr(I32))
        if k < 0.75:
            return '\n(if %s (then %s) (else %s))' % (self.expr(I32), self.some(depth + 1), self.some(depth + 1))
        name = '$x%d' % r.randrange(10 ** 9)
        if k < 0.87:
            self.labels.append(name)
            text = '\n(block %s %s)' % (name, self.some(depth + 1))
            self.labels.pop()
            return text
        counter = len(self.types) + self.loops
        self.loops += 1
        return '\n(local.set %d (i32.const %d)) (loop %s %s (br_if %s (local.tee %d (i32.sub (local.get %d) (i32.const 1)))))' % (
            counter, r.randrange(1, 6), name, self.some(depth + 1), name, counter, counter)

    def text(self, name):
        types = ' '.join(NAME[x] for x in self.types[2:] + [I32] * self.loops)
        out = ' '.join(['(local.get 1)', '(i32.xor (local.get 0))', '(i32.xor (local.get 3))'])
        return '(func $%s (export "%s") (param i32 i32) (result i32) (local %s) %s\n%s)' % (name, name, types, ' '.join(self.body), out)


def wrapped(text):
    """The functions, each exported one through another that only calls it: the interpreter runs what is called first."""
    exported = re.compile(r'\(func (\$\w+ )?\(export "(\w+)"\)((?: \((?:param|result)[^)]*\))*)')
    out = []

    def rename(found):
        name, sig = found[1] or '$f_%s ' % found[2], found[3]
        params = re.findall(r'\bi32|\bi64|\bf32|\bf64', ' '.join(re.findall(r'\(param[^)]*\)', sig)))
        result = re.search(r'\(result[^)]*\)', sig)
        out.append('(func (export "%s") (param %s) %s (call %s %s))' % (
            found[2], ' '.join(params), result[0] if result else '', name, ' '.join('(local.get %d)' % i for i in range(len(params)))))
        return '(func ' + name + sig
    return exported.sub(rename, text) + '\n'.join(['', *out])


def main():
    functions = list(plain_functions()) + [CONTROL]
    functions += [Random(seed, 6, 3).text('r%d' % seed) for seed in range(8)]
    # One in a loop of its own, and large: it is split, and the loop can be entered after a pause. Two locals live only
    # from one turn to the next, so that entering it with a wrong one shows in the result.
    big = Random(100, 45, 4)
    turns, sum_, last = (len(big.types) + big.loops + i for i in range(3))
    big.loops += 3
    big.body = ['(local.set %d (i32.const 5)) (loop $turns' % turns, *big.body, """
(local.set {1} (i32.add (i32.mul (local.get {1}) (i32.const 31)) (i32.xor (local.get 0) (local.get {2}))))
(local.set {2} (i32.add (local.get {2}) (local.get {0})))
(br_if $turns (local.tee {0} (i32.sub (local.get {0}) (i32.const 1)))))
(local.set 1 (i32.xor (local.get 1) (local.get {1})))""".format(turns, sum_, last)]
    functions.append(big.text('big'))
    # Three loops that can be entered, one in another, and a pause may come where the innermost is entered: what the
    # others have before it must not run again.
    both = Random(101, 75, 4)
    first, outer, inner, sum_ = (len(both.types) + both.loops + i for i in range(4))
    both.loops += 4
    head, foot = """(local.set {0} (i32.const {2})) (loop
(local.set {1} (i32.add (i32.mul (local.get {1}) (i32.const 31)) (i32.add (local.get 0) (i32.const {2}))))""", """
(local.set {1} (i32.add (i32.mul (local.get {1}) (i32.const 17)) (i32.xor (local.get 0) (local.get 1))))
(br_if 0 (local.tee {0} (i32.sub (local.get {0}) (i32.const 1)))))"""
    loops = [(first, 2), (outer, 3), (inner, 4)]
    both.body = [head.format(i, sum_, n) for i, n in loops] + both.body + [foot.format(i, sum_) for i, _ in loops[::-1]]
    both.body.append('(local.set 1 (i32.xor (local.get 1) (local.get %d)))' % sum_)
    functions.append(both.text('both'))
    text = '''(module
(type $one (func (param i32) (result i32)))
(type $one64 (func (param i64) (result i64)))
(type $none (func (param i32)))
(import "env" "h" (func $h (param i32) (result i32)))
(import "env" "say" (func $say (param i32)))
(memory (export "memory") 1 4)
(global $g0 (mut i32) (i32.const 1000))
(global $g1 (mut i32) (i32.const 0))
(table 8 funcref)
(elem (i32.const 1) $t0 $t1 $t2 $t3 $t0)
(data (i32.const 16) "\\80\\ff\\00\\7f\\01\\02\\03\\84\\f0\\0f\\aa\\55\\12\\34\\56\\78")
%s)
''' % wrapped('\n'.join(functions))
    done = subprocess.run(['wasm-tools', 'parse', '-', '-o', HERE + '/small.wasm'], input=text.encode())
    if done.returncode == 0:
        done = subprocess.run(['wasm-tools', 'strip', '-a', HERE + '/small.wasm', '-o', HERE + '/small.wasm'])
    sys.exit(done.returncode)


if __name__ == '__main__':
    main()
