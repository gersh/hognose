"""The script benchmarks' baseline: tests/bench_baseline.json, what jsrun/bench/run.py and
wasm/bench.py measured on a given day and machine, for a later run to compare with.

Each benchmark has its seconds in each recorded run (`--record FILE` adds one), and
`--baseline [FILE]` prints how many times faster the present run is: the fastest recorded run's
seconds over this run's (the fastest, so that other work on the machine then flatters nobody now). Another machine, or this one with other work on it, isn't the same: where
there is a native time beside ours (jsrun), the ratio of the slowdowns against native is printed too,
which mostly cancels the machine out.
"""
import datetime, json, os, platform, statistics, subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(ROOT, 'tests', 'bench_baseline.json')


def options(ap):
    ap.add_argument('--baseline', nargs='?', const=FILE, metavar='FILE',
                    help='compare with the runs recorded there (tests/bench_baseline.json)')
    ap.add_argument('--record', nargs='?', const=FILE, metavar='FILE', help='add this run to the file')


def machine():
    """What the numbers depend on besides the program."""
    cpu = ''
    try:
        for l in open('/proc/cpuinfo'):
            if l.startswith('model name'):
                cpu = l.split(':', 1)[1].strip()
                break
        memory = round(os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 1e9, 1)
    except OSError:
        memory = None
    return {'cpu': cpu, 'cores': os.cpu_count(), 'memory_gb': memory, 'system': f'{platform.system()} {platform.machine()}'}


def commit():
    r = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() or None


def record(path, bench, times, **more):
    """Adds a run of `bench` to the file: `times` is {name: {what: seconds}}."""
    data = json.load(open(path)) if os.path.exists(path) else {}
    of = data.setdefault(bench, {})
    of.update(date=datetime.date.today().isoformat(), commit=commit(), machine=machine(), **more)
    runs = of.setdefault('runs', [])
    runs.append({'load_average': round(os.getloadavg()[0], 1),
                 'times': {n: {k: round(v, 4) for k, v in t.items()} for n, t in times.items()}})
    with open(path, 'w') as f:
        json.dump(data, f, indent=1)
        f.write('\n')


def compare(path, bench, times):
    """Prints each benchmark's speed against the fastest of the recorded runs."""
    of = json.load(open(path))[bench]
    print(f"\nagainst {len(of['runs'])} runs of {of['date']} at {of['commit']} on {of['machine']['cpu']}:")
    if machine() != of['machine']:
        print('(another machine: the ratios of seconds say little)')
    ratios = []
    for name, now in times.items():
        was = [r['times'][name] for r in of['runs'] if name in r['times']]
        if not was:
            print(f'{name:8} not recorded')
            continue
        fastest = min(t['ours'] for t in was)
        ratios.append(fastest / now['ours'])
        line = f"{name:8} {fastest:7.3f}s then {now['ours']:7.3f}s now  {ratios[-1]:5.2f}x as fast"
        if 'native' in now:
            slow = statistics.median(t['ours'] / t['native'] for t in was)
            line += f"  ({slow:.0f}x native then, {now['ours'] / now['native']:.0f}x now)"
        print(line)
    if ratios:
        print(f'{"all":8} {statistics.geometric_mean(ratios):.2f}x as fast (geometric mean), {min(ratios):.2f}x at the least')
