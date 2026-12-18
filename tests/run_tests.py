#!/usr/bin/env python3
"""Runs html5lib-tests' tokenizer suite against the html5tok binary.

Usage: run_tests.py BINARY TESTS_DIR [--failures FILE] [--only FILE.test] [--results RESULTS.md]

A test "run" is one test in one initial state. Two pass rates are reported:
  tokens  - the token stream matches (adjacent character tokens coalesced, as html5lib requires);
  errors  - the tokens match and so does the list of parse errors (code, line, column), in any order.
Runs whose input has a lone surrogate can't be UTF-8, so they are skipped and counted apart.

This file is test code, outside the proof boundary.
"""

import argparse
import concurrent.futures
import glob
import json
import os
import re
import subprocess
import sys

STATES = {
    "Data state": "data",
    "PLAINTEXT state": "plaintext",
    "RCDATA state": "rcdata",
    "RAWTEXT state": "rawtext",
    "Script data state": "script",
    "CDATA section state": "cdata",
}


def unescape(s):
    return re.sub(r"\\u([0-9A-Fa-f]{4})", lambda m: chr(int(m.group(1), 16)), s)


def deep_unescape(value):
    if isinstance(value, str):
        return unescape(value)
    if isinstance(value, list):
        return [deep_unescape(v) for v in value]
    if isinstance(value, dict):
        return {unescape(k): deep_unescape(v) for k, v in value.items()}
    return value


def has_surrogate(s):
    return any(0xD800 <= ord(c) <= 0xDFFF for c in s)


def text(field):
    return "" if field == "-" else bytes.fromhex(field).decode("utf-8", errors="surrogateescape")


def optional(field):
    return None if field == "~" else text(field)


def parse_output(out, preprocessed):
    """Turns html5tok's output into html5lib's token lists and errors."""
    tokens, errors = [], []
    for line in out.decode("ascii").splitlines():
        kind, *fields = line.split(" ")
        if kind == "S":
            tokens.append(["StartTag", text(fields[0]), {}] + ([True] if fields[1] == "1" else []))
        elif kind == "A":
            tokens[-1][2][text(fields[0])] = text(fields[1])
        elif kind == "E":
            tokens.append(["EndTag", text(fields[0])])
        elif kind == "M":
            tokens.append(["Comment", text(fields[0])])
        elif kind == "C":
            tokens.append(["Character", text(fields[0])])
        elif kind == "D":
            tokens.append(["DOCTYPE", optional(fields[0]), optional(fields[1]), optional(fields[2]),
                           fields[3] == "0"])
        elif kind == "P":
            tokens.append(["ProcessingInstruction", text(fields[0]), text(fields[1])])
        elif kind == "!":
            line_no, col = position(preprocessed, int(fields[1]))
            errors.append({"code": fields[0], "line": line_no, "col": col})
        else:
            raise ValueError(f"unknown line {line!r}")
    return coalesce(tokens), errors


def position(preprocessed, offset):
    """The 1-based line and column of a byte offset, counting columns in UTF-16 code units as
    html5lib-tests does (a character outside the BMP counts twice)."""
    before = preprocessed[:offset]
    line = before.count(b"\n") + 1
    start = before.rfind(b"\n") + 1
    col = len(before[start:].decode("utf-8", errors="replace").encode("utf-16-le")) // 2 + 1
    return line, col


def coalesce(tokens):
    out = []
    for token in tokens:
        if token[0] == "Character" and out and out[-1][0] == "Character":
            out[-1] = ["Character", out[-1][1] + token[1]]
        else:
            out.append(token)
    return out


def preprocess(data):
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def run_one(binary, test, state):
    """Returns ('skip'|'pass'|'tokens'|'fail', detail)."""
    data = test["input"]
    expected = test["output"]
    expected_errors = test.get("errors", [])
    if test.get("doubleEscaped"):
        data = unescape(data)
        expected = deep_unescape(expected)
    if has_surrogate(data):
        return "skip", None
    raw = data.encode("utf-8")
    args = [binary, STATES[state]]
    if "lastStartTag" in test:
        args.append(test["lastStartTag"])
    try:
        proc = subprocess.run(args, input=raw, capture_output=True, timeout=20)
    except subprocess.TimeoutExpired:
        return "fail", "timeout"
    if proc.returncode != 0:
        return "fail", f"exit {proc.returncode}: {proc.stderr[-300:]!r}"
    got, got_errors = parse_output(proc.stdout, preprocess(raw))
    expected = coalesce([t for t in expected if t != "ParseError"])
    if got != expected:
        return "fail", {"expected": expected, "got": got}
    key = lambda e: (e["line"], e["col"], e["code"])
    if sorted(got_errors, key=key) != sorted(expected_errors, key=key):
        return "tokens", {"expected_errors": expected_errors, "got_errors": got_errors}
    return "pass", None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary")
    parser.add_argument("tests")
    parser.add_argument("--failures")
    parser.add_argument("--only")
    parser.add_argument("--results")
    args = parser.parse_args()

    files = sorted(glob.glob(os.path.join(args.tests, "*.test")))
    if args.only:
        files = [f for f in files if os.path.basename(f) == args.only]
    jobs = []
    for path in files:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if "xmlViolationTests" in data:
            continue  # tests the infoset coercion, which a tokenizer doesn't do
        for test in data["tests"]:
            for state in test.get("initialStates", ["Data state"]):
                jobs.append((os.path.basename(path), test, state))

    with concurrent.futures.ThreadPoolExecutor(max_workers=os.cpu_count() * 2) as pool:
        results = list(pool.map(lambda job: run_one(args.binary, job[1], job[2]), jobs))

    per_file = {}
    failures = []
    for (name, test, state), (verdict, detail) in zip(jobs, results):
        row = per_file.setdefault(name, {"runs": 0, "skip": 0, "tokens": 0, "pass": 0})
        row["runs"] += 1
        if verdict == "skip":
            row["skip"] += 1
            continue
        if verdict in ("pass", "tokens"):
            row["tokens"] += 1
        if verdict == "pass":
            row["pass"] += 1
        if verdict != "pass":
            failures.append({"file": name, "state": state, "description": test["description"],
                             "input": test["input"], "verdict": verdict, "detail": detail})

    lines = ["| File | Runs | Skipped | Tokens match | Tokens + errors match |",
             "|---|---:|---:|---:|---:|"]
    total = {"runs": 0, "skip": 0, "tokens": 0, "pass": 0}

    def pct(n, d):
        return f"{n} ({100 * n / d:.1f}%)" if d else "-"

    for name, row in per_file.items():
        ran = row["runs"] - row["skip"]
        lines.append(f"| {name} | {row['runs']} | {row['skip']} | {pct(row['tokens'], ran)} | {pct(row['pass'], ran)} |")
        for k in total:
            total[k] += row[k]
    ran = total["runs"] - total["skip"]
    lines.append(f"| **all** | {total['runs']} | {total['skip']} | {pct(total['tokens'], ran)} | {pct(total['pass'], ran)} |")
    table = "\n".join(lines)
    print(table)
    if args.failures:
        with open(args.failures, "w", encoding="utf-8") as f:
            json.dump(failures, f, indent=1, ensure_ascii=False)
    if args.results:
        with open(args.results, "w", encoding="utf-8") as f:
            f.write(table + "\n")


if __name__ == "__main__":
    sys.exit(main())
