#!/usr/bin/env python3
"""Robustness and scaling check for the html5tok binary (test code, outside the proof boundary).

1. Fuzz: random byte strings and random mixes of HTML fragments, in every initial state. Each run must
   exit with status 0 and print well-formed output lines.
2. Scaling: large adversarial inputs, timed, to show the cost per byte stays flat.

Usage: stress.py BINARY [--runs N] [--seed S]
"""
import argparse
import random
import subprocess
import time

STATES = [[], ["plaintext"], ["rcdata", "title"], ["rawtext", "style"], ["script", "script"], ["cdata"]]
FRAGMENTS = [b"<", b">", b"</", b"/>", b"<!", b"<!--", b"-->", b"--!>", b"<!DOCTYPE", b" PUBLIC", b" SYSTEM",
             b'"', b"'", b"=", b"&", b"&amp", b"&amp;", b"&#", b"&#x", b"&#X1F600;", b"&#0;", b"&notin",
             b"<![CDATA[", b"]]>", b"<?", b"?>", b"<script>", b"</script>", b"<!--<script>", b"\x00",
             b"\r\n", b"\r", b"\t", b" ", b"a", b"Z", b"\xef\xbf\xbf", b"\xc2\x80", b"\xff", b"\xf0\x9f\x98"]
TAGS = (b"S", b"A", b"E", b"M", b"C", b"D", b"P", b"!")


def run(binary, data, state):
    proc = subprocess.run([binary, *state], input=data, capture_output=True, timeout=300)
    if proc.returncode != 0:
        raise SystemExit(f"exit {proc.returncode} on {data[:80]!r} in {state}")
    for line in proc.stdout.splitlines():
        if not line.startswith(TAGS):
            raise SystemExit(f"bad output line {line[:80]!r} on {data[:80]!r} in {state}")
    return proc.stdout


def fuzz(binary, runs, rng):
    for i in range(runs):
        if i % 2:
            data = bytes(rng.randrange(256) for _ in range(rng.randrange(200)))
        else:
            data = b"".join(rng.choice(FRAGMENTS) for _ in range(rng.randrange(60)))
        run(binary, data, rng.choice(STATES))
    print(f"fuzz: {runs} runs, all exited 0 with well-formed output")


def scaling(binary):
    cases = {
        "plain text": b"hello world ",
        "many tags": b"<a href='x' id=y>t</a>",
        "many attributes, one tag": None,
        "unclosed comment": b"<!-- a -",
        "ampersands": b"&",
        "named references": b"&notin;&amp",
        "numeric references": b"&#x1F600;&#128;",
        "script escapes": b"<!--<script>-",
        "random bytes": None,
    }
    rng = random.Random(1)
    print("| Input | 1 MB | 8 MB | ratio |")
    print("|---|---:|---:|---:|")
    for name, unit in cases.items():
        times = []
        for size in (1 << 20, 8 << 20):
            if name == "many attributes, one tag":
                count = size // 8
                data = b"<a " + b" ".join(b"a%d=1" % k for k in range(count))
                data = data[:size] + b">"
            elif name == "random bytes":
                data = rng.randbytes(size)
            else:
                data = (unit * (size // len(unit) + 1))[:size]
            start = time.perf_counter()
            run(binary, data, [])
            times.append(time.perf_counter() - start)
        print(f"| {name} | {times[0]:.2f} s | {times[1]:.2f} s | {times[1] / times[0]:.1f}× |")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary")
    parser.add_argument("--runs", type=int, default=20000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    fuzz(args.binary, args.runs, random.Random(args.seed))
    scaling(args.binary)


if __name__ == "__main__":
    main()
