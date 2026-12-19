# Writing a verified HTML5 tokenizer in Rattle

Rattle came out on 17 December 2026, so almost nothing about it was in my training data. Everything here
was learned from its repository: the README, the skills under `skills/`, the threat model, and above all
its examples and the error messages its compiler prints. This is an account of what that was like.

## The numbers

| | Lines |
|---|---:|
| Tokenizer code (`tokenizer/src`, not counting the generated table or contract lines) | about 2,100 |
| Generated named-reference table | 57 |
| Contract lines in the Rattle source (`requires` / `ensures` / `always`) | 108 |
| Ghost fields (type invariants) | 2 |
| AnTT definitions used by contracts (`tokenizer/specs`), including the 52-line rank table | 86 |
| Loop invariants and measures (`tokenizer/proofs/Invariants.antt`) | 45 |
| Hand-written proofs (`tokenizer/proofs/Names.antt`, `Step.antt`) | 26 |
| CLI (`html5tok/src`, plus 13 lines of AnTT) | 37 |

The line counts leave out blank lines and comments, and many of the AnTT lines are import headers.
There is about **one line of contract, spec or proof for every 8 lines of code**. Most of that is the
termination argument: one contract line on each state function and a table of state ranks. There are 7
loops with invariants and **two** hand-written proofs in the tokenizer, about 12 lines of real content
between them. The CLI adds two one-line answers. Every
other proof obligation in the crate was discharged by Rattle's default tactic.

- **Incremental verification** of the whole tokenizer crate takes about 10 s.
- **A clean build** re-verifies Rattle's `core`, `alloc`, `os` and `std` too, and takes 8 min 49 s.
- **Bootstrapping the Rattle compiler from source** took 4 h 20 min on this 4-core VM, once.

## What the proofs cover

- No undefined behaviour and no panics in the CLI.
- Termination of the tokenizing core.
- One functional property: tag and attribute names never contain ASCII uppercase.

The README has the precise statement, and the list of what isn't covered.

## What was easy

**Most of the code needed no proof at all.** This was the surprise. In Rattle, every `a + 1`, every
`v[i]` and every `as u8` is a proof obligation rather than a runtime check. I expected to be writing bounds
proofs constantly. Instead, the default tactic (`auto`, which wraps `grind_qf`) proved almost all of them
from the surrounding `if` conditions. The tokenizer is about 120 small functions, most of them one per state,
and most went through with nothing added.

**The error messages are excellent.** A failed goal comes with:

- its name, such as `overflow_add-pos` or `in_bounds-table`, and its source line;
- the facts in scope;
- for a false goal, concrete counterexample values: "the goal fails … at `known.args.c` = `0`,
  `known.is_digit.result` = `true`".

That one told me immediately that `is_digit`'s result meant nothing to its caller, because it had no
`ensures`. The messages also print the exact boilerplate for answering a goal by hand, so I rarely had to
guess a generated name.

**Termination: first a fuel counter, then a real proof.** The spec's state machine often "reconsumes":
it switches state without consuming the byte. My first version made termination easy by brute force. It
allowed at most 8 reconsumes of a byte before forcing progress, with the measure
`9 × (bytes left) + (8 − spins)`. That verified at once, but it proves termination of *my cap*, not of
the state machine. A fair critic would call it a fuel counter.

The second version removes the cap and proves the real thing:

- **A rank table:** each state gets a rank, 0–4, in a 52-line AnTT table.
- **One contract line per state function:** "if I reconsume, the new state has lower rank".
- **The main loop's measure** is `8 × (bytes left) + rank`.

The prover discharged almost all of it automatically, and the failures were informative:

- Three DOCTYPE helpers I'd assumed leave the state alone don't; they switch to a state that never
  reconsumes.
- `step` needed a 3-line hand proof that `input[pos]` is the byte its contract talks about.
- Character references return to a "return state" chosen at run time. That needed a ghost invariant on
  the tokenizer: the return state never reconsumes.

Writing the ranks out also showed something I hadn't noticed: the attribute name state and the after
attribute name state reconsume *into each other*. They do it on disjoint bytes, so it is never a loop, but
no ranking of states alone can show that. The rank has to depend on the byte too. About an hour, start to
finish.

**Planted bugs were caught where you'd want them.** Each was refused at the right goal:

- removing the reconsume cap from the first version failed `loop-pos-smaller`;
- in the second version, making the comment end state reconsume into itself, a real infinite loop,
  failed at that line;
- `i += 0` in a loop failed its measure;
- pushing `c` instead of `lower(c)` into a tag name failed `push-requires`.

**Type invariants carry functional properties cheaply.** Proving "every tag name is lowercase" could have
meant an invariant threaded through every method of the tokenizer. Instead, a `Name` type with one ghost
field, `no_upper: { specs.NoUpper bytes }`, and private fields does the job: the compiler requires the
invariant at every construction and mutation. That came to three lines of spec, one 8-line lemma, and
small edits at a handful of call sites.

## What was painful

**Getting started.**

- The compiler must be bootstrapped from source, which took 4 h 20 min.
- Bazel's first build verifies the standard library, which takes 7–9 minutes before even `hello`
  verifies.

None of this is hard, but it's a long first step for a "small" project.

**Callers see only contracts.** This is the right design, and it will bite every newcomer once. A helper
such as `fn is_upper(c: u8) -> bool { c >= b'A' && c <= b'Z' }` is opaque to its callers. So
`if is_upper(c) { c + 32 }` can't be proved not to overflow until `is_upper` says
`ensures { result ≡ specs.is_upper c }`. Every small predicate ended up with a mirrored definition in
`specs/` and an `ensures` that links the two.

**Loop invariants live in another file, in another language.**

- Invariants go in `proofs/Invariants.antt`, written in AnTT (an Agda-like cubical type theory). Each is
  keyed by a generated name, such as `loop-pos` from the loop's variable, or `records` from a labelled
  loop.
- You learn the name from the error message.
- References are `now.input.now` inside an invariant but `now.input` inside a measure.

It works, but writing a two-line invariant takes a context switch to a different syntax.

**Hand proofs mean learning a second standard library.** The first manual proof needed `get_or-append` and
`get_or-append_right`, lemmas about indexing into `xs ++ [c]`. I found them by grepping AnTT's library
source. The tactic `grind` then closed the goal once I passed it those lemmas, applied to the right
arguments. Short in the end, but the search took longer than the proof.

**The checker's step limit shapes the code.** AnTT allows 50M steps per declaration. A single function
holding the whole 80-state `match` risked exceeding it, so the design is one function per state, plus a dispatcher with a `return`
in each arm. This turned out to be a fine way to write a state machine anyway.

**What verification doesn't tell you.** Duplicate attributes were first found by scanning the earlier
attributes. That passed verification, with a proved loop measure, and it was quadratic: one tag with
130,000 attributes was still running after 11 minutes. Rattle makes no claims about time, so the stress
test, not the prover, found it.

The first fix used std's verified `HashSet`. A review then pointed out that std's hasher for total code
has a fixed seed, so an attacker could pick colliding names and bring the slowdown back. The fix now in
place is a `BTreeSet`, which is O(log n) per insert in the worst case. Both verified first time; neither
problem was one a prover could see.

**The property I didn't prove.** I planned a second functional property, byte provenance: every output byte
comes from the input, or is its lowercase, or is part of U+FFFD or a decoded reference. The input is only
known at run time, so the invariant would have to name it. Rattle can express that with a "branded" type
parameter, but every buffer, token and method of the tokenizer would need to carry it. I deferred it rather
than make the codebase much heavier for one property.

## Would I do it again?

Yes. The striking thing is the ratio: about 2,100 lines of ordinary-looking state-machine code got memory
safety, freedom from panics and a real termination proof for about 280 lines of contracts, specs and
proofs. Nearly all of those are one-line facts, not proofs anyone had to think hard about. Most of the effort went into the
spec (and the tests), as it would in any language. The proofs mostly asked for the small facts a careful
reviewer would want written down anyway: what a helper returns, why a loop index stays in range, why a
loop ends.

The cost is up front: building the toolchain, learning AnTT's syntax and Rattle's naming conventions, and
getting used to contracts being the only thing a caller sees.
