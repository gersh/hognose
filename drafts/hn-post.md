# Hacker News submission draft

## Title (80 characters max)

Show HN: An HTML5 tokenizer in Rattle, proved panic-free and terminating

(72 characters. Alternative:
- "Show HN: A formally verified HTML5 tokenizer in Rattle (99.8% of html5lib-tests)" — 79)

## URL

https://github.com/gersh/hognose-tokenizer

## First comment (post this yourself, right after submitting; edit it into your own voice)

Rattle, Anthropic's verified Rust-like language, came out on Dec 17. I wanted to see how far a real
project could get in it, so I had Claude, working as a coding agent, build a WHATWG HTML5 tokenizer in it.
Claude learned the language from the repo, since Rattle postdates its training. I set the rules: no
axioms, no trusted escape hatches, report every assumption.

What's proved, for every input (the README is precise about the trusted base):
- no undefined behaviour and no panics. In Rattle, bounds, overflow and casts are proof obligations, not
  runtime checks. Like any verified program, it can still abort on out-of-memory or stack overflow;
- the tokenizing core always terminates. The CLI around it does I/O, which Rattle never counts as total.
  The first version used a reconsume cap, which is really a fuel counter. The current one gives every
  state a rank, and each state function proves that reconsuming a byte moves to a lower rank. Writing
  the ranks out showed that two attribute states reconsume into each other, on disjoint bytes, so the
  rank has to depend on the byte;
- tag and attribute names in the returned tokens never contain ASCII uppercase (a type invariant).

What's tested, not proved: spec conformance. It matches 100% of the 7,042 html5lib-tests tokenizer runs
it executes on tokens, and 99.8% on tokens plus error positions. The 16 misses look like a bug in the
test data (issue: LINK). It also gives the same tokens as html5ever's tokenizer (tags, attributes, text,
comments; not error lists) on about 27k inputs. The exceptions are processing instructions, a recent spec
addition html5ever doesn't implement yet.

Two things I found interesting:
- About 2,100 lines of code needed about 280 lines of contracts, specs and proofs. Almost all were
  one-liners the default tactic finished, and there are two short hand-written proofs.
- The prover happily accepted a quadratic duplicate-attribute check: termination isn't speed. A stress
  test caught it: 130k attributes took over 11 minutes. A `BTreeSet` fixed it. A `HashSet` would have been
  open to chosen collisions, since std's hasher for total code has a fixed seed.

It runs at 1.0–2.7× html5ever's tokenizer time on the same inputs; the caveats are in the README.
Building it needs Rattle's toolchain, whose bootstrap took 4 h 20 min here. WRITEUP.md has what writing
the proofs was actually like.
