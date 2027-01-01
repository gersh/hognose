#!/usr/bin/env python3
"""Says what a change does to the promises that the proofs check.

    python3 tests/check_contracts.py BASE [HEAD]     (HEAD: the commit checked out, by default)
    python3 tests/check_contracts.py --plants        (does it catch what it should?)

A build proves that the code meets its contracts, not that the contracts still say what they
did. This compares the two commits' text, runs nothing of theirs, and sorts what it finds:

- REFUSED: a new way round the proofs: `#[trusted]`, `assume`, `admit`, an axiom or postulate,
  and `proved = False`, `unproved` or `axioms` in a build rule; `#![dialect(Rust)]` or a `.rs`
  file, whose functions can panic with no word of it.
- TO NAME: a promise that is gone or different: an `ensures` that is no longer there as it was, a
  new or different `requires`, a function or crate that was total (or never panicked) and isn't,
  a different type invariant (`ghost`), lines gone from a `specs/` or `lemmas/` file, a planted bug
  or a test script removed. It can't tell a better contract from a weaker one, so the change
  says which it is, for a person to read, in a line of one of its commit messages:

      Contract-change: skip_ws: exact now, it was only a lower bound

  A clause that is only added, a function moved within its crate and a new layout need no line.
- TO READ: new `#[unconfined]` functions, and changes to what does the checking (workflows, this
  script, the compiler's version).

It exits with 1 if anything is refused, or to be named and isn't.
"""
import argparse, os, re, subprocess, sys, tempfile

CLAUSES = ('requires', 'ensures', 'total_if', 'panics_only_if', 'limited_to')
# From the strongest promise to the weakest. A function with no mark may panic or never end.
LEVELS = {'total': 3, 'never_panics': 2, 'partial': 1, 'unconfined': 0}
ROUND = [  # what no change may add: (files, pattern, what it is)
    (r'\.rt$', r'#!?\[\s*trusted\b[^\]]*\]', 'a trusted function'),
    (r'\.rt$', r'\b(assume|admit)\s*!?\s*\{', 'an assumption'),
    (r'\.rt$', r'#!\[\s*dialect\s*\(\s*Rust\b[^\]]*\]', "Rust's dialect, whose functions may panic"),
    (r'\.antt$', r'(?m)^\s*(?:pub\s+)?(?:axiom|postulate)\b[^\n]*', 'an axiom'),
    (r'(^|/)BUILD(\.bazel)?$|\.bzl$', r'\bproved\s*=\s*[^,\n]*', 'a rule that may skip its proofs'),
    (r'(^|/)BUILD(\.bazel)?$|\.bzl$', r'\bunproved\s*=\s*[^,\n]*', 'modules left out of the proof'),
    (r'(^|/)BUILD(\.bazel)?$|\.bzl$', r'\baxioms\s*=\s*[^\n]*', 'axioms allowed'),
]
CHECKERS = r'^(\.github/|\.bazelrc|\.bazelversion|MODULE\.bazel|tests/check_contracts\.py|tests/run_box_checks\.py|AGENTS\.md)'


def git(*args, cwd=None):
    r = subprocess.run(['git', *args], cwd=cwd, capture_output=True)
    if r.returncode:
        sys.exit(f"git {' '.join(args[:3])}: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout.decode(errors='replace')


def text_at(commit, path, cwd):
    r = subprocess.run(['git', 'show', f'{commit}:{path}'], cwd=cwd, capture_output=True)
    return r.stdout.decode(errors='replace') if r.returncode == 0 else ''


def bare(text, antt=False):
    """The text without comments, and with nothing inside its string and character literals."""
    if antt:
        return re.sub(r'(?m)(^|\s)--.*$', r'\1', re.sub(r'(?s)\{-(?!#).*?-\}', ' ', text))
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if text.startswith('//', i):
            i = text.find('\n', i)
            if i < 0:
                break
        elif text.startswith('/*', i):
            depth, i = 1, i + 2
            while i < n and depth:
                if text.startswith('/*', i):
                    depth, i = depth + 1, i + 2
                elif text.startswith('*/', i):
                    depth, i = depth - 1, i + 2
                else:
                    i += 1
            out.append(' ')
        elif (m := re.compile(r'b?r(#*)"').match(text, i)) and not (i and (text[i - 1].isalnum() or text[i - 1] == '_')):
            end = text.find('"' + m[1], m.end())
            i = n if end < 0 else end + 1 + len(m[1])
            out.append('""')
        elif c == '"':
            i += 1
            while i < n and text[i] != '"':
                i += 2 if text[i] == '\\' else 1
            i += 1
            out.append('""')
        elif c == "'" and (m := re.compile(r"'(\\(x..|u\{[^}]*\}|.)|[^\\'\n])'").match(text, i)):
            i = m.end()
            out.append("' '")
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def closing(t, i):
    """Just after the bracket that closes the one at `i`."""
    depth = 0
    for j in range(i, len(t)):
        if t[j] in '({[':
            depth += 1
        elif t[j] in ')}]':
            depth -= 1
            if depth == 0:
                return j + 1
    return len(t)


WORD = re.compile(r'[^\W\d]\w*')


def items(t):
    """[(name, marks, [clause], line)] of the functions and `ghost` invariants in bare text `t`.
    A name has the types and modules that it is in, as in `Jar::admit`."""
    out, scope, marks, header, i = [], [], [], 0, 0
    while i < len(t):
        c = t[i]
        if c == '#' and (m := re.compile(r'#(!?)\s*\[').match(t, i)):
            end = closing(t, m.end() - 1)
            if not m[1]:
                marks += re.findall(r'\b(total|never_panics|partial|unconfined)\b', t[m.end():end - 1])
            i = header = end
        elif c == '{':
            h = ' '.join(t[header:i].split())
            m = re.search(r'\b(impl|trait|mod|struct|enum|union)\b\s*(.*)', h)
            scope.append((m[1], m[2].strip()) if m else ('', ''))
            i += 1
            header, marks = i, []
        elif c == '}':
            if scope:
                scope.pop()
            i += 1
            header, marks = i, []
        elif c == ';':
            i += 1
            header, marks = i, []
        elif m := WORD.match(t, i):
            word, start = m[0], i
            i = m.end()
            within = '::'.join(s for k, s in scope if s)
            if word == 'ghost' and (g := re.compile(r'\s*\{').match(t, i)) and any(k in ('struct', 'enum', 'impl', 'trait') for k, _ in scope):
                end = closing(t, g.end() - 1)
                out.append((within + '::ghost', [], ['ghost ' + ' '.join(t[g.end():end - 1].split())], t.count('\n', 0, start) + 1))
                i = header = end
            elif word == 'fn' and (f := re.compile(r'\s+(\w+)').match(t, i)):
                name, i, clauses = f[1], f.end(), []
                while i < len(t) and t[i] not in ';{':
                    if t[i] in '([':
                        i = closing(t, i)
                    elif w := WORD.match(t, i):
                        i = w.end()
                        b = re.compile(r'\s*\{').match(t, i)
                        if w[0] in CLAUSES and b:
                            end = closing(t, b.end() - 1)
                            clauses.append(w[0] + ' ' + ' '.join(t[b.end():end - 1].split()))
                            i = end
                    else:
                        i += 1
                full = '::'.join(x for x in (within, name) if x)
                out.append((full, marks, clauses, t.count('\n', 0, start) + 1))
                marks = []
                # The body is walked too: a function may hold others.
        else:
            i += 1
    return out


def crate_of(path):
    m = re.match(r'(.*?)/?(?:src|specs|proofs|tests|lemmas)/', path)
    return m[1] if m else os.path.dirname(path)


def compare(base, head, cwd=None):
    """({kind: [(name, what)]}, what the commit messages name)."""
    fork = git('merge-base', base, head, cwd=cwd).strip()
    changed = []
    for line in git('diff', '--no-renames', '--name-status', '-z', fork, head, cwd=cwd).split('\0')[:-1]:
        changed.append(line)
    files = list(zip(changed[1::2], changed[0::2]))
    refused, name, read = [], [], []
    old, new = {}, {}  # crate -> [(function, marks, clauses, path, line)]
    default = {}

    def level(crate, commit):
        if (crate, commit) not in default:
            root = ''
            for f in ('lib.rt', 'main.rt'):
                root += bare(text_at(commit, f'{crate}/src/{f}', cwd))
            found = re.findall(r'#!\s*\[\s*(total|never_panics)\s*\]', root)
            default[crate, commit] = (max(found, key=LEVELS.get) if found else None, bool(root))
        return default[crate, commit]

    for path, status in files:
        was, now = text_at(fork, path, cwd), text_at(head, path, cwd)
        antt = path.endswith('.antt')
        code = path.endswith(('.rt', '.antt', '.bzl')) or os.path.basename(path).startswith('BUILD')
        if code:
            a, b = (bare(was, antt), bare(now, antt)) if path.endswith(('.rt', '.antt')) else (
                re.sub(r'(?m)#.*$', '', was), re.sub(r'(?m)#.*$', '', now))
            for where, pattern, what in ROUND:
                if re.search(where, path):
                    x = [m[0] for m in re.finditer(pattern, a)]
                    for m in re.finditer(pattern, b):
                        if m[0] in x:
                            x.remove(m[0])
                        elif not re.fullmatch(r'proved\s*=\s*True', m[0].strip()):
                            refused.append((path, f"{what}: `{' '.join(m[0].split())[:120]}`"))
            if path.endswith('.rt'):
                for t, side in ((a, old), (b, new)):
                    side.setdefault(crate_of(path), []).extend((*f, path) for f in items(t))
            if antt and re.search(r'(^|/)(specs|lemmas)/', path):
                lines = [' '.join(l.split()) for l in b.splitlines()]
                gone = [l for l in (' '.join(l.split()) for l in a.splitlines()) if l and l not in lines]
                if gone:
                    name.append((path, f'{len(gone)} lines of a specification gone or different, first `{gone[0][:100]}`'))
        if path.endswith('.rs') and status == 'A' and not re.match(r'(bench|tests|tools)/', path):
            refused.append((path, 'a `.rs` file, whose functions may panic'))
        if status == 'D' and re.match(r'tests/[^/]*\.(py|js|sh)$', path):
            name.append((path, 'a test script removed'))
        if path == 'tests/planted_bugs.py':
            about = lambda t: re.findall(r'(?m)^    \("((?:[^"\\]|\\.)*)",', t)
            left = set(about(now))
            name += [('planted_bugs', f'a planted bug removed: {w}') for w in about(was) if w not in left]
        if re.match(CHECKERS, path):
            read.append((path, 'changes what does the checking'))

    for crate in sorted(set(old) | set(new)):
        (was_all, had), (now_all, has) = level(crate, fork), level(crate, head)
        rank = lambda mark: LEVELS.get(mark, 1)
        if had and has and rank(now_all) < rank(was_all):
            name.append((crate, f'the crate was `#![{was_all}]` and is ' + (f'`#![{now_all}]`' if now_all else 'not')))
        left = {}
        for f in new.get(crate, []):
            left.setdefault(f[0], []).append(f)
        pairs = []
        olds = old.get(crate, [])
        # The same function first (its words, then its file), so that namesakes don't mix.
        for test in (lambda x, y: x[1:3] == y[1:3] and x[4] == y[4], lambda x, y: x[1:3] == y[1:3],
                     lambda x, y: x[4] == y[4], lambda x, y: True):
            rest = []
            for f in olds:
                g = next((g for g in left.get(f[0], []) if test(f, g)), None)
                if g:
                    left[f[0]].remove(g)
                    pairs.append((f, g))
                else:
                    rest.append(f)
            olds = rest
        for f in olds:
            if any(not c.startswith('requires') for c in f[2]):
                name.append((f[0], f'{f[4]}:{f[3]}: gone, with `{f[2][-1][:160]}`'))
        for f, g in pairs:
            at = f'{g[4]}:{g[3]}'
            x, y = list(f[2]), list(g[2])
            for c in list(x):
                if c in y:
                    x.remove(c)
                    y.remove(c)
            for c in x:
                if not c.startswith('requires'):
                    name.append((f[0], f'{at}: no longer says `{c[:200]}`'))
            for c in y:
                if not c.startswith('ensures') and not (c.startswith('ghost') and not x):
                    name.append((f[0], f'{at}: asks or allows `{c[:200]}`'))
            mine = lambda marks, all_: marks[-1] if marks else all_
            m, k = mine(f[1], was_all), mine(g[1], now_all)
            if rank(k) < rank(m) and (f[1] != g[1] or was_all == now_all):
                name.append((f[0], f'{at}: was `{m}`, is ' + (f'`{k}`' if k else 'not')))
        for fs in left.values():
            read += [(g[0], f'{g[4]}:{g[3]}: new `#[unconfined]` function') for g in fs if 'unconfined' in g[1]]

    said = re.findall(r'(?mi)^\s*Contract-change:\s*(\S.*)$', git('log', '--format=%B', f'{fork}..{head}', cwd=cwd))
    return refused, name, read, said


def is_named(item, said):
    """Whether a line of `said` names the item, by its whole name or its last part, and says why."""
    for line in said:
        m = re.match(r'`?((?:::|[^\s`:,])+)`?[\s:,-]+(\S.*)', line)
        if m and m[1] in (item, item.split('::')[-1], item.split('/')[-1]):
            return True
    return False


def report(base, head, cwd=None, out=print):
    refused, name, read, said = compare(base, head, cwd)
    unnamed = [x for x in name if not is_named(x[0], said)]
    for title, rows in (('REFUSED', refused), ('TO NAME', unnamed),
                        ('NAMED', [x for x in name if x not in unnamed]), ('TO READ', read)):
        for item, what in rows:
            out(f'{title}  {item}: {what}')
    if unnamed:
        out('Say of each one TO NAME why it changed, in a commit message: "Contract-change: NAME: why".')
    out(f'contracts: {len(refused)} refused, {len(unnamed)} to name, {len(name) - len(unnamed)} named, {len(read)} to read')
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary and cwd is None:
        cell = lambda s: s.replace('|', '\\|').replace('<', '&lt;').replace('@', '&#64;')
        with open(summary, 'a') as f:
            f.write('### Contracts\n\n')
            f.write('No promise is gone or different.\n\n' if not refused and not name else '')
            if refused or name or read:
                f.write('| | Where | What |\n|---|---|---|\n')
                for title, rows in (('**Refused**', refused), ('**To name**', unnamed),
                                    ('Named, to read', [x for x in name if x not in unnamed]), ('To read', read)):
                    f.writelines(f'| {title} | {cell(i)} | {cell(w)} |\n' for i, w in rows)
            f.writelines(f'- Contract-change: {cell(s)}\n' for s in said)
    return 1 if refused or unnamed else 0


LIB = '''//! A crate.
#![total]

/// The larger. "ensures { }" in a comment { counts for nothing.
pub fn max(a: usize, b: usize) -> usize
    ensures { a ≤ result }
    ensures { b ≤ result }
{
    if a < b { b } else { a }
}

pub struct Even { n: usize, ghost { even n } }

impl Even {
    pub fn half(&self) -> usize
        requires { self.now.n ≤ 8 }
        ensures { result ≤ 4 }
    { let c = '{'; let s = b"}"; self.n / 2 }
}
'''
BUILD = 'rattle_library(name = "a")\n'
SPEC = 'abbrev pub larger : ℕ → ℕ → ℕ\nlarger x y = cond (ltb x y) y x\n'
E = 'a/src/lib.rt'
PLANTS = [  # (what, file, old, new, message, whether it has to be caught)
    ('an ensures is gone', E, '    ensures { b ≤ result }\n', '', '', True),
    ('an ensures says less', E, 'result ≤ 4', 'result ≤ 5', '', True),
    ('a requires is added', E, '    ensures { a ≤ result }', '    requires { a ≤ b }\n    ensures { a ≤ result }', '', True),
    ('a function with a contract is gone', E, LIB[LIB.index('impl'):], '', '', True),
    ('a function stops being total', E, 'pub fn max', '#[partial]\npub fn max', '', True),
    ('a crate stops being total', E, '#![total]', '#![never_panics]', '', True),
    ('a type invariant is gone', E, ', ghost { even n }', '', '', True),
    ('a function is trusted', E, 'pub fn max', '#[trusted]\npub fn max', 'Contract-change: max: honest', True),
    ('a build skips its proofs', 'a/BUILD.bazel', '"a")', '"a", proved = False)', '', True),
    ('an axiom is allowed', 'a/BUILD.bazel', '"a")', '"a", axioms = ["Prim.Axiom.lem"])', '', True),
    ('a specification says something else', 'a/specs/Lib.antt', ') y x', ') x y', '', True),
    ('an axiom is declared', 'a/specs/Lib.antt', 'abbrev', 'axiom pub no : ⊥\nabbrev', '', True),
    ('a change is named with no reason', E, 'result ≤ 4', 'result ≤ 5', 'Contract-change: half', True),
    ('another function is named', E, 'result ≤ 4', 'result ≤ 5', 'Contract-change: max: why', True),
    ('a changed contract is named', E, 'result ≤ 4', 'result ≡ halved self.now', 'Contract-change: half: exact now', False),
    ('a changed contract is named with its type', E, 'result ≤ 4', 'result ≤ 5', 'Contract-change: Even::half: why', False),
    ('an ensures is added', E, '    ensures { b ≤ result }\n', '    ensures { b ≤ result }\n    ensures { ⊤ }\n', '', False),
    ('a contract has another layout', E, 'ensures { a ≤ result }', 'ensures {\n        a ≤ // a word\n            result }', '', False),
    ('only a body changes', E, 'if a < b { b } else { a }', 'if b < a { a } else { b }', '', False),
    ('a new function without a contract', E, 'pub struct', 'fn one() -> u8 { 1 }\n\npub struct', '', False),
]


def plants():
    failed = 0
    for what, path, was, now, message, caught in PLANTS + [('a function moves to another file', None, '', '', '', False)]:
        with tempfile.TemporaryDirectory() as d:
            run = lambda *a: git('-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false', *a, cwd=d)
            tree = {E: LIB, 'a/BUILD.bazel': BUILD, 'a/specs/Lib.antt': SPEC}

            def commit(tree, message):
                for f, t in tree.items():
                    os.makedirs(os.path.dirname(f'{d}/{f}'), exist_ok=True)
                    open(f'{d}/{f}', 'w', encoding='utf-8').write(t)
                run('add', '-A')
                run('commit', '-qm', message)
                return run('rev-parse', 'HEAD').strip()
            run('init', '-q')
            base = commit(tree, 'base')
            if path is None:
                cut = LIB.index('impl')
                tree = {E: 'mod half;\n' + LIB[:cut], 'a/src/half.rt': LIB[cut:]}
            else:
                assert tree[path].count(was) == 1, what
                tree = {path: tree[path].replace(was, now)}
            got = report(base, commit(tree, 'change\n\n' + message), d, out=lambda s: None)
        ok = got == caught
        failed += not ok
        print(f"{('CAUGHT' if caught else 'LET BY') if ok else 'WRONG '}  {what}")
    print('plants: ' + ('all as they should be' if not failed else f'{failed} wrong'))
    return 1 if failed else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('base', nargs='?')
    ap.add_argument('head', nargs='?', default='HEAD')
    ap.add_argument('--plants', action='store_true')
    a = ap.parse_args()
    if a.plants:
        return plants()
    if not a.base:
        ap.error('which commit to compare with?')
    return report(a.base, a.head)


if __name__ == '__main__':
    sys.exit(main())
