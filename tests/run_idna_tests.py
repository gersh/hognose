#!/usr/bin/env python3
"""Runs WPT's IDNA tests (url/resources/IdnaTestV2.json, IdnaTestV2-removed.json and toascii.json)
against `urltest`, the way WPT's IdnaTestV2.any.js and toascii.window.js do: "https://" + input + "/x" must parse to the host `output`, or
fail where `output` is null.

Usage: run_idna_tests.py IdnaTestV2.json [toascii.json ...] [--binary PATH] [-v]
"""
import json, subprocess, sys

def utf8(s):
    # Lone surrogates in the tests stand for U+FFFD once encoded as UTF-8.
    return s.encode("utf-8", "surrogatepass").decode("utf-8", "replace").encode("utf-8")

def main():
    args = sys.argv[1:]
    verbose = "-v" in args
    binary = "bazel-bin/urltest/urltest"
    if "--binary" in args:
        binary = args[args.index("--binary") + 1]
    files = [a for a in args if a.endswith(".json")]
    total_pass = total = 0
    for f in files:
        # As in WPT's IdnaTestV2.any.js: the empty input can't be tested through a URL.
        cases = [c for c in json.load(open(f, encoding="utf-8")) if isinstance(c, dict) and c["input"] != ""]
        lines = "".join(f"{utf8('https://' + c['input'] + '/x').hex()} -\n" for c in cases)
        out = subprocess.run([binary], input=lines.encode(), capture_output=True, check=True).stdout
        results = out.decode().split("\n")[:-1]
        assert len(results) == len(cases)
        failed = []
        for c, r in zip(cases, results):
            got = None if r == "failure" else bytes.fromhex(r).decode("utf-8", "replace")
            want = None if c["output"] is None else "https://" + c["output"] + "/x"
            if got != want:
                failed.append((c, got))
        passed = len(cases) - len(failed)
        total_pass += passed
        total += len(cases)
        print(f"{f.split('/')[-1]}: {passed}/{len(cases)} passed ({100 * passed / len(cases):.1f}%)")
        if verbose:
            for c, got in failed:
                print(f"    {c['input']!r} want={c['output']!r} got={got!r} {c.get('comment', '')}")
    print(f"all: {total_pass}/{total} passed ({100 * total_pass / total:.1f}%)")

main()
