#!/usr/bin/env python3
"""Differential fuzz of web/src/idna.rt (through `urltest`) against a reference built from the
`idna` package from PyPI and Python's own unicodedata and punycode codec.

The reference follows UTS #46 with the URL Standard's flags, like idna.rt, but shares none of its
code: the mapping and NFC come from idna's uts46_remap, CheckJoiners and the bidi rule from
idna.core's valid_contextj and check_bidi (applied to every label once any label is
right-to-left, as UTS #46 says), and Punycode from Python's codec. WPT's IdnaTestV2 leaves out
bidi cases, so the bidi rule is mostly tested here.

Usage: python3 tests/run_idna_fuzz.py IDNA_PACKAGE_DIR [--runs N] [--seed S] [--binary PATH]
"""
import argparse, random, re, subprocess, sys, unicodedata

ALPHABET = (
    list("abcxyzAZ09-") + ["ß", "é", "Ü", "ｇ", "。", "．", "\u00ad", "\u200b"] +   # Latin, mapped, ignored
    ["\u05d0", "\u05d1", "\u05be", "\u05b0"] +                                     # Hebrew: R, R, R, NSM
    ["\u0628", "\u0627", "\u0644", "\u064b", "\u0660", "\u06f1"] +                 # Arabic: D, R, D, NSM, AN, EN
    ["\u0915", "\u094d", "\u093c"] +                                               # Devanagari, virama, nukta
    ["\u200c", "\u200d"] +                                                         # joiners
    ["\u0301", "\u0323", "\u0307", "e\u0301", "\u1100", "\u1161", "\u11a8"] +      # NFC, Hangul jamo
    ["\u2488", "\u2163", "\u00a0", "\u0378", "\ud7a4", "\U0001f600", "\u00b7"]     # mapped, disallowed, other
)

def forbidden(c):
    return c in "\0\t\n\r #/:<>?@[\\]^|%" or ord(c) < 0x20 or ord(c) == 0x7f

def reference(domain, core, data):
    if all(ord(c) < 0x80 for c in domain):
        return domain.lower() or None
    try:
        s = core.uts46_remap(domain, std3_rules=False, transitional=False)
    except Exception:
        return None
    import bisect
    def valid(c):
        cp = ord(c)
        i = cp if cp < 256 else bisect.bisect_right(data.uts46_starts, cp) - 1
        return chr(data.uts46_statuses[i]) in "VD"
    labels = []
    for l in s.split("."):
        if l.startswith("xn--"):
            if any(ord(c) >= 0x80 for c in l):
                return None
            try:
                d = l[4:].encode("ascii").decode("punycode")
            except Exception:
                return None
            if d == "" or all(ord(c) < 0x80 for c in d) or unicodedata.normalize("NFC", d) != d:
                return None
            if not all(valid(c) for c in d):
                return None
            labels.append(d)
        else:
            labels.append(l)
    for l in labels:
        if not l:
            continue
        if l.startswith("xn--") or "." in l or unicodedata.category(l[0])[0] == "M":
            return None
        for i, c in enumerate(l):
            if c in "\u200c\u200d" and not core.valid_contextj(l, i):
                return None
    if any(unicodedata.bidirectional(c) in ("R", "AL", "AN") for l in labels for c in l):
        for l in labels:
            if l:
                try:
                    core.check_bidi(l, check_ltr=True)
                except Exception:
                    return None
    out = ".".join("xn--" + l.encode("punycode").decode() if any(ord(c) >= 0x80 for c in l) else l
                   for l in labels)
    if out == "" or any(forbidden(c) for c in out):
        return None
    return out

def ends_in_number(host):
    parts = host.split(".")
    if parts and parts[-1] == "" and len(parts) > 1:
        parts = parts[:-1]
    last = parts[-1] if parts else ""
    return bool(re.fullmatch(r"[0-9]+|0[xX][0-9a-fA-F]*", last))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("idna_dir")
    ap.add_argument("--runs", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--binary", default="bazel-bin/urltest/urltest")
    args = ap.parse_args()
    sys.path.insert(0, args.idna_dir)
    from idna import core, uts46data
    rng = random.Random(args.seed)
    cases = []
    while len(cases) < args.runs:
        labels = []
        for _ in range(rng.randint(1, 3)):
            label = "".join(rng.choice(ALPHABET) for _ in range(rng.randint(1, 6)))
            if rng.random() < 0.15:
                try:
                    label = "xn--" + label.encode("punycode").decode()
                except Exception:
                    pass
            labels.append(label)
        domain = ".".join(labels)
        if all(ord(c) < 0x80 for c in domain):
            continue
        want = reference(domain, core, uts46data)
        if want is not None and ends_in_number(want):
            continue
        cases.append((domain, want))
    lines = "".join(("https://" + d + "/x").encode("utf-8", "surrogatepass").hex() + " -\n" for d, _ in cases)
    out = subprocess.run([args.binary], input=lines.encode(), capture_output=True, check=True).stdout.decode().split("\n")
    bad = []
    passes = 0
    for (d, want), r in zip(cases, out):
        got = None if r == "failure" else bytes.fromhex(r).decode("utf-8", "replace")
        if got is not None:
            got = got[len("https://"):-len("/x")]
        if got == want:
            passes += 1
        else:
            bad.append((d, want, got))
    accepted = sum(1 for _, w in cases if w is not None)
    print(f"{passes}/{len(cases)} domains agree (seed {args.seed}; {accepted} valid in the reference)")
    for d, w, g in bad[:15]:
        print(f"    {d!r} reference={w!r} idna.rt={g!r}")
    sys.exit(0 if not bad else 1)

main()
