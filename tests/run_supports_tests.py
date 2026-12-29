#!/usr/bin/env python3
"""Compares `@supports` with Chromium's: each condition of tests/css/supports.txt, a line each,
decides a rule in a page of its own for cssdump and in one page of Chromium's.

  tests/run_supports_tests.py [--binary PATH] [--file PATH]
"""
import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--binary', default=os.path.join(ROOT, 'bazel-bin/cssdump/cssdump'))
    ap.add_argument('--file', default=os.path.join(ROOT, 'tests/css/supports.txt'))
    args = ap.parse_args()
    lines = [x.rstrip('\n') for x in open(args.file, encoding='utf-8')]
    conditions = [x for x in lines if x and not x.startswith('# ')]
    r = subprocess.run(['node', os.path.join(ROOT, 'tests/selectors_chromium.js')],
                       input=json.dumps({'conditions': conditions}), capture_output=True, text=True, check=True)
    failed = 0
    for c, want in zip(conditions, json.loads(r.stdout)['conditions']):
        page = '<!DOCTYPE html><style>@supports ' + c + '{i{display:block}}</style><i></i>'
        r = subprocess.run([args.binary], input=page.encode(), capture_output=True)
        got = '<i> block' in r.stdout.decode()
        if r.returncode != 0 or got != want:
            failed += 1
            print(f'FAIL {c}: want {want}, got {got}')
    print(f'{len(conditions) - failed}/{len(conditions)} @supports tests passed')
    sys.exit(0 if failed == 0 else 1)


if __name__ == '__main__':
    main()
