#!/usr/bin/env python3
"""Runs the pages in jsdom/tests/pages, which build their content with scripts, through jspage
(the page engine on the verified interpreter), and compares what each prints (the scripts'
console output, then the document in html5lib-tests' tree format) with NAME.expected. A page
with NAME.actions is driven by it (`jspage --do`: clicks, typing, waiting); one with NAME.url
is served from that URL, with the pages' folder as the server's files. One with NAME.storage
starts with that localStorage file (`jspage --storage`), and the file as the page left it is
printed after.

    python3 tests/run_page_tests.py [--update]

Some pages use libraries from npm (jQuery, Preact, htm). They are fetched with `npm pack` into
jsdom/tests/pages/lib the first time. --update rewrites the .expected files; read the diff
before committing one.
"""
import os, shutil, subprocess, sys, tarfile, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
PAGES = os.path.join(HERE, '..', 'jsdom', 'tests', 'pages')
JSPAGE = os.path.join(HERE, '..', 'bazel-bin', 'jspage', 'jspage')
ENGINE = os.path.join(HERE, '..', 'jsdom', 'engine', 'engine.wasm')
LIBS = {  # file in lib/: (npm package, path in the package)
    'jquery.js': ('jquery@4.1.0', 'package/dist/jquery.js'),
    'preact.umd.js': ('preact@10.29.8', 'package/dist/preact.umd.js'),
    'hooks.umd.js': ('preact@10.29.8', 'package/hooks/dist/hooks.umd.js'),
    'htm.umd.js': ('htm@3.1.1', 'package/dist/htm.umd.js'),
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
            with tarfile.open(os.path.join(tmp, tgz)) as t:
                src = t.extractfile(path)
                with open(os.path.join(lib, name), 'wb') as out:
                    shutil.copyfileobj(src, out)


def main():
    update = '--update' in sys.argv
    fetch_libs()
    failures = 0
    for name in sorted(n for n in os.listdir(PAGES) if n.endswith('.html')):
        start = time.time()
        actions = os.path.join(PAGES, name[:-5] + '.actions')
        more = ['--do', actions] if os.path.exists(actions) else []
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
        p = subprocess.run([JSPAGE, '--tree'] + more + [ENGINE, os.path.join(PAGES, name)], capture_output=True)
        took = time.time() - start
        got = p.stdout + (b'' if not p.stderr else b'--- stderr\n' + p.stderr)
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
        print('%d failed' % failures)
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    main()
