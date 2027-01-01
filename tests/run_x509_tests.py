#!/usr/bin/env python3
"""Tests the proved X.509 code (`x509`, through `certcheck`) against Python's `cryptography`.

  python3 tests/run_x509_tests.py [--certdata certdata.txt]

certdata.txt is lib/ckfw/builtins/certdata.txt of Mozilla's NSS at the changeset that
x509/src/roots_data.rt names.

- roots: the compiled roots are exactly those that certdata.txt trusts for websites, and a root
  that Mozilla has removed isn't among them (that one without certdata.txt too).
- fields: every compiled root and generated certificates (RSA 2048 to 4096, P-256, P-384; with and without each extension), each field certcheck
  prints compared with what cryptography reads.
- refusals: certificates that must be refused (an unknown critical extension, a v2 unique
  identifier, a bad time, trailing bytes, a non-minimal length, an algorithm not supported).
- hosts: dNSNames against host names, compared with RFC 6125 written out in Python.
- chains: generated paths (leaf, intermediates, root) through `certcheck verify`, which runs
  `x509::chain::validate`, compared with cryptography's own verifier (`x509.verification`), and
  cases where this is stricter on purpose, with what each must give.
- Mozilla's limits on five roots: made roots with their names and keys of our own, around each
  date and around `.tr`, through an intermediate and cross-signed by another root. With
  certdata.txt, every root's name: its date there is kept, and no other root has one.
- fuzz: mutated certificates must not crash certcheck.
"""
import argparse, datetime, hashlib, importlib.util, ipaddress, os, random, struct, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509 import verification
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

HERE = os.path.dirname(os.path.abspath(__file__))
CERTCHECK = os.path.join(HERE, '..', 'bazel-bin', 'certcheck', 'certcheck')
ALGS = {'1.2.840.113549.1.1.11': 1, '1.2.840.113549.1.1.12': 2, '1.2.840.113549.1.1.13': 3,
        '1.2.840.10045.4.3.2': 4, '1.2.840.10045.4.3.3': 5}


def run(der, *args):
    r = subprocess.run([CERTCHECK, *args], input=der, capture_output=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(f'certcheck exited {r.returncode}: {r.stderr[:200]}')
    return r.stdout.decode()


def expected(der):
    c = x509.load_der_x509_certificate(der)
    alg = ALGS.get(c.signature_algorithm_oid.dotted_string, 0)
    k = c.public_key()
    if isinstance(k, rsa.RSAPublicKey):
        kind, bits = 1, k.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.PKCS1)
    elif isinstance(k, ec.EllipticCurvePublicKey) and k.curve.name in ('secp256r1', 'secp384r1'):
        kind = 2 if k.curve.name == 'secp256r1' else 3
        bits = k.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    else:
        return 'none\n'
    exts = {e.oid.dotted_string: e for e in c.extensions}
    basic = exts.get('2.5.29.19')
    b = (0, 255) if basic is None else (int(basic.value.ca), 255 if basic.value.path_length is None else basic.value.path_length)
    ku = exts.get('2.5.29.15')
    if ku is None:
        u = 255
    else:
        v = ku.value
        u = (128 * v.digital_signature + 64 * v.content_commitment + 32 * v.key_encipherment
             + 16 * v.data_encipherment + 8 * v.key_agreement + 4 * v.key_cert_sign + 2 * v.crl_sign
             + (v.encipher_only if v.key_agreement else 0))
    eku = exts.get('2.5.29.37')
    servers = 1 if eku is None or ExtendedKeyUsageOID.SERVER_AUTH in eku.value else 0
    return ''.join([
        f'alg {alg}\n', f'issuer {c.issuer.public_bytes().hex()}\n',
        f'subject {c.subject.public_bytes().hex()}\n',
        f'not_before {int(c.not_valid_before_utc.timestamp())}\n',
        f'not_after {int(c.not_valid_after_utc.timestamp())}\n', f'key {kind}\n', f'key_bits {bits.hex()}\n',
        f'basic {b[0]} {b[1]}\n', f'usage {u}\n', f'servers {servers}\n',
        f'name_constraints {int("2.5.29.30" in exts)}\n'])


# ---- Generated certificates

def key(kind, rng):
    if kind == 'p256':
        return ec.generate_private_key(ec.SECP256R1())
    if kind == 'p384':
        return ec.generate_private_key(ec.SECP384R1())
    return rsa.generate_private_key(public_exponent=65537, key_size={'rsa1024': 1024, 'rsa2048': 2048, 'rsa3072': 3072, 'rsa4096': 4096}[kind])


def name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn), x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'Test')])


def make(rng, subject_key, issuer_key, *, hosts=('example.com',), ca=False, path=None, ku=True, eku=True,
         nc=False, hash_=None, start=None, days=90, extra=()):
    start = start or datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    b = (x509.CertificateBuilder().subject_name(name('leaf' if not ca else 'ca'))
         .issuer_name(name('issuer')).public_key(subject_key.public_key())
         .serial_number(rng.getrandbits(120)).not_valid_before(start)
         .not_valid_after(start + datetime.timedelta(days=days)))
    if hosts:
        b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(h) for h in hosts]), critical=False)
    if ca or path is not None:
        b = b.add_extension(x509.BasicConstraints(ca=ca, path_length=path), critical=True)
    if ku:
        b = b.add_extension(x509.KeyUsage(digital_signature=not ca, content_commitment=False, key_encipherment=False,
                                          data_encipherment=False, key_agreement=False, key_cert_sign=ca,
                                          crl_sign=ca, encipher_only=False, decipher_only=False), critical=True)
    if eku:
        b = b.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH, ExtendedKeyUsageOID.SERVER_AUTH]
                                                  if eku is True else [ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
    if nc:
        b = b.add_extension(x509.NameConstraints(permitted_subtrees=[x509.DNSName('example.com')], excluded_subtrees=None), critical=True)
    for e, crit in extra:
        b = b.add_extension(e, critical=crit)
    h = hash_ or (hashes.SHA384() if isinstance(issuer_key, ec.EllipticCurvePrivateKey) and issuer_key.curve.name == 'secp384r1' else hashes.SHA256())
    return b.sign(issuer_key, h).public_bytes(serialization.Encoding.DER)


def generated(rng):
    keys = {k: key(k, rng) for k in ('rsa2048', 'rsa3072', 'rsa4096', 'p256', 'p384')}
    out = []
    for sk in keys:
        for ik in keys:
            out.append(make(rng, keys[sk], keys[ik]))
    for h in (hashes.SHA256(), hashes.SHA384(), hashes.SHA512()):
        out.append(make(rng, keys['p256'], keys['rsa2048'], hash_=h))
    out.append(make(rng, keys['p256'], keys['p256'], hash_=hashes.SHA384()))
    out += [make(rng, keys['p256'], keys['p256'], ca=True, path=p) for p in (None, 0, 1, 5)]
    out += [make(rng, keys['p256'], keys['p256'], ku=False), make(rng, keys['p256'], keys['p256'], eku=False),
            make(rng, keys['p256'], keys['p256'], eku='client'), make(rng, keys['p256'], keys['p256'], hosts=()),
            make(rng, keys['p256'], keys['p256'], ca=True, nc=True),
            make(rng, keys['p256'], keys['p256'], start=datetime.datetime(2049, 12, 31, 23, 59, 59, tzinfo=datetime.timezone.utc), days=1),
            make(rng, keys['p256'], keys['p256'], start=datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc), days=366),
            make(rng, keys['p256'], keys['p256'], start=datetime.datetime(2028, 2, 29, 12, 0, 0, tzinfo=datetime.timezone.utc), days=30000),
            make(rng, keys['p256'], keys['p256'], extra=[(x509.UnrecognizedExtension(x509.ObjectIdentifier('1.2.3.4'), b'\x05\x00'), False)])]
    for _ in range(40):
        out.append(make(rng, keys[rng.choice(list(keys))], keys[rng.choice(list(keys))],
                        hosts=[f'h{rng.randrange(1000)}.example.org' for _ in range(rng.randrange(1, 6))],
                        ca=rng.random() < 0.3, ku=rng.random() < 0.7, eku=rng.choice([True, False, 'client']),
                        days=rng.randrange(1, 4000)))
    return out, keys


def refused(rng, keys):
    """Certificates the code must refuse, each with why."""
    k = keys['p256']
    base = make(rng, k, k)
    cases = [
        ('unknown critical extension', make(rng, k, k, extra=[(x509.UnrecognizedExtension(x509.ObjectIdentifier('1.2.3.4'), b'\x05\x00'), True)])),
        ('trailing byte', base + b'\x00'),
        ('truncated', base[:-1]),
        ('P-521 key', make(rng, ec.generate_private_key(ec.SECP521R1()), k)),
    ]
    # A non-minimal length: the outer SEQUENCE's length written with one more octet.
    if base[1] == 0x82:
        cases.append(('non-minimal length', bytes([0x30, 0x83, 0]) + base[2:]))
    # A time with a bad month: patch the notBefore's month digits in the UTCTime.
    i = base.find(b'\x17\x0d')
    if i > 0:
        bad = bytearray(base)
        bad[i + 4:i + 6] = b'13'
        cases.append(('month 13', bytes(bad)))
        bad = bytearray(base)
        bad[i + 6:i + 8] = b'30'
        bad[i + 4:i + 6] = b'02'
        cases.append(('February 30', bytes(bad)))
    return cases


# ---- Host names: RFC 6125 as the spec reads it, in Python

def names(dns, host):
    d, h = dns.lower(), host.lower()
    if d == h:
        return True
    if d.startswith('*.') and '.' in d[2:] and '.' in h:
        first = h.index('.')
        return first > 0 and d[1:] == h[first:]
    return False


def hosts(rng, keys):
    k = keys['p256']
    pairs = [('example.com', 'example.com'), ('Example.COM', 'example.com'), ('*.example.com', 'www.example.com'),
             ('*.example.com', 'example.com'), ('*.example.com', 'a.b.example.com'), ('*.com', 'example.com'),
             ('*.co.uk', 'example.co.uk'), ('w*.example.com', 'www.example.com'), ('*.example.com', '.example.com'),
             ('example.com', 'example.com.'), ('xn--bcher-kva.example', 'xn--bcher-kva.example'),
             ('*.EXAMPLE.com', 'WWW.example.COM'), ('example.com', 'example.co'), ('a.example.com', 'b.example.com')]
    alphabet = 'ab.*-'
    for _ in range(300):
        d = ''.join(rng.choice(alphabet) for _ in range(rng.randrange(1, 8)))
        h = ''.join(rng.choice('ab.-') for _ in range(rng.randrange(1, 8)))
        pairs.append((d, h))
    cases = []
    for d, h in pairs:
        try:
            der = make(rng, k, k, hosts=[d])
        except Exception:
            continue
        cases.append((d, h, der))
    # several names, the match not first
    cases.append(('a.test,*.example.com', 'x.example.com', make(rng, k, k, hosts=['a.test', '*.example.com'])))
    return cases


# ---- Chains

UTC = datetime.timezone.utc
NOW = datetime.datetime(2026, 6, 1, tzinfo=UTC)


class CA:
    """A key and a name that issues certificates."""

    def __init__(self, rng, kind, cn):
        self.key, self.name, self.rng = key(kind, rng), name(cn), rng
        self.cert = None


def issue(rng, subject, issuer, *, ca=False, path=None, hosts=None, ku=True, eku=True, nc=False, days=(-30, 365),
          signer=None, hash_=None, ku_sign=None, bc=True, since=None):
    """subject (a CA or a leaf key and name) issued by issuer; signer signs in place of issuer's key;
    since is the notBefore, in place of days[0]."""
    b = (x509.CertificateBuilder().subject_name(subject.name).issuer_name(issuer.name)
         .public_key(subject.key.public_key()).serial_number(rng.getrandbits(120) + 1)
         .not_valid_before(since or NOW + datetime.timedelta(days=days[0])).not_valid_after(NOW + datetime.timedelta(days=days[1])))
    b = b.add_extension(x509.SubjectKeyIdentifier.from_public_key(subject.key.public_key()), critical=False)
    if subject is not issuer:
        b = b.add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer.key.public_key()), critical=False)
    if hosts:
        b = b.add_extension(x509.SubjectAlternativeName([x509.IPAddress(h) if isinstance(h, ipaddress.IPv4Address) else x509.DNSName(h) for h in hosts]), critical=False)
    if bc:
        b = b.add_extension(x509.BasicConstraints(ca=ca, path_length=path if ca else None), critical=True)
    if ku:
        cs = ca if ku_sign is None else ku_sign
        b = b.add_extension(x509.KeyUsage(digital_signature=not ca, content_commitment=False, key_encipherment=False,
                                          data_encipherment=False, key_agreement=False, key_cert_sign=cs, crl_sign=ca,
                                          encipher_only=False, decipher_only=False), critical=True)
    if eku:
        b = b.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH] if eku is True else [ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
    if nc:
        b = b.add_extension(x509.NameConstraints(permitted_subtrees=[x509.DNSName('example.com')], excluded_subtrees=None), critical=True)
    k = (signer or issuer).key
    h = hash_ or (hashes.SHA384() if isinstance(k, ec.EllipticCurvePrivateKey) and k.curve.name == 'secp384r1' else hashes.SHA256())
    return b.sign(k, h).public_bytes(serialization.Encoding.DER)


def verify_input(chain, roots, when=NOW):
    out = struct.pack('>Q', int(when.timestamp()))
    for tag, ders in ((b'C', chain), (b'R', roots)):
        for d in ders:
            out += tag + struct.pack('>I', len(d)) + d
    return out


def theirs(chain, roots, host, when=NOW):
    store = verification.Store([x509.load_der_x509_certificate(r) for r in roots])
    verifier = verification.PolicyBuilder().store(store).time(when).build_server_verifier(verification.DNSName(host))
    try:
        verifier.verify(x509.load_der_x509_certificate(chain[0]), [x509.load_der_x509_certificate(c) for c in chain[1:]])
        return True
    except verification.VerificationError:
        return False


def chain_cases(rng):
    """(why, chain, roots, host, time, what this must give or None to agree with cryptography)."""
    kinds = ('p256', 'p384', 'rsa2048')
    cases = []
    root = CA(rng, 'p256', 'Root P-256')
    root.cert = issue(rng, root, root, ca=True)
    others = {}
    for kind in kinds:
        r = CA(rng, kind, f'Root {kind}')
        r.cert = issue(rng, r, r, ca=True)
        others[kind] = r
    leafk = CA(rng, 'p256', 'leaf')
    for rk in kinds:
        for ik in kinds:
            for lk in kinds:
                r = others[rk]
                i = CA(rng, ik, f'Int {ik} under {rk}')
                ic = issue(rng, i, r, ca=True, path=0)
                l = CA(rng, lk, 'www.example.com')
                lc = issue(rng, l, i, hosts=['www.example.com'])
                cases.append((f'leaf {lk} < int {ik} < root {rk}', [lc, ic], [r.cert], 'www.example.com', NOW, True))
    i1, i2 = CA(rng, 'p256', 'Int one'), CA(rng, 'p384', 'Int two')
    i1c = issue(rng, i1, root, ca=True, path=1)
    i2c = issue(rng, i2, i1, ca=True, path=0)
    lc = issue(rng, leafk, i2, hosts=['a.example.com', '*.example.org'])
    roots = [others['rsa2048'].cert, others['p384'].cert, root.cert]
    cases += [
        ('two intermediates', [lc, i2c, i1c], roots, 'a.example.com', NOW, True),
        ('intermediates out of order', [lc, i1c, i2c], roots, 'a.example.com', NOW, True),
        ('an unrelated certificate sent too', [lc, others['p256'].cert, i2c, i1c], roots, 'a.example.com', NOW, True),
        ('wildcard host', [lc, i2c, i1c], roots, 'x.example.org', NOW, True),
        ('wildcard over two labels', [lc, i2c, i1c], roots, 'y.x.example.org', NOW, False),
        ('wrong host', [lc, i2c, i1c], roots, 'b.example.com', NOW, False),
        ('missing intermediate', [lc, i2c], roots, 'a.example.com', NOW, False),
        ('root not in the store', [lc, i2c, i1c], [others['p256'].cert], 'a.example.com', NOW, False),
        ('expired leaf (at a later time)', [lc, i2c, i1c], roots, 'a.example.com', NOW + datetime.timedelta(days=400), False),
        ('not yet valid', [lc, i2c, i1c], roots, 'a.example.com', NOW - datetime.timedelta(days=40), False),
    ]
    # pathlen 0 at the upper intermediate with one below it
    j1 = CA(rng, 'p256', 'Int tight')
    j1c = issue(rng, j1, root, ca=True, path=0)
    j2 = CA(rng, 'p256', 'Int below tight')
    j2c = issue(rng, j2, j1, ca=True, path=0)
    cases.append(('pathlen 0 with a CA below', [issue(rng, leafk, j2, hosts=['p.example.com']), j2c, j1c], [root.cert], 'p.example.com', NOW, False))
    # a forged signature: the right names, another key
    forger = CA(rng, 'p256', 'forger')
    cases.append(('signed by another key', [issue(rng, leafk, i2, hosts=['f.example.com'], signer=forger), i2c, i1c], roots, 'f.example.com', NOW, False))
    # an intermediate that is not a CA, or may not sign certificates
    n = CA(rng, 'p256', 'Not a CA')
    nc = issue(rng, n, root, ca=False, hosts=['n.example.com'])
    cases.append(('issuer not a CA', [issue(rng, leafk, n, hosts=['n.example.com']), nc], [root.cert], 'n.example.com', NOW, False))
    k = CA(rng, 'p256', 'No keyCertSign')
    kc = issue(rng, k, root, ca=True, ku_sign=False)
    cases.append(('issuer without keyCertSign', [issue(rng, leafk, k, hosts=['k.example.com']), kc], [root.cert], 'k.example.com', NOW, False))
    e = CA(rng, 'p256', 'Client only')
    ec_ = issue(rng, e, root, ca=True, eku='client')
    cases.append(('intermediate for clients only', [issue(rng, leafk, e, hosts=['e.example.com']), ec_], [root.cert], 'e.example.com', NOW, False))
    cases.append(('leaf for clients only', [issue(rng, leafk, i2, hosts=['c.example.com'], eku='client'), i2c, i1c], roots, 'c.example.com', NOW, False))
    cases.append(('expired intermediate', [issue(rng, leafk, i2, hosts=['x.example.com']), issue(rng, i2, i1, ca=True, path=0, days=(-400, -1)), i1c], roots, 'x.example.com', NOW, False))
    cases.append(('leaf directly under the root', [issue(rng, leafk, root, hosts=['d.example.com'])], [root.cert], 'd.example.com', NOW, True))
    for h in (hashes.SHA256(), hashes.SHA384(), hashes.SHA512()):
        r = others['rsa2048']
        cases.append((f'RSA {h.name}', [issue(rng, leafk, r, hosts=['h.example.com'], hash_=h)], [r.cert], 'h.example.com', NOW, True))
    cases.append(('ECDSA P-256 key, SHA-384', [issue(rng, leafk, root, hosts=['s.example.com'], hash_=hashes.SHA384())], [root.cert], 's.example.com', NOW, True))
    weak = CA(rng, 'rsa1024', 'Weak')
    weakc = issue(rng, weak, root, ca=True)
    cases.append(('RSA-1024 leaf, which this refuses', [issue(rng, CA(rng, 'rsa1024', 'weak leaf'), root, hosts=['w.example.com'])], [root.cert], 'w.example.com', NOW, 'strict'))
    cases.append(('RSA-1024 intermediate', [issue(rng, leafk, weak, hosts=['w.example.com']), weakc], [root.cert], 'w.example.com', NOW, False))
    cases.append(('a CA as the leaf', [issue(rng, CA(rng, 'p256', 'ca leaf'), root, ca=True, ku=False, hosts=['l.example.com'])], [root.cert], 'l.example.com', NOW, False))
    old = CA(rng, 'p256', 'Old root')
    old.cert = issue(rng, old, old, ca=True, days=(-800, -1))
    cases.append(('expired root', [issue(rng, leafk, old, hosts=['o.example.com'])], [old.cert], 'o.example.com', NOW, False))
    # Stricter than cryptography on purpose (each a rule in spec.Valid):
    m = CA(rng, 'p256', 'Constrained')
    mc = issue(rng, m, root, ca=True, nc=True)
    cases.append(('nameConstraints, which this refuses', [issue(rng, leafk, m, hosts=['www.example.com']), mc], [root.cert], 'www.example.com', NOW, 'strict'))
    # No keyUsage allows every use (RFC 5280, section 4.2.1.3).
    cases.append(('leaf without keyUsage', [issue(rng, leafk, root, hosts=['u.example.com'], ku=False)], [root.cert], 'u.example.com', NOW, True))
    return cases


# ---- Mozilla's limits on roots (specs/Limits.antt)

LATE = datetime.datetime(2027, 1, 1, tzinfo=UTC)
FOREVER = (-400, 4000)
SECOND = datetime.timedelta(seconds=1)
ARANY = '6c61dac3a2def031506be036d2a6fe401994fbd13df9c8d466599274c446ec98'
TUBITAK = '46edc3689046d53a453fb3104ab80dcaec658b2660ea1629dd7e867990648716'
# The last second at which each may have issued a server's certificate, by the root's SHA-256.
DATES = {
    '2530cc8e98321502bad96f9b1fba1b099e2d299e0f4548bb914f363bc0d4531f': datetime.datetime(2026, 4, 15, 23, 59, 59, tzinfo=UTC),
    '57de0583efd2b26e0361da99da9df4648def7ee8441c3b728afa9bcde0f9b26a': datetime.datetime(2026, 8, 6, 7, 1, 0, tzinfo=UTC),
    '552f7bdcf1a7af9e6ce672017f4f12abf77240c78e761ac203d1d9d20ac89988': datetime.datetime(2026, 9, 14, 23, 59, 59, tzinfo=UTC),
    '40f6af0346a99aa1cd1d555a4e9cce62c7f9634603ee406615833dc8c8d00367': datetime.datetime(2026, 11, 16, 23, 59, 59, tzinfo=UTC),
}


def stand_in(rng, der):
    """A root of our own with the name of the root der."""
    ca = CA(rng, 'p256', 'x')
    ca.name = x509.load_der_x509_certificate(der).subject
    assert ca.name.public_bytes() in der
    ca.cert = issue(rng, ca, ca, ca=True, days=FOREVER)
    return ca


def limit_cases(rng, roots):
    """chain_cases for the limited roots; roots: the compiled ones."""
    by = {hashlib.sha256(r).hexdigest(): r for r in roots}
    cases = []
    plain = CA(rng, 'p256', 'Root without limits')
    plain.cert = issue(rng, plain, plain, ca=True, days=FOREVER)
    mid = CA(rng, 'p256', 'Int under a limited root')
    leafk = CA(rng, 'p256', 'leaf')

    def leaf(issuer, hosts, since):
        der = issue(rng, leafk, issuer, hosts=hosts, days=FOREVER, since=since)
        assert x509.load_der_x509_certificate(der).not_valid_before_utc == since
        return der

    h = 'www.example.com'
    for sha, last in DATES.items():
        root = stand_in(rng, by[sha])
        cn = root.name.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value
        midc = issue(rng, mid, root, ca=True, days=FOREVER)
        cross = issue(rng, root, plain, ca=True, days=FOREVER)
        late = leaf(root, [h], last + SECOND)
        cases += [
            (f'{cn}: issued in its last second', [leaf(root, [h], last)], [root.cert], h, LATE, True),
            (f'{cn}: issued a second late', [late], [root.cert], h, LATE, 'strict'),
            (f'{cn}: issued a second late, by an intermediate', [leaf(mid, [h], last + SECOND), midc], [root.cert], h, LATE, 'strict'),
            (f'{cn}: issued late, and cross-signed by another root', [late, cross], [root.cert, plain.cert], h, LATE, True),
            (f'{cn}: issued in time, by an intermediate that was not',
             [leaf(mid, [h], last), issue(rng, mid, root, ca=True, days=FOREVER, since=last + SECOND)], [root.cert], h, LATE, True),
        ]
    root = stand_in(rng, by[TUBITAK])
    midc = issue(rng, mid, root, ca=True, days=FOREVER)
    cross = issue(rng, root, plain, ca=True, days=FOREVER)
    since = datetime.datetime(2026, 12, 1, tzinfo=UTC)
    for hosts, host, want in [
            (['www.example.gov.tr'], 'www.example.gov.tr', True),
            (['WWW.example.gov.TR'], 'www.example.gov.tr', True),
            (['*.example.gov.tr'], 'a.example.gov.tr', True),
            ([h], h, 'strict'),
            (['www.example.gov.tr', h], 'www.example.gov.tr', 'strict'),
            (['www.exampletr'], 'www.exampletr', 'strict'),
            (['tr'], 'tr', 'strict'),
            (['x.tr'], 'x.tr', True),
            (['*.com.tr'], 'www.com.tr', True),
            (['www.example.gov.tr', ipaddress.IPv4Address('192.0.2.1')], 'www.example.gov.tr', True),
            ([ipaddress.IPv4Address('192.0.2.1'), h, 'www.example.gov.tr'], 'www.example.gov.tr', 'strict'),
            (['www.example.gov.tr', '*.example.com'], 'www.example.gov.tr', 'strict'),
            (['www.example.gov.tr', 'www.example.gov.tr.example'], 'www.example.gov.tr', 'strict'),
            (['www.tr.example.com'], 'www.tr.example.com', 'strict')]:
        cases.append((f'TUBITAK for {", ".join(map(str, hosts))}', [leaf(root, hosts, since)], [root.cert], host, LATE, want))
    for host, want in (('www.example.com.tr', True), (h, 'strict')):
        cases.append((f'TUBITAK, by an intermediate, for {host}', [leaf(mid, [host], since), midc], [root.cert], host, LATE, want))
        cases.append((f'TUBITAK, cross-signed by another root, for {host}', [leaf(root, [host], since), cross], [plain.cert], host, LATE, want))
    return cases


def sweep(rng, roots):
    """Each root's name (roots: gen_roots.Root, read from certdata.txt): a date there is kept to the
    second, and a root without one may vouch for any name, TUBITAK's apart."""
    leafk, failures = CA(rng, 'p256', 'leaf'), 0
    for r in roots:
        root = stand_in(rng, r.der)

        def accepted(since):
            lc = issue(rng, leafk, root, hosts=['www.example.com'], days=FOREVER, since=since)
            return run(verify_input([lc], [root.cert], LATE), 'verify', 'www.example.com').startswith('ok ')

        if r.after:
            last = datetime.datetime.strptime(r.after, '%y%m%d%H%M%SZ').replace(tzinfo=UTC)
            ok = accepted(last) and not accepted(last + SECOND)
        else:
            ok = accepted(LATE) == (r.sha256 != TUBITAK)
        if not ok:
            failures += 1
            print(f'LIMIT {r.label}: not as in certdata.txt ({r.after})')
    print(f'limits: {len(roots) - failures}/{len(roots)} roots\' names as in certdata.txt')
    return failures


def run_chains(rng, roots):
    failures = 0
    cases = chain_cases(rng) + limit_cases(rng, roots)
    for why, chain, roots, host, when, want in cases:
        got = run(verify_input(chain, roots, when), 'verify', host).startswith('ok ')
        them = theirs(chain, roots, host, when)
        if want == 'strict':
            ok = not got
            note = f'(cryptography: {"accepts" if them else "refuses"})'
        else:
            ok = got == want and them == want
            note = f'(cryptography: {them})'
        if not ok:
            failures += 1
            print(f'CHAIN {why}: got {got}, want {want} {note}')
    print(f'chains: {len(cases) - failures}/{len(cases)} as expected')
    return failures


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--certdata', default=None)
    ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    failures = 0

    roots = [bytes.fromhex(l) for l in run(b'', 'roots').split()]
    gone = ARANY not in [hashlib.sha256(r).hexdigest() for r in roots]
    failures += not gone
    print(f'root store: {len(roots)} compiled roots, ' + ('without' if gone else 'WITH') + ' NetLock Arany, which Mozilla removed')
    mozilla = []
    if a.certdata:
        spec = importlib.util.spec_from_file_location('gen_roots', os.path.join(HERE, '..', 'tools', 'gen_roots.py'))
        gen_roots = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gen_roots)
        mozilla, _ = gen_roots.roots(open(a.certdata, encoding='utf-8').read())
        same = roots == [r.der for r in mozilla]
        failures += not same
        print(f'root store: {"equals" if same else "DIFFERS from"} certdata.txt ({len(mozilla)} roots)')
    gen, keys = generated(rng)
    certs = roots + gen
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda d: (d, run(d, 'fields')), certs))
    ok = 0
    for der, got in results:
        want = expected(der)
        if got == want:
            ok += 1
        else:
            failures += 1
            if failures <= 5:
                print('MISMATCH', x509.load_der_x509_certificate(der).subject.rfc4514_string())
                for g, w in zip(got.splitlines(), want.splitlines()):
                    if g != w:
                        print('  got ', g[:150]); print('  want', w[:150])
                if len(got.splitlines()) != len(want.splitlines()):
                    print('  got', got[:300]); print('  want', want[:300])
    print(f'fields: {ok}/{len(certs)} agree ({len(roots)} roots, {len(gen)} generated)')

    rf = refused(rng, keys)
    bad = [why for why, der in rf if run(der, 'fields') != 'none\n']
    failures += len(bad)
    print(f'refusals: {len(rf) - len(bad)}/{len(rf)} refused' + (f'; accepted: {bad}' if bad else ''))

    hs = hosts(rng, keys)
    hok = 0
    for d, h, der in hs:
        want = any(names(x, h) for x in d.split(',')) if ',' in d else names(d, h)
        got = run(der, 'host', h) == 'yes\n'
        if got == want:
            hok += 1
        else:
            failures += 1
            print(f'HOST MISMATCH dns={d!r} host={h!r} got={got} want={want}')
    print(f'hosts: {hok}/{len(hs)} agree')

    failures += run_chains(rng, roots)
    if mozilla:
        failures += sweep(rng, mozilla)

    crashes = 0
    seeds = certs[:60]
    with ThreadPoolExecutor(8) as pool:
        def fuzz(i):
            r = random.Random(i)
            der = bytearray(r.choice(seeds))
            for _ in range(r.randrange(1, 4)):
                op = r.randrange(3)
                j = r.randrange(len(der))
                if op == 0:
                    der[j] = r.randrange(256)
                elif op == 1:
                    del der[j]
                else:
                    der.insert(j, r.randrange(256))
            try:
                run(bytes(der), 'fields')
                run(bytes(der), 'host', 'example.com')
                return 0
            except Exception as e:
                print('CRASH', e)
                return 1
        crashes = sum(pool.map(fuzz, range(2000)))
    failures += crashes
    print(f'fuzz: 2000 mutated certificates, {crashes} crashes')
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    main()
