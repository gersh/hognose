#!/usr/bin/env python3
"""Fuzz of imgdump: mutated PNG, GIF and JPEG files must never crash it or hang it.

Each case takes a seed file from the directories given and flips bytes, overwrites runs, inserts
or deletes bytes, or truncates it. A case passes if imgdump exits with status 0 within the time
limit and prints either `error ...` or `W H` followed by exactly W*H*4 bytes. Where both imgdump
and Pillow decode a case to the same size, how often the pixels agree is counted too (corrupt
data is where decoders legitimately differ, so this is reported, not required).

    python3 tests/run_image_fuzz.py DIR... [--seed N] [--cases N] [--binary PATH]
"""
import io, os, random, subprocess, sys

os.environ["JSIMD_FORCENONE"] = "1"

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
BINARY = os.path.join(HERE, "..", "bazel-bin", "imgdump", "imgdump")
Image.MAX_IMAGE_PIXELS = 16_777_216


def arg(name, default):
    if name in sys.argv:
        return sys.argv[sys.argv.index(name) + 1]
    return default


def seeds(dirs):
    out = []
    for d in dirs:
        for name in sorted(os.listdir(d)):
            p = os.path.join(d, name)
            if name.lower().endswith((".png", ".gif", ".jpg", ".jpeg")) and os.path.getsize(p) <= 400_000:
                out.append(open(p, "rb").read())
    return out


def mutate(rng, data):
    b = bytearray(data)
    for _ in range(rng.choice([1, 1, 2, 3, 8])):
        if not b:
            break
        k = rng.randrange(6)
        i = rng.randrange(len(b))
        if k == 0:
            b[i] ^= 1 << rng.randrange(8)
        elif k == 1:
            b[i] = rng.choice([0, 0xFF, 0x7F, 0x80, rng.randrange(256)])
        elif k == 2:
            n = rng.randrange(1, 16)
            b[i:i + n] = bytes(rng.randrange(256) for _ in range(n))
        elif k == 3:
            b[i:i] = bytes(rng.randrange(256) for _ in range(rng.randrange(1, 8)))
        elif k == 4:
            del b[i:i + rng.randrange(1, 32)]
        else:
            del b[i:]
    return bytes(b)


def pillow(data):
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
        return im.size, np.array(im.convert("RGBA"))
    except Exception:
        return None


def main():
    dirs = [a for a in sys.argv[1:] if not a.startswith("--") and os.path.isdir(a)]
    binary = arg("--binary", BINARY)
    rng = random.Random(int(arg("--seed", "1")))
    cases = int(arg("--cases", "2000"))
    corpus = seeds(dirs)
    bad = 0
    decoded = refused = both = agree = 0
    for n in range(cases):
        data = mutate(rng, rng.choice(corpus))
        try:
            p = subprocess.run([binary], input=data, capture_output=True, timeout=30)
        except subprocess.TimeoutExpired:
            bad += 1
            print(f"HANG  case {n}")
            open(f"image_fuzz_{n}.bin", "wb").write(data)
            continue
        out = p.stdout
        ok = p.returncode == 0
        if ok and out.startswith(b"error "):
            refused += 1
        elif ok:
            head, _, rest = out.partition(b"\n")
            try:
                w, h = (int(x) for x in head.split())
                ok = len(rest) == w * h * 4 and w > 0 and h > 0
            except ValueError:
                ok = False
            if ok:
                decoded += 1
                ref = pillow(data)
                if ref is not None and ref[0] == (w, h):
                    both += 1
                    agree += np.array_equal(np.frombuffer(rest, np.uint8).reshape(h, w, 4), ref[1])
        if not ok:
            bad += 1
            print(f"FAIL  case {n}: exit {p.returncode}, {out[:40]!r}")
            open(f"image_fuzz_{n}.bin", "wb").write(data)
    print(f"{cases} cases: {decoded} decoded, {refused} refused, {bad} crashed, hung or malformed")
    print(f"decoded by both to the same size: {both}, same pixels: {agree}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
