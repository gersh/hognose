#!/usr/bin/env python3
"""Tests the cookie crate through `cookiejar`, against three suites:

- WPT's cookie tests (`cookies/` in a WPT checkout): the cases of the tests built on
  `httpCookieTest` and `domCookieTest`, pulled out by tests/cookie_cases.js (which needs node).
  A case is a page at http(s)://web-platform.test/... that sets cookies from a response for
  /cookies/resources/cookie.py, or by `document.cookie`, and reads `document.cookie` back (from
  /cookies/resources/ for the default-path cases, as the tests' iframe does);
- the Public Suffix List's own tests (tests/test_psl.txt in github.com/publicsuffix/list);
- the http-state working group's cookie-date examples (tests/data/dates in
  github.com/abarth/http-state).

Usage: run_cookie_tests.py WPT_CHECKOUT TEST_PSL_TXT HTTP_STATE_CHECKOUT [--binary PATH] [-v]
"""

import calendar
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def h(b):
    return b.hex() if b else ""


def run(binary, lines):
    out = subprocess.run([binary], input="".join(l + "\n" for l in lines).encode(), capture_output=True, check=True)
    return out.stdout.decode().splitlines()


def unhex(s):
    return b"" if s == "-" else bytes.fromhex(s)


def wpt(binary, checkout, verbose):
    data = json.loads(subprocess.run(["node", os.path.join(HERE, "cookie_cases.js"), checkout],
                                     capture_output=True, check=True).stdout)
    lines = []
    for c in data["cases"]:
        scheme = "https" if c["secure"] else "http"
        host = "www.web-platform.test" if ".www." in c["file"] else "web-platform.test"
        page = f"{scheme}://{host}/{c['file']}"
        cookies = c["cookie"] if isinstance(c["cookie"], list) else [c["cookie"]]
        lines.append("clear")
        lines.append(f"time {data['now']}")
        for k in cookies:
            k = k.encode("utf-8")
            if c["kind"] == "http":
                lines.append(f"set {h((scheme + '://' + host + '/cookies/resources/cookie.py').encode())} {h(k)}")
            else:
                lines.append(f"script {h(page.encode())} {h(k)}")
        read = f"{scheme}://{host}/cookies/resources/echo-cookie.html" if c["defaultPath"] else page
        lines.append(f"doc {h(read.encode())}")
    got = run(binary, lines)
    passed = 0
    skipped = []
    by_file = {}
    for c, g in zip(data["cases"], got):
        cookies = c["cookie"] if isinstance(c["cookie"], list) else [c["cookie"]]
        if c["kind"] == "http" and any(ch in k for k in cookies for ch in "\0\r\n"):
            # A raw NUL, CR or LF in a header: RFC 9110 has the HTTP layer reject the message or
            # replace the byte, and the test passes either way. That is HTTP framing, which
            # never reaches the jar, so these are not run here.
            skipped.append(c)
            continue
        ok = unhex(g) == c["expected"].encode("utf-8")
        passed += ok
        f = by_file.setdefault(c["file"], [0, 0])
        f[0] += ok
        f[1] += 1
        if not ok and verbose:
            print(f"FAIL {c['file']} [{c['kind']}] {c['name']}\n     cookie {c['cookie']!r}\n     want {c['expected']!r}\n     got  {unhex(g)!r}")
    for f, (p, n) in sorted(by_file.items()):
        print(f"  {f:50} {p}/{n}")
    run_count = len(data["cases"]) - len(skipped)
    print(f"WPT cookie cases: {passed}/{run_count}, and {len(skipped)} skipped (a raw NUL, CR or LF in an HTTP header)")
    return passed, run_count


def psl(binary, path, verbose):
    cases = []
    for line in open(path, encoding="utf-8"):
        m = re.match(r"checkPublicSuffix\((null|'[^']*'), (null|'[^']*')\);", line.strip())
        if m:
            arg = None if m.group(1) == "null" else m.group(1)[1:-1]
            want = None if m.group(2) == "null" else m.group(2)[1:-1]
            cases.append((arg, want))
    lines = [f"psl {h(a.encode('utf-8')) if a else '-'}" for a, _ in cases]
    got = run(binary, lines)
    passed = 0
    for (a, want), g in zip(cases, got):
        value = None if g == "null" else unhex(g).decode()
        # The input goes through domain to ASCII, so an expected Unicode domain is compared in ASCII.
        want_ascii = want.encode("idna").decode() if want and not want.isascii() else want
        ok = value == want or value == want_ascii or (a is None and value is None)
        passed += ok
        if not ok and verbose:
            print(f"FAIL psl {a!r}: want {want!r}, got {value!r}")
    print(f"Public Suffix List tests: {passed}/{len(cases)}")
    return passed, len(cases)


def dates(binary, checkout, verbose):
    cases = []
    for name in ("examples.json", "bsd-examples.json"):
        text = open(os.path.join(checkout, "tests", "data", "dates", name)).read()
        text = "\n".join(l for l in text.splitlines() if not l.strip().startswith("//"))
        cases += json.loads(text)
    lines = [f"date {h(c['test'].encode('utf-8')) or '-'}" for c in cases]
    got = run(binary, lines)
    passed = 0
    for c, g in zip(cases, got):
        if c["expected"] is None:
            want = "invalid"
        else:
            t = calendar.timegm(time.strptime(c["expected"], "%a, %d %b %Y %H:%M:%S GMT"))
            want = str(max(t, 0))
        ok = g == want
        passed += ok
        if not ok and verbose:
            print(f"FAIL date {c['test']!r}: want {want} ({c['expected']}), got {g}")
    print(f"http-state date examples: {passed}/{len(cases)}")
    return passed, len(cases)


def main():
    args = [a for a in sys.argv[1:] if a != "-v"]
    verbose = "-v" in sys.argv
    binary = "bazel-bin/cookiejar/cookiejar"
    if "--binary" in args:
        i = args.index("--binary")
        binary = args[i + 1]
        del args[i:i + 2]
    if len(args) != 3:
        print(__doc__)
        return 2
    total = [0, 0]
    for p, n in (wpt(binary, args[0], verbose), psl(binary, args[1], verbose), dates(binary, args[2], verbose)):
        total[0] += p
        total[1] += n
    return 0 if total[0] == total[1] else 1


if __name__ == "__main__":
    sys.exit(main())
