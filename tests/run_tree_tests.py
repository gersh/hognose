#!/usr/bin/env python3
"""Runs html5lib-tests' tree-construction suite (the .dat files) against the html5tree binary.

Each test gives an input (#data), maybe a context element (#document-fragment), and the expected
tree (#document). Tests marked #script-on are skipped: html5tree parses with scripting disabled.
Parse errors are not compared.
"""

import argparse
import collections
import os
import subprocess
import sys


def parse_dat(path):
    """Yields dicts of the sections of each test in a .dat file."""
    with open(path, "rb") as f:
        data = f.read().decode("utf-8", "surrogateescape")
    tests = []
    current = None
    section = None
    for line in data.split("\n"):
        if line.startswith("#") and line[1:].strip() in (
            "data", "errors", "new-errors", "document", "document-fragment", "script-on", "script-off"
        ):
            name = line[1:].strip()
            if name == "data":
                if current is not None:
                    tests.append(current)
                current = {}
            section = name
            current[section] = []
            continue
        if current is not None and section is not None:
            current[section].append(line)
    if current is not None:
        tests.append(current)
    out = []
    for t in tests:
        d = {k: "\n".join(v) for k, v in t.items()}
        # The last line of #data and #document is followed by a blank line separator.
        d["data"] = d.get("data", "")
        if "document" in d:
            d["document"] = d["document"].rstrip("\n")
        out.append(d)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("binary")
    ap.add_argument("tests", help="directory of .dat files")
    ap.add_argument("--failures", type=int, default=0, help="print this many failures")
    ap.add_argument("--only", help="run only files whose name contains this")
    ap.add_argument("--results", help="write a markdown table here")
    args = ap.parse_args()

    files = sorted(f for f in os.listdir(args.tests) if f.endswith(".dat"))
    if args.only:
        files = [f for f in files if args.only in f]
    rows = []
    totals = collections.Counter()
    shown = 0
    for name in files:
        c = collections.Counter()
        for t in parse_dat(os.path.join(args.tests, name)):
            if "script-on" in t:
                c["skipped"] += 1
                continue
            c["run"] += 1
            data = t["data"].encode("utf-8", "surrogateescape")
            argv = [args.binary]
            if "document-fragment" in t:
                argv.append(t["document-fragment"].strip())
            p = subprocess.run(argv, input=data, capture_output=True, timeout=20)
            got = p.stdout.decode("utf-8", "surrogateescape").rstrip("\n")
            if "#out-of-fuel" in got:
                c["fuel"] += 1
            if p.returncode == 0 and got == t["document"]:
                c["passed"] += 1
            elif shown < args.failures:
                shown += 1
                print("=== %s\n--- input\n%s\n--- expected\n%s\n--- got (exit %d)\n%s\n" % (
                    name, t["data"], t["document"], p.returncode, got))
        rows.append((name, c))
        totals.update(c)
    lines = ["| file | run | skipped | passed |", "|---|---|---|---|"]
    for name, c in rows + [("**all**", totals)]:
        pct = 100.0 * c["passed"] / c["run"] if c["run"] else 100.0
        lines.append("| %s | %d | %d | %d (%.1f%%) |" % (name, c["run"], c["skipped"], c["passed"], pct))
    table = "\n".join(lines)
    print(table)
    if totals["fuel"]:
        print("tokens that hit the reprocessing cap: %d" % totals["fuel"])
    if args.results:
        with open(args.results, "w") as f:
            f.write(table + "\n")
    if not node_cap(args.binary):
        sys.exit(1)


MAX_NODES = 1 << 22


def node_cap(binary):
    """A document holds at most MAX_NODES nodes (html::MAX_NODES): past it, the rest of the input is
    left out. 4.3 million <br> after the document, doctype, html, head and body: MAX_NODES - 5 are
    kept, and the closing paragraph isn't."""
    data = b"<!doctype html><body>" + b"<br>" * 4300000 + b"<p>the end"
    p = subprocess.run([binary], input=data, capture_output=True, timeout=120)
    got = p.stdout.decode("utf-8", "surrogateescape")
    brs = got.count("<br>")
    ok = p.returncode == 0 and brs == MAX_NODES - 5 and "the end" not in got
    print("node cap: %s (%d <br> kept, of 4300000)" % ("ok" if ok else "FAIL", brs))
    return ok


if __name__ == "__main__":
    main()
