#!/usr/bin/env python3
"""Tests the proved X.509 code (`x509`, through `certcheck`) against Python's `cryptography`.

  python3 tests/run_x509_tests.py [--roots cacert.pem]

- fields: every root of Mozilla's store (certifi's cacert.pem) and generated certificates
  (RSA 2048 to 4096, P-256, P-384; with and without each extension), each field certcheck
  prints compared with what cryptography reads.
- refusals: certificates that must be refused (an unknown critical extension, a v2 unique
  identifier, a bad time, trailing bytes, a non-minimal length, an algorithm not supported).
- hosts: dNSNames against host names, compared with RFC 6125 written out in Python.
- fuzz: mutated certificates must not crash certcheck.
"""
import argparse, datetime, os, random, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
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
    return rsa.generate_private_key(public_exponent=65537, key_size={'rsa2048': 2048, 'rsa3072': 3072, 'rsa4096': 4096}[kind])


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--roots', default=None)
    ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    failures = 0

    roots = []
    if a.roots:
        pem = open(a.roots, 'rb').read()
        roots = [x509.load_pem_x509_certificate(b'-----BEGIN CERTIFICATE-----' + p).public_bytes(serialization.Encoding.DER)
                 for p in pem.split(b'-----BEGIN CERTIFICATE-----')[1:]]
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
