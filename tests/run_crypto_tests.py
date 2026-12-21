#!/usr/bin/env python3
"""Checks the proved primitives of `crypto` (through `cryptodump`) against Python (test code).

SHA-256 against hashlib: the NIST FIPS 180-4 example messages, every length from 0 to 200 (every
padding case), random inputs and one million `a`s. Multiplication modulo 2 ^ 255 - 19 against
Python's integers: random limbs below 2 ^ 52, all-largest limbs, zeros and ones.

Usage: tests/run_crypto_tests.py [--binary PATH]
"""
import argparse
import hashlib
import random
import subprocess
import sys
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default="bazel-bin/cryptodump/cryptodump")
    args = ap.parse_args()
    rng = random.Random(180_4)
    cases = [
        b"",
        b"abc",
        b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq",
        b"abcdefghbcdefghicdefghijdefghijkefghijklfghijklmghijklmnhijklmnoijklmnopjklmnopqklmnopqrlmnopqrsmnopqrstnopqrstu",
        b"a" * 1_000_000,
    ]
    cases += [bytes(rng.randrange(256) for _ in range(n)) for n in range(201)]
    cases += [bytes(rng.randrange(256) for _ in range(rng.randrange(1, 70_000))) for _ in range(40)]
    failed = 0
    started = time.monotonic()
    for m in cases:
        got = subprocess.run([args.binary, "sha256"], input=m, capture_output=True, check=True).stdout
        want = (hashlib.sha256(m).hexdigest() + "\n").encode()
        if got != want:
            failed += 1
            print(f"length {len(m)}: got {got!r}, want {want!r}")
    # Speed: 16 MiB through one run.
    big = bytes(rng.randrange(256) for _ in range(1 << 24))
    t = time.monotonic()
    subprocess.run([args.binary, "sha256"], input=big, capture_output=True, check=True)
    speed = 16 / (time.monotonic() - t)
    print(f"sha256: {len(cases) - failed}/{len(cases)} digests agree with hashlib "
          f"({time.monotonic() - started:.1f} s); {speed:.0f} MiB/s on 16 MiB")
    return 1 if failed or field(args.binary, rng) else 0


P = 2 ** 255 - 19


def limbs(l):
    return b"".join(x.to_bytes(8, "little") for x in l)


def value(l):
    return sum(x << (51 * i) for i, x in enumerate(l))


def field(binary, rng):
    top = (1 << 52) - 1
    pairs = [([top] * 5, [top] * 5), ([0] * 5, [top] * 5), ([1, 0, 0, 0, 0], [top] * 5)]
    pairs += [([rng.randrange(1 << 52) for _ in range(5)], [rng.randrange(1 << 52) for _ in range(5)])
              for _ in range(100_000)]
    data = b"".join(limbs(a) + limbs(b) for a, b in pairs)
    t = time.monotonic()
    out = subprocess.run([binary, "fmul"], input=data, capture_output=True, check=True).stdout
    took = time.monotonic() - t
    failed = 0
    if len(out) != 40 * len(pairs):
        print(f"fmul: {len(out)} bytes for {len(pairs)} pairs")
        return 1
    for k, (a, b) in enumerate(pairs):
        r = [int.from_bytes(out[40 * k + 8 * i: 40 * k + 8 * i + 8], "little") for i in range(5)]
        if any(x > top for x in r) or value(r) % P != value(a) * value(b) % P:
            failed += 1
            if failed < 5:
                print(f"fmul: {a} * {b} gave {r}")
    print(f"fmul: {len(pairs) - failed}/{len(pairs)} products agree with Python modulo 2^255-19 "
          f"({len(pairs) / took / 1e6:.2f} M/s including the pipe)")
    return failed


if __name__ == "__main__":
    sys.exit(main())
