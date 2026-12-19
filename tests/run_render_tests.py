#!/usr/bin/env python3
"""Runs tests/render/render.txt against htmlrender: tests/run_render_tests.py [--binary PATH]."""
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
            case = {"name": line[6:], "data": [], "width": ["40"], "expected": []}
            section = None
        elif line in ("#data", "#width", "#expected"):
            section = line[1:]
            if section == "width":
                case["width"] = []
        elif case is None or section is None or (line.startswith("#") and section != "data"):
            continue
        else:
            if line.startswith("|"):
                line = line[1:]
            case[section].append(line)
    if case:
        yield case


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default="bazel-bin/htmlrender/htmlrender")
    ap.add_argument("--file", default="tests/render/render.txt")
    args = ap.parse_args()
    passed = failed = 0
    for c in cases(args.file):
        while c["expected"] and c["expected"][-1] == "":
            c["expected"].pop()
        data = "\n".join(c["data"])
        # A case that starts with "<!" brings its own doctype, or (with a comment) none: quirks mode.
        doc = data if data.startswith("<!") else "<!DOCTYPE html>" + data
        out = subprocess.run([args.binary, "--width", c["width"][0]], input=doc.encode(), capture_output=True)
        got = out.stdout.decode().rstrip("\n").split("\n")
        if out.returncode == 0 and got == c["expected"]:
            passed += 1
        else:
            failed += 1
            print(f"FAIL {c['name']}")
            print("  want:\n" + "\n".join("    |" + l for l in c["expected"]))
            print("  got:\n" + "\n".join("    |" + l for l in got))
    print(f"{passed}/{passed + failed} render tests passed")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
