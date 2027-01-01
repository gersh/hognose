# x509

X.509 certificates for TLS (RFC 5280), with no assumption in its proofs: DER, a certificate's
fields and extensions, host names, signatures, and the validation of a path up to a root. Each
function is proved against `specs/`, which reads DER by position in the bytes.

| File | Proved against | What it says |
|------|----------------|--------------|
| `src/der.rt` | `specs/Der.antt` | tags and lengths in DER: minimal lengths only, no high tags, contents inside their parent |
| `src/time.rt` | `specs/Der.antt` | UTCTime (YY < 50 is 20YY) and GeneralizedTime, as seconds since 1970; real dates only |
| `src/cert.rt` | `specs/Cert.antt` | a v3 certificate: TBSCertificate, algorithm (the same inside and out), signature, names, validity, key |
| `src/ext.rt` | `specs/Cert.antt` | extensions: an unknown critical one or a repeated known one refuses the certificate; basicConstraints, keyUsage, extKeyUsage |
| `src/name.rt` | `specs/Names.antt` | RFC 6125 host matching on subjectAltName dNSNames |
| `src/limits.rt` | `specs/Limits.antt` | Mozilla's limits on five of its roots: a date for four, `.tr` for one |
| `src/sig.rt` | `specs/Valid.antt` (`Signs`) | the signature, by the proved verifiers of `crypto` |
| `src/chain.rt` | `specs/Valid.antt` (`Valid`) | `check`: a path that it accepts is valid; `validate` builds one and checks it |
| `src/roots.rt` | | Mozilla's roots, as data from NSS (`tools/gen_roots.py`) |

## What `Valid` says

`Valid path root host now` holds when the path is not empty and:

- the leaf (the path's first certificate) names the host in a dNSName of its subjectAltName,
  exactly up to ASCII case or by a leftmost `*.` over one label followed by at least two; its
  extKeyUsage, if it has one, allows serverAuth; its keyUsage, if it has one, allows
  digitalSignature; it is not a CA;
- every certificate is issued by the next one, the last by the root: both decode, `now` is
  within the validity periods of both (the root's too), an RSA key in the certificate has at
  least 2048 bits, its issuer is the issuer's subject byte for byte, the issuer has no
  nameConstraints, and its signature verifies under the issuer's key over its TBSCertificate
  (RSA PKCS #1 v1.5 with SHA-256, SHA-384 or SHA-512 and a key of at least 2048 bits; ECDSA
  P-256 or P-384 with SHA-256 or SHA-384);
- each issuer that is not the root is a CA (basicConstraints cA), its pathLenConstraint allows
  the CAs below it, its keyUsage allows keyCertSign, and its extKeyUsage, if it has one, allows
  serverAuth. The root is trusted as it is, apart from its validity period and Mozilla's limits;
  its own signature and extensions aren't checked;
- **Mozilla's limits on its roots are kept.** A root is known by its subject, byte for byte.
  - If the path's root is one of these, the leaf's notBefore is no later than the time given
    (that second itself is allowed): Izenpe.com, 2026-04-15 23:59:59 UTC; Autoridad de
    Certificacion Firmaprofesional CIF A62634068, 2026-08-06 07:01:00; DigiCert Trusted Root G4,
    2026-09-14 23:59:59; emSign Root CA - G1, 2026-11-16 23:59:59.
  - If any issuer in the path is TUBITAK Kamu SM SSL Kok Sertifikasi - Surum 1, every dNSName of
    the leaf ends in `.tr`, in any case, with something before it. So a cross-certificate for
    that root doesn't lift the limit.

An absent keyUsage allows every use (RFC 5280, section 4.2.1.3), and an absent pathLenConstraint
is read as 255, more than any path this builds. Two rules are stricter than RFC 5280: a CA can't
be the leaf, and a self-issued CA counts against the pathLenConstraints above it.

## Where the limits come from

They are Mozilla's as of NSS changeset `019b24a872d10bb0cb7b0a7fd38b1b76b31390fc`, the one the roots are
from: `CKA_NSS_SERVER_DISTRUST_AFTER` in its `certdata.txt`, and the built-in name constraints in its
`genname.c`. They are constants in the spec, so they don't follow Mozilla by themselves.
`tools/gen_roots.py` refuses to write the roots from a newer list whose limits aren't these.
`genname.c` has one more entry, for the French government's IGC/A, which isn't in the list any more.

Where this isn't exactly what Firefox does:

- Firefox knows a dated root by its whole certificate, and lifts the date from a root that the
  user added. Here a root added with `HOGNOSE_EXTRA_ROOTS` that has a dated root's subject keeps the
  date. That is stricter.
- Firefox also holds the dNSNames in the CA certificates below TUBITAK's root to `.tr`. Here only
  the leaf's are, the only ones that are ever compared with a host.
- Firefox checks that each dNSName is well formed. Here only its ending is looked at.

## What it doesn't do

- **nameConstraints**: a path with an issuer that has them is refused, not checked.
- **Revocation** (CRLs, OCSP) and Certificate Transparency: not checked.
- **IP addresses** in subjectAltName, and names in the subject's commonName: not matched.
- **A wildcard over a public suffix** (`*.co.uk`) matches like any other; the Baseline
  Requirements forbid CAs to issue one.
- **Lint-level rules** of RFC 5280 and the Baseline Requirements that don't bear on whom a
  certificate names or who signed it are not checked: that authority and subject key
  identifiers are present, the serial number's size, an underscore in a dNSName, a commonName
  that is also in the subjectAltName, the root's own extensions, the AIA's contents.
- **Path building** is greedy, not proved, and not needed for soundness: at each step it tries
  the roots that name the last certificate's issuer, then the first unused certificate that does,
  up to 8 under the root; every path it would return goes through the proved `check`. A server
  whose chain needs backtracking (two certificates with the same name, one cross-signed) can fail
  to validate where a browser would succeed.
- Other algorithms (RSA-PSS in certificates, P-521, Ed25519, SHA-1) make a certificate's
  signature unverifiable. Such a certificate can still be a root, since a root's own signature is
  never checked.

## Tests

`tests/run_x509_tests.py --certdata certdata.txt` (NSS's file, at the changeset above) checks that the
compiled roots are exactly those it trusts for websites, and compares `certcheck` (which runs this
code) with Python's `cryptography`: every field of the roots and of generated certificates, malformed
certificates that must be refused, host matching, generated chains checked by both this code and
`cryptography`'s verifier, and mutated certificates that must not crash it. 28 of the chains are
about Mozilla's limits, with roots made for the test that have the real ones' names: each date to the second,
`.tr` and what only looks like it, through an intermediate, and cross-signed. Then each of the 112
roots' names is tried against the file's limits.
