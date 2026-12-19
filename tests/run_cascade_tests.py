#!/usr/bin/env python3
"""Runs tests/css/cascade.txt against cssdump: tests/run_cascade_tests.py [--binary PATH]."""
import argparse
import subprocess
import sys


def cases(path):
    case = None
    section = None
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\n")
        if line.startswith("#name "):
            if case:
                yield case
            case = {"name": line[6:], "data": [], "expected": []}
            section = None
        elif line in ("#data", "#expected"):
            section = line[1:]
        elif line.startswith("#") or case is None or section is None:
            continue
        elif line or section == "data":
            case[section].append(line)
    if case:
        yield case


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default="bazel-bin/cssdump/cssdump")
    ap.add_argument("--file", default="tests/css/cascade.txt")
    args = ap.parse_args()
    passed = failed = 0
    for c in cases(args.file):
        doc = "<!DOCTYPE html><html><head></head><body>" + "\n".join(c["data"]).strip("\n")
        out = subprocess.run([args.binary], input=doc.encode(), capture_output=True)
        lines = [l.strip() for l in out.stdout.decode().splitlines()]
        start = lines.index("<body> block") + 1 if "<body> block" in lines else 0
        got = lines[start:]
        if out.returncode == 0 and got == c["expected"]:
            passed += 1
        else:
            failed += 1
            print(f"FAIL {c['name']}\n  want {c['expected']}\n  got  {got}")
    print(f"{passed}/{passed + failed} cascade tests passed")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
