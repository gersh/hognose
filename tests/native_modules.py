"""Native code for many modules in one program, for run_native_wasm.py.

`build` translates each module and writes the package //wasm/aot/many: a runner of wasmspec's scripts that has the functions
of module K, which the first line of its input names, as native code. The package is built without proofs, since the
tests ask what the code computes, and its functions say nothing of that but for those of `exact.py`.
"""
import os
import re
import shlex
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT + '/wasm/aot')
sys.dont_write_bytecode = True
import translate
from reader import Module, leb

PACKAGE = ROOT + '/wasm/aot/many'
EACH = 60                       # modules in a crate


def number(n):
    out = bytearray()
    while True:
        out.append(n & 127 | (128 if n > 127 else 0))
        n >>= 7
        if not n:
            return bytes(out)


def sections(b):
    p = 8
    while p < len(b):
        size, at = leb(b, p + 1)
        yield b[p], b[at:at + size]
        p = at + size


def exports(b):
    """The exported functions: their names and numbers."""
    for kind, x in sections(b):
        if kind == 7:
            count, p = leb(x, 0)
            for _ in range(count):
                n, q = leb(x, p)
                k, p = leb(x, q + n + 1)
                if x[q + n] == 0:
                    yield x[q:q + n], k


def wrapped(b):
    """The module with each exported function called by a small one that is exported instead. The interpreter runs what
    is called from outside itself, so that only a function's callees run as native code."""
    m = Module(b)
    extra, kept = [], []

    def export(x):
        count, p = leb(x, 0)
        out = b''
        for _ in range(count):
            n, q = leb(x, p)
            kind, (k, end) = x[q + n], leb(x, q + n + 1)
            if kind == 0:
                # It stays exported too: `ref.func` may only name a function that something else does.
                own = b'\0%d' % len(extra)
                kept.append(number(len(own)) + own + b'\0' + number(k))
                extra.append(k)
                k = len(m.funcs) + len(extra) - 1
            out += x[p:q + n + 1] + number(k)
            p = end
        return number(count + len(kept)) + out + b''.join(kept)

    def more(x, items):
        count, p = leb(x, 0)
        return number(count + len(items)) + x[p:] + b''.join(items)

    def body(f):
        code = b'\0' + b''.join(b'\x20' + number(i) for i in range(len(m.type(f)[0]))) + b'\x10' + number(f) + b'\x0b'
        return number(len(code)) + code
    parts = [(k, export(x) if k == 7 else x) for k, x in sections(b)]
    if not any(k == 3 for k, _ in parts):
        return b
    parts = [(k, more(x, [number(m.funcs[f]) for f in extra]) if k == 3 else more(x, [body(f) for f in extra]) if k == 10 else x)
             for k, x in parts]
    return b[:8] + b''.join(bytes([k]) + number(len(x)) + x for k, x in parts)


def rust(m, name):
    """Module `m`'s functions as a Rattle module, or None if there are none."""
    found = translate.translated(m, range(m.imported, len(m.funcs)), 1 << 30)
    if not found.of:
        return None, 0
    found.exact.claims = lambda f: []
    found = translate.Crates(m, sorted(found.of), 1 << 30, 'aot')
    found.exact.claims = lambda f: []
    found.translate()
    head = re.compile(r'^(//!|#!\[).*\n', re.M)
    out = [head.sub('', found.top())]
    for k in range(found.count):
        uses = ''.join('use super::aot%d;\n' % i for i in range(k))
        text = found.crate_text(k).replace('ghost { from Rattle.aot_exact.specs use returned, trap, trapped };\n', '')
        out.append('pub mod aot%d {\n%s%s}\n' % (k, uses, head.sub('', text)))
    return 'pub mod %s {\n%s}\n' % (name, '\n'.join(out)), len(found.of)


MAIN = '''//! A runner of wasmspec's scripts with native code for many modules (tests/native_modules.py).
use wasm::native::{self, Ctx, Native};

#[derive(Drop)]
pub struct Many { k: u32 }

impl Native for Many {
    fn of(&self) -> u64 { match self.k { %(of)s _ => 0 } }
    fn has(&self, f: u32) -> bool { match self.k { %(has)s _ => false } }
    fn loops(&self) -> &'static [u32] { match self.k { %(loops)s _ => &[] } }
    fn run(&self, m: &mut [u8], c: &mut Ctx, f: u32, a: &[u64]) -> Option<u64> { match self.k { %(run)s _ => { c.why = native::RETRY; None } } }
    fn resume(&self, m: &mut [u8], c: &mut Ctx, at: u32, v: &[u64]) -> Option<u64> { match self.k { %(resume)s _ => { c.why = native::RETRY; None } } }
}

#[unconfined]
fn main() -> u8 {
    let Some(input) = cli::read_input() else { return cli::CALL_FAILED };
    let mut k: u32 = 0;
    let mut i: usize = 0;
    while i < input.len() && input[i] != b'\\n' {
        k = k * 10 + (input[i] - b'0') as u32;
        i += 1;
    }
    cli::write_output(&wasmscript::run(&Many { k }, &input[i + 1..]))
}
'''


def build(modules):
    """The runner's path, and how many functions of each module it has."""
    shutil.rmtree(PACKAGE, ignore_errors=True)
    os.makedirs(PACKAGE + '/src')
    counts, crates = [], {}
    for k, b in enumerate(modules):
        text, count = None, 0
        try:
            text, count = rust(Module(b), 'm%d' % k)
        except (IndexError, KeyError, NotImplementedError) as e:
            print('not translated: module %d, %r' % (k, e))
        counts.append(count)
        if count:
            crates.setdefault(k // EACH, []).append(text)
    rules = ['load("@rattle//bazel:rules.bzl", "rattle_binary", "rattle_library")\n']
    deps = ['//wasm/aot/exact:aot_exact', '//wasm/aot/ops:aot_ops', '//wasm', '@rattle//library/std']
    for c, texts in crates.items():
        os.makedirs('%s/c%d/src' % (PACKAGE, c))
        os.makedirs('%s/c%d/specs' % (PACKAGE, c))
        with open('%s/c%d/src/lib.rt' % (PACKAGE, c), 'w') as f:
            f.write('#![targets("x86_64-linux")]\n#![total]\n\n' + '\n'.join(texts))
        with open('%s/c%d/specs/Lib.antt' % (PACKAGE, c), 'w') as f:
            f.write(translate.SPECS)
        with open('%s/c%d/BUILD.bazel' % (PACKAGE, c), 'w') as f:
            f.write(rules[0] + '\nrattle_library(\n    name = "c%d",\n    visibility = ["//visibility:public"],\n    deps = %r,\n)\n' % (c, deps))
    arms = {}
    for what, call in [('of', 'of()'), ('has', 'has(f)'), ('loops', 'loops()'), ('run', 'run(m, c, f, a)'), ('resume', 'resume(m, c, at, v)')]:
        arms[what] = ' '.join('%d => c%d::m%d::Translated.%s,' % (k, k // EACH, k, call) for k, n in enumerate(counts) if n)
    with open(PACKAGE + '/src/main.rt', 'w') as f:
        f.write(MAIN % arms)
    with open(PACKAGE + '/BUILD.bazel', 'w') as f:
        f.write(rules[0] + '\nrattle_binary(\n    name = "many",\n    proved = False,\n    deps = %r,\n)\n' % (
            deps + ['//cli', '//wasmspec/script:wasmscript'] + ['//wasm/aot/many/c%d' % c for c in crates]))
    command = shlex.split(os.environ.get('BUILD', 'bazel build -c opt'))
    if subprocess.run(command + ['//wasm/aot/many'], cwd=ROOT).returncode != 0:
        sys.exit('the runner does not build')
    return ROOT + '/bazel-bin/wasm/aot/many/many', counts
