#!/usr/bin/env python3
"""run_aot_stack.py [PROGRAM...]: how much stack translated functions can take, from the programs' machine code.

A call of a Wasm function lowers the depth that `wasm/aot/translate.py` passes on, and at depth 0 native code hands over to the
interpreter, which keeps its frames on the heap. So this takes the size of each compiled function's frame and the calls
between them from `objdump`, and looks for the most that DEPTH calls can add up to. A call that the compiler has put
into its caller counts as none, so the true chain is shorter. A thread's stack is 8 MB by default, that of the
browser's worker too, and more than half of it fails.
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT + '/wasm/aot')
sys.dont_write_bytecode = True
from translate import DEPTH

LIMIT = 4 << 20
PROGRAMS = ['jspage', 'jsrun', 'gui', 'browse']


def frames(program):
    """Each function's frame in bytes, and what it calls."""
    size, calls, name = {}, collections.defaultdict(set), None
    text = subprocess.Popen(['objdump', '-d', '--no-show-raw-insn', program], stdout=subprocess.PIPE, text=True)
    for line in text.stdout:
        if m := re.match(r'[0-9a-f]+ <(.*)>:', line):
            name = m[1]
            size[name] = 8
        elif m := re.search(r'\tsub\s+\$0x([0-9a-f]+),%rsp', line):
            size[name] += int(m[1], 16)
        elif '\tpush' in line:
            size[name] += 8
        elif m := re.search(r'\t(?:call|jmp)\w*\s+[0-9a-f]+ <([^+>]*)>', line):
            calls[name].add(m[1])
    return size, calls


def most(size, calls):
    native = [n for n in size if re.search(r'(engine|qjs)\d*(::|\d)|Translated', n)]
    functions = {n for n in native if re.search(r'(::|\d)f\d+(\W|$)', n)}
    # What isn't translated is a helper, which calls little.
    inside = set(native)
    helpers = {n: max([size.get(c, 0) + 1024 for c in calls[n] if c not in inside] or [0]) for n in native}

    def deeper(n, c):
        """Whether `n` gives `c` a lower depth than its own. A call into a crate above goes through `up` and `call`, with
        the depth of the function that `call` picks."""
        if re.search(r'::(up|call)(\W|$)', c):
            return not re.search(r'::up(\W|$)', n)
        return c in functions and not re.search(r'::call(\W|$)', n)
    before = dict.fromkeys(native, 0)
    for _ in range(DEPTH + 1):
        now = {}

        def cost(n, above):
            if n not in now:
                if n in above:
                    sys.exit('%s calls itself without a call of a Wasm function' % n)
                now[n] = size[n] + max([helpers[n]] + [
                    before[c] if deeper(n, c) else cost(c, above | {n}) for c in calls[n] if c in inside])
            return now[n]
        for n in native:
            cost(n, frozenset())
        before = now
    return len(functions), max(before.values())


def main():
    bad = 0
    for program in sys.argv[1:] or [ROOT + '/bazel-bin/%s/%s' % (n, n) for n in PROGRAMS]:
        count, bytes_ = most(*frames(program))
        ok = count > 500 and bytes_ <= LIMIT
        bad += not ok
        print('%s %s: %d translated functions, at most %d bytes of stack at depth %d' % (
            'pass' if ok else 'FAIL', os.path.basename(program), count, bytes_, DEPTH))
    sys.exit(bad > 0)


main()
