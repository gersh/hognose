#!/usr/bin/env python3
"""Runs the pages in jsdom/tests/pages, which build their content with scripts, through jspage
(the page engine on the verified interpreter), and compares what each prints (the scripts'
console output, then the document in html5lib-tests' tree format) with NAME.expected. A page
with NAME.actions is driven by it (`jspage --do`: clicks, typing, waiting); one with NAME.url
is served from that URL, with the pages' folder as the server's files. One with NAME.storage
starts with that localStorage file (`jspage --storage`), and the file as the page left it is
printed after. One whose first line mentions `jspage --room N` gives its scripts room for N bytes of nodes and
text; one whose first line mentions `jspage --composed` prints the tree the browser
lays out, with the shadow trees in it; one whose first line mentions `cssdump` also prints the
styles cssdump computes for that tree.

The engine starts from its snapshot (made first: tests/snapshot.py). Some pages are run again
without it, and with snapshots that are damaged or of another engine, which are not used: each
way, what the page prints is the same.

    python3 tests/run_page_tests.py [--update]

Some pages use libraries from npm (jQuery, Preact, htm). They are fetched with `npm pack` into
jsdom/tests/pages/lib the first time. --update rewrites the .expected files; read the diff
before committing one.
"""
import base64, hashlib, os, re, shutil, subprocess, sys, tarfile, tempfile, time
import snapshot

HERE = os.path.dirname(os.path.abspath(__file__))
PAGES = os.path.join(HERE, '..', 'jsdom', 'tests', 'pages')
JSPAGE = os.path.join(HERE, '..', 'bazel-bin', 'jspage', 'jspage')
CSSDUMP = os.path.join(HERE, '..', 'bazel-bin', 'cssdump', 'cssdump')
ENGINE = os.path.join(HERE, '..', 'jsdom', 'engine', 'engine.wasm')
LIBS = {  # file in lib/: (npm package, path in the package)
    'jquery.js': ('jquery@4.1.0', 'package/dist/jquery.js'),
    'preact.umd.js': ('preact@10.29.8', 'package/dist/preact.umd.js'),
    'hooks.umd.js': ('preact@10.29.8', 'package/hooks/dist/hooks.umd.js'),
    'htm.umd.js': ('htm@3.1.1', 'package/dist/htm.umd.js'),
}


INTEGRITY = {  # SHA-512 of each package, as npm's registry gives it
    'jquery@4.1.0': 'tnN2N83S+xD3yhmdBP4nnJ1XOO0Fl586rG23FA5h/JAe8XN3W9a1zGwDMltBptn+UpcqEKicnO61+jQ0EiF2fw==',
    'preact@10.29.8': 'ej2aVZ+vZ8WO7tvlQWRM9N63A0KzF9q4mWJfDUHgYaIofWY9hu74QdnQrjoPMmZi2/nZ5gN0bJCQF49xQqx09Q==',
    'htm@3.1.1': '983Vyg8NwUE7JkZ6NmOqpCZ+sh1bKv2iYTlUkzlWmA5JD2acKoxd4KVxbMmxX/85mtfdnDmTFoNKcg5DGAvxNQ==',
}


def fetch_libs():
    lib = os.path.join(PAGES, 'lib')
    os.makedirs(lib, exist_ok=True)
    for name, (pkg, path) in LIBS.items():
        if os.path.exists(os.path.join(lib, name)):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(['npm', 'pack', pkg, '--silent'], cwd=tmp, check=True, capture_output=True)
            tgz = [f for f in os.listdir(tmp) if f.endswith('.tgz')][0]
            with open(os.path.join(tmp, tgz), 'rb') as f:
                got = base64.b64encode(hashlib.sha512(f.read()).digest()).decode()
            if got != INTEGRITY[pkg]:
                sys.exit(f'{pkg}: wrong SHA-512')
            with tarfile.open(os.path.join(tmp, tgz)) as t:
                src = t.extractfile(path)
                with open(os.path.join(lib, name), 'wb') as out:
                    shutil.copyfileobj(src, out)


# Pages run again without the snapshot, which must print the same.
WITHOUT = ['hello.html', 'live.html', 'todo.html']


def other_engine(tmp):
    """A copy of the engine with a custom section added: the same code, another engine."""
    path = os.path.join(tmp, 'other.wasm')
    body = b'\x05other' + b'.'  # a custom section named "other" holding "." 
    with open(path, 'wb') as f:
        f.write(open(ENGINE, 'rb').read() + b'\x00' + bytes([len(body)]) + body)
    return path


def snapshot_cases():
    """Runs a page with the snapshot, without it, and with ones that must not be used."""
    failures = 0
    page = os.path.join(PAGES, 'hello.html')
    plain = subprocess.run([JSPAGE, '--tree', '--no-snapshot', ENGINE, page], capture_output=True)
    snap = open(ENGINE + '.snap', 'rb').read()
    note = b"jspage: the snapshot isn't of this engine; it starts without it\n"
    with tempfile.TemporaryDirectory() as tmp:
        cases = []
        e = os.path.join(tmp, 'engine.wasm')
        shutil.copyfile(ENGINE, e)
        cases.append(('the snapshot is used', e, snap, b''))
        cases.append(('a cut-short snapshot is not', e, snap[:len(snap) // 2], note))
        cases.append(('a snapshot with a byte more is not', e, snap + b'\x00', note))
        far = bytearray(snap)
        # The first memory's first chunk is said to be far past the memory's end.
        at = snap.index(b'hgsnap02') + 8 + 8 + 4
        n = int.from_bytes(snap[at:at + 4], 'little')
        at += 4 + 8 * n + 4 + 8 + 4
        far[at:at + 4] = (0xffffff).to_bytes(4, 'little')
        cases.append(('a snapshot with a chunk past the memory is not', e, bytes(far), note))
        cases.append(('a snapshot of another engine is not', other_engine(tmp), snap, note))
        for what, engine, data, err in cases:
            with open(engine + '.snap', 'wb') as f:
                f.write(data)
            p = subprocess.run([JSPAGE, '--tree', engine, page], capture_output=True)
            ok = p.stdout == plain.stdout and p.stderr == err and p.returncode == 0
            failures += not ok
            print('%s  snapshot: %s' % ('pass' if ok else 'FAIL', what))
            if not ok:
                print(p.stderr.decode(errors='replace')[:500])
    # An engine may ask nothing about the page before it is READY (jsdom/tests/engines).
    engines = os.path.join(HERE, '..', 'jsdom', 'tests', 'engines')
    for name, status, err in [('early', 125, b'jspage: the engine trapped: the engine asked about the page before it was ready\n'),
                              ('ready', 0, b'')]:
        p = subprocess.run([JSPAGE, '--no-snapshot', os.path.join(engines, name + '.wasm'), page], capture_output=True)
        ok = p.returncode == status and p.stderr == err
        failures += not ok
        print('%s  an engine that %s' % ('pass' if ok else 'FAIL',
              'asks about the page before READY stops' if status else 'says READY first runs'))
        if not ok:
            print(p.returncode, p.stderr.decode(errors='replace')[:300])
    return failures


def options(name):
    """What jspage is told of page `name`, and the folder that its storage file is in, if it has one."""
    actions = os.path.join(PAGES, name[:-5] + '.actions')
    more = ['--do', actions] if os.path.exists(actions) else []
    # A page whose first line says `jspage --composed` prints the tree the browser lays out.
    # One that says `jspage --room N` has N bytes for what its scripts keep in it.
    first = open(os.path.join(PAGES, name), 'rb').readline()
    if b'jspage --composed' in first:
        more.append('--composed')
    if b'jspage --room ' in first:
        more += ['--room', re.search(rb'jspage --room (\d+)', first)[1].decode()]
    # A page with NAME.url is at that URL, its folder the server's root.
    url = os.path.join(PAGES, name[:-5] + '.url')
    if os.path.exists(url):
        more += ['--url', open(url).read().strip(), '--root', PAGES + '/']
    # A page with NAME.storage starts with that localStorage file, and prints the file after.
    stored = os.path.join(PAGES, name[:-5] + '.storage')
    tmp = None
    if os.path.exists(stored):
        tmp = tempfile.mkdtemp()
        shutil.copy(stored, os.path.join(tmp, 'storage'))
        more += ['--storage', os.path.join(tmp, 'storage')]
    return more, tmp


def main():
    update = '--update' in sys.argv
    fetch_libs()
    if not snapshot.make(ENGINE):
        print('FAIL  the engine could not be saved after its prelude (jspage --snapshot)')
        sys.exit(1)
    failures = 0
    for name in sorted(n for n in os.listdir(PAGES) if n.endswith('.html')):
        start = time.time()
        first = open(os.path.join(PAGES, name), 'rb').readline()
        more, tmp = options(name)
        p = subprocess.run([JSPAGE, '--tree'] + more + [ENGINE, os.path.join(PAGES, name)], capture_output=True)
        took = time.time() - start
        if name in WITHOUT and not update and not tmp:
            q = subprocess.run([JSPAGE, '--tree', '--no-snapshot'] + more + [ENGINE, os.path.join(PAGES, name)],
                               capture_output=True)
            if (q.stdout, q.stderr, q.returncode) != (p.stdout, p.stderr, p.returncode):
                print('FAIL  %s prints otherwise without the snapshot' % name)
                failures += 1
        got = p.stdout + (b'' if not p.stderr else b'--- stderr\n' + p.stderr)
        if b'cssdump' in first:
            # The styles the browser computes for that tree, its scripts left out.
            q = subprocess.run([JSPAGE, '--composed'] + [x for x in more if x != '--composed'] + [ENGINE, os.path.join(PAGES, name)], capture_output=True)
            markup = re.sub(rb'<script>.*?</script>', b'', q.stdout, flags=re.S)
            got += b'--- cssdump\n' + subprocess.run([CSSDUMP], input=markup, capture_output=True).stdout
        if tmp:
            got += b'--- storage\n' + open(os.path.join(tmp, 'storage'), 'rb').read()
            shutil.rmtree(tmp)
        expected_path = os.path.join(PAGES, name[:-5] + '.expected')
        if update:
            with open(expected_path, 'wb') as f:
                f.write(got)
            print('wrote  %s' % name)
            continue
        expected = open(expected_path, 'rb').read() if os.path.exists(expected_path) else None
        ok = got == expected and p.returncode == 0
        failures += not ok
        print('%s  %-16s %.2fs' % ('pass' if ok else 'FAIL', name, took))
    if not update:
        failures += snapshot_cases()
        print('%d failed' % failures)
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    main()
