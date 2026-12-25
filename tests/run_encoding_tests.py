#!/usr/bin/env python3
"""Tests `web::encoding` (through `encdump`) against Chromium's decoders, which are
independent of the Encoding Standard data that `tools/gen_encodings.py` made our tables from.

For every encoding of the standard: each of its labels (and the label with white space and
capitals) must name it, and random bytes, and every byte 00–FF, must decode as Chromium's
`TextDecoder` decodes them (multi-byte East Asian encodings are not decoded: only their labels
are tested). Then the document rules: byte order marks, the `Content-Type` charset, and
`<meta charset>` (a UTF-16 label there meaning UTF-8, x-user-defined meaning windows-1252),
against `document.characterSet` in Chromium. (One rule differs on purpose and is not tested: a
document that declares nothing and is valid UTF-8 is read as UTF-8; Chromium reads it as
windows-1252.) Usage: run_encoding_tests.py [BINARY] [-v]
"""
import json, os, random, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MULTI = {"Shift_JIS", "EUC-JP", "ISO-2022-JP", "GBK", "gb18030", "Big5", "EUC-KR"}

CHROME = r"""
const { chromium } = require('playwright');
(async () => {
  const cases = JSON.parse(require('fs').readFileSync(process.argv[2]));
  const b = await chromium.launch();
  const p = await b.newPage();
  const out = { decoded: [], labels: {}, docs: [] };
  out.labels = await p.evaluate((labels) => {
    const r = {};
    for (const l of labels) { try { r[l] = new TextDecoder(l).encoding; } catch (e) { r[l] = null; } }
    return r;
  }, cases.labels);
  out.decoded = await p.evaluate((ds) => ds.map(([l, hex]) => {
    const bytes = new Uint8Array(hex.match(/../g)?.map(h => parseInt(h, 16)) || []);
    try { return Array.from(new TextDecoder(l).decode(bytes)).map(c => c.codePointAt(0)); } catch (e) { return null; }
  }), cases.decode);
  await p.route('**/doc*', (route) => {
    const k = Number(new URL(route.request().url()).pathname.slice(4));
    const [ct, hex] = cases.docs[k];
    route.fulfill({ status: 200, headers: { 'content-type': ct }, body: Buffer.from(hex, 'hex') });
  });
  for (let k = 0; k < cases.docs.length; k++) {
    await p.goto('http://encoding.test/doc' + k);
    out.docs.push(await p.evaluate(() => document.characterSet));
  }
  await b.close();
  console.log(JSON.stringify(out));
})();
"""


def labels_and_names():
    """Our labels, from the generated table."""
    import re
    s = open(os.path.join(ROOT, "web/src/encoding_labels.rt")).read()
    names = {int(k): v for k, v in re.findall(r'\s(\d+) => b"([^"]+)",', s)}
    labels = {}
    for line in s.splitlines():
        m = re.match(r'\s+(b".*) => Some\((\d+)\),', line)
        if m:
            for l in re.findall(r'b"([^"]+)"', m.group(1)):
                labels[l] = names[int(m.group(2))]
    return labels, sorted(set(labels.values()))


def run(binary, head, body):
    out = subprocess.run([binary], input=head + b"\n" + body, capture_output=True, check=True).stdout
    name, _, text = out.partition(b"\n")
    return name.decode(), text


def main():
    args = [a for a in sys.argv[1:] if a != "-v"]
    verbose = "-v" in sys.argv
    binary = args[0] if args else os.path.join(ROOT, "bazel-bin/encdump/encdump")
    rng = random.Random(1)
    labels, names = labels_and_names()
    decode = []
    for n in names:
        if n in MULTI or n == "replacement":
            continue
        decode.append((n, bytes(range(256)).hex()))
        for _ in range(20):
            decode.append((n, bytes(rng.randrange(256) for _ in range(rng.randrange(1, 40))).hex()))
    # UTF-16 edge cases: surrogate pairs, lone surrogates, odd lengths.
    for hexs in ["3dd800de", "00d8", "00dc41", "41", "0041", "00d800d8", "ffdbffdf41", "00d800", "d80000", "d800d8", "2a0000"]:
        decode.append(("UTF-16LE", hexs))
        decode.append(("UTF-16BE", hexs))
    docs = []
    meta = lambda l: f'<!doctype html><meta charset="{l}"><p>x'.encode().hex()
    for l in sorted(labels):
        docs.append(("text/html", meta(l)))
    for l in ["utf-16", "x-user-defined", "koi8-r", "nonsense", " Latin2 "]:
        docs.append(("text/html; charset=" + l.strip(), b"<p>\xe9".hex()))
    docs += [("text/html", "efbbbf3c703e78"), ("text/html", "feff003c0070003e"), ("text/html", "fffe3c0070003e00"),
             ("text/html", b"<p>\xe9".hex()),
             ("text/html; charset=iso-8859-2", "efbbbf3c703e78"),
             ("text/html", b'<meta http-equiv="Content-Type" content="text/html; charset=koi8-r"><p>'.hex())]
    tested_labels = sorted(labels) + [" \tUTF-8\n", "LATIN1", "x-mac-ukrainian", "nonsense", ""]
    with tempfile.TemporaryDirectory() as tmp:
        cases = os.path.join(tmp, "cases.json")
        json.dump({"labels": tested_labels, "decode": decode, "docs": docs}, open(cases, "w"))
        script = os.path.join(tmp, "chrome.js")
        open(script, "w").write(CHROME)
        env = dict(os.environ, NODE_PATH=subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip())
        want = json.loads(subprocess.run(["node", script, cases], capture_output=True, text=True, check=True, env=env).stdout)
    failures = []
    for l in tested_labels:
        got, _ = run(binary, l.encode(), b"")
        # TextDecoder names encodings in lowercase, and refuses `replacement` (§7.1).
        w = want["labels"][l]
        g = None if got in ("unknown", "replacement") else got.lower()
        if g != w:
            failures.append(f"label {l!r}: {got}, Chromium {w}")
    for (n, hexs), w in zip(decode, want["decoded"]):
        got_name, text = run(binary, n.encode(), bytes.fromhex(hexs))
        got = [ord(c) for c in text.decode("utf-8")]
        if got_name != n or got != w:
            failures.append(f"decode {n} {hexs[:40]}: {got[:12]}, Chromium {w and w[:12]}")
    for (ct, hexs), w in zip(docs, want["docs"]):
        got, _ = run(binary, b"sniff " + ct.encode(), bytes.fromhex(hexs))
        if got != w:
            failures.append(f"document {ct} {bytes.fromhex(hexs)[:50]!r}: {got}, Chromium {w}")
    # TextDecoder refuses `replacement`, so it is checked here: anything decodes as one U+FFFD.
    for body, w in [(b"", ""), (b"abc", "\ufffd"), (b"\xff\x00", "\ufffd")]:
        got_name, text = run(binary, b"csiso2022kr", body)
        if got_name != "replacement" or text.decode() != w:
            failures.append(f"replacement {body!r}: {text!r}")
    total = len(tested_labels) + len(decode) + len(docs) + 3
    for f in failures[: None if verbose else 20]:
        print("FAIL", f)
    print(f"encoding: {total - len(failures)}/{total} agree with Chromium "
          f"({len(tested_labels)} labels, {len(decode)} decodings, {len(docs)} documents)")
    sys.exit(1 if failures else 0)


main()
