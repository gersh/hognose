#!/usr/bin/env python3
"""Writes x509/src/roots_data.rt: the roots that x509::roots trusts for TLS servers.

Usage: python3 -I tools/gen_roots.py certdata.txt genname.c CHANGESET > x509/src/roots_data.rt

The roots come from Mozilla's NSS (https://hg.mozilla.org/projects/nss, under the Mozilla Public
License 2.0), at the changeset CHANGESET: lib/ckfw/builtins/certdata.txt lists them, and
lib/certdb/genname.c has the names that some may vouch for. Kept are those that NSS trusts for
websites (CKA_TRUST_SERVER_AUTH is CKT_NSS_TRUSTED_DELEGATOR), each as its DER, in the file's order.

NSS limits some of them. Those limits are in the proved path check (x509/specs/Limits.antt and
x509/src/limits.rt), not in what this writes. So this writes nothing if NSS's limits aren't the
ones in LIMITS and NAMES below: change the spec, the code and these tables together.

Which roots are trusted is the input that the path check takes on trust, not something proved.
"""

import hashlib
import re
import sys

# The roots (by the SHA-256 of their DER) whose certificates NSS refuses if issued after a time
# (CKA_NSS_SERVER_DISTRUST_AFTER, as YYMMDDHHMMSSZ).
LIMITS = {
    "2530cc8e98321502bad96f9b1fba1b099e2d299e0f4548bb914f363bc0d4531f": "260415235959Z",  # Izenpe.com
    "57de0583efd2b26e0361da99da9df4648def7ee8441c3b728afa9bcde0f9b26a": "260806070100Z",  # Firmaprofesional
    "552f7bdcf1a7af9e6ce672017f4f12abf77240c78e761ac203d1d9d20ac89988": "260914235959Z",  # DigiCert Trusted Root G4
    "40f6af0346a99aa1cd1d555a4e9cce62c7f9634603ee406615833dc8c8d00367": "261116235959Z",  # emSign Root CA - G1
}
# genname.c's built-in name constraints: the names of the entries, and TUBITAK1's own, `.tr`.
# ANSSI's root (IGC/A) isn't in NSS's list any more.
NAMES = ["ANSSI", "TUBITAK1"]
DOT_TR = b"\x30\x09\xa0\x07\x30\x05\x82\x03.tr"

WHERE = "x509/specs/Limits.antt, x509/src/limits.rt and the tables in tools/gen_roots.py"


class Root:
    def __init__(self, label, der, subject, after):
        self.label, self.der, self.subject, self.after = label, der, subject, after
        self.sha256 = hashlib.sha256(der).hexdigest()


def objects(text):
    """certdata.txt's objects, each a dict from an attribute to its text, or to bytes if octal."""
    lines = iter(text[text.index("\nBEGINDATA"):].split("\n")[2:])
    found = []
    for line in lines:
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split(None, 2)
        if parts[0] == "CKA_CLASS":
            found.append({})
        if parts[1] == "MULTILINE_OCTAL":
            value = b""
            for more in lines:
                if more.strip() == "END":
                    break
                value += bytes(int(o, 8) for o in re.findall(r"\\([0-7]{3})", more))
        else:
            value = parts[2] if len(parts) > 2 else ""
        found[-1][parts[0]] = value
    return found


def roots(text):
    """(the roots trusted for websites, in order; the others that have a date, which don't matter)."""
    every = objects(text)
    trust = {(o["CKA_ISSUER"], o["CKA_SERIAL_NUMBER"]): o["CKA_TRUST_SERVER_AUTH"]
             for o in every if o["CKA_CLASS"] == "CKO_NSS_TRUST"}
    kept, rest = [], []
    for o in every:
        if o["CKA_CLASS"] != "CKO_CERTIFICATE":
            continue
        after = o.get("CKA_NSS_SERVER_DISTRUST_AFTER", "CK_FALSE")
        root = Root(o["CKA_LABEL"].strip('"'), o["CKA_VALUE"], o["CKA_SUBJECT"],
                    after.decode("ascii") if isinstance(after, bytes) else None)
        if root.after is None and after != "CK_FALSE":
            sys.exit(f"{root.label}: a distrust-after value that this can't read: {after}")
        if trust[o["CKA_ISSUER"], o["CKA_SERIAL_NUMBER"]] == "CKT_NSS_TRUSTED_DELEGATOR":
            kept.append(root)
        elif root.after:
            rest.append(root)
    return kept, rest


def c_bytes(source, name):
    """The bytes of the C string macro `name`."""
    body = re.search(r"#define " + name + r"\b((?:[^\n]*\\\n)*[^\n]*)", source)
    if not body:
        sys.exit(f"genname.c: no {name}")
    text = re.sub(r"/\*.*?\*/", "", body[1])
    out = b""
    for part in re.findall(r'"((?:\\.|[^"\\])*)"', text):
        for h, c in re.findall(r"\\x([0-9a-fA-F]{2})|([^\\])", part):
            out += bytes([int(h, 16)]) if h else c.encode("ascii")
    return out


def check(kept, genname):
    """What of NSS's limits isn't what LIMITS and NAMES say."""
    wrong = []
    now = {r.sha256: r for r in kept}
    for r in kept:
        if r.after != LIMITS.get(r.sha256):
            wrong.append(f"{r.label} ({r.sha256}): distrust after {r.after}, here {LIMITS.get(r.sha256)}")
    wrong += [f"{h}: has a limit here and isn't trusted for websites now" for h in LIMITS if h not in now]
    table = re.search(r"builtInNameConstraints\[\]\[2\] = \{(.*?)\};", genname, re.S)
    names = re.findall(r"NAME_CONSTRAINTS_ENTRY\((\w+)\)", table[1]) if table else None
    if names != NAMES:
        return wrong + [f"genname.c limits the names of {names}, here {NAMES}"]
    if c_bytes(genname, "TUBITAK1_NAME_CONSTRAINTS") != DOT_TR:
        wrong.append("genname.c's constraint for TUBITAK1 isn't .tr any more")
    if [r.subject for r in kept].count(c_bytes(genname, "TUBITAK1_SUBJECT_DN")) != 1:
        wrong.append("not exactly one root has TUBITAK1's subject")
    if any(r.subject == c_bytes(genname, "ANSSI_SUBJECT_DN") for r in kept):
        wrong.append("a root has ANSSI's subject, whose limit isn't here")
    # The proved check goes by the subject, so another root of the same name would share the limit.
    limited = [r.subject for r in kept if r.after]
    wrong += [f"{r.label}: has a limited root's subject and isn't it" for r in kept
              if not r.after and r.subject in limited]
    return wrong


def literal(data: bytes) -> str:
    return 'b"' + "".join(f"\\x{b:02x}" for b in data) + '"'


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    data = open(sys.argv[1], "rb").read()
    genname = open(sys.argv[2], encoding="utf-8").read()
    kept, rest = roots(data.decode("utf-8"))
    for r in rest:
        print(f"note: {r.label} has a date ({r.after}) and isn't trusted for websites: left out", file=sys.stderr)
    wrong = check(kept, genname)
    if wrong:
        sys.exit("NSS's limits on roots aren't the ones here:\n  " + "\n  ".join(wrong) + f"\nChange {WHERE}.")
    print("//! The roots for roots.rt, generated by tools/gen_roots.py. Do not edit.")
    print(f"//! From Mozilla's NSS at changeset {sys.argv[3]}")
    print(f"//! (certdata.txt, SHA-256 {hashlib.sha256(data).hexdigest()}),")
    print(f"//! under the Mozilla Public License 2.0: the {len(kept)} CA certificates it trusts for websites.")
    print("//! Mozilla's limits on five of them are in limits.rt.")
    print()
    print("/// How many roots there are.")
    print(f"pub const COUNT: usize = {len(kept)};")
    print()
    print("/// The DER of root `n`; empty past the last.")
    print("pub(crate) fn root(n: usize) -> &'static [u8] {")
    for i, r in enumerate(kept):
        print(f"    if n == {i} {{")
        print("        return " + literal(r.der) + ";")
        print("    }")
    print('    b""')
    print("}")


if __name__ == "__main__":
    main()
