#!/usr/bin/env python3
"""Runs the WPT URL parsing tests (url/resources/urltestdata.json) against `urltest`.

A case passes if the parser fails exactly when the test expects failure, and otherwise
serializes to the expected href. Usage: run_url_tests.py URLTESTDATA.json [BINARY] [-v]
"""
import json, subprocess, sys

def utf8(s):
    # Lone surrogates in the tests stand for U+FFFD once encoded as UTF-8.
    return s.encode("utf-8", "surrogatepass").decode("utf-8", "replace").encode("utf-8")

def main():
    args = [a for a in sys.argv[1:] if a != "-v"]
    verbose = "-v" in sys.argv
    data = json.load(open(args[0], encoding="utf-8"))
    binary = args[1] if len(args) > 1 else "bazel-bin/urltest/urltest"
    cases = [c for c in data if isinstance(c, dict)]
    lines = []
    for c in cases:
        base = "-" if c.get("base") is None else utf8(c["base"]).hex()
        lines.append(f"{utf8(c['input']).hex()} {base}\n")
    out = subprocess.run([binary], input="".join(lines).encode(), capture_output=True, check=True).stdout
    results = out.decode().split("\n")[:-1]
    assert len(results) == len(cases), (len(results), len(cases))
    passed = 0
    failures = {}
    for c, r in zip(cases, results):
        got = None if r == "failure" else bytes.fromhex(r).decode("utf-8", "replace")
        want = None if c.get("failure") else c["href"]
        if got == want:
            passed += 1
        else:
            failures.setdefault("expected failure" if want is None else ("failed" if got is None else "wrong href"), []).append((c, got))
    print(f"{passed}/{len(cases)} passed ({100*passed/len(cases):.1f}%)")
    for kind, fs in failures.items():
        print(f"  {kind}: {len(fs)}")
        if verbose:
            for c, got in fs:
                print(f"    {c['input']!r} base={c.get('base')!r} want={c.get('href')!r} got={got!r}")

main()
