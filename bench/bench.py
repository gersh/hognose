#!/usr/bin/env python3
"""Times html5tok against html5ever's tokenizer on the same inputs (benchmark code, not verified).

Both are run as whole programs: read stdin, tokenize, write one or more lines per token to stdout
(sent to /dev/null). Each figure is the median wall-clock time of 5 runs.

Usage: bench.py HTML5TOK HTML5EVER_TOK REAL_PAGE.html
"""
import statistics
import subprocess
import sys
import tempfile
import time


def median_time(command, path):
    times = []
    for _ in range(5):
        with open(path, "rb") as f:
            start = time.perf_counter()
            subprocess.run(command, stdin=f, stdout=subprocess.DEVNULL, check=True)
            times.append(time.perf_counter() - start)
    return statistics.median(times)


def main():
    ours, theirs, page = sys.argv[1:4]
    with open(page, "rb") as f:
        real = f.read()
    inputs = {
        "HTML spec, parsing chapter (real page)": real,
        "same, ×10": real * 10,
        "tag soup": (b"<div class=a id='b' data-x=1><p>text &amp; more</p><br/><!-- note --></div>\n") * 100_000,
        "plain text": b"lorem ipsum dolor sit amet " * 400_000,
    }
    print("| Input | Size | html5tok | html5ever | html5ever, inexact errors | html5tok / html5ever |")
    print("|---|---:|---:|---:|---:|---:|")
    for name, data in inputs.items():
        with tempfile.NamedTemporaryFile() as tmp:
            tmp.write(data)
            tmp.flush()
            a = median_time([ours], tmp.name)
            b = median_time([theirs], tmp.name)
            c = median_time([theirs, "fast"], tmp.name)
        print(f"| {name} | {len(data) / 1e6:.1f} MB | {a * 1000:.0f} ms | {b * 1000:.0f} ms | {c * 1000:.0f} ms "
              f"| {a / b:.1f}× – {a / c:.1f}× |")


if __name__ == "__main__":
    main()
