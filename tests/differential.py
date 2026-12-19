#!/usr/bin/env python3
"""Differential test: html5tok against html5ever's tokenizer (test code, outside the proof boundary).

Both run in the data state, with no tree builder, and print tokens in html5tok's hex format
(`html5ever-tok hex`). The comparison covers:
- start tags with their attributes, end tags and DOCTYPE names;
- comments, and character data, with adjacent character tokens merged.

It ignores parse errors, the self-closing flag and DOCTYPE identifiers, which html5ever's sink here
doesn't print.

Processing instructions (`<?`) were added to the spec in 2025, after html5ever's tokenizer was
written, so inputs containing `<?` are counted separately.

Usage: differential.py HTML5TOK HTML5EVER_TOK HTML5LIB_TOKENIZER_DIR [EXTRA.html ...]
"""
import glob
import json
import os
import random
import subprocess
import sys

FRAGMENTS = ["<", ">", "</", "/>", "<!", "<!--", "-->", "--!>", "<!DOCTYPE", " PUBLIC", " SYSTEM", '"', "'",
             "=", "&", "&amp", "&amp;", "&#", "&#x", "&#X1F600;", "&#0;", "&notin", "&noti;", "<![CDATA[",
             "]]>", "<script>", "</script>", "<!--<script>", "\0", "\r\n", "\r", "\t", " ", "a", "Z", "é",
             "😀", "<a href=x>", "<B Id=1 iD=2>", "</p x=1>", "<br/>", "&#128;", "&#xD800;", "\x0b"]


def tokens(command, data):
    proc = subprocess.run(command, input=data, capture_output=True, timeout=60)
    if proc.returncode != 0:
        raise SystemExit(f"{command[0]} exited {proc.returncode} on {data[:80]!r}")
    out, text = [], []
    for line in proc.stdout.decode().splitlines():
        kind, *fields = line.split(" ")
        if kind == "!":
            continue
        if kind == "C":
            text.append(bytes.fromhex(fields[0]) if fields[0] != "-" else b"")
            continue
        if text:
            out.append(("C", b"".join(text)))
            text = []
        if kind == "D":
            fields = fields[:1]  # name only
        if kind == "S":
            fields = fields[:1]  # drop the self-closing flag
        out.append((kind, *fields))
    if text:
        out.append(("C", b"".join(text)))
    return out


def corpus(tests_dir, extra, rng):
    # The html5lib tokenizer tests' inputs, for those that start in the data state.
    for path in sorted(glob.glob(os.path.join(tests_dir, "*.test"))):
        for test in json.load(open(path, encoding="utf-8")).get("tests", []):
            if test.get("initialStates", ["Data state"]) != ["Data state"] and "Data state" not in test.get("initialStates", []):
                continue
            text = test["input"]
            if test.get("doubleEscaped"):
                continue  # these encode lone surrogates, which aren't UTF-8
            try:
                yield "html5lib tokenizer inputs", text.encode("utf-8")
            except UnicodeEncodeError:
                continue
    for path in extra:
        yield "real page", open(path, "rb").read()
    for _ in range(20000):
        yield "fuzz", "".join(rng.choice(FRAGMENTS) for _ in range(rng.randrange(40))).encode()


def main():
    ours, theirs, tests_dir, *extra = sys.argv[1:]
    stats = {}
    shown = 0
    for source, data in corpus(tests_dir, extra, random.Random(0)):
        key = source + (" (with <?)" if b"<?" in data else "")
        row = stats.setdefault(key, [0, 0])
        row[0] += 1
        a, b = tokens([ours], data), tokens([theirs, "hex"], data)
        if a == b:
            row[1] += 1
        elif "<?" not in key and shown < 5:
            shown += 1
            print(f"DIFF on {data[:100]!r}\n  html5tok:  {a[:8]}\n  html5ever: {b[:8]}")
    print("| Inputs | Count | Identical tokens |")
    print("|---|---:|---:|")
    for key, (n, same) in stats.items():
        print(f"| {key} | {n} | {same} ({100 * same / n:.1f}%) |")


if __name__ == "__main__":
    main()
