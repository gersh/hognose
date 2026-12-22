#!/usr/bin/env python3
"""Runs x509-limbo (https://github.com/C2SP/x509-limbo, limbo.json) through `certcheck verify`.

  python3 tests/run_limbo.py limbo.json [--jobs 8] [--show N]

Each server-validation case gives trusted roots, untrusted intermediates, a leaf, a host name, a
time and the result a validator should give. What matters most is that no case limbo expects to
fail is accepted: those are listed one by one. Cases that expect success and are refused are
counted (this is stricter than browsers in places, see x509/README.md), as are the cases skipped:
client validation, IP and e-mail names, revocation (CRLs), which this doesn't check, and
limbo's own limits on depth.
"""
import argparse, datetime, json, os, struct, subprocess, sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from cryptography import x509
from cryptography.hazmat.primitives import serialization

# Cases limbo expects to fail that this accepts, each for a rule it doesn't check on purpose
# (x509/README.md, "What it doesn't do"). Any other such case fails the run.
LINT = 'a lint-level rule, not about whom the certificate names or who signed it'
KNOWN = {
    **{i: LINT for i in [
        'rfc5280::aki::cross-signed-root-missing-aki', 'rfc5280::aki::intermediate-missing-aki',
        'rfc5280::aki::leaf-missing-aki', 'rfc5280::ski::intermediate-missing-ski', 'rfc5280::ski::root-missing-ski',
        'webpki::aki::root-with-aki-all-fields', 'webpki::aki::root-with-aki-authoritycertissuer',
        'webpki::aki::root-with-aki-authoritycertserialnumber', 'webpki::aki::root-with-aki-missing-keyidentifier',
        'webpki::aki::root-with-aki-ski-mismatch', 'rfc5280::serial::too-long', 'rfc5280::serial::zero',
        'rfc5280::san::underscore-dns', 'rfc5280::san::noncritical-with-empty-subject',
        'webpki::san::san-critical-with-nonempty-subject', 'rfc5280::ca-empty-subject', 'rfc5280::pc::ica-noncritical-pc',
        'rfc5280::leaf-ku-keycertsign', 'webpki::malformed-aia', 'webpki::eku::ee-critical-eku',
        'webpki::forbidden-rsa-key-not-divisible-by-8-in-leaf', 'webpki::forbidden-rsa-not-divisible-by-8-in-root']},
    **{i: "the root's own extensions are not checked" for i in [
        'rfc5280::root-inconsistent-ca-extensions', 'rfc5280::root-missing-basic-constraints',
        'rfc5280::root-non-critical-basic-constraints', 'webpki::eku::root-has-eku']},
    **{i: 'the commonName is never read' for i in [
        'webpki::cn::case-mismatch', 'webpki::cn::not-in-san', 'webpki::cn::punycode-not-in-san',
        'webpki::cn::utf8-vs-punycode-mismatch']},
    'rfc5280::nc::not-allowed-in-ee-critical': "a leaf's own nameConstraints constrain nothing below it",
    'rfc5280::nc::not-allowed-in-ee-noncritical': "a leaf's own nameConstraints constrain nothing below it",
    'webpki::eku::ee-without-eku': 'no extKeyUsage allows every use (RFC 5280, section 4.2.1.12)',
    'webpki::eku::ee-anyeku': 'anyExtendedKeyUsage allows every use (RFC 5280, section 4.2.1.12)',
    'webpki::san::public-suffix-multi-label-wildcard-san': 'a wildcard over a public suffix is not refused',
}

HERE = os.path.dirname(os.path.abspath(__file__))
CERTCHECK = os.path.join(HERE, '..', 'bazel-bin', 'certcheck', 'certcheck')


def der(pem):
    return x509.load_pem_x509_certificate(pem.encode()).public_bytes(serialization.Encoding.DER)


def run(case):
    when = case['validation_time']
    when = datetime.datetime.fromisoformat(when) if when else datetime.datetime.now(datetime.timezone.utc)
    blob = struct.pack('>Q', max(0, int(when.timestamp())))
    for tag, pems in ((b'C', [case['peer_certificate']] + case['untrusted_intermediates']), (b'R', case['trusted_certs'])):
        for p in pems:
            d = der(p)
            blob += tag + struct.pack('>I', len(d)) + d
    host = case['expected_peer_name']['value']
    r = subprocess.run([CERTCHECK, 'verify', host], input=blob, capture_output=True, timeout=600)
    if r.returncode != 0:
        return 'crash'
    return 'ok' if r.stdout.startswith(b'ok ') else 'no'


def skip(case):
    if case['validation_kind'] != 'SERVER':
        return 'client validation'
    name = case['expected_peer_name']
    if not name or name['kind'] != 'DNS':
        return 'not a DNS name'
    if case['crls']:
        return 'revocation'
    if case['max_chain_depth'] is not None:
        return 'a depth limit of the harness'
    eku = case['extended_key_usage'] or []
    if eku and eku != ['serverAuth']:
        return 'other extended key usage'
    try:
        der(case['peer_certificate'])
        [der(p) for p in case['untrusted_intermediates'] + case['trusted_certs']]
    except Exception:
        return 'cryptography cannot read it'
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('limbo')
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--show', type=int, default=40)
    a = ap.parse_args()
    cases = json.load(open(a.limbo))['testcases']
    skipped = Counter()
    todo = []
    for c in cases:
        why = skip(c)
        if why:
            skipped[why] += 1
        else:
            todo.append(c)
    with ThreadPoolExecutor(a.jobs) as pool:
        got = list(pool.map(run, todo))
    tally = Counter()
    wrong = []
    refused = Counter()
    for c, g in zip(todo, got):
        want = c['expected_result']
        if g == 'crash':
            tally['crash'] += 1
            wrong.append(('CRASH', c))
        elif want == 'FAILURE' and g == 'ok' and c['id'] in KNOWN:
            tally['accepted, limbo expects failure, known (see KNOWN)'] += 1
        elif want == 'FAILURE' and g == 'ok':
            tally['accepted, limbo expects failure'] += 1
            wrong.append(('ACCEPTED', c))
        elif want == 'SUCCESS' and g == 'no':
            tally['refused, limbo expects success'] += 1
            refused[c['id'].split('::')[0]] += 1
        else:
            tally['agree'] += 1
    for kind, c in wrong[:a.show]:
        print(f"{kind} {c['id']}: {c['description'][:160]!r}")
    print(f'limbo {json.load(open(a.limbo))["version"]}: {len(todo)} cases run, {sum(skipped.values())} skipped {dict(skipped)}')
    for k, v in sorted(tally.items()):
        print(f'  {k}: {v}')
    if refused:
        print('  refused by family:', dict(refused.most_common()))
    sys.exit(1 if wrong else 0)


if __name__ == '__main__':
    main()
