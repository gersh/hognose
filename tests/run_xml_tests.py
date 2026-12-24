#!/usr/bin/env python3
"""Checks the XML parser (xml::parse, reached through DOMParser in jspage) against Chromium's
DOMParser. One page parses every case and prints a dump of each document: every node's type,
name, namespace, prefix and local name, its attributes with their namespaces, and its data. A
document that isn't well-formed prints ERROR (the two browsers' error documents differ).

The cases are a hand list (namespaces, references, CDATA, processing instructions, doctypes,
errors) and RANDOM documents made from a seed, some of them broken on purpose.

    python3 tests/run_xml_tests.py [RANDOM [SEED]]
"""
import json, os, random, subprocess, sys, tempfile
import snapshot

HERE = os.path.dirname(os.path.abspath(__file__))
JSPAGE = os.path.join(HERE, '..', 'bazel-bin', 'jspage', 'jspage')
ENGINE = os.path.join(HERE, '..', 'jsdom', 'engine', 'engine.wasm')

CASES = [
    '<a/>', '<a></a>', '<a>text</a>', '<?xml version="1.0"?><a/>',
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<a/>\n',
    '<a b="1" c=\'2\'/>', '<a  b = "1"\n c="x y"/>', '<a b="&lt;&amp;&gt;&quot;&apos;"/>',
    '<a b="a\tb\nc"/>', '<a>&#65;&#x42;&#x1F600;</a>', '<a>&lt;b&gt;</a>',
    '<a><![CDATA[<b>&amp;</b>]]></a>', '<a><!-- c --><b/><!--x--></a>', '<a><?pi data?></a>',
    '<?pi?><a/>', '<?pi  some  data ?><a/><?after?>', '<!DOCTYPE a><a/>',
    '<!DOCTYPE a SYSTEM "a.dtd"><a/>', '<!DOCTYPE a PUBLIC "-//X//Y" "a.dtd"><a/>',
    '<!DOCTYPE a [<!ELEMENT a ANY>]><a/>', '<a xmlns="urn:x"><b/></a>',
    '<a xmlns="http://www.w3.org/1999/xhtml"><p>x</p></a>',
    '<svg xmlns="http://www.w3.org/2000/svg"><rect width="1"/></svg>',
    '<p:a xmlns:p="urn:p"><p:b/><c/></p:a>', '<a xmlns:p="urn:p" p:x="1" y="2"/>',
    '<a xmlns="urn:x"><b xmlns=""/></a>', '<a xmlns:p="urn:p"><b xmlns:p="urn:q"><p:c/></b><p:d/></a>',
    '<a xml:lang="en"/>', '<a xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="#"/>',
    '<a>\n  <b>1</b>\n  <c>2</c>\n</a>', '<a>x<b>y</b>z</a>', '<A B="1"/>', '<a-b.c_d/>',
    '<_a/>', '<\u00e9t\u00e9/>', '<a>\u00e9\u4e2d</a>', '<a>]]&gt;</a>', '<a>\r\n\r</a>',
    # Not well-formed.
    '', 'text', '<a>', '<a></b>', '<a><b></a></b>', '<a/><b/>', '<a b="1" b="2"/>',
    '<a b=1/>', '<a b="<"/>', '<a>&nope;</a>', '<a>&#0;</a>', '<a>&#xD800;</a>', '<a>&amp</a>',
    '<p:a/>', '<a xmlns:p=""/>', '<1a/>', '<a><!-- -- --></a>', '<a>x</a>trailing',
    '<?xml version="1.0"?>', ' <?xml version="1.0"?><a/>', '<a><![CDATA[x</a>', '<a b></a>',
    '<a>]]></a>', '<a xmlns:xmlns="urn:x"/>', '<a xmlns:xml="urn:x"/>', '<a><?xml x?></a>',
    '<a p:b="1"/>', '<a k="1" xmlns:p="urn:p" xmlns="urn:x" p:j="2"/>', '<a><![CDATA[]]></a>',
    '<a>x<![CDATA[y]]>z</a>', '<a><!---></a>', '<a><!----></a>', '<a><!-- x- --></a>', '<a xmlns:p="urn:p" xmlns:q="urn:p" p:x="1" q:x="2"/>',
]

DUMP = r'''
function dump(d) {
  if (d.getElementsByTagNameNS('*', 'parsererror').length) return 'ERROR';
  const out = [];
  (function walk(n, depth) {
    let line = ' '.repeat(depth) + n.nodeType + ' ' + n.nodeName;
    if (n.nodeType === 1) {
      line += ' ns=' + n.namespaceURI + ' prefix=' + n.prefix + ' local=' + n.localName;
      for (const a of n.attributes) line += ' [' + a.name + ' ns=' + a.namespaceURI + ' local=' + a.localName + ' ' + JSON.stringify(a.value) + ']';
    } else if (n.nodeType === 10) line += ' ' + JSON.stringify([n.publicId, n.systemId]);
    else if (n.nodeType !== 9) line += ' ' + JSON.stringify(n.data);
    out.push(line);
    for (const k of n.childNodes) walk(k, depth + 1);
  })(d, 0);
  return out.join('\n');
}
for (let i = 0; i < CASES.length; i++) {
  let r;
  try { r = dump(new DOMParser().parseFromString(CASES[i], 'application/xml')); } catch (e) { r = 'THREW ' + e; }
  console.log('#' + i + '\n' + r);
}
'''


def random_doc(rng):
    names = ['a', 'b', 'c', 'p:x', 'q:y', 'item', 'z1']
    out = []
    if rng.random() < 0.3:
        out.append('<?xml version="1.0"?>')
    def element(depth):
        name = rng.choice(names)
        attrs = ''
        if name.startswith('p:') or rng.random() < 0.3:
            attrs += ' xmlns:p="urn:p%d"' % rng.randrange(2)
        if name.startswith('q:') or rng.random() < 0.2:
            attrs += ' xmlns:q="urn:q"'
        if rng.random() < 0.3:
            attrs += ' xmlns="urn:d%d"' % rng.randrange(3)
        for k in range(rng.randrange(3)):
            attrs += ' %s="%s"' % (rng.choice(['k', 'v%d' % k, 'p:k', 'q:k']), rng.choice(['1', 'a b', '&amp;', '&#x41;', '']))
        if depth > 3 or rng.random() < 0.3:
            return '<%s%s/>' % (name, attrs)
        kids = ''
        for _ in range(rng.randrange(4)):
            r = rng.random()
            if r < 0.4:
                kids += element(depth + 1)
            elif r < 0.6:
                kids += rng.choice(['text', ' ', '\n  ', '&lt;', 'x&#233;y'])
            elif r < 0.7:
                kids += '<!--c-->'
            elif r < 0.8:
                kids += '<![CDATA[<raw>]]>'
            else:
                kids += '<?t d?>'
        return '<%s%s>%s</%s>' % (name, attrs, kids, name)
    out.append(element(0))
    s = ''.join(out)
    if rng.random() < 0.15:  # break it
        i = rng.randrange(len(s) + 1)
        s = s[:i] + rng.choice(['<', '&', '"', '']) + s[i:]
    return s


def page(cases):
    return '<!DOCTYPE html><script>const CASES = %s;%s</script>' % (json.dumps(cases), DUMP)


CHROME = r"""
const { chromium } = require('playwright');
(async () => {
  const html = require('fs').readFileSync(process.argv[2], 'utf8');
  const b = await chromium.launch();
  const p = await b.newPage();
  const lines = [];
  p.on('console', (m) => lines.push(m.text()));
  await p.setContent(html);
  await p.waitForTimeout(200);
  await b.close();
  process.stdout.write(lines.join(String.fromCharCode(10)) + String.fromCharCode(10));
})();
"""


def chromium(html):
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, 'page.html'), 'w') as f:
            f.write(html)
        with open(os.path.join(tmp, 'run.js'), 'w') as f:
            f.write(CHROME)
        env = dict(os.environ, NODE_PATH=subprocess.run(['npm', 'root', '-g'], capture_output=True, text=True).stdout.strip())
        p = subprocess.run(['node', os.path.join(tmp, 'run.js'), os.path.join(tmp, 'page.html')], capture_output=True, check=True, env=env)
    return p.stdout.decode('utf-8')


def ours(html):
    with tempfile.NamedTemporaryFile('w', suffix='.html', delete=False) as f:
        f.write(html)
    try:
        p = subprocess.run([JSPAGE, ENGINE, f.name], capture_output=True)
    finally:
        os.unlink(f.name)
    return p.stdout.decode('utf-8', 'replace')


def split(text):
    out, cur = {}, None
    for line in text.split('\n'):
        if line.startswith('<!DOCTYPE html>'):  # jspage prints the page after its console
            break
        if line.startswith('#') and line[1:].isdigit():
            cur = int(line[1:])
            out[cur] = []
        elif cur is not None:
            out[cur].append(line)
    return {k: '\n'.join(v).rstrip('\n') for k, v in out.items()}


def main():
    snapshot.make(ENGINE)  # pages start from the engine saved after its prelude
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
    cases = CASES + [random_doc(rng) for _ in range(count)]
    html = page(cases)
    want, got = split(chromium(html)), split(ours(html))
    failed = 0
    for i, c in enumerate(cases):
        if want.get(i) != got.get(i):
            failed += 1
            if failed <= int(os.environ.get("SHOW", "10")):
                print('FAIL %d %r\n--- chromium\n%s\n--- ours\n%s\n' % (i, c, want.get(i), got.get(i)))
    print('%d/%d match Chromium' % (len(cases) - failed, len(cases)))
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
