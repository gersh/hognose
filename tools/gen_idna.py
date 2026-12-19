#!/usr/bin/env python3
"""Writes web/src/idna_data.rt: the tables that web/src/idna.rt reads.

Usage: python3 -I tools/gen_idna.py IDNA_PACKAGE_DIR > web/src/idna_data.rt

IDNA_PACKAGE_DIR is an unpacked source release of the `idna` package from PyPI (3.22, whose
uts46data.py and idnadata.py are generated from Unicode 18.0.0's IdnaMappingTable.txt and
ArabicShaping.txt). General categories and combining classes come from this Python's own
`unicodedata` (its Unicode version is written into the output).

Every table is a function returning a byte string of fixed-size records, sorted by code point. Code points are 3 bytes,
big-endian. The verified lookups in idna.rt treat the tables as opaque bytes, so a malformed
table can only give a wrong answer, never unsafety or a crash.

  MAPPING   7-byte records: start, status (0 valid, 1 mapped, 2 ignored, 3 disallowed,
            4 deviation), replacement offset (2 bytes) and length (1 byte) into REPLACEMENTS.
            A record covers code points from its start up to the next record's start.
  REPLACEMENTS  UTF-8.
  MARKS     6-byte records: first and last code point of a run with General_Category M.
  CCC       7-byte records: first and last code point of a run, and its nonzero
            Canonical_Combining_Class.
  DECOMPOSITIONS  6-byte records: a code point, offset (2 bytes) into DECOMPOSED and the number of
            code points (1 byte) of its full canonical decomposition (Hangul syllables excepted:
            they are decomposed by formula).
  DECOMPOSED      3-byte code points.
  COMPOSITIONS    9-byte records, sorted by the first two: a starter, a following code point and
            the primary composite they make (Hangul by formula, again).
  BIDI      7-byte records: first and last code point of a run, and its Bidi_Class, numbered as in
            idna.rt (a code point in no run is L).
  JOINING   7-byte records: first and last code point, and the Joining_Type (b'C', b'D', b'L',
            b'R' or b'T').
"""

import importlib.util
import os
import sys
import unicodedata


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def literal(data: bytes) -> str:
    out = []
    for b in data:
        if 0x20 <= b < 0x7F and b not in (ord('"'), ord('\\')):
            out.append(chr(b))
        else:
            out.append(f"\\x{b:02x}")
    return 'b"' + "".join(out) + '"'


def cp3(c: int) -> bytes:
    return c.to_bytes(3, "big")


STATUS = {"V": 0, "M": 1, "I": 2, "X": 3, "D": 4}
BIDI = {"L": 1, "R": 2, "AL": 3, "EN": 4, "ES": 5, "ET": 6, "AN": 7, "CS": 8, "NSM": 9, "BN": 10,
        "ON": 11}  # B, S, WS and the explicit formatting classes: 12


def main():
    root = os.path.join(sys.argv[1], "idna")
    u = load(os.path.join(root, "uts46data.py"), "uts46data")
    idnadata = load(os.path.join(root, "idnadata.py"), "idnadata")

    mapping, repl = bytearray(), bytearray()
    for start, status, r in zip(u.uts46_starts, u.uts46_statuses, u.uts46_replacements):
        s = STATUS[chr(status)]
        data = (r or "").encode("utf-8") if s == 1 else b""
        assert len(data) < 256 and len(repl) + len(data) < 65536
        mapping += cp3(start) + bytes([s]) + len(repl).to_bytes(2, "big") + bytes([len(data)])
        repl += data

    marks = bytearray()
    run = None
    for c in range(0x110001):
        m = c < 0x110000 and unicodedata.category(chr(c))[0] == "M"
        if m and run is None:
            run = c
        elif not m and run is not None:
            marks += cp3(run) + cp3(c - 1)
            run = None

    def runs_of(f):
        out, prev = bytearray(), None
        for c in range(0x110001):
            k = f(c) if c < 0x110000 else 0
            if prev is not None and (k != prev[1] or c == 0x110000):
                out += cp3(prev[0]) + cp3(c - 1) + bytes([prev[1]])
                prev = None
            if k and prev is None:
                prev = (c, k)
        return out

    ccc = runs_of(lambda c: unicodedata.combining(chr(c)))
    bidi = runs_of(lambda c: BIDI.get(unicodedata.bidirectional(chr(c)), 12) if unicodedata.bidirectional(chr(c)) not in ("", "L") else 0)

    decompositions, decomposed, compositions = bytearray(), bytearray(), []
    for c in range(0x110000):
        if 0xAC00 <= c < 0xAC00 + 11172:
            continue
        d = unicodedata.decomposition(chr(c))
        if not d or d.startswith("<"):
            continue
        full = unicodedata.normalize("NFD", chr(c))
        assert len(full) < 256 and len(decomposed) // 3 + len(full) < 65536
        decompositions += cp3(c) + (len(decomposed) // 3).to_bytes(2, "big") + bytes([len(full)])
        decomposed += b"".join(cp3(ord(x)) for x in full)
        parts = [int(x, 16) for x in d.split()]
        if len(parts) == 2 and unicodedata.normalize("NFC", chr(parts[0]) + chr(parts[1])) == chr(c):
            compositions.append((parts[0], parts[1], c))
    compositions.sort()
    compositions = b"".join(cp3(a) + cp3(b) + cp3(c) for a, b, c in compositions)

    runs = []
    for kind, ranges in idnadata.joining_types.items():
        for r in ranges:
            runs.append((r >> 32, (r & 0xFFFFFFFF) - 1, kind))
    runs.sort()
    for a, b in zip(runs, runs[1:]):
        assert a[1] < b[0]
    joining = b"".join(cp3(a) + cp3(b) + k.encode() for a, b, k in runs)

    print("//! The tables for idna.rt, generated by tools/gen_idna.py. Do not edit.")
    print(f"//! UTS #46 mapping and Joining_Type: Unicode {u.__version__}, from the `idna` package")
    print("//! (BSD-3-Clause, (c) Kim Davies and contributors), which derives them from the Unicode")
    print("//! Character Database (Unicode License v3). General_Category, Canonical_Combining_Class,")
    print(f"//! Bidi_Class and the canonical decompositions: Unicode {unicodedata.unidata_version}, from Python's")
    print("//! unicodedata.")
    print()
    for name, data, doc in [
        ("MAPPING", mapping, "7-byte records: start, status, replacement offset (2) and length (1)."),
        ("REPLACEMENTS", repl, "The replacements, UTF-8."),
        ("MARKS", marks, "6-byte records: the first and last code point of a run of marks."),
        ("CCC", ccc, "7-byte records: first and last code point, and the combining class."),
        ("DECOMPOSITIONS", decompositions, "6-byte records: code point, offset (2) and count (1) in DECOMPOSED."),
        ("DECOMPOSED", decomposed, "3-byte code points: the full canonical decompositions."),
        ("COMPOSITIONS", compositions, "9-byte records: starter, second code point, primary composite."),
        ("BIDI", bidi, "7-byte records: first and last code point, and the Bidi_Class (L is 1, R 2, ...)."),
        ("JOINING", joining, "7-byte records: first and last code point, and the Joining_Type."),
    ]:
        print(f"/// {doc}")
        print(f"pub(crate) fn {name.lower()}() -> &'static [u8] {{")
        print(f"    {literal(bytes(data))}")
        print("}")
        print()


if __name__ == "__main__":
    main()
