# Working on hognose

This file is for contributors and the coding agents they use. The [README](README.md) says what the
project is. Each crate's README says what it does, what is proved and how it is tested.

## The rules

These keep the README's claims true. A pull request that breaks one will not be merged.

- **Don't cheat a proof.** Don't weaken a contract, or add an `assume`, `admit`, axiom, `trusted`
  function or `proved = False`, to get a build through. `#[partial]` (no termination proof) is
  only for functions that wait on I/O. If one is truly needed,
  say so in the pull request, and list it in the README under
  [Assumptions](README.md#assumptions).
- **Keep crates as strong as they are.** Parsers, decoders and anything pure stay `#![total]`.
  Only code that does I/O (`net`, `browse`, the CLIs) may be `#![never_panics]`.
- **A failing proof is a finding.** When a goal won't prove, the code may be wrong, so look for
  the bug before you look for a proof. If you are stuck, say what the obstacle is in the pull
  request rather than working around it.
- **Audit a third party's package before it is trusted.** Anything that isn't Anthropic's own Rattle
  (a crate, a tool, a GitHub action, a library, a font or data) gets a thorough audit before it is
  built, run or linked here: who writes it, what all of its code does, what it runs, reads and
  sends, what it leaves unproved, and its licence. Pin it to the exact version that was read, by
  commit or SHA-256, and audit what changed before moving to another. Write down what was read and
  found in the pull request that adds it, and give it an entry in [THIRD_PARTY.md](THIRD_PARTY.md),
  which lists everything from outside and what of it is still unaudited. If a small thing of our own
  does the job, prefer that.
- **Report what you ran.** Say which builds and tests you ran, and their results, failures
  included. Don't round up a pass rate.
- **No secrets or personal details** in code, tests or commit messages.

## Building

You need Rattle, built as its README says, checked out beside this repository as `../rattle`, and
Bazelisk as `bazel` (the README's "Try it" has the steps).

```bash
bazel build -c opt //browse
```

**The build is the verdict.** Proofs are checked as each crate builds. If one fails, Bazel stops
and prints the open goals, each with its known facts and often a counterexample. A build that
succeeds prints nothing but the axioms it used. Build every target you touched, and the ones that
depend on it.

**Scripts' native code is proved in every build of a browser binary**, which takes long the first time
([wasm/README.md](wasm/README.md#ahead-of-time-translation)). Add `--define=native=off` while you work on
other parts, and leave it out for the last build.

Building with `-c opt` matters for speed: the interpreter is far slower in a debug build.
`tests/planted_bugs.py` builds in the default mode, so build again with `-c opt` after it.

A crate rebuilds and reproves as a whole. Keep crates to about a thousand lines, and split one
that grows past that.

## Writing Rattle

Rattle looks like Rust and isn't. Learn it from its repository first: `skills/rattle/SKILL.md`,
then `rattle/docs/GUIDE.md`. [notes/RATTLE_NOTES.md](notes/RATTLE_NOTES.md) has what this project
learned the hard way. A few things that come up all the time:

- Arithmetic, indexing and slicing aren't checked at run time: each one is a goal the prover must
  discharge. Restructure the code so that the bound is evident, rather than adding checks that
  can't fail.
- Types are linear: a struct needs `#[derive(Drop)]` to go out of scope.
- **Loops need records.** Each crate's `proofs/Invariants.antt` has a record per function with
  loops, named `module-function` and imported from `Rattle.CRATE.crate.given`. Each loop has an
  invariant (`loop-i`, named after its variable) and, in total code, a measure
  (`loop-i-measure`) that strictly decreases. The build error names the record and field it
  wants.
- **Goals the default tactic can't prove** are answered in `proofs/Lib.antt`, as
  `pub NAME {𝓁} : NAME-goal {𝓁}`, imported from `Rattle.CRATE.crate.needs`. All `from` lines go
  at the top of the file.
- In `#![never_panics]` code, use the `try_` forms of the time and sleep calls
  (`Instant::try_now`, `std::thread::try_sleep`).

## Testing

Run the tests that cover what you changed. Each crate's README lists its tests. These are the main
ones:

| Area | Scripts in `tests/` |
|---|---|
| the tokenizer and tree builder (html5lib-tests) | `run_tests.py`, `run_tree_tests.py` |
| URLs and IDNA (WPT and Unicode's tests) | `run_url_tests.py`, `run_idna_tests.py`, `run_idna_fuzz.py` |
| HTTP and networking | `run_http_fuzz.py`, `run_net_tests.py` |
| CSS and layout | `run_css_tests.py`, `run_cascade_tests.py`, `run_color_tests.py` (needs `boxdump` and Chromium too), `run_layout_props.py` |
| rendering and the pager | `run_render_tests.py`, `run_ui_tests.py` |
| WebAssembly | `run_wasm_spec.py`, `run_wasm_diff.py`, `run_wasm_fuzz.py`, `run_wasm_tests.py`, `run_aot_tests.py` (native code; needs `//aotcheck`), `run_native_wasm.py` (the spec tests and random modules through the translator), `run_aot_stack.py` |
| WASI and QuickJS | `run_quickjs_tests.py`, `run_test262.py`, `run_native_tests.py` (translated engines against the interpreter) |
| JavaScript and the DOM | `run_page_tests.py`, `run_live_tests.py`, `run_wpt_dom.py` |
| cookies | `run_cookie_tests.py`, `run_cookie_live_tests.py` |
| images | `run_image_tests.py`, `run_image_fuzz.py`, `run_image_page_tests.py` |
| fonts and painting | `run_font_tests.py`, `run_font_fuzz.py`, `run_raster_tests.py` |
| pixel layout (needs Playwright's Chromium) | `run_box_tests.py`, `run_box_props.py`, `run_box_goldens.py`, `run_hit_tests.py`, `run_scroll_tests.py`, `run_transition_tests.py`, and `run_site_tests.py` (no site may drop; after a merge too) |
| VNC and the graphical browser | `run_vnc_tests.py`, `run_gui_tests.py`, `run_gui_moving_tests.py`, `run_gui_light_tests.py` (runaway scripts, memory), `run_gui_shared_tests.py` (two tabs' cookies at once), `run_gui_kept_tests.py` (layouts kept as pictures come; `--sites all` for the snapshots too), `run_x11_tests.py` (Xvfb, python-xlib); each top site's main action: `tools/top100_actions.py` (snapshots, Playwright's Chromium); memory, CPU and answering while pages run: `tools/light.py` |
| the top sites' snapshots in the repository | `run_snapshot_tests.py` (`--archive` checks `tests/sites/top100.tar.xz` too) |
| the proofs have teeth | `planted_bugs.py` (`--find`: only that each still finds its code) |
| what a change does to the contracts | `check_contracts.py BASE` |

Each script's header says what arguments it takes. Some need a checkout of an outside test
suite, and the header says which one.

- **A bug fix comes with a test** that fails without it.
- **A new property comes with a planted bug.** If you prove something new, add an entry to
  `tests/planted_bugs.py` that breaks it, and check that the build refuses it. A proof that
  doesn't refuse a real bug proves less than it seems to.
- **Keep the numbers honest.** When a change moves a pass rate, update it in the README, the
  crate's README and the plan file that reports it.

## Pull requests

- One topic per pull request. Say what changed, what is proved, and what you tested.
- Commit messages say what changed and why.
- `.github/workflows/checks.yml` runs on each pull request. `tests/check_contracts.py` compares its
  contracts with the base's (`python3 tests/check_contracts.py origin/main` does it here). It refuses
  a new way round the proofs. Any promise that is gone or different needs a line in a commit
  message, `Contract-change: NAME: why`, stronger ones too: it can't tell which is which.
- The checks don't run the proofs or the suites, so passing them is not enough. A person reads each
  pull request, builds it, and merges it: nothing is merged automatically.
- Keep the style of the docs: short sentences, plain words, and claims you can back up.
