Test vectors from [Wycheproof](https://github.com/C2SP/wycheproof) (Apache License 2.0), cut
down to the groups in scope: 96-bit IVs and 128-bit tags, 256-bit keys for ChaCha20-Poly1305
and 128-bit keys for AES-GCM; all of `x25519_test.json`, with only the fields the test reads. `tests/run_crypto_tests.py` runs them.
