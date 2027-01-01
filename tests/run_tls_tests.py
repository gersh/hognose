#!/usr/bin/env python3
"""Tests the proved TLS 1.3 client (`tls`, through `net::https` and `tlsget`) against OpenSSL.

  python3 tests/run_tls_tests.py

Each case starts `openssl s_server` on loopback with certificates made here (a test root, an
intermediate, leaves), runs `tlsget 127.0.0.1 PORT HOST root.der`, and checks what it gives:

- good: each suite the client offers (ChaCha20-Poly1305, AES-128-GCM), each key type for
  CertificateVerify (ECDSA P-256, P-384, RSA-PSS with RSA keys of 2048 and 3072 bits, with
  SHA-256, -384 and -512), a chain through an intermediate, and a large response (a file served
  with `-WWW`, compared byte for byte).
- refused: a suite not offered (AES-256-GCM), TLS 1.2 only, no X25519, the wrong host, an
  untrusted root, an expired leaf, a leaf not for servers, a CA as the leaf, a server whose key
  is not its certificate's, a root limited by Mozilla that vouches for what it may not (made
  here with the real one's name: TUBITAK's outside `.tr`, and Izenpe's after its date; TUBITAK's
  under `.tr` is good), and a proxy that changes one byte of the server's flight or of a
  record of the response.
- the browser: `browse --dump https://localhost:PORT/` loads a page when the test root is in
  `HOGNOSE_EXTRA_ROOTS`, and refuses the server without it; and a page and its stylesheet, from
  a server (Python's `ssl`) that keeps connections open, come over one connection.
"""
import datetime, http.server, re, ssl, os, shutil, socket, subprocess, sys, tempfile, threading, time
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

HERE = os.path.dirname(os.path.abspath(__file__))
TLSGET = os.path.join(HERE, '..', 'bazel-bin', 'tlsget', 'tlsget')
BROWSE = os.path.join(HERE, '..', 'bazel-bin', 'browse', 'browse')
HOST = 'hognose.test'
NOW = datetime.datetime.now(datetime.timezone.utc)


def name(cn):
    if isinstance(cn, x509.Name):
        return cn
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def make(subject, key, issuer=None, issuer_key=None, ca=False, host=HOST, servers=True,
         days=(-1, 30), alg=hashes.SHA256()):
    issuer = issuer or subject
    issuer_key = issuer_key or key
    b = (x509.CertificateBuilder().subject_name(name(subject)).issuer_name(name(issuer))
         .public_key(key.public_key()).serial_number(x509.random_serial_number())
         .not_valid_before(NOW + datetime.timedelta(days=days[0]))
         .not_valid_after(NOW + datetime.timedelta(days=days[1])))
    if ca:
        b = b.add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        b = b.add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
    else:
        b = b.add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        b = b.add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), critical=True)
        b = b.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH if servers else ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
        if host:
            b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
    return b.sign(issuer_key, alg)


def mozillas(cn):
    """The whole name, as it is encoded, of Mozilla's root whose common name is cn."""
    for lit in re.findall(r'return b"(.*?)";', open(os.path.join(HERE, '..', 'x509', 'src', 'roots_data.rt')).read()):
        der = bytes.fromhex(lit.replace('\\x', ''))
        if cn.encode() in der:
            s = x509.load_der_x509_certificate(der).subject
            if [a.value for a in s.get_attributes_for_oid(NameOID.COMMON_NAME)] == [cn]:
                return s
    sys.exit(f'no root named {cn}')


def pem(c):
    return c.public_bytes(serialization.Encoding.PEM)


def key_pem(k):
    return k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Server:
    """`openssl s_server` with a certificate (and chain) and options, on a free port."""

    def __init__(self, d, cert, key, chain=(), options=(), www=None):
        self.port = free_port()
        cp, kp = os.path.join(d, f'c{self.port}.pem'), os.path.join(d, f'k{self.port}.pem')
        open(cp, 'wb').write(pem(cert))
        open(kp, 'wb').write(key_pem(key))
        args = ['openssl', 's_server', '-accept', str(self.port), '-cert', cp, '-key', kp, '-quiet', '-naccept', '1']
        if chain:
            chp = os.path.join(d, f'ch{self.port}.pem')
            open(chp, 'wb').write(b''.join(pem(c) for c in chain))
            args += ['-cert_chain', chp]
        args += ['-WWW'] if www else ['-www']
        args += list(options)
        self.p = subprocess.Popen(args, cwd=www or d, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                socket.create_connection(('127.0.0.1', self.port), timeout=0.1).close()
                break
            except OSError:
                time.sleep(0.05)
        # That probe was the one connection -naccept allows: start it again for tlsget.
        self.p.wait(timeout=10)
        self.p = subprocess.Popen(args, cwd=www or d, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.3)

    def stop(self):
        self.p.kill()
        self.p.wait()


class Flipper:
    """A proxy that changes byte `at` of what the server sends, counted from the first byte
    after `after` bytes of it."""

    def __init__(self, target, at):
        self.port = free_port()
        self.target, self.at = target, at
        self.ls = socket.socket()
        self.ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.ls.bind(('127.0.0.1', self.port))
        self.ls.listen(1)
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        c, _ = self.ls.accept()
        s = socket.create_connection(('127.0.0.1', self.target))
        def up():
            try:
                while (b := c.recv(65536)):
                    s.sendall(b)
            except OSError:
                pass
        threading.Thread(target=up, daemon=True).start()
        seen = 0
        try:
            while (b := s.recv(65536)):
                b = bytearray(b)
                if seen <= self.at < seen + len(b):
                    b[self.at - seen] ^= 1
                seen += len(b)
                c.sendall(bytes(b))
        except OSError:
            pass
        c.close()


def tlsget(port, root, host=HOST, path='/'):
    r = subprocess.run([TLSGET, '127.0.0.1', str(port), host, path, root], capture_output=True, timeout=120)
    return r.returncode, r.stdout, r.stderr.decode(errors='replace').strip()


def browse(url, roots=None):
    env = dict(os.environ)
    env.pop('HOGNOSE_EXTRA_ROOTS', None)
    if roots:
        env['HOGNOSE_EXTRA_ROOTS'] = roots
    r = subprocess.run([BROWSE, '--dump', url], capture_output=True, timeout=60, env=env)
    return r.returncode, r.stdout.decode(errors='replace'), r.stderr.decode(errors='replace').strip()


class KeepServer:
    """A TLS 1.3 server (Python's `ssl`, over OpenSSL) that answers any number of HTTP/1.1
    requests on a connection, and counts connections and requests."""
    ROUTES = {
        '/kept.html': (b'text/html', b'<link rel=stylesheet href="/k.css"><p class=u>one connection'),
        '/k.css': (b'text/css', b'.u { text-transform: uppercase }'),
    }
    def __init__(self, d, cert, key):
        open(os.path.join(d, 'keep.pem'), 'wb').write(pem(cert))
        open(os.path.join(d, 'keep.key'), 'wb').write(key_pem(key))
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        self.ctx.load_cert_chain(os.path.join(d, 'keep.pem'), os.path.join(d, 'keep.key'))
        self.connections = 0
        self.requests = 0
        self.listener = socket.socket()
        self.listener.bind(('127.0.0.1', 0))
        self.listener.listen(8)
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()
    def serve(self):
        while True:
            try:
                conn, _ = self.listener.accept()
            except OSError:
                return
            self.connections += 1
            threading.Thread(target=self.answer, args=(conn,), daemon=True).start()
    def answer(self, raw):
        try:
            with self.ctx.wrap_socket(raw, server_side=True) as conn:
                data = b''
                while True:
                    while b'\r\n\r\n' not in data:
                        chunk = conn.recv(4096)
                        if not chunk:
                            return
                        data += chunk
                    head, data = data.split(b'\r\n\r\n', 1)
                    self.requests += 1
                    path = head.split(b' ')[1].decode()
                    ty, body = self.ROUTES.get(path, (b'text/plain', b'no route'))
                    conn.sendall(b'HTTP/1.1 200 OK\r\nContent-Type: ' + ty + b'\r\nContent-Length: %d\r\n\r\n' % len(body) + body)
        except (OSError, ssl.SSLError):
            return
    def stop(self):
        self.listener.close()


def browser(d, root, root_key):
    """The whole browser over https, on loopback: a page, a redirect, and a root it lacks."""
    if not os.path.exists(BROWSE):
        print('FAIL browser: build first: bazel build -c opt //browse')
        return 1
    failures = 0
    roots = os.path.join(d, 'roots.pem')
    open(roots, 'wb').write(pem(root))
    www = os.path.join(d, 'site')
    os.mkdir(www)
    open(os.path.join(www, 'index.html'), 'w').write(
        '<!DOCTYPE html><title>Over TLS</title><h1>Proved all the way</h1><p>This page came over TLS 1.3.</p>'
        '<a href="/second.html">second</a>')
    k = ec.generate_private_key(ec.SECP256R1())
    cert = make('localhost', k, 'Test Root', root_key, host='localhost')
    srv = Server(d, cert, k, www=www)
    url = f'https://localhost:{srv.port}/index.html'
    code, out, err = browse(url, roots)
    srv.stop()
    ok = code == 0 and 'Proved all the way' in out and f'https://localhost:{srv.port}/second.html' in out
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} browser: a page over https{'' if ok else ': ' + str(code) + ' ' + err + out[:300]}")
    srv = Server(d, cert, k, www=www)
    code, out, err = browse(f'https://localhost:{srv.port}/index.html')
    srv.stop()
    ok = code == 1 and 'TLS' in (err + out)
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} browser: refused without the test root: {code} {(err + out).strip()[:120]}")
    keep = KeepServer(d, cert, k)
    try:
        code, out, err = browse(f'https://localhost:{keep.port}/kept.html', roots)
    except subprocess.TimeoutExpired:
        code, out, err = -1, '', 'timed out'
    keep.stop()
    ok = code == 0 and 'ONE CONNECTION' in out and keep.connections == 1 and keep.requests == 2
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} browser: a page and its stylesheet over one TLS connection: "
          f"{keep.connections} connections, {keep.requests} requests{'' if ok else ': ' + str(code) + ' ' + err + out[:300]}")
    failures += mixed(d, cert, k, roots)
    return failures


def mixed(d, cert, k, roots):
    """An https page's parts: an http style sheet from another host is blocked, one from
    127.0.0.1 (this machine) is not, and a local file is blocked: none of the blocked ones is
    even asked for."""
    asked = []

    class Plain(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.headers.get('Host', ''), self.path))
            body = {'/a.css': b'.a { text-transform: uppercase }', '/b.css': b'.b { text-transform: uppercase }'}.get(self.path, b'')
            self.send_response(200)
            self.send_header('Content-Type', 'text/css')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    plain = http.server.ThreadingHTTPServer(('', 0), Plain)
    threading.Thread(target=plain.serve_forever, daemon=True).start()
    port = plain.server_address[1]
    local = os.path.join(d, 'c.css')
    open(local, 'w').write('.c { text-transform: uppercase }')
    KeepServer.ROUTES['/mixed.html'] = (b'text/html', (
        f'<link rel=stylesheet href="http://127.0.0.2:{port}/a.css">'
        f'<link rel=stylesheet href="http://127.0.0.1:{port}/b.css">'
        f'<link rel=stylesheet href="file://{local}">'
        '<p class=a>another host<p class=b>this machine<p class=c>a local file').encode())
    keep = KeepServer(d, cert, k)
    try:
        code, out, err = browse(f'https://localhost:{keep.port}/mixed.html', roots)
    except subprocess.TimeoutExpired:
        code, out, err = -1, '', 'timed out'
    keep.stop()
    plain.shutdown()
    paths = sorted(p for _, p in asked)
    ok = (code == 0 and 'another host' in out and 'THIS MACHINE' in out and 'a local file' in out
          and paths == ['/b.css'])
    print(f"{'ok  ' if ok else 'FAIL'} browser: mixed content and local files blocked, loopback allowed: "
          f"asked for {paths}{'' if ok else ': ' + str(code) + ' ' + err + out[:300]}")
    return 0 if ok else 1


def main():
    if not os.path.exists(TLSGET):
        sys.exit('build first: bazel build -c opt //tlsget')
    d = tempfile.mkdtemp()
    ec256 = lambda: ec.generate_private_key(ec.SECP256R1())
    root_key = ec256()
    root = make('Test Root', root_key, ca=True)
    root_der = os.path.join(d, 'root.der')
    open(root_der, 'wb').write(root.public_bytes(serialization.Encoding.DER))
    other_key = ec256()
    other_root = make('Other Root', other_key, ca=True)
    other_der = os.path.join(d, 'other.der')
    open(other_der, 'wb').write(other_root.public_bytes(serialization.Encoding.DER))
    mid_key = ec256()
    mid = make('Test Intermediate', mid_key, 'Test Root', root_key, ca=True)

    def leaf(key, **kw):
        return make(HOST, key, 'Test Root', root_key, **kw)

    k256, k384 = ec256(), ec.generate_private_key(ec.SECP384R1())
    r2048 = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    r3072 = rsa.generate_private_key(public_exponent=65537, key_size=3072)

    def limited(cn):
        """A root of ours with the name of Mozilla's root cn: its key, its name and its file."""
        key, full = ec256(), mozillas(cn)
        path = os.path.join(d, f'{cn[:7]}.der')
        open(path, 'wb').write(make(full, key, ca=True).public_bytes(serialization.Encoding.DER))
        return key, full, path

    tr_key, tr, tr_der = limited('TUBITAK Kamu SM SSL Kok Sertifikasi - Surum 1')
    iz_key, iz, iz_der = limited('Izenpe.com')
    good = [
        ('ChaCha20-Poly1305, P-256', leaf(k256), k256, (), ['-ciphersuites', 'TLS_CHACHA20_POLY1305_SHA256']),
        ('AES-128-GCM, P-256', leaf(k256), k256, (), ['-ciphersuites', 'TLS_AES_128_GCM_SHA256']),
        ('P-384', leaf(k384), k384, (), []),
        ('RSA-2048, PSS SHA-256', leaf(r2048), r2048, (), ['-sigalgs', 'rsa_pss_rsae_sha256']),
        ('RSA-2048, PSS SHA-384', leaf(r2048), r2048, (), ['-sigalgs', 'rsa_pss_rsae_sha384']),
        ('RSA-3072, PSS SHA-512', leaf(r3072), r3072, (), ['-sigalgs', 'rsa_pss_rsae_sha512']),
        ('chain through an intermediate', make(HOST, k256, 'Test Intermediate', mid_key), k256, (mid,), []),
        ('AES-128-GCM, through an intermediate, RSA', make(HOST, r2048, 'Test Intermediate', mid_key), r2048, (mid,),
         ['-ciphersuites', 'TLS_AES_128_GCM_SHA256']),
    ]
    refused = [
        ('a suite not offered', leaf(k256), k256, (), ['-ciphersuites', 'TLS_AES_256_GCM_SHA384'], root_der, HOST, 'alert'),
        ('TLS 1.2 only', leaf(k256), k256, (), ['-tls1_2'], root_der, HOST, 'alert'),
        ('no X25519', leaf(k256), k256, (), ['-groups', 'P-256'], root_der, HOST, ''),
        ('the wrong host', leaf(k256), k256, (), [], root_der, 'other.test', 'check out'),
        ('an untrusted root', leaf(k256), k256, (), [], other_der, HOST, 'check out'),
        ('an expired leaf', leaf(k256, days=(-30, -1)), k256, (), [], root_der, HOST, 'check out'),
        ('a leaf not for servers', leaf(k256, servers=False), k256, (), [], root_der, HOST, 'check out'),
        ('a CA as the leaf', make(HOST, k256, 'Test Root', root_key, ca=True), k256, (), [], root_der, HOST, 'check out'),
        ("TUBITAK's root for a name outside .tr", make(HOST, k256, tr, tr_key), k256, (), [], tr_der, HOST, 'check out'),
        ("Izenpe's root for a certificate from after its date", make(HOST, k256, iz, iz_key), k256, (), [], iz_der, HOST, 'check out'),
    ]
    good = [(*g, root_der, HOST) for g in good] + [
        ("TUBITAK's root for a name under .tr", make(HOST, k256, tr, tr_key, host='hognose.tr'), k256, (), [], tr_der, 'hognose.tr')]
    failures = 0
    for label, cert, key, chain, options, r, host in good:
        srv = Server(d, cert, key, chain, options)
        t = time.time()
        code, out, err = tlsget(srv.port, r, host)
        srv.stop()
        ok = code == 0 and out.startswith(b'HTTP/1.0 200 ok')
        failures += not ok
        print(f"{'ok  ' if ok else 'FAIL'} good: {label} ({time.time() - t:.1f} s){'' if ok else f': {code} {err}'}")
    for label, cert, key, chain, options, r, host, why in refused:
        srv = Server(d, cert, key, chain, options)
        code, out, err = tlsget(srv.port, r, host)
        srv.stop()
        ok = code == 1 and why in err
        failures += not ok
        print(f"{'ok  ' if ok else 'FAIL'} refused: {label}: {code} {err}")

    # A server whose key isn't its certificate's: OpenSSL won't serve that, so the certificate
    # comes from one key and the server signs with another, which OpenSSL checks; instead the
    # leaf is for k256 and the server is given a second certificate with the same name for
    # another key, under the other root.
    k2 = ec256()
    srv = Server(d, make(HOST, k2, 'Other Root', other_key), k2)
    code, out, err = tlsget(srv.port, root_der)
    srv.stop()
    ok = code == 1
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} refused: a key under another root: {err}")

    # A large file, to see many records.
    www = os.path.join(d, 'www')
    os.mkdir(www)
    data = os.urandom(300_000)
    open(os.path.join(www, 'big.bin'), 'wb').write(data)
    srv = Server(d, leaf(k256), k256, www=www)
    code, out, err = tlsget(srv.port, root_der, path='/big.bin')
    srv.stop()
    ok = code == 0 and out.endswith(data)
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} good: a file of {len(data)} bytes through many records{'' if ok else ': ' + err}")

    # One byte changed in what the server sends: in the ServerHello (byte 60), in the flight
    # (byte 400), and in the response (byte 2000, well after the handshake).
    for at in (60, 400, 2000):
        srv = Server(d, leaf(k256), k256)
        fl = Flipper(srv.port, at)
        code, out, err = tlsget(fl.port, root_der)
        srv.stop()
        ok = code == 1
        failures += not ok
        print(f"{'ok  ' if ok else 'FAIL'} refused: byte {at} from the server changed: {err}")
    failures += browser(d, root, root_key)
    shutil.rmtree(d)
    print(f'{failures} failures')
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    main()
