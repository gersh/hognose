#!/usr/bin/env python3
"""How light hognose's window is: memory, processor, time to load, and whether it always answers.

    python3 tools/light.py [-k NAME] [--set sites,scripted,worst] [--report FILE] [--results FILE]
        [--bin DIR] [--limit SECONDS] [--cap MB]

The goal it checks: no page uses more than 1 GB of memory or keeps a CPU core busy once it has
loaded; a tab that runs away is stopped without the browser hanging; each of the top 100 sites
loads in under 5 s. The pages are

- sites: the snapshots of Moz's top 100 (tools/top100.py takes them; none is taken here). They
  have no scripts, which a real load has: their numbers are a floor;
- scripted: pages with scripts, from this repository (tools/light_pages.py);
- worst: pages made to take all they can (also there): endless scripts and timers, memory that only
  grows, huge documents, canvases, images and responses, and style sheets that blow up.

Each is opened in the `gui` binary, over VNC at 1280 x 836, by typing its address in the bar, with
scripts on for all but the sites, and served by a server here, in a network namespace with no way
out (both from tools/top100_actions.py). For each page it records

- peak and settled memory: the process's resident set, its high-water mark (VmHWM, reset before
  Enter is pressed) and what it is 10 s after the load. The browser with no page has some too: the
  report says how much;
- picture: the time from Enter to the last change of the page's part of the window as it loads;
- loaded: the time from Enter until the loading strip is gone;
- cpu: the processor time the process takes in the 10 s after loading, as a share of one core. A
  viewer is connected and asks for each change, as real ones do;
- answers: while it runs (a second after Enter if it is still loading then, in a window of its own,
  and after the 10 s), how long until a letter typed in the address bar shows, and until Ctrl+T
  shows another tab;
- again, for a page opened in many tabs (each after the one before has loaded; its peak is that of
  them all): the time until the first of them is shown and loaded, if its page had been let go;
- stopped, for a page that runs away: how long after Enter the process takes under BUSY of a core
  again, all by itself.

A page passes a part of the goal if its peak is at most 1 GB (10^9 bytes); its cpu is under BUSY; a
runaway page is stopped within --limit seconds; it loads, picture and all, in 5 s (sites and scripted
pages); and each answer takes at most 1 s. It is killed when it holds more than --cap MB, and fails.
One page is measured at a time, so other work on the machine shows: the report has the load average.
"""
import argparse, json, os, re, shutil, sys, tempfile, threading, time, urllib.parse, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import light_pages
import rfb
import snapshot
import top100
import top100_actions as act
from top100_actions import BAR, H, STRIP, W

MEMORY = 10 ** 9      # bytes
BUSY = 0.25           # of a core
LOAD = 5.0            # seconds
ANSWER = 1.0          # seconds
IDLE = 10.0           # seconds the processor is watched for
QUIET = 0.5           # seconds without the loading strip that make a page loaded
GIVE_UP = 15.0        # seconds an answer is waited for
PARTS = ('memory', 'cpu', 'stopped', 'load', 'answers')
TAB_ROW = 0xeceef1    # the tab strip's colour behind the tab not shown
CONTROL, ENTER = 0xffe3, 0xff0d
TICK = os.sysconf('SC_CLK_TCK')


class Web(act.Web):
    """The server, for a page with scripts: its files, and no policy against them."""
    HEADERS = ''

    def __init__(self, page, certificates):
        super().__init__('light.test', '', [], certificates)
        self.page = page

    def answer(self, method, url, body):
        self.seen = True
        found = self.page.get(urllib.parse.unquote(urllib.parse.urlsplit(url).path))
        if found is None:
            return '404 Not Found', 'text/plain', b''
        return '200 OK', found[1], found[0]


class Window(act.Window):
    """A gui, watched: a thread of its own reads every frame the gui sends and asks for the next,
    and another samples the memory and stops the gui at `cap` bytes."""
    def __init__(self, gui, web, roots, cap):
        self.cap, self.killed, self.ended, self.changes, self.strips, self.cleared = cap, False, None, [], [], None
        super().__init__(gui, web, None, roots)
        self.lock = threading.Lock()
        self.crc = zlib.crc32(self.c.fb[BAR:])
        self.frames = 0
        self.c.request(True)
        threading.Thread(target=self.read, daemon=True).start()
        threading.Thread(target=self.guard, daemon=True).start()

    def read(self):
        """Keeps when the page's part of the window changed (`changes`), and when a frame with the
        loading strip in it came (`strips`), and the first without it since (`cleared`)."""
        try:
            while True:
                if self.c.message()[0] != 'update':
                    continue
                now = time.time()
                crc = zlib.crc32(self.c.fb[BAR:])
                with self.lock:
                    self.frames += 1
                    if crc != self.crc:
                        self.crc = crc
                        self.changes.append(now)
                    if self.loading():
                        self.strips.append(now)
                        self.cleared = None
                    elif self.cleared is None:
                        self.cleared = now
                self.c.request(True)
        except (EOFError, OSError, ValueError) as e:
            self.ended = f'{type(e).__name__}: {e}'

    def guard(self):
        while self.p.poll() is None:
            if self.memory() > self.cap:
                self.killed = True
                self.p.kill()
                return
            time.sleep(0.05)

    def alive(self):
        return self.p.poll() is None and self.ended is None

    def status(self, key):
        try:
            for l in open(f'/proc/{self.p.pid}/status'):
                if l.startswith(key + ':'):
                    return int(l.split()[1]) * 1024
        except OSError:
            pass
        return 0

    def memory(self):
        return self.status('VmRSS')

    def peak(self):
        return self.status('VmHWM')

    def cpu(self):
        """Processor seconds taken so far, all threads'."""
        try:
            f = open(f'/proc/{self.p.pid}/stat').read().rsplit(')', 1)[1].split()
            return (int(f[11]) + int(f[12])) / TICK
        except OSError:
            return 0.0

    def go(self, url):
        """Types `url` in the address bar; gives when Enter was sent."""
        self.command('l')
        for ch in url:
            self.c.tap(ord(ch))
        time.sleep(0.5)
        open(f'/proc/{self.p.pid}/clear_refs', 'w').write('5')
        t = time.time()
        self.c.tap(ENTER)
        return t

    def command(self, letter):
        self.c.key(CONTROL, True)
        self.c.tap(ord(letter))
        self.c.key(CONTROL, False)

    def loaded(self, start, limit):
        """Waits for the load to end; the time of the first frame without the strip, or None. (No
        frame at all comes while the window lays the page out: that isn't the end.)"""
        while self.alive() and time.time() < start + limit:
            now = time.time()
            with self.lock:
                strips, cleared = len(self.strips) > 0, self.cleared
            if self.web.busy == 0 and getattr(self.web, 'seen', True):
                since = cleared if strips else start + 1.0
                if since is not None and now - since > QUIET:
                    return since
            time.sleep(0.02)
        return None

    def answer(self, do, shown):
        """Seconds until what `do` asks for is `shown`, or None after GIVE_UP."""
        t = time.time()
        try:
            do()
        except OSError:
            return None
        while time.time() < t + GIVE_UP and self.alive():
            if shown():
                return round(time.time() - t, 2)
            time.sleep(0.01)
        return None

    def address(self):
        """How long a letter typed in the address bar takes to show."""
        before = self.c.fb[:BAR - 4].copy()
        def do():
            self.command('l')
            self.c.tap(ord('z'))
        return self.answer(do, lambda: (self.c.fb[:BAR - 4] != before).any())

    def tab(self):
        """How long another tab takes to show."""
        before = self.c.fb[BAR + 4:BAR + 24].copy()
        def shown():
            row = self.c.fb[BAR + 4:BAR + 24]
            return (row == TAB_ROW).mean() > 0.05 and (row != before).any()
        return self.answer(lambda: self.command('t'), shown)


def others(w, url, n, limit):
    """Opens `url` in `n` tabs, each once the one before has loaded, and one more, empty: the most
    memory the process had meanwhile."""
    most = 0
    for _ in range(n):
        start = w.go(url)
        if w.loaded(start, limit) is None:
            raise RuntimeError('a tab did not load')
        most = max(most, w.peak())
        w.command('t')
        time.sleep(0.3)
        with w.lock:
            w.strips, w.cleared = [], None
    return most


def answers(w):
    a = w.address()
    return [a, None if a is None else w.tab()]


def measure(gui, make_web, url, roots, cap, limit, runaway, tabs=1):
    """What one page does, as a row of the results."""
    row = {}
    web = make_web()
    w = Window(gui, web, roots, cap)
    try:
        row['before_mb'] = round(w.memory() / 1e6)
        most = others(w, url, tabs - 1, limit)
        with w.lock:
            w.changes = []
        cpu, start = w.cpu(), w.go(url)
        end = w.loaded(start, limit)
        row['loaded'] = None if end is None else round(end - start, 2)
        row['load_cpu'] = round(w.cpu() - cpu, 2)
        with w.lock:
            changes = [c for c in w.changes if c <= (end or time.time()) + 0.1]
        row['picture'] = round(changes[-1] - start, 2) if changes else None
        cpu, t = w.cpu(), time.time()
        while w.alive() and time.time() < t + IDLE:
            time.sleep(0.05)
        row['cpu'] = round((w.cpu() - cpu) / (time.time() - t), 3) if w.alive() else None
        row['settled_mb'], row['peak_mb'] = round(w.memory() / 1e6), round(max(most, w.peak()) / 1e6)
        if runaway:
            # Stopped: a second with little work in it, and the next two the same.
            calm, row['stopped'] = 0, None
            while w.alive() and time.time() < start + limit + IDLE:
                cpu, t = w.cpu(), time.time()
                time.sleep(1)
                calm = calm + 1 if (w.cpu() - cpu) / (time.time() - t) < BUSY else 0
                if calm == 3:
                    row['stopped'] = round(time.time() - 3 - start, 1)
                    break
            row['peak_mb'] = max(row['peak_mb'], round(w.peak() / 1e6))
        row['answers_after'] = answers(w)
        if tabs > 1:
            # The first of them, whose page may have to load again.
            with w.lock:
                w.strips, w.cleared = [], None
            start = time.time()
            w.command('1')
            end = w.loaded(start, limit)
            row['again'] = None if end is None else round(end - start, 2)
            row['peak_mb'] = max(row['peak_mb'], round(w.peak() / 1e6))
        if w.killed:
            row['peak_mb'] = round(cap / 1e6)
            row['error'] = f'killed at {cap / 1e6:.0f} MB'
        elif not w.alive():
            row['error'] = f'the gui ended (status {w.p.poll()}; {w.ended})'
    finally:
        w.close()
        web.close()
    if 'error' not in row and (row['loaded'] is None or row['loaded'] > 1.5):
        # Again, to see whether it answers as it loads (which the first run must not disturb).
        web = make_web()
        w = Window(gui, web, roots, cap)
        try:
            w.go(url)
            time.sleep(1)
            row['answers_loading'] = answers(w)
        finally:
            w.close()
            web.close()
    return row


def judge(row, kind, runaway):
    """Which parts of the goal the page passes: True, False, or None where a part is not asked."""
    bad = 'error' in row
    said = row.get('answers_after', []) + row.get('answers_loading', [])
    return {
        'memory': row.get('peak_mb', 0) * 1e6 <= MEMORY and not bad,
        'cpu': (row.get('cpu') is not None and row['cpu'] < BUSY and not bad) if not runaway else None,
        'stopped': (row.get('stopped') is not None and not bad) if runaway else None,
        'load': None if kind == 'worst' else (row.get('loaded') is not None and row['loaded'] <= LOAD and (row['picture'] or 0) <= LOAD and not bad),
        'answers': len(said) > 0 and all(a is not None and a <= ANSWER for a in said) and row.get('again', 0) is not None and not bad,
    }


def jobs(sets, key):
    """(set, name, what, make_web, url, runaway, missing, tabs) of each page asked for."""
    out = []
    if 'sites' in sets:
        top100.ready(key)
        for s in json.load(open(top100.LIST)):
            d = s['domain']
            if key and key not in d or not os.path.exists(os.path.join(top100.CACHE, d, 'page.html')):
                continue
            def make(certificates, d=d):
                (html, images), _ = top100.snapshot(d, False)
                return act.Web(d, html, images, certificates)
            out.append(('sites', d, f'rank {s["rank"]}', make, f'https://{d}/', False, None, 1))
    for kind, pages in (('scripted', light_pages.scripted), ('worst', light_pages.worst)):
        if kind in sets:
            for p in pages():
                if not key or key in p.name:
                    out.append((kind, p.name, p.what, lambda c, p=p: Web(p, c), 'https://light.test/', p.runaway, p.missing, p.tabs))
    return out


def write_report(path, rows, about):
    seconds = lambda v: '' if v is None else f'{v:.1f} s'
    waits = lambda v: ', '.join('none' if a is None else f'{a:.2f}' for a in v) if v else ''
    with open(path, 'w') as f:
        f.write('# How light the window is\n\nMeasured by `tools/light.py`: see its header for what each column is.\n\n' + about + '\n')
        for kind in ('sites', 'scripted', 'worst'):
            of = [r for r in rows if r['set'] == kind]
            if not of:
                continue
            f.write(f'\n## {kind}\n\n')
            for part in PARTS:
                asked = [r for r in of if r['pass'][part] is not None]
                if asked:
                    f.write(f"- {part}: {sum(r['pass'][part] for r in asked)} of {len(asked)} pass\n")
            f.write('\n| Page | | Peak | Settled | Picture | Loaded | CPU of the load | CPU after | Stopped | Answers loading (bar, tab) | Answers after | Fails |\n|---|---|---|---|---|---|---|---|---|---|---|---|\n')
            for r in of:
                fails = ', '.join(p for p in PARTS if r['pass'][p] is False)
                f.write(f"| {r['name']} | {r['what']} | {r.get('peak_mb', '')} MB | {r.get('settled_mb', '')} MB | {seconds(r.get('picture'))} | "
                        f"{seconds(r.get('loaded')) or 'never'} | {seconds(r.get('load_cpu'))} | {'' if r.get('cpu') is None else format(r['cpu'], '.0%')} | "
                        f"{'' if 'stopped' not in r else seconds(r['stopped']) or 'never'} | {waits(r.get('answers_loading'))} | {waits(r.get('answers_after'))} | "
                        f"{fails}{' (' + r['error'] + ')' if 'error' in r else ''} |\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('-k')
    ap.add_argument('--set', default='sites,scripted,worst')
    ap.add_argument('--report', default=os.path.join(ROOT, 'LIGHT.md'))
    ap.add_argument('--results')
    ap.add_argument('--resume', action='store_true', help='keep the pages --results has, and measure the others')
    ap.add_argument('--bin', default=os.path.join(ROOT, 'bazel-bin'))
    ap.add_argument('--limit', type=float, default=60)
    ap.add_argument('--cap', type=float, default=3000)
    a = ap.parse_args()
    gui = os.path.join(os.path.abspath(a.bin), 'gui/gui')
    if not os.path.exists(gui):
        sys.exit('no gui: bazel build -c opt //gui //jspage')
    act.alone(__file__)
    if not snapshot.make(os.path.join(ROOT, 'jsdom/engine/engine.wasm')):
        print('no snapshot of the page engine (bazel build -c opt //jspage): each page with scripts starts slower')
    folder, rows = tempfile.mkdtemp(), []
    if a.resume and a.results and os.path.exists(a.results):
        rows = json.load(open(a.results))
    done = {(r['set'], r['name']) for r in rows}
    load = os.getloadavg()[0]
    try:
        certificates = act.Certificates(folder)
        for kind, name, what, make, url, runaway, missing, tabs in jobs(a.set.split(','), a.k):
            if (kind, name) in done:
                continue
            if missing:
                print(f'{kind:8} {name:24} left out: {missing}', flush=True)
                continue
            try:
                row = measure(gui, lambda: make(certificates), url, certificates.roots, a.cap * 1e6, a.limit, runaway, tabs)
            except Exception as e:
                row = {'error': f'{type(e).__name__}: {e}'[:200]}
            row.update(set=kind, name=name, what=what, load_average=round(os.getloadavg()[0], 1))
            row['pass'] = judge(row, kind, runaway)
            rows.append(row)
            if a.results:
                json.dump(rows, open(a.results, 'w'), indent=1)
            fails = [p for p in PARTS if row['pass'][p] is False]
            shown = {k: v for k, v in row.items() if k not in ('set', 'name', 'what', 'pass', 'before_mb')}
            print(f"{kind:8} {name:24} {'pass' if not fails else 'FAIL ' + ','.join(fails)}  {json.dumps(shown)}", flush=True)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if not rows:
        sys.exit('no such page')
    before = sorted(r['before_mb'] for r in rows if 'before_mb' in r)
    about = (f"{len(rows)} pages. The browser with no page holds {before[len(before) // 2] if before else 0} MB. "
             f"The load average was {load:.1f} at the start and {min(r['load_average'] for r in rows)} to {max(r['load_average'] for r in rows)} on the way, on {os.cpu_count()} cores.\n")
    write_report(a.report, rows, about)
    for part in PARTS:
        asked = [r for r in rows if r['pass'][part] is not None]
        good = sum(r['pass'][part] for r in asked)
        print(f"{'pass' if good == len(asked) else 'FAIL'}  {part}: {good} of {len(asked)} pages")
    sys.exit(0 if all(v is not False for r in rows for v in r['pass'].values()) else 1)


if __name__ == '__main__':
    main()
