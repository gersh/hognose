#!/usr/bin/env python3
"""Runs web-platform-tests on the page engine: QuickJS-ng with the DOM bindings, on the
verified interpreter (bazel-bin/jspage/jspage with jsdom/engine/engine.wasm).

    python3 tests/run_wpt_dom.py WPT [-j N] [-v] [DIR_OR_FILE...]

WPT is a checkout of web-platform-tests/wpt with at least resources/, common/ and dom/ (by
default dom/nodes is run; dom/events, the fetch/api folders and webstorage run the same way). Each .html
test runs as it is; each .window.js and .any.js test runs in a page with testharness.js, as
wptserve would make. The test files that are themselves XML documents (.xhtml, .svg, .xml) are
left out. Files are served as they are, so a test that asks one of wptserve's Python handlers
gets the handler's source (most of fetch/api/basic, the cache and CORS tests). A test's results
are its subtests' as testharness.js reports them, through a testharnessreport.js that prints
them.
"""
import json, os, re, subprocess, sys, tempfile
import snapshot
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
JSPAGE = os.path.join(HERE, '..', 'bazel-bin', 'jspage', 'jspage')
ENGINE = os.path.join(HERE, '..', 'jsdom', 'engine', 'engine.wasm')
REPORT = '''add_completion_callback(function (tests, status) {
  for (const t of tests) console.log('RESULT ' + JSON.stringify({ name: t.name, status: t.status, message: t.message }));
  console.log('HARNESS ' + JSON.stringify({ status: status.status, message: status.message }));
});
'''
STATUS = ['PASS', 'FAIL', 'TIMEOUT', 'NOTRUN', 'PRECONDITION_FAILED']


def handled(wpt):
    """The documents wptserve's Python handlers in dom/nodes would answer, as files named with
    their queries (which `jspage` serves first): `encoding.py?label=L` for each label that the
    character-set tests ask for."""
    import html
    nodes = os.path.join(wpt, 'dom', 'nodes')
    labels = set()
    for f in os.listdir(nodes):
        if f.startswith('Document-characterSet-normalization'):
            src = open(os.path.join(nodes, f), encoding='utf-8').read()
            m = src[src.find('var encodingMap'):]
            labels |= set(re.findall(r'^\s*"([^"\n]*)",?\s*$', m[:m.find('};')], re.M))
    for l in sorted(labels):
        yield 'encoding.py?label=' + l, ('<!doctype html><meta charset="%s">' % html.escape(l)).encode()


def make_root(wpt):
    root = tempfile.mkdtemp(prefix='wptroot')
    os.mkdir(os.path.join(root, 'resources'))
    for d in os.listdir(wpt):
        if d not in ('resources', 'dom') and not d.startswith('.'):
            os.symlink(os.path.join(wpt, d), os.path.join(root, d))
    # dom/nodes is copied as links, with what wptserve's handlers would make (`handled`).
    os.makedirs(os.path.join(root, 'dom', 'nodes'))
    for d in os.listdir(os.path.join(wpt, 'dom')):
        if d != 'nodes':
            os.symlink(os.path.join(wpt, 'dom', d), os.path.join(root, 'dom', d))
    for f in os.listdir(os.path.join(wpt, 'dom', 'nodes')):
        os.symlink(os.path.join(wpt, 'dom', 'nodes', f), os.path.join(root, 'dom', 'nodes', f))
    for name, body in handled(wpt):
        with open(os.path.join(root, 'dom', 'nodes', name), 'wb') as f:
            f.write(body)
    for f in os.listdir(os.path.join(wpt, 'resources')):
        if f != 'testharnessreport.js':
            os.symlink(os.path.join(wpt, 'resources', f), os.path.join(root, 'resources', f))
    with open(os.path.join(root, 'resources', 'testharnessreport.js'), 'w') as f:
        f.write(REPORT)
    return root


def page_for(root, rel):
    """The page that runs a .window.js or .any.js test, as wptserve would serve it."""
    src = open(os.path.join(root, rel), encoding='utf-8', errors='replace').read()
    metas = re.findall(r'^// META: *(\w+)=(.*)$', src, re.M)
    if any(k == 'global' and 'window' not in v for k, v in metas):
        return None
    scripts = ['/resources/testharness.js', '/resources/testharnessreport.js']
    title = ''
    for k, v in metas:
        if k == 'script':
            scripts.append(v.strip() if v.strip().startswith('/') else '/' + os.path.dirname(rel) + '/' + v.strip())
        elif k == 'title':
            title = v.strip()
    scripts.append('/' + rel)
    html = '<!doctype html><meta charset=utf-8><title>%s</title>\n' % title
    html += ''.join('<script src="%s"></script>\n' % s for s in scripts)
    html += '<div id=log></div>\n'
    path = os.path.join(root, '.generated', rel.replace('/', '_') + '.html')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(html)
    return path


def run(root, rel):
    if rel.endswith('.html'):
        page = os.path.join(root, rel)
    else:
        page = page_for(root, rel)
        if page is None:
            return rel, 'skipped', []
    url = 'http://web-platform.test:8000/' + rel.replace('.window.js', '.window.html').replace('.any.js', '.any.html')
    try:
        p = subprocess.run([JSPAGE, '--root', root, '--url', url, '--fuel', '40000000000', ENGINE, page],
                           capture_output=True, timeout=600, cwd=os.path.dirname(page))
    except subprocess.TimeoutExpired:
        return rel, 'timeout', []
    out = p.stdout.decode('utf-8', 'replace')
    results = [json.loads(l[7:]) for l in out.split('\n') if l.startswith('RESULT ')]
    harness = [json.loads(l[8:]) for l in out.split('\n') if l.startswith('HARNESS ')]
    if p.returncode == 125:
        kind = 'out of fuel' if b'out of fuel' in p.stderr else 'trapped'
    elif not harness:
        kind = 'no report'
    elif harness[0]['status'] != 0:
        kind = 'harness ' + ['OK', 'ERROR', 'TIMEOUT', 'PRECONDITION_FAILED'][harness[0]['status']]
    else:
        kind = 'ok'
    return rel, kind, results


def tests_in(wpt, targets):
    out = []
    for t in targets:
        full = os.path.join(wpt, t)
        if os.path.isfile(full):
            out.append(t)
            continue
        for n in sorted(os.listdir(full)):
            if n.endswith('.html') or n.endswith('.window.js') or n.endswith('.any.js'):
                if '-manual' in n or n.endswith('-ref.html') or n.endswith('.sub.html'):
                    continue
                out.append(os.path.join(t, n))
    return out


def main():
    snapshot.make(ENGINE)  # pages start from the engine saved after its prelude
    args = sys.argv[1:]
    wpt = args.pop(0)
    jobs, verbose, targets = os.cpu_count() or 4, False, []
    while args:
        a = args.pop(0)
        if a == '-j':
            jobs = int(args.pop(0))
        elif a == '-v':
            verbose = True
        else:
            targets.append(a)
    targets = targets or ['dom/nodes']
    root = make_root(wpt)
    tests = tests_in(wpt, targets)
    passed = total = 0
    kinds = {}
    files_all_pass = 0
    with ThreadPoolExecutor(jobs) as ex:
        for rel, kind, results in ex.map(lambda r: run(root, r), tests):
            kinds[kind] = kinds.get(kind, 0) + 1
            p = sum(1 for r in results if r['status'] == 0)
            passed += p
            total += len(results)
            if kind == 'ok' and results and p == len(results):
                files_all_pass += 1
            if verbose or kind not in ('ok', 'skipped'):
                print('%-70s %-14s %d/%d' % (rel, kind, p, len(results)))
            if verbose:
                for r in results:
                    if r['status'] != 0:
                        print('    %s: %s: %s' % (STATUS[r['status']], r['name'], (r['message'] or '')[:200]))
    print()
    print('files: %d (%s)' % (len(tests), ', '.join('%s %d' % kv for kv in sorted(kinds.items()))))
    print('files with every subtest passing: %d' % files_all_pass)
    print('subtests: %d/%d pass (%.1f%%)' % (passed, total, 100.0 * passed / max(total, 1)))


if __name__ == '__main__':
    main()
