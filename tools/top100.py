#!/usr/bin/env python3
"""Moz's top 100 sites, from snapshots: how close hognose comes to Chromium on each.

    python3 tools/top100.py [--refresh] [--chromium] [-k DOMAIN] [--report FILE] [--actions FILE]

The sites are tests/top100.json: the first 100 root domains of Moz's Top 500 whose page can be
had. tests/top100_left_out.json has those passed over (they refuse automated browsers, or don't
answer), and the report names them. Each site is fetched
once from https://DOMAIN/ as tests/run_site_tests.py does it (the page as served, its style
sheets put inline, its images fetched, scripts out, every font DejaVu Sans, the pseudo-elements' too) and kept in
tests/sites/cache/top100/ (not in git), and from there in tests/sites/top100.tar.xz, which is
(tools/top100_snapshots.py): a site that the cache lacks is unpacked from it. --chromium asks again for those that failed, through
Playwright's Chromium, which some sites answer where they refuse a script; it says it is an
automated browser, and a site that refuses it stays without a snapshot. Each snapshot is laid out by `boxdump` and by Chromium
(Playwright's) at 1280 x 800, and scored:

- boxes: the share of laid-out elements whose border box is within 1 px of Chromium's (0 if
  the two trees differ). As in tests/run_box_tests.py, an element with no box here matches one
  whose box in Chromium is empty (0 x 0), as an empty inline element's is;
- pixels: the share of the first screen's pixels whose colour is within PIXEL (of 255, in each
  channel) of Chromium's.

A site passes at 95% of boxes and 97% of pixels. The report (TOP100.md by default) has every
site's scores, and says which snapshots could not be taken. Its last column says whether the
site's main action and its scrolling work, from the results of tools/top100_actions.py (--actions;
TOP100_ACTIONS.json by default): blank for a site that isn't in them, or without the file.
"""
import argparse, json, os, shutil, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import run_box_tests as T
import pagecheck
import top100_snapshots

LIST = os.path.join(ROOT, 'tests/top100.json')
LEFT_OUT = os.path.join(ROOT, 'tests/top100_left_out.json')
CACHE = os.path.join(ROOT, 'tests/sites/cache/top100')
W, H = 1280, 800
PIXEL = 16
BOXES_NEEDED, PIXELS_NEEDED = 0.95, 0.97


# Addresses of the list with no page of their own (they serve other pages' files, or old short
# links): what a visitor sees there is the owner's error page, so that is their snapshot.
NO_HOME_PAGE = {'googleusercontent.com', 'gstatic.com', 'goo.gl'}


def snapshot(domain, refresh, chromium=False):
    """(html, images) for the site, or None with why if it couldn't be fetched. With `chromium`,
    a site that failed before is asked for again through Chromium."""
    folder = os.path.join(CACHE, domain)
    page = os.path.join(folder, 'page.html')
    failed = os.path.join(folder, 'failed.txt')
    if refresh and os.path.isdir(folder):
        shutil.rmtree(folder)
    if chromium and os.path.exists(failed):
        os.remove(failed)
    elif os.path.exists(failed):
        return None, open(failed).read()
    if not os.path.exists(page):
        os.makedirs(folder, exist_ok=True)
        browser = pagecheck.Chromium() if chromium else None
        try:
            html, _, images = pagecheck.load(f'https://{domain}/', browser.fetch if browser else pagecheck.fetch)
            if browser and browser.status >= 400 and domain not in NO_HOME_PAGE:
                raise OSError(f'refuses Chromium too: HTTP {browser.status}')
        except Exception as e:
            open(failed, 'w').write(f'{type(e).__name__}: {e}'[:300])
            return None, open(failed).read()
        finally:
            if browser:
                browser.close()
        open(page, 'w', encoding='utf-8').write(html)
        json.dump([src for src, _ in images], open(os.path.join(folder, 'images.json'), 'w'))
        for k, (src, data) in enumerate(images):
            open(os.path.join(folder, f'image{k}'), 'wb').write(data)
    html = pagecheck.prepare(open(page, encoding='utf-8').read(), False, False)
    srcs = json.load(open(os.path.join(folder, 'images.json')))
    images = [(src, open(os.path.join(folder, f'image{k}'), 'rb').read()) for k, src in enumerate(srcs)]
    return (html, images), None


def pixels(a, b):
    """The share of pixels of the first screen within PIXEL in each channel."""
    from PIL import Image, ImageChops
    w, h = min(a.width, b.width, W), min(a.height, b.height, H)
    if w == 0 or h == 0:
        return 0.0
    d = ImageChops.difference(a.crop((0, 0, w, h)), b.crop((0, 0, w, h)))
    r, g, bl = d.split()
    ok = [max(x, y, z) <= PIXEL for x, y, z in zip(r.getdata(), g.getdata(), bl.getdata())]
    return sum(ok) / len(ok)


def ready(key=None):
    """Unpacks the snapshots the cache lacks from the archive in the repository: those of the sites
    whose names have `key` in them, if given."""
    done = top100_snapshots.unpack(top100_snapshots.ARCHIVE, CACHE,
                                   [s['domain'] for s in json.load(open(LIST)) if not key or key in s['domain']])
    if done:
        print(f'unpacked the snapshots of {len(done)} sites', flush=True)


def scores(html, images):
    """(boxes, pixels, elements, seconds) of our layout and paint against Chromium's."""
    from PIL import Image
    t = time.time()
    ours = T.ours(html, W, H, images, with_parents=True)
    tmp = tempfile.mkdtemp()
    try:
        r = subprocess.run([T.BOXDUMP], input=T.boxdump_input(html, f'paint {W} {H} 0', images),
                           capture_output=True, timeout=600)
        took = time.time() - t
        if ours is None or r.returncode != 0:
            return 0.0, 0.0, 0, took
        _, rects, _ = ours
        shot = os.path.join(tmp, 'chromium.png')
        theirs = T.chromium([('page', html, W, H, images, shot)])[0]['rects']
        laid = good = 0
        for (tag, rr), c in zip(rects, theirs):
            cb = c[1:] if c[1] is not None else None
            # As tests/run_box_tests.py counts it: no box here and none, or an empty one, there.
            if rr is None and (cb is None or (cb[2] == 0 and cb[3] == 0)):
                if cb is not None:
                    laid += 1
                    good += 1
                continue
            laid += 1
            if (rr is None) == (cb is None) and (rr is None or all(abs(x - y) <= 1 for x, y in zip(rr, cb))):
                good += 1
        boxes = good / laid if laid and len(rects) == len(theirs) else 0.0
        ppm = os.path.join(tmp, 'ours.ppm')
        open(ppm, 'wb').write(r.stdout)
        a = Image.open(ppm).convert('RGB')
        b = Image.open(shot).convert('RGB')
        return boxes, pixels(a, b), laid, took
    finally:
        shutil.rmtree(tmp)


def action(r):
    """The report's cell for a site's entry in tools/top100_actions.py's results."""
    if r is None:
        return ''
    said = {'pass': f"{r['kind']} works", 'FAIL': f"{r['kind']} fails", 'none': 'none without scripts'}[r['action']]
    return said + ('' if r['scroll'] == 'pass' else '; scrolling fails')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--refresh', action='store_true')
    ap.add_argument('--chromium', action='store_true', help='ask for the sites with no snapshot again, through Chromium')
    ap.add_argument('-k')
    ap.add_argument('--report', default=os.path.join(ROOT, 'TOP100.md'))
    ap.add_argument('--actions', default=os.path.join(ROOT, 'TOP100_ACTIONS.json'))
    a = ap.parse_args()
    if not a.refresh:
        ready(a.k)
    actions = json.load(open(a.actions)) if os.path.exists(a.actions) else {}
    rows = []
    for site in json.load(open(LIST)):
        d = site['domain']
        if a.k and a.k not in d:
            continue
        snap, why = snapshot(d, a.refresh, a.chromium)
        if snap is None:
            rows.append((site['rank'], d, None, None, 0, 0.0, why))
            print(f"{site['rank']:3} {d:28} no snapshot: {why[:60]}", flush=True)
            continue
        try:
            b, p, n, took = scores(*snap)
            note = 'the address has no page: this is its error page' if d in NO_HOME_PAGE else ''
        except Exception as e:
            b, p, n, took, note = 0.0, 0.0, 0, 0.0, f'{type(e).__name__}: {e}'[:120]
        rows.append((site['rank'], d, b, p, n, took, note))
        ok = b >= BOXES_NEEDED and p >= PIXELS_NEEDED
        print(f"{site['rank']:3} {d:28} boxes {b:6.1%}  pixels {p:6.1%}  {n:5} elements  {took:5.1f}s  {'pass' if ok else 'FAIL'} {note}", flush=True)
    passed = sum(1 for r in rows if r[2] is not None and r[2] >= BOXES_NEEDED and r[3] >= PIXELS_NEEDED)
    with open(a.report, 'w') as f:
        f.write('# Moz top 100: hognose against Chromium\n\n')
        f.write(f'From snapshots (`tools/top100.py`): each site\'s page as served, scripts out, at {W} x {H}. '
                f'Boxes: elements whose border box is within 1 px of Chromium\'s. Pixels: the first screen\'s '
                f'pixels within {PIXEL}/255 of Chromium\'s in each channel. A site passes at '
                f'{BOXES_NEEDED:.0%} of boxes and {PIXELS_NEEDED:.0%} of pixels.\n\n')
        f.write(f'**{passed} of {len(rows)} pass.**')
        done = [r for d, r in actions.items() if any(d == row[1] for row in rows)]
        if done:
            asked = [r for r in done if r['kind'] != 'none']
            f.write(f" In the running window (`tools/top100_actions.py`), the main action works on "
                    f"{sum(r['action'] == 'pass' for r in asked)} of the {len(asked)} sites that have one without their "
                    f"scripts ({len(done) - len(asked)} have none: Chromium can't do it on the snapshot either), and "
                    f"{sum(r['scroll'] == 'pass' for r in done)} of {len(done)} pages scroll as in Chromium.")
        f.write('\n\n')
        f.write('| Rank | Site | Boxes | Pixels | Elements | Layout and paint | Pass | Note | Main action |\n|---|---|---|---|---|---|---|---|---|\n')
        for rank, d, b, p, n, took, note in rows:
            if b is None:
                f.write(f'| {rank} | {d} | | | | | no | no snapshot: {note} | |\n')
            else:
                ok = b >= BOXES_NEEDED and p >= PIXELS_NEEDED
                f.write(f'| {rank} | {d} | {b:.1%} | {p:.1%} | {n} | {took:.1f} s | {"yes" if ok else "no"} | {note} | {action(actions.get(d))} |\n')
        f.write('\n## Sites passed over\n\nThe next ones on the list stand in for these, whose page could not be had:\n\n'
                '| Rank | Site | Why |\n|---|---|---|\n')
        for s in json.load(open(LEFT_OUT)):
            f.write(f"| {s['rank']} | {s['domain']} | {s['why']} |\n")
    print(f'{passed} of {len(rows)} pass; report in {a.report}')


if __name__ == '__main__':
    main()
