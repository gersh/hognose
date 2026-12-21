#!/usr/bin/env python3
"""Checks the proved primitives of `crypto` (through `cryptodump`) against Python (test code).

SHA-256, SHA-384 and SHA-512 against hashlib: the NIST FIPS 180-4 example messages, every length
from 0 to 399 (every padding case), random inputs and one million `a`s. Multiplication modulo 2 ^ 255 - 19 against
Python's integers: random limbs below 2 ^ 52, all-largest limbs, zeros and ones. HMAC-SHA-256
against RFC 4231's cases and Python's hmac; HKDF-SHA-256 against RFC 5869's cases 1-3 and
RFC 5869 computed in Python. X25519 against RFC 7748 (its vectors and 1,000 iterations),
Wycheproof and cryptography.

Usage: tests/run_crypto_tests.py [--binary PATH]
"""
import argparse
import hashlib
import hmac
import os
import random
import pathlib
import subprocess
import sys
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default="bazel-bin/cryptodump/cryptodump")
    args = ap.parse_args()
    rng = random.Random(180_4)
    cases = [
        b"",
        b"abc",
        b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq",
        b"abcdefghbcdefghicdefghijdefghijkefghijklfghijklmghijklmnhijklmnoijklmnopjklmnopqklmnopqrlmnopqrsmnopqrstnopqrstu",
        b"a" * 1_000_000,
    ]
    cases += [bytes(rng.randrange(256) for _ in range(n)) for n in range(201)]
    cases += [bytes(rng.randrange(256) for _ in range(rng.randrange(1, 70_000))) for _ in range(40)]
    # SHA-512 and SHA-384 blocks are 128 bytes: lengths around them too.
    cases += [bytes(rng.randrange(256) for _ in range(n)) for n in range(201, 400)]
    big = bytes(rng.randrange(256) for _ in range(1 << 24))
    failed = 0
    for name in ["sha256", "sha384", "sha512"]:
        bad = 0
        started = time.monotonic()
        for m in cases:
            got = subprocess.run([args.binary, name], input=m, capture_output=True, check=True).stdout
            want = (hashlib.new(name, m).hexdigest() + "\n").encode()
            if got != want:
                bad += 1
                print(f"{name} length {len(m)}: got {got!r}, want {want!r}")
        took = time.monotonic() - started
        # Speed: 16 MiB through one run.
        t = time.monotonic()
        subprocess.run([args.binary, name], input=big, capture_output=True, check=True)
        speed = 16 / (time.monotonic() - t)
        print(f"{name}: {len(cases) - bad}/{len(cases)} digests agree with hashlib "
              f"({took:.1f} s); {speed:.0f} MiB/s on 16 MiB")
        failed += bad
    failed += field(args.binary, rng)
    failed += macs(args.binary, rng)
    failed += chacha(args.binary, rng)
    failed += poly(args.binary, rng)
    failed += aead(args.binary, rng)
    failed += aes(args.binary, rng)
    failed += x25519(args.binary, rng)
    failed += modpow(args.binary, rng)
    failed += rsa_pkcs1(args.binary, rng)
    failed += rsa_pss(args.binary, rng)
    failed += ecdsa(args.binary, rng)
    return 1 if failed else 0


P = 2 ** 255 - 19


def limbs(l):
    return b"".join(x.to_bytes(8, "little") for x in l)


def value(l):
    return sum(x << (51 * i) for i, x in enumerate(l))


def field(binary, rng):
    top = (1 << 52) - 1
    pairs = [([top] * 5, [top] * 5), ([0] * 5, [top] * 5), ([1, 0, 0, 0, 0], [top] * 5)]
    pairs += [([rng.randrange(1 << 52) for _ in range(5)], [rng.randrange(1 << 52) for _ in range(5)])
              for _ in range(100_000)]
    data = b"".join(limbs(a) + limbs(b) for a, b in pairs)
    t = time.monotonic()
    out = subprocess.run([binary, "fmul"], input=data, capture_output=True, check=True).stdout
    took = time.monotonic() - t
    failed = 0
    if len(out) != 40 * len(pairs):
        print(f"fmul: {len(out)} bytes for {len(pairs)} pairs")
        return 1
    for k, (a, b) in enumerate(pairs):
        r = [int.from_bytes(out[40 * k + 8 * i: 40 * k + 8 * i + 8], "little") for i in range(5)]
        if any(x > top for x in r) or value(r) % P != value(a) * value(b) % P:
            failed += 1
            if failed < 5:
                print(f"fmul: {a} * {b} gave {r}")
    print(f"fmul: {len(pairs) - failed}/{len(pairs)} products agree with Python modulo 2^255-19 "
          f"({len(pairs) / took / 1e6:.2f} M/s including the pipe)")
    return failed



def field2(b):
    return len(b).to_bytes(2, "big") + b


def hkdf(salt, ikm, info, l):
    prk = hmac.new(salt, ikm, "sha256").digest()
    okm, t, i = b"", b"", 1
    while len(okm) < l:
        t = hmac.new(prk, t + info + bytes([i]), "sha256").digest()
        okm += t
        i += 1
    return prk, okm[:l]


def macs(binary, rng):
    h = bytes.fromhex
    # RFC 4231, test cases 1-4, 6 and 7 (case 5 truncates its output).
    rfc4231 = [
        (b"\x0b" * 20, b"Hi There", "b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7"),
        (b"Jefe", b"what do ya want for nothing?", "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"),
        (b"\xaa" * 20, b"\xdd" * 50, "773ea91e36800e46854db8ebd09181a72959098b3ef8c122d9635514ced565fe"),
        (h("0102030405060708090a0b0c0d0e0f10111213141516171819"), b"\xcd" * 50,
         "82558a389a443c0ea4cc819899f2083a85f0faa3e578f8077a2e3ff46729665b"),
        (b"\xaa" * 131, b"Test Using Larger Than Block-Size Key - Hash Key First",
         "60e431591ee0b67f0d8a26aacbf5b77f8e0bc6213728c5140546040f0ee37f54"),
        (b"\xaa" * 131, b"This is a test using a larger than block-size key and a larger than block-size data. The key needs to be hashed before being used by the HMAC algorithm.",
         "9b09ffa71b942fcb27635fbcd5b0e944bfdc63644f0713938a7f51535c3a35e2"),
    ]
    cases = [(k, m, w) for k, m, w in rfc4231]
    for _ in range(300):
        k = bytes(rng.randrange(256) for _ in range(rng.choice([0, 1, 31, 32, 63, 64, 65, 100, 128, 200])))
        m = bytes(rng.randrange(256) for _ in range(rng.randrange(300)))
        cases.append((k, m, hmac.new(k, m, "sha256").hexdigest()))
    bad = 0
    for k, m, want in cases:
        got = subprocess.run([binary, "hmac"], input=field2(k) + m, capture_output=True, check=True).stdout
        if got != (want + "\n").encode():
            bad += 1
            print(f"hmac key {k.hex()} message {m.hex()}: got {got!r}, want {want}")
    print(f"hmac: {len(cases) - bad}/{len(cases)} agree (RFC 4231 and Python's hmac)")
    # RFC 5869, test cases 1-3: (ikm, salt, info, L, PRK, OKM).
    rfc5869 = [
        (b"\x0b" * 22, h("000102030405060708090a0b0c"), h("f0f1f2f3f4f5f6f7f8f9"), 42,
         "077709362c2e32df0ddc3f0dc47bba6390b6c73bb50f9c3122ec844ad7c2b3e5",
         "3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865"),
        (bytes(range(0x00, 0x50)), bytes(range(0x60, 0xb0)), bytes(range(0xb0, 0x100)), 82,
         "06a6b88c5853361a06104c9ceb35b45cef760014904671014a193f40c15fc244",
         "b11e398dc80327a1c8e7f78c596a49344f012eda2d4efad8a050cc4c19afa97c59045a99cac7827271cb41c65e590e09da3275600c2f09b8367793a9aca3db71cc30c58179ec3e87c14c01d5c1f3434f1d87"),
        (b"\x0b" * 22, b"", b"", 42,
         "19ef24a32c717b167f33a91d6f648bdf96596776afdb6377ac434c1c293ccb04",
         "8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec3454e5f3c738d2d9d201395faa4b61a96c8"),
    ]
    cases = [(salt, ikm, info, l, prk + "\n" + okm + "\n") for ikm, salt, info, l, prk, okm in rfc5869]
    for _ in range(200):
        salt = bytes(rng.randrange(256) for _ in range(rng.choice([0, 32, 64, 80])))
        ikm = bytes(rng.randrange(256) for _ in range(rng.randrange(100)))
        info = bytes(rng.randrange(256) for _ in range(rng.randrange(60)))
        l = rng.choice([0, 1, 12, 16, 31, 32, 33, 64, 100, 255 * 32])
        prk, okm = hkdf(salt, ikm, info, l)
        cases.append((salt, ikm, info, l, prk.hex() + "\n" + okm.hex() + "\n"))
    worse = 0
    for salt, ikm, info, l, want in cases:
        data = field2(salt) + field2(ikm) + field2(info) + l.to_bytes(2, "big")
        got = subprocess.run([binary, "hkdf"], input=data, capture_output=True, check=True).stdout
        if got != want.encode():
            worse += 1
            print(f"hkdf L={l}: got {got[:80]!r}, want {want[:80]!r}")
    print(f"hkdf: {len(cases) - worse}/{len(cases)} agree (RFC 5869 and Python)")
    return bad + worse


def chacha(binary, rng):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms
    # RFC 8439, section 2.4.2.
    key = bytes(range(32))
    nonce = bytes.fromhex("000000000000004a00000000")
    text = (b"Ladies and Gentlemen of the class of '99: If I could offer you only one tip for the future, "
            b"sunscreen would be it.")
    want = bytes.fromhex(
        "6e2e359a2568f98041ba0728dd0d6981e97e7aec1d4360c20a27afccfd9fae0bf91b65c5524733ab8f593dabcd62b357"
        "1639d624e65152ab8f530c359f0861d807ca0dbf500d6a6156a38e088a22b65e52bc514d16ccf806818ce91ab7793736"
        "5af90bbf74a35be6b40b8eedf2785e42874d")
    cases = [(key, nonce, 1, text, want)]
    for _ in range(300):
        k = bytes(rng.randrange(256) for _ in range(32))
        n = bytes(rng.randrange(256) for _ in range(12))
        c = rng.choice([0, 1, 7, 2 ** 32 - 3])
        m = bytes(rng.randrange(256) for _ in range(rng.choice([0, 1, 63, 64, 65, 127, 128, 129, 1000])))
        if c + (len(m) + 63) // 64 > 2 ** 32:
            continue
        enc = Cipher(algorithms.ChaCha20(k, c.to_bytes(4, "little") + n), None).encryptor()
        cases.append((k, n, c, m, enc.update(m)))
    bad = 0
    for k, n, c, m, want in cases:
        got = subprocess.run([binary, "chacha20"], input=k + n + c.to_bytes(4, "little") + m,
                             capture_output=True, check=True).stdout
        if got != want:
            bad += 1
            print(f"chacha20 counter {c} length {len(m)}: got {got[:16].hex()}, want {want[:16].hex()}")
    big = bytes(rng.randrange(256) for _ in range(1 << 22))
    t = time.monotonic()
    subprocess.run([binary, "chacha20"], input=bytes(48) + big, capture_output=True, check=True)
    speed = 4 / (time.monotonic() - t)
    print(f"chacha20: {len(cases) - bad}/{len(cases)} agree (RFC 8439 and cryptography); {speed:.0f} MiB/s on 4 MiB")
    return bad


def poly(binary, rng):
    from cryptography.hazmat.primitives.poly1305 import Poly1305
    # RFC 8439, section 2.5.2.
    key = bytes.fromhex("85d6be7857556d337f4452fe42d506a80103808afb0db2fd4abff6af4149f51b")
    cases = [(key, b"Cryptographic Forum Research Group", bytes.fromhex("a8061dc1305136c6c22b8baf0c0127a9"))]
    for i in range(400):
        # Keys and messages at the edges as well: r and s all ones, blocks all 0xff.
        k = bytes(rng.choice([0, 255]) if i % 4 == 0 else rng.randrange(256) for _ in range(32))
        size = rng.choice([0, 1, 15, 16, 17, 31, 32, 33, 64, 100, 1000])
        m = bytes(255 if i % 3 == 0 else rng.randrange(256) for _ in range(size))
        cases.append((k, m, Poly1305.generate_tag(k, m)))
    bad = 0
    for k, m, want in cases:
        got = subprocess.run([binary, "poly1305"], input=k + m, capture_output=True, check=True).stdout.strip()
        if got != want.hex().encode():
            bad += 1
            print(f"poly1305 length {len(m)}: got {got.decode()}, want {want.hex()}")
    big = bytes(rng.randrange(256) for _ in range(1 << 22))
    t = time.monotonic()
    subprocess.run([binary, "poly1305"], input=bytes(32) + big, capture_output=True, check=True)
    speed = 4 / (time.monotonic() - t)
    print(f"poly1305: {len(cases) - bad}/{len(cases)} agree (RFC 8439 and cryptography); {speed:.0f} MiB/s on 4 MiB")
    return bad


def aead(binary, rng):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305
    bad = sealing(binary, rng, "", 32, ChaCha20Poly1305, "chacha20-poly1305", "RFC 8439")
    bad += wycheproof(binary, "", "chacha20_poly1305_test.json", "chacha20-poly1305")
    bad += sealing(binary, rng, "gcm-", 16, AESGCM, "aes-128-gcm", "SP 800-38D")
    return bad + wycheproof(binary, "gcm-", "aes_gcm_test.json", "aes-128-gcm")


def wycheproof(binary, prefix, file, name):
    import json
    path = pathlib.Path(__file__).parent / "wycheproof" / file
    bad = 0
    count = 0
    for group in json.loads(path.read_text())["testGroups"]:
        for t in group["tests"]:
            k, n, a, m, c, tag = (bytes.fromhex(t[f]) for f in ("key", "iv", "aad", "msg", "ct", "tag"))
            data = k + n + len(a).to_bytes(2, "big") + a
            opened = subprocess.run([binary, prefix + "open"], input=data + c + tag, capture_output=True,
                                    check=True).stdout
            sealed = subprocess.run([binary, prefix + "seal"], input=data + m, capture_output=True,
                                    check=True).stdout
            count += 1
            if t["result"] == "invalid":
                ok = opened == b"refused" and sealed != c + tag
            else:
                ok = opened == b"opened:" + m and sealed == c + tag
            if not ok:
                bad += 1
                print(f"{name} Wycheproof {t['tcId']} ({t['result']}, {t['comment']}): opened {opened[:20]!r}")
    print(f"{name}: {count - bad}/{count} Wycheproof cases right")
    return bad


def sealing(binary, rng, prefix, size, Cipher, name, standard):
    def run(mode, k, n, a, m):
        data = k + n + len(a).to_bytes(2, "big") + a + m
        return subprocess.run([binary, prefix + mode], input=data, capture_output=True, check=True).stdout
    if prefix == "":
        # RFC 8439, section 2.8.2.
        key = bytes(range(0x80, 0xa0))
        nonce = bytes.fromhex("070000004041424344454647")
        aad = bytes.fromhex("50515253c0c1c2c3c4c5c6c7")
        text = (b"Ladies and Gentlemen of the class of '99: If I could offer you only one tip for the future, "
                b"sunscreen would be it.")
        tag = bytes.fromhex("1ae10b594f09e26a7e902ecbd0600691")
    else:
        # The GCM specification's test case 4.
        key = bytes.fromhex("feffe9928665731c6d6a8f9467308308")
        nonce = bytes.fromhex("cafebabefacedbaddecaf888")
        aad = bytes.fromhex("feedfacedeadbeeffeedfacedeadbeefabaddad2")
        text = bytes.fromhex("d9313225f88406e5a55909c5aff5269a86a7a9531534f7da2e4c303d8a318a721c3c0c95956809532fcf0e24"
                             "49a6b525b16aedf5aa0de657ba637b39")
        tag = bytes.fromhex("5bc94fbc3221a5db94fae95ae7121a47")
    cases = [(key, nonce, aad, text)]
    for _ in range(200):
        cases.append((bytes(rng.randrange(256) for _ in range(size)), bytes(rng.randrange(256) for _ in range(12)),
                      bytes(rng.randrange(256) for _ in range(rng.choice([0, 1, 12, 16, 17, 100]))),
                      bytes(rng.randrange(256) for _ in range(rng.choice([0, 1, 15, 16, 17, 64, 65, 300])))))
    bad = 0
    checks = 0
    for k, n, a, m in cases:
        want = Cipher(k).encrypt(n, m, a)
        got = run("seal", k, n, a, m)
        checks += 1
        if got != want or (m == text and got[-16:] != tag):
            bad += 1
            print(f"seal length {len(m)}: got {got[-16:].hex()}, want {want[-16:].hex()}")
        checks += 1
        if run("open", k, n, a, want) != b"opened:" + m:
            bad += 1
            print(f"open length {len(m)}: did not open")
        # Any change to the ciphertext, the tag or the additional data is refused.
        i = rng.randrange(len(want))
        changed = want[:i] + bytes([want[i] ^ (1 << rng.randrange(8))]) + want[i + 1:]
        a2 = a[:-1] + bytes([a[-1] ^ 1]) if a else b"x"
        for kind, a3, c3 in [("ciphertext or tag", a, changed), ("additional data", a2, want),
                             ("truncated", a, want[:rng.randrange(16)])]:
            checks += 1
            if run("open", k, n, a3, c3) != b"refused":
                bad += 1
                print(f"open accepted a changed message ({kind}), length {len(m)}")
    big = bytes(rng.randrange(256) for _ in range(1 << 22))
    t = time.monotonic()
    run("seal", bytes(size), bytes(12), b"", big)
    speed = 4 / (time.monotonic() - t)
    print(f"{name}: {checks - bad}/{checks} seal/open checks agree ({standard} and cryptography; "
          f"changed messages refused); seal {speed:.0f} MiB/s on 4 MiB")
    return bad


def aes(binary, rng):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    # FIPS 197, appendix C.1.
    cases = [(bytes(range(16)), bytes.fromhex("00112233445566778899aabbccddeeff"),
              bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a"))]
    for _ in range(300):
        k = bytes(rng.randrange(256) for _ in range(16))
        m = bytes(rng.randrange(256) for _ in range(16 * rng.randrange(1, 5)))
        cases.append((k, m, Cipher(algorithms.AES(k), modes.ECB()).encryptor().update(m)))
    bad = 0
    for k, m, want in cases:
        got = subprocess.run([binary, "aes128"], input=k + m, capture_output=True, check=True).stdout
        if got != want:
            bad += 1
            print(f"aes128: got {got[:16].hex()}, want {want[:16].hex()}")
    big = bytes(rng.randrange(256) for _ in range(1 << 22))
    t = time.monotonic()
    subprocess.run([binary, "aes128"], input=bytes(16) + big, capture_output=True, check=True)
    speed = 4 / (time.monotonic() - t)
    print(f"aes128: {len(cases) - bad}/{len(cases)} agree (FIPS 197 and cryptography); {speed:.0f} MiB/s on 4 MiB")
    return bad


def x25519(binary, rng):
    import json
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey

    def run(k, u):
        return bytes.fromhex(subprocess.run([binary, "x25519"], input=k + u, capture_output=True,
                                            check=True).stdout.strip().decode())
    h = bytes.fromhex
    # RFC 7748, sections 5.2 and 6.1.
    cases = [
        (h("a546e36bf0527c9d3b16154b82465edd62144c0ac1fc5a18506a2244ba449ac4"),
         h("e6db6867583030db3594c1a424b15f7c726624ec26b3353b10a903a6d0ab1c4c"),
         h("c3da55379de9c6908e94ea4df28d084f32eccf03491c71f754b4075577a28552")),
        (h("4b66e9d4d1b4673c5ad22691957d6af5c11b6421e0ea01d42ca4169e7918ba0d"),
         h("e5210f12786811d3f4b7959d0538ae2c31dbe7106fc03c3efc4cd549c715a493"),
         h("95cbde9476e8907d7aade45cb4b873f88b595a68799fa152e6f8f7647aac7957")),
        (h("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a"), (9).to_bytes(32, "little"),
         h("8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a")),
        (h("5dab087e624a8a4b79e17f8b83800ee66f3bb1292618b6fd1c2f8b27ff88e0eb"), (9).to_bytes(32, "little"),
         h("de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f")),
        (h("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a"),
         h("de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f"),
         h("4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742")),
    ]
    for _ in range(300):
        k = bytes(rng.randrange(256) for _ in range(32))
        u = bytes(rng.randrange(256) for _ in range(32))
        # cryptography refuses a point of small order; a random u almost never is one.
        want = X25519PrivateKey.from_private_bytes(k).exchange(X25519PublicKey.from_public_bytes(u))
        cases.append((k, u, want))
    path = pathlib.Path(__file__).parent / "wycheproof" / "x25519_test.json"
    proof = [(h(t["private"]), h(t["public"]), h(t["shared"]))
             for g in json.loads(path.read_text())["testGroups"] for t in g["tests"]]
    bad = 0
    started = time.monotonic()
    for k, u, want in cases + proof:
        got = run(k, u)
        if got != want:
            bad += 1
            print(f"x25519 {k.hex()} {u.hex()}: got {got.hex()}, want {want.hex()}")
    took = time.monotonic() - started
    # RFC 7748, section 5.2: k and u become X25519(k, u) and k, 1,000 times.
    k = u = (9).to_bytes(32, "little")
    for _ in range(1000):
        k, u = run(k, u), k
    iterated = k == h("684cf59ba83309552800ef566f2f4d3c1c3887c49360e3875f2eb94d99532c51")
    if not iterated:
        print(f"x25519 1,000 iterations: got {k.hex()}")
    count = len(cases) + len(proof)
    print(f"x25519: {count - bad}/{count} agree (RFC 7748, Wycheproof {len(proof)} and cryptography; "
          f"{took / count * 1000:.1f} ms each with the process); 1,000 iterations {'right' if iterated else 'WRONG'}")
    return bad + (0 if iterated else 1)


def modpow(binary, rng):
    """x ^ e modulo n on big numbers, against Python's pow, and the refusals."""
    def field(b):
        return len(b).to_bytes(2, "big") + b

    def run(x, e, n, size, esize):
        data = field(x.to_bytes(4 * size, "little")) + field(e.to_bytes(4 * esize, "little")) \
            + field(n.to_bytes(4 * size, "little"))
        out = subprocess.run([binary, "modpow"], input=data, capture_output=True, check=True).stdout.strip()
        return None if out == b"none" else int.from_bytes(bytes.fromhex(out.decode()), "little")
    cases = []
    for size in [1, 2, 3, 8, 12, 64, 96]:
        for _ in range(40 if size < 64 else 5):
            n = rng.getrandbits(32 * size) | 1
            if n < 3:
                continue
            e = rng.choice([65537, 3, 0, 1, rng.getrandbits(32 * size)])
            cases.append((rng.randrange(n), e, n, size, None))
    bad = 0
    started = time.monotonic()
    for x, e, n, size, _ in cases:
        esize = max(1, (e.bit_length() + 31) // 32)
        got = run(x, e, n, size, esize)
        if got != pow(x, e, n):
            bad += 1
            print(f"modpow {x:x} ^ {e:x} mod {n:x}: got {got}, want {pow(x, e, n):x}")
    took = time.monotonic() - started
    # n even, n = 1, x not below n: refused.
    refusals = [(5, 3, 10), (1, 3, 1), (9, 3, 7), (7, 3, 7)]
    for x, e, n in refusals:
        if run(x, e, n, 1, 1) is not None:
            bad += 1
            print(f"modpow {x} ^ {e} mod {n}: not refused")
    count = len(cases) + len(refusals)
    print(f"modpow: {count - bad}/{count} agree (Python's pow, and refusals; "
          f"{took / len(cases) * 1000:.1f} ms each with the process)")
    return bad


def rsa_pss(binary, rng):
    """RSASSA-PSS verification against Wycheproof and keys made by cryptography."""
    import json
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    width = {"SHA-256": 32, "SHA-384": 48, "SHA-512": 64}

    def field(b):
        return len(b).to_bytes(2, "big") + b

    def run(n, e, sig, msg, w, sl):
        params = bytes([w]) + sl.to_bytes(2, "big")
        out = subprocess.run([binary, "rsa-pss"], input=field(n) + field(e) + field(sig) + field(msg) + field(params),
                             capture_output=True, check=True).stdout.strip().decode()
        return out == "valid"
    bad = count = 0
    for path in sorted((pathlib.Path(__file__).parent / "wycheproof").glob("rsa_pss_*_test.json")):
        for g in json.loads(path.read_text())["testGroups"]:
            n = bytes.fromhex(g["publicKey"]["modulus"]).lstrip(b"\0")
            e = bytes.fromhex(g["publicKey"]["publicExponent"])
            for t in g["tests"]:
                got = run(n, e, bytes.fromhex(t["sig"]), bytes.fromhex(t["msg"]), width[g["sha"]], g["sLen"])
                count += 1
                if t["result"] != "acceptable" and got != (t["result"] == "valid"):
                    bad += 1
                    print(f"rsa-pss {path.name} case {t['tcId']}: got {got}, want {t['result']}")
    made = 0
    hs = {32: hashes.SHA256(), 48: hashes.SHA384(), 64: hashes.SHA512()}
    for bits in [2048, 3072, 4096]:
        key = rsa.generate_private_key(public_exponent=65537, key_size=bits)
        pub = key.public_key().public_numbers()
        n = pub.n.to_bytes(bits // 8, "big")
        e = pub.e.to_bytes(3, "big")
        for w in [32, 48, 64]:
            msg = bytes(rng.randrange(256) for _ in range(rng.randrange(100)))
            sig = key.sign(msg, padding.PSS(mgf=padding.MGF1(hs[w]), salt_length=w), hs[w])
            flipped = bytearray(sig)
            flipped[rng.randrange(len(sig))] ^= 1 << rng.randrange(8)
            for s, m, sl, want in [(sig, msg, w, True), (bytes(flipped), msg, w, False), (sig, msg + b"x", w, False), (sig, msg, w + 1, False)]:
                made += 1
                if run(n, e, s, m, w, sl) != want:
                    bad += 1
                    print(f"rsa-pss made key {bits} w {w}: got {not want}, want {want}")
    print(f"rsa-pss: {count + made - bad}/{count + made} agree (Wycheproof {count} and cryptography's keys)")
    return bad


def ecdsa(binary, rng):
    """ECDSA verification on P-256 and P-384 against Wycheproof and keys made by cryptography."""
    import concurrent.futures
    import json
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, utils
    curves = [("ecdsa-p256", 32, "sha256", ec.SECP256R1(), hashes.SHA256(), "ecdsa_secp256r1_sha256_p1363_test.json"),
              ("ecdsa-p384", 48, "sha384", ec.SECP384R1(), hashes.SHA384(), "ecdsa_secp384r1_sha384_p1363_test.json")]

    def field(b):
        return len(b).to_bytes(2, "big") + b

    def run(job):
        mode, qx, qy, h, r, s = job[:6]
        out = subprocess.run([binary, mode], input=field(qx) + field(qy) + field(h) + field(r) + field(s),
                             capture_output=True, check=True).stdout.strip().decode()
        return out == "valid"
    jobs = []
    for mode, size, hname, curve, hh, name in curves:
        data = json.loads((pathlib.Path(__file__).parent / "wycheproof" / name).read_text())
        for g in data["testGroups"]:
            key = bytes.fromhex(g["publicKey"]["uncompressed"])
            qx, qy = key[1:1 + size], key[1 + size:]
            for t in g["tests"]:
                sig = bytes.fromhex(t["sig"])
                h = hashlib.new(hname, bytes.fromhex(t["msg"])).digest()
                if t["result"] != "acceptable":
                    jobs.append((mode, qx, qy, h, sig[:len(sig) // 2], sig[len(sig) // 2:], t["result"] == "valid",
                                 f"{name} case {t['tcId']}"))
        for i in range(8):
            k = ec.generate_private_key(curve)
            pub = k.public_key().public_numbers()
            qx, qy = pub.x.to_bytes(size, "big"), pub.y.to_bytes(size, "big")
            msg = bytes(rng.randrange(256) for _ in range(rng.randrange(100)))
            r, s = utils.decode_dss_signature(k.sign(msg, ec.ECDSA(hh)))
            rb, sb = r.to_bytes(size, "big"), s.to_bytes(size, "big")
            h = hashlib.new(hname, msg).digest()
            other = hashlib.new(hname, msg + b"x").digest()
            off = ((pub.y + 1) % 2 ** (8 * size)).to_bytes(size, "big")
            bit = bytearray(sb)
            bit[rng.randrange(size)] ^= 1 << rng.randrange(8)
            for case, args, want in [("good", (qx, qy, h, rb, sb), True), ("other message", (qx, qy, other, rb, sb), False),
                                     ("flipped s", (qx, qy, h, rb, bytes(bit)), False), ("r and s swapped", (qx, qy, h, sb, rb), False),
                                     ("key off the curve", (qx, off, h, rb, sb), False)]:
                jobs.append((mode,) + args + (want, f"made key {i} {case}"))
    started = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count() or 1) as pool:
        got = list(pool.map(run, jobs))
    bad = 0
    for job, g in zip(jobs, got):
        if g != job[6]:
            bad += 1
            print(f"{job[0]} {job[7]}: got {g}, want {job[6]}")
    print(f"ecdsa: {len(jobs) - bad}/{len(jobs)} agree (Wycheproof P-256 and P-384, and cryptography's keys; "
          f"{time.monotonic() - started:.0f} s)")
    return bad


def rsa_pkcs1(binary, rng):
    """RSASSA-PKCS1-v1_5 verification against Wycheproof and keys made by cryptography."""
    import hashlib
    import json
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    prefix = {"SHA-256": bytes.fromhex("3031300d060960864801650304020105000420"),
              "SHA-384": bytes.fromhex("3041300d060960864801650304020205000430")}
    digest = {"SHA-256": hashlib.sha256, "SHA-384": hashlib.sha384}

    def field(b):
        return len(b).to_bytes(2, "big") + b

    def run(n, e, sig, info):
        out = subprocess.run([binary, "rsa-pkcs1"], input=field(n) + field(e) + field(sig) + field(info),
                             capture_output=True, check=True).stdout.strip().decode()
        return out == "valid"
    bad = count = 0
    for name in ["rsa_signature_2048_sha256_test.json", "rsa_signature_3072_sha384_test.json"]:
        path = pathlib.Path(__file__).parent / "wycheproof" / name
        for g in json.loads(path.read_text())["testGroups"]:
            n = bytes.fromhex(g["publicKey"]["modulus"]).lstrip(b"\0")
            e = bytes.fromhex(g["publicKey"]["publicExponent"])
            for t in g["tests"]:
                info = prefix[g["sha"]] + digest[g["sha"]](bytes.fromhex(t["msg"])).digest()
                got = run(n, e, bytes.fromhex(t["sig"]), info)
                count += 1
                if t["result"] != "acceptable" and got != (t["result"] == "valid"):
                    bad += 1
                    print(f"rsa-pkcs1 {name} case {t['tcId']}: got {got}, want {t['result']}")
    made = 0
    started = time.monotonic()
    for bits in [2048, 3072, 4096]:
        key = rsa.generate_private_key(public_exponent=65537, key_size=bits)
        pub = key.public_key().public_numbers()
        n = pub.n.to_bytes((bits + 7) // 8, "big")
        e = pub.e.to_bytes(3, "big")
        for _ in range(4):
            msg = bytes(rng.randrange(256) for _ in range(rng.randrange(100)))
            sig = key.sign(msg, padding.PKCS1v15(), hashes.SHA256())
            info = prefix["SHA-256"] + hashlib.sha256(msg).digest()
            flipped = bytearray(sig)
            flipped[rng.randrange(len(sig))] ^= 1 << rng.randrange(8)
            other = prefix["SHA-256"] + hashlib.sha256(msg + b"x").digest()
            for s, i, want in [(sig, info, True), (bytes(flipped), info, False), (sig, other, False)]:
                made += 1
                if run(n, e, s, i) != want:
                    bad += 1
                    print(f"rsa-pkcs1 {bits}-bit key: got {not want}, want {want}")
    took = time.monotonic() - started
    print(f"rsa-pkcs1: {count + made - bad}/{count + made} agree (Wycheproof {count} and cryptography's keys; "
          f"{took / made * 1000:.1f} ms each with the process)")
    return bad


if __name__ == "__main__":
    sys.exit(main())
