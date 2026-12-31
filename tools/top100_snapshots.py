#!/usr/bin/env python3
"""The top 100 sites' snapshots, in one archive kept in the repository.

    python3 tools/top100_snapshots.py pack [--out FILE] [--jobs N]
    python3 tools/top100_snapshots.py unpack [-k DOMAIN] [--archive FILE] [--to FOLDER]
    python3 tools/top100_snapshots.py check [--archive FILE]

tools/top100.py takes the snapshots into tests/sites/cache/top100/, which is not in git: a page
as served and its images, for each site. `pack` writes those of the sites in tests/top100.json
to tests/sites/top100.tar.xz, three kinds of file for each:

    DOMAIN/page.html     the page as the tools lay it out (pagecheck.prepare: scripts out)
    DOMAIN/images.json   the names the page has for its images, in order
    DOMAIN/image0 ...    the images

First it cleans every page in the cache, of these sites and of any other there, of what its site
wrote for the visitor who fetched it (tools/snapshot_clean.py: the machine's IP address, the place
guessed from it, tokens, keys). It then checks each page it is to pack, and packs nothing if
anything of the kind is left. The archive depends on the snapshots alone: no times, owners or
order of the disk are in it, so packing again gives the same bytes. It says how large it is, and
fails above MAX_ARCHIVE.

`unpack` puts back the sites that the cache doesn't have; it never changes one that is there. The
archive is read as if a stranger had made it: only the names above are taken, only plain files, of
the sites in tests/top100.json, and up to MAX_UNPACKED bytes; anything else and nothing at all is
written. tools/top100.py, tools/top100_actions.py and tools/light.py unpack by themselves.

`check` reads the whole archive so, and looks for what cleaning should have taken out.
tests/run_snapshot_tests.py tests all of it.
"""
import argparse, concurrent.futures, io, json, lzma, os, re, shutil, sys, tarfile, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import snapshot_clean

LIST = os.path.join(ROOT, 'tests/top100.json')
CACHE = os.path.join(ROOT, 'tests/sites/cache/top100')
ARCHIVE = os.path.join(ROOT, 'tests/sites/top100.tar.xz')
MAX_ARCHIVE = 60 * 10**6
MAX_UNPACKED = 400 * 10**6
NAME = re.compile(r'([a-z0-9]+(?:[.-][a-z0-9]+)*)/(page\.html|images\.json|image(?:0|[1-9]\d{0,3}))')


class Refused(Exception):
    """What was asked for can't be done, and why."""


def sites():
    return [s['domain'] for s in json.load(open(LIST))]


# ---- Packing ----

def read(path):
    return open(path, encoding='utf-8').read()


def clean_page(path):
    """Cleans the page in the cache, in place. Whether it changed."""
    html = read(path)
    better = snapshot_clean.clean(html)
    if better == html:
        return False
    fresh = path + '.new'
    with open(fresh, 'w', encoding='utf-8') as f:
        f.write(better)
    os.replace(fresh, path)
    return True


def site_files(folder):
    """The site's files as they are packed, [(name, bytes)], and what is left in its page that
    shouldn't be."""
    import pagecheck
    html = snapshot_clean.clean(pagecheck.prepare(read(os.path.join(folder, 'page.html')), False, False))
    if pagecheck.prepare(html, False, False) != html:
        raise Refused(f'{folder}: the page as prepared would be prepared again to something else')
    srcs = json.load(open(os.path.join(folder, 'images.json')))
    files = [('page.html', html.encode()), ('images.json', json.dumps(srcs).encode())]
    for k in range(len(srcs)):
        files.append((f'image{k}', open(os.path.join(folder, f'image{k}'), 'rb').read()))
    return files, snapshot_clean.left(html)


def write_archive(out, packed):
    """`packed`, [(domain, files)], as an archive whose bytes depend on nothing else."""
    fresh = out + '.new'
    with lzma.open(fresh, 'wb', format=lzma.FORMAT_XZ, check=lzma.CHECK_SHA256, preset=9 | lzma.PRESET_EXTREME) as z:
        with tarfile.open(fileobj=z, mode='w', format=tarfile.USTAR_FORMAT) as t:
            for domain, files in packed:
                for name, data in files:
                    entry = tarfile.TarInfo(f'{domain}/{name}')   # time 0, owner 0, mode 644
                    entry.size = len(data)
                    t.addfile(entry, io.BytesIO(data))
    size = os.path.getsize(fresh)
    if size > MAX_ARCHIVE:
        os.remove(fresh)
        raise Refused(f'the archive would be {size / 1e6:.1f} MB, over {MAX_ARCHIVE / 1e6:.0f} MB')
    os.replace(fresh, out)
    return size


def pack(out, cache=CACHE, domains=None, jobs=4):
    domains = sorted(sites() if domains is None else domains)
    missing = [d for d in domains if not os.path.exists(os.path.join(cache, d, 'page.html'))]
    if missing:
        raise Refused(f'no snapshot of {", ".join(missing)}')
    pages = [p for d in sorted(os.listdir(cache)) if os.path.isfile(p := os.path.join(cache, d, 'page.html'))]
    with concurrent.futures.ProcessPoolExecutor(jobs) as pool:
        changed = sum(pool.map(clean_page, pages))
        print(f'cleaned {changed} of the {len(pages)} pages in the cache')
        read_in = list(pool.map(site_files, [os.path.join(cache, d) for d in domains]))
    bad = [f'{d}: {kind} {name!r} at character {at}' for d, (_, found) in zip(domains, read_in) for kind, name, at in found]
    if bad:
        raise Refused('left in the pages, so nothing is packed:\n  ' + '\n  '.join(bad))
    size = write_archive(out, [(d, files) for d, (files, _) in zip(domains, read_in)])
    whole = sum(len(data) for files, _ in read_in for _, data in files)
    count = sum(len(files) for files, _ in read_in)
    print(f'packed {len(domains)} sites, {count} files, {whole / 1e6:.1f} MB, into {size / 1e6:.1f} MB: {out}')


# ---- Unpacking ----

def entries(archive, known):
    """The archive's files, (domain, name, bytes), each checked before it is given."""
    total, seen = 0, set()
    try:
        with lzma.open(archive) as z, tarfile.open(fileobj=z, mode='r|') as t:
            for e in t:
                m = NAME.fullmatch(e.name)
                if m is None or m.group(1) not in known:
                    raise Refused(f'{archive}: {e.name!r} is no file of a snapshot')
                if not e.isreg() or e.sparse is not None:
                    raise Refused(f'{archive}: {e.name!r} is not a plain file')
                if e.name in seen:
                    raise Refused(f'{archive}: {e.name!r} is there twice')
                seen.add(e.name)
                total += e.size
                if total > MAX_UNPACKED:
                    raise Refused(f'{archive}: more than {MAX_UNPACKED / 1e6:.0f} MB in it')
                yield m.group(1), m.group(2), t.extractfile(e).read()
    except (tarfile.TarError, lzma.LZMAError, EOFError) as e:
        raise Refused(f'{archive}: damaged ({e})')


def unpack(archive=ARCHIVE, cache=CACHE, only=None):
    """Puts the sites that `cache` lacks (those of `only`, if given) there; which they were. A site
    appears whole or not at all, and none does if anything in the archive is refused."""
    known = set(sites())
    wanted = {d for d in (known if only is None else known & set(only))
              if not os.path.exists(os.path.join(cache, d, 'page.html'))}
    if not wanted or not os.path.exists(archive):
        return []
    os.makedirs(cache, exist_ok=True)
    new = tempfile.mkdtemp(prefix='unpacking-', dir=cache)
    try:
        for domain, name, data in entries(archive, known):
            if domain in wanted:
                os.makedirs(os.path.join(new, domain), exist_ok=True)
                with open(os.path.join(new, domain, name), 'wb') as f:
                    f.write(data)
        done = []
        for domain in sorted(os.listdir(new)):
            if not os.path.exists(os.path.join(new, domain, 'page.html')):
                raise Refused(f'{archive}: {domain} has no page')
        for domain in sorted(os.listdir(new)):
            there = os.path.join(cache, domain)
            if os.path.isdir(there) and not os.path.exists(os.path.join(there, 'page.html')):
                shutil.rmtree(there)   # What a failed fetch left (failed.txt).
            try:
                os.rename(os.path.join(new, domain), there)
                done.append(domain)
            except OSError:
                if not os.path.exists(os.path.join(there, 'page.html')):   # else another run was first
                    raise
        return done
    finally:
        shutil.rmtree(new)


def check(archive):
    """How many sites and files the archive has; Refused if a page holds what it shouldn't."""
    known, count, bad = set(sites()), {}, []
    for domain, name, data in entries(archive, known):
        count[domain] = count.get(domain, 0) + 1
        if name == 'page.html':
            bad += [f'{domain}: {kind} {what!r} at character {at}' for kind, what, at in snapshot_clean.left(data.decode())]
    if bad:
        raise Refused('left in the pages:\n  ' + '\n  '.join(bad))
    if set(count) != known:
        raise Refused(f'not in the archive: {", ".join(sorted(known - set(count)))}')
    return len(count), sum(count.values())


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    todo = ap.add_subparsers(dest='todo', required=True)
    p = todo.add_parser('pack')
    p.add_argument('--out', default=ARCHIVE)
    p.add_argument('--jobs', type=int, default=4)
    p = todo.add_parser('unpack')
    p.add_argument('-k', help='only the sites whose names have this in them')
    p.add_argument('--archive', default=ARCHIVE)
    p.add_argument('--to', default=CACHE)
    p = todo.add_parser('check')
    p.add_argument('--archive', default=ARCHIVE)
    a = ap.parse_args()
    try:
        if a.todo == 'pack':
            pack(a.out, jobs=a.jobs)
        elif a.todo == 'unpack':
            if not os.path.exists(a.archive):
                raise Refused(f'there is no {a.archive}')
            done = unpack(a.archive, a.to, [d for d in sites() if a.k is None or a.k in d])
            print(f'unpacked {len(done)} sites' + (': ' + ' '.join(done) if done else ', as none was missing'))
        else:
            n, files = check(a.archive)
            print(f'{n} sites, {files} files, {os.path.getsize(a.archive) / 1e6:.1f} MB; nothing of a visit left in a page')
    except Refused as e:
        sys.exit(str(e))


if __name__ == '__main__':
    main()
