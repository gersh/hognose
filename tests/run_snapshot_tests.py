#!/usr/bin/env python3
"""Tests the top 100 snapshots' archive (tools/top100_snapshots.py) and what is cleaned out of
them (tools/snapshot_clean.py).

    python3 tests/run_snapshot_tests.py [--archive]

- cleaning: made-up pages with each kind of thing a site writes for its visitor, in each spelling
  (attributes, JSON in an attribute, queries, scripts), are cleaned, and nothing the page shows
  or loads changes; the check finds each in the page as it was, and none after;
- packing: twice gives the same bytes, whatever the files' times and order; a page that can't be
  cleaned stops it;
- unpacking: only missing sites, each byte as packed; an archive with an unsafe path, a link, a
  file twice, a site not on the list or cut short is refused, and nothing is written.

--archive also reads the archive in the repository and checks its pages (a minute).
"""
import io, json, lzma, os, shutil, sys, tarfile, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import snapshot_clean as C
import top100_snapshots as S

# Made up, all of them. (Joined here so that no scanner takes them for real ones.)
IP = '.'.join(['93', '184', '216', '34'])
TOKEN = 'Zq9' + 'hT4vLm2RxW8pKd3'
UUID = '7c1d8e0a-55b4' + '-4e21-9f3c-0a1b2c3d4e5f'
JWT = 'eyJ' + 'hbGciOiJIUzI1NiJ9.eyJ' + 'jaXR5IjoiU29tZXdoZXJlIn0.' + 'a1b2c3d4e5f6g7h8'
HEX = UUID.replace('-', '')
VISIT = '-'.join(['123', '4567890', '1234567'])
REQUEST = '7ABCD1EFGH' + '2JKLM3NPQR'
KEY = 'AIza' + 'Sy' + 'A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q'[:33]

DIRTY = {   # what is in the page: what must be gone
    f'<div data-x="{{&quot;scrubbedIp&quot;:&quot;{IP}&quot;}}">': IP,
    f'<body data-client-ip="{IP}">': IP,
    f'<script>var a={{clientip:"{IP}",b:1}}</script>': IP,
    f'<script>x={{"remoteHost":"{IP}"}}</script>': IP,
    f'<a href="/x?ip={IP}&amp;y=1">': IP,
    '<i data-j="{&quot;geo_city&quot;:&quot;Someplace&quot;}">': 'Someplace',
    '<i data-j="{&quot;geo_zip&quot;:&quot;98765&quot;}">': '98765',
    '<i data-j="{&quot;geo_lat&quot;:&quot;12.3456&quot;}">': '12.3456',
    '<img src="/map?center=12.345678%2C-65.432109&amp;zoom=1">': '12.345678',
    f'<meta name="csrf-token" content="{TOKEN}">': TOKEN,
    f'<meta content="{TOKEN}" name="_csrf">': TOKEN,
    f'<input type="hidden" name="authenticity_token" value="{TOKEN}">': TOKEN,
    f'<input value="{TOKEN}" name="iflsig" type="hidden">': TOKEN,
    f'<link rel="preload" nonce="{TOKEN}==">': TOKEN,
    f'<p data-r="{{&quot;nonce&quot;:&quot;{TOKEN}&quot;}}">': TOKEN,
    f'<meta name="request-id" content="A1B2:33C4D5:{TOKEN}">': TOKEN,
    f'<div data-visitor-id="{UUID}">': UUID,
    f'<a href="/r?sessionId={UUID}">': UUID,
    f'<a href="/r?session_id%3D{UUID}">': UUID,
    f'<img src="/i.jpg?a=1&amp;sig={TOKEN}">': TOKEN,
    f'<img src="/i.jpg?a=1&amp;signature={TOKEN}">': TOKEN,
    f'<meta name="x" content="{JWT}">': JWT,
    f'<img src="https://maps.example/s?key={KEY}">': KEY,
    f"<b data-weather-api-token='{UUID.replace('-', '')}'>": UUID[:8],
    f'<div id="tsuid_{TOKEN}_1">': TOKEN,
    '<span class="geo-info" data-region_code="ZZ" data-city="SOMEPLACE">': 'SOMEPLACE',
    '<span data-zip="98765-98766">': '98765',
    '<span data-county="SOMECOUNTY">': 'SOMECOUNTY',
    '<span data-areacode="987">': '987',
    '<span data-region_code="ZZ">': 'ZZ',
    '<span data-timezone="ZST">': 'ZST',
    f'<span style="display:none">This is the Trace Id: {HEX}</span>': HEX,
    f'<i data-s="{{&quot;aid&quot;:&quot;{HEX}&quot;, &quot;b&quot;:1}}">': HEX,
    f'<i data-d="{{&quot;spt&quot;:&quot;us%7cRefA%3d{HEX}.RefC&quot;}}">': HEX,
    f'<input type="hidden" id="initial_request_id" name="initial_request_id" value="{TOKEN}">': TOKEN,
    f'<input type="hidden" name="amzn" value="{TOKEN}==" />': TOKEN,
    f"<img src='//logs.example/1/OP/SHOP:{VISIT}:{REQUEST}$data=id%3D{REQUEST}:0'>": REQUEST,
    f'<a href="/help/ref=footer/{VISIT}?ie=UTF8">': VISIT,
    f'<i data-acp-params="ts=1;rid={REQUEST};d1=9">': REQUEST,
    f'<i data-t="{{&quot;pf_rd_r&quot;:&quot;{REQUEST}&quot;}}">': REQUEST,
}
CLEAN = (   # what must stay as it is
    '<p>Signature: sha256-7597e1b2c3d4e5f60718293a4b5c6d7e</p>',
    '<path d="M1.5.75 0 001 98.12.34.56 2.88.77.66.55">',
    '<p>The resolver 1.1.1.1 and 8.8.8.8</p><b data-host="127.0.0.1">',
    '<i data-version="101.20.30.40">',
    '<style>.token-3f9a8b7c6d5e4f3a{color:red}</style>',
    '<style nonce="">@font-face{src:url(data:font/woff2;base64,AAAAeyJ1234567890abcdef=)}</style>',
    '<img alt="" src="data:image/png;base64,iVBORw0KGgosig=1234567890abcdef">',
    '<section data-region="main menu" data-time="12:30" data-area="sports">',
    '<p>Request number: see the letter of 2026-12-29</p><a href="/p/123-4567890">',
    '<meta name="viewport" content="width=device-width,initial-scale=1">',
    '<meta property="business:contact_data:street_address" content="555 W 18th St, New York 10011">',
    '<input name="q" value="sessions 2026">',
    '<a class="session-active" href="/visit/sessions-and-tokens">',
    '<img src="https://img.example/photo-1920x1080.jpg">',
)


class Cleaning(unittest.TestCase):
    def test_each_is_taken_out(self):
        for page, secret in DIRTY.items():
            with self.subTest(page=page[:30]):
                self.assertTrue(C.left(page), 'the check does not see it')
                out = C.clean(page)
                self.assertNotIn(secret, out)
                self.assertEqual(C.left(out), [])
                self.assertEqual(C.clean(out), out)
                self.assertEqual(len(out), len(page) if secret != IP else len(page) - len(IP) + len(C.ADDRESS))

    def test_the_rest_stays(self):
        for page in CLEAN:
            with self.subTest(page=page[:30]):
                self.assertEqual(C.clean(page), page)
                self.assertEqual(C.left(page), [])

    def test_the_report_gives_nothing_away(self):
        for page, secret in DIRTY.items():
            self.assertNotIn(secret, repr(C.left(page)))

    def test_a_new_spelling_is_seen(self):
        self.assertTrue(C.left(f'<div data-my-new-authenticity="{TOKEN}">'))
        self.assertTrue(C.left(f'<div data-somewhere="{IP}">'))


class Archive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.cache = os.path.join(self.tmp, 'cache')
        self.domains = S.sites()[:3]
        for k, d in enumerate(self.domains):
            os.makedirs(os.path.join(self.cache, d))
            self.write(d, 'page.html', f'<!doctype html><script>1</script><meta name="csrf" content="{TOKEN}{k}"><p>{k} é\n'.encode())
            self.write(d, 'images.json', json.dumps(['a.png'] * k).encode())
            for i in range(k):
                self.write(d, f'image{i}', bytes([k, i]) * 1000)
        self.out = os.path.join(self.tmp, 'a.tar.xz')

    def write(self, d, name, data):
        with open(os.path.join(self.cache, d, name), 'wb') as f:
            f.write(data)

    def pack(self, out=None):
        S.pack(out or self.out, self.cache, self.domains, 1)

    def test_there_and_back(self):
        self.pack()
        self.assertEqual(self.domains, S.sites()[:3])
        to = os.path.join(self.tmp, 'to')
        self.assertEqual(S.unpack(self.out, to), sorted(self.domains))
        for k, d in enumerate(self.domains):
            page = open(os.path.join(to, d, 'page.html'), encoding='utf-8').read()
            self.assertIn(f'{k} é', page)
            self.assertNotIn('script', page)
            self.assertNotIn(TOKEN, page)
            self.assertNotIn(TOKEN, open(os.path.join(self.cache, d, 'page.html')).read(), 'the cache is cleaned too')
            for i in range(k):
                self.assertEqual(open(os.path.join(to, d, f'image{i}'), 'rb').read(), bytes([k, i]) * 1000)
        self.assertEqual(sorted(os.listdir(to)), sorted(self.domains))
        # What is there is left alone, and a site whose fetch had failed is filled in.
        open(os.path.join(to, self.domains[0], 'page.html'), 'w').write('mine')
        shutil.rmtree(os.path.join(to, self.domains[1]))
        os.makedirs(os.path.join(to, self.domains[1]))
        open(os.path.join(to, self.domains[1], 'failed.txt'), 'w').write('no')
        self.assertEqual(S.unpack(self.out, to), [self.domains[1]])
        self.assertEqual(open(os.path.join(to, self.domains[0], 'page.html')).read(), 'mine')
        self.assertFalse(os.path.exists(os.path.join(to, self.domains[1], 'failed.txt')))

    def test_same_bytes(self):
        self.pack()
        for d in self.domains:
            for n in os.listdir(os.path.join(self.cache, d)):
                os.utime(os.path.join(self.cache, d, n), (1, 1))
        self.domains.reverse()
        again = os.path.join(self.tmp, 'b.tar.xz')
        self.pack(again)
        self.assertEqual(open(self.out, 'rb').read(), open(again, 'rb').read())

    def test_packs_nothing_if_something_is_left(self):
        self.write(self.domains[1], 'page.html', f'<div data-my-new-authenticity="{TOKEN}">'.encode())
        with self.assertRaises(S.Refused) as e:
            self.pack()
        self.assertNotIn(TOKEN, str(e.exception))
        self.assertFalse(os.path.exists(self.out))

    def test_too_large(self):
        was, S.MAX_ARCHIVE = S.MAX_ARCHIVE, 100
        self.addCleanup(setattr, S, 'MAX_ARCHIVE', was)
        self.assertRaises(S.Refused, self.pack)
        self.assertFalse(os.path.exists(self.out))

    def bad(self, *entries, cut=None):
        """An archive with a good site first and then `entries`."""
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode='w') as t:
            for name, kind in ((f'{self.domains[0]}/page.html', tarfile.REGTYPE),) + entries:
                e = tarfile.TarInfo(name)
                e.type = kind
                if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
                    e.linkname = '/etc/passwd'
                    t.addfile(e)
                else:
                    e.size = 2 if kind == tarfile.REGTYPE else 0
                    t.addfile(e, io.BytesIO(b'hi'))
        data = lzma.compress(raw.getvalue())
        open(self.out, 'wb').write(data[:cut])

    def test_refused(self):
        d = self.domains[1]
        for entries, cut in (
            (((f'../{d}/page.html', tarfile.REGTYPE),), None),
            ((('../../x', tarfile.REGTYPE),), None),
            (((f'{d}/../../x', tarfile.REGTYPE),), None),
            (((f'/{d}/page.html', tarfile.REGTYPE),), None),
            (((f'{d}/page.html', tarfile.SYMTYPE),), None),
            (((f'{d}/page.html', tarfile.LNKTYPE),), None),
            (((f'{d}', tarfile.DIRTYPE),), None),
            (((f'{d}/page.html', tarfile.FIFOTYPE),), None),
            (((f'{d}/other.py', tarfile.REGTYPE),), None),
            (((f'{d}/page.html\n', tarfile.REGTYPE),), None),
            ((('not-on-the-list.example/page.html', tarfile.REGTYPE),), None),
            (((f'{self.domains[0]}/page.html', tarfile.REGTYPE),), None),
            (((f'{d}/image0', tarfile.REGTYPE),), None),
            ((), -40),
        ):
            with self.subTest(entries=entries, cut=cut):
                self.bad(*entries, cut=cut)
                to = os.path.join(self.tmp, 'to')
                self.assertRaises(S.Refused, S.unpack, self.out, to)
                self.assertEqual(os.listdir(to), [])
                self.assertEqual(sorted(os.listdir(self.tmp)), ['a.tar.xz', 'cache', 'to'])

    def test_too_much(self):
        was, S.MAX_UNPACKED = S.MAX_UNPACKED, 3
        self.addCleanup(setattr, S, 'MAX_UNPACKED', was)
        self.bad((f'{self.domains[1]}/page.html', tarfile.REGTYPE))
        self.assertRaises(S.Refused, S.unpack, self.out, os.path.join(self.tmp, 'to'))


class InTheRepository(unittest.TestCase):
    @unittest.skipUnless('--archive' in sys.argv, 'only with --archive')
    def test_archive(self):
        self.assertEqual(S.check(S.ARCHIVE)[0], len(S.sites()))
        self.assertLess(os.path.getsize(S.ARCHIVE), S.MAX_ARCHIVE)


if __name__ == '__main__':
    unittest.main(warnings='ignore', argv=[a for a in sys.argv if a != '--archive'])
