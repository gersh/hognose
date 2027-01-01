# tls

A TLS 1.3 client ([RFC 8446](https://www.rfc-editor.org/rfc/rfc8446)), `#![total]`, proved
against the specs in `specs/`. `net::https` moves its records over a socket; `tlsget` runs it
from the command line for the tests.

## The protocol theorem

`handshake::accept` gives keys only when `Accepted` (in `specs/Handshake.antt`) holds for the
ClientHello the client sent, its X25519 private key, the ServerHello and the server's flight:

- the ServerHello says TLS 1.3 in supported_versions, echoes the empty session id, picks a
  suite that was offered and has an X25519 key share;
- the shared secret isn't all zeros;
- the flight is EncryptedExtensions, Certificate, CertificateVerify and Finished, and nothing
  else;
- there is a path `p` that is `Valid` (x509's `specs/Valid.antt`) for the host at the time,
  up to one of the roots, with Mozilla's limits on those roots kept, and **the leaf of `p`** signed the transcript up to Certificate in
  CertificateVerify (ECDSA P-256/SHA-256, P-384/SHA-384, or RSA-PSS with SHA-256/384/512 under
  an RSA key, as section 4.4.3 says);
- the server's Finished is the HMAC, under the server's handshake traffic secret, of the
  transcript up to CertificateVerify;
- the application keys and IVs, and the client's own Finished, are those of section 7 for this
  transcript.

A `client::Session` holds those application keys, and its ghost field says that `Accepted`
holds for them: `establish` is the only way to make one. `Session::open` is proved to give only
what opens, under the server's keys of the session and as the next sequence number, by
`specs/Record.antt`'s `Opens`: a record whose header says application_data and its length,
whose body the suite's AEAD opens with the header as additional data, and whose plaintext
unpads to the content and its type. So every byte of application data the browser reads was
authenticated under keys from a handshake that `Accepted` holds for.

The key schedule (`specs/Schedule.antt`), the records (`specs/Record.antt`) and
CertificateVerify (`specs/Verify.antt`) are each proved equal to their spec, function by
function, over the proved `crypto` crate. So are the ClientHello, byte for byte
(`specs/Hello.antt`: TLS 1.3 alone, the two suites, X25519 alone, the signature algorithms,
server_name for a host of 1 to 255 bytes), and the handshake keys that decrypt the server's
flight (`HandshakeKeys` in `specs/Handshake.antt`: those of section 7.3 from the handshake
traffic secrets of this transcript).

The math under the checks is proved too: `crypto/proofs/PrimeCerts.antt` proves P-256's and
P-384's p and n, and 2^255 − 19, prime, by Pocklington certificates checked by computation
over `crypto/proofs/Primes.antt` (Euclid's lemma, Fermat's little theorem by the binomial
theorem, Pocklington's criterion; no axiom). So the inverse x ^ (p − 2) that the ECDSA and
X25519 specs use is the inverse modulo each (`p256-p-finv` and the others, `x25519-inverse`).
`tools/prime_certs.py check` checks the certificates again in Python, and `emit` writes the
file from `tools/prime_certs.json`.

## From the server's bytes to the page

`src/stream.rt` is the connection's client side as a machine over bytes, with no I/O. Its
`Records` cuts the server's bytes into records, and is proved to (`next`: the record and what is
left are, in order, what was held). Its `Client` sends the ClientHello and runs the handshake;
its `Open`, which only a `Client` whose handshake gave a `Session` can become, reads the rest.
`Open::read` is proved to pass on, as application data, only what the next record cut off the
front of the server's bytes opens to, as application data, under the session's server keys and
its next sequence number (`record::Opens`); and a `Session` holds only keys that
`handshake::accept` gave, whose contract is the protocol theorem. So each byte of the page is
one the server sent, under the keys of a handshake that `Accepted` holds for, in its order.

## What is not proved

- **The socket loop in `net::https`**: it writes what `stream::Client::output` gives, feeds
  `Client::feed` what it reads, and stops reading when `web::http::message_end` says the response
  is whole. That is all it does; cutting the bytes into records, the handshake, the Finished and
  opening each record are `stream.rt`'s, which is total. Rattle's `std::net::TcpStream` has no
  contract (it is `#[unconfined]`), so no proof covers a byte between the kernel and `feed`.
- **That the private key and the random come from `getrandom`**: `net::https` takes them from
  it, and that is read, not proved.
- **Side channels**: nothing here is constant time (see `crypto/README.md`).

## Left out on purpose

- Only X25519 is offered, so a server that wants another group sends an alert, or a
  HelloRetryRequest, which is refused.
- No PSK, session resumption or 0-RTT. NewSessionTicket is read and dropped.
- KeyUpdate from the server is refused (the connection fails); the client never sends one.
- No client certificates: a CertificateRequest makes the flight one this client doesn't take.
- An empty legacy_session_id, and no ChangeCipherSpec from the client (middlebox compatibility
  mode is optional; servers that ask for it are rare).
- No ALPN: HTTP/1.1 only.
- Ed25519 and RSA PKCS #1 v1.5 are not taken in CertificateVerify (TLS 1.3 forbids the second).

## Tests

`tests/run_tls_tests.py` runs `tlsget` against `openssl s_server` on loopback, with
certificates it makes: both suites, each key type, chains through an intermediate, a large
file through many records; and servers that must be refused (a suite or version not offered,
no X25519, the wrong host, an untrusted root, an expired leaf, a leaf not for servers, a CA as
the leaf, a root that Mozilla limits vouching for what it may not, a byte changed by a proxy in the ServerHello, the flight or the response).
`tests/planted_bugs.py` has 15 bugs in `tls`, each of which the prover refuses.
