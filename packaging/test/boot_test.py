"""Boots the installers' Linux in QEMU and drives the browser in it over VNC, as the apps do:

    python3 packaging/test/boot_test.py --arch x86_64 --kernel bzImage --initrd initramfs-x86_64.cpio.gz
    python3 packaging/test/boot_test.py --arch arm64 --kernel Image --initrd initramfs-arm64.cpio.gz

It serves a page on this machine, which the VM reaches through QEMU's user network at 10.0.2.2,
waits for the console's `HOGNOSE-READY`, connects to the VM's port 5900 (forwarded) with the VNC
password from the kernel command line, and checks that the page's script ran (the page is green),
then types a second address in the bar and checks that it loads (blue). An arm64 VM has no
Rosetta here, so it also tests init's fallback to QEMU's x86_64 emulator. With --https URL
RRGGBB, it also loads that page and checks that its background is that colour (needs the network).
The browser's own error page is white, so name a page that isn't. --shot DIR saves the frames."""
import argparse, collections, http.server, os, socketserver, subprocess, sys, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'tests'))
import rfb

BAR = 36
GREEN, BLUE, RED = 0x00cc00, 0x0000cc, 0xcc0000
PAGES = {
    '/': b'<!DOCTYPE html><html><head><title>VM test</title></head><body style="background:#c00">'
         b'<h1>Hello from the VM</h1><script>document.body.setAttribute("style", "background:#0c0")'
         b'</script></body></html>',
    '/two.html': b'<!DOCTYPE html><html><body style="background:#00c"><h1>Two</h1></body></html>',
}

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path)
        self.send_response(200 if body else 404)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Content-Length', str(len(body or b'')))
        self.end_headers()
        self.wfile.write(body or b'')
    def log_message(self, *a):
        pass

def near(a, b, tol=24):
    return all(abs(((a >> s) & 255) - ((b >> s) & 255)) <= tol for s in (0, 8, 16))

def background(c):
    """The commonest colour below the bar: an error page's is white, whatever its text says."""
    return rfb.to_rgb(c.fmt, collections.Counter(c.fb[BAR * c.width:]).most_common(1)[0][0])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--arch', choices=['x86_64', 'arm64'], required=True)
    ap.add_argument('--kernel', required=True)
    ap.add_argument('--initrd', required=True)
    ap.add_argument('--accel', default='tcg', help='kvm where there is /dev/kvm')
    ap.add_argument('--https', nargs=2, metavar=('URL', 'RRGGBB'))
    ap.add_argument('--shot')
    ap.add_argument('--timeout', type=float, default=600)
    a = ap.parse_args()

    server = socketserver.ThreadingTCPServer(('0.0.0.0', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://10.0.2.2:{server.server_address[1]}'
    import socket
    s = socket.socket(); s.bind(('127.0.0.1', 0)); vnc = s.getsockname()[1]; s.close()
    password = 'pw' + os.urandom(3).hex()
    console = 'ttyS0' if a.arch == 'x86_64' else 'ttyAMA0'
    append = (f'console={console} quiet hognose.password={password} hognose.size=800x600 '
              f'hognose.url={base}/ hognose.time={int(time.time())}')
    if a.arch == 'x86_64':
        cmd = ['qemu-system-x86_64', '-cpu', 'max' if a.accel == 'tcg' else 'host', '-accel', a.accel]
    else:
        cmd = ['qemu-system-aarch64', '-M', 'virt', '-cpu', 'max']
    cmd += ['-m', '1024', '-smp', '2', '-nographic', '-no-reboot', '-kernel', a.kernel,
            '-initrd', a.initrd, '-append', append,
            '-netdev', f'user,id=n0,hostfwd=tcp:127.0.0.1:{vnc}-:5900',
            '-device', 'virtio-net-pci,netdev=n0']
    vm = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    ready = threading.Event()
    lines = []
    def watch():
        for raw in vm.stdout:
            line = raw.decode('utf-8', 'replace').rstrip()
            lines.append(line)
            print('vm|', line, flush=True)
            if 'HOGNOSE-READY' in line:
                ready.set()
    threading.Thread(target=watch, daemon=True).start()
    start = time.time()
    try:
        while not ready.wait(1):
            if vm.poll() is not None or time.time() - start > a.timeout:
                raise SystemExit('FAIL: the VM did not say HOGNOSE-READY')
        print(f'ready after {time.time() - start:.0f}s', flush=True)
        c = rfb.socket_client('127.0.0.1', vnc, timeout=120)
        c.handshake(password.encode())
        assert c.security == 2, 'the VM asked for no password'
        c.set_encodings([1, 0])
        shot = [0]
        def frame(name):
            c.request(False)
            while c.message()[0] != 'update':
                pass
            if a.shot:
                from PIL import Image
                os.makedirs(a.shot, exist_ok=True)
                im = Image.new('RGB', (c.width, c.height))
                im.putdata([((q >> 16) & 255, (q >> 8) & 255, q & 255) for q in (rfb.to_rgb(c.fmt, v) for v in c.fb)])
                shot[0] += 1
                im.save(os.path.join(a.shot, f'{a.arch}-{shot[0]}-{name}.png'))
        def wait_for(color, what, x=100, y=BAR + 80):
            t = time.time()
            while time.time() - t < a.timeout:
                frame(what)
                got = rfb.to_rgb(c.fmt, c.fb[y * c.width + x])
                if near(got, color):
                    print(f'ok: {what} ({time.time() - t:.0f}s)', flush=True)
                    return
                time.sleep(2)
            raise SystemExit(f'FAIL: {what}: pixel is #{got:06x}, not #{color:06x}')
        def go(url):
            c.click(300, 18)
            for ch in url.encode():
                c.tap(ch)
            c.tap(0xff0d)
        wait_for(GREEN, 'the page loaded over the VM network and its script ran')
        go(base + '/two.html')
        wait_for(BLUE, 'a typed address loaded')
        if a.https:
            url, want = a.https[0], int(a.https[1], 16)
            go(url)
            t = time.time()
            while True:
                frame('https')
                bg = background(c)
                if near(bg, want, 2):
                    break
                if time.time() - t > min(a.timeout, 120):
                    raise SystemExit(f'FAIL: {url} did not draw: the background is #{bg:06x}, not #{want:06x}')
                time.sleep(2)
            print('ok: an https page drew', flush=True)
        c.sock.close()
        print('PASS', flush=True)
    finally:
        vm.kill()
        vm.wait()
        server.shutdown()

main()
