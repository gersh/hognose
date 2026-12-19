#!/usr/bin/env python3
"""Property tests of htmlrender on random documents.

For random nested blocks, lists, inline elements, links and tables:
  - words: the words of the output (without list markers and link numbers) are the words of
    the document, in order (with tables, the same words: cells side by side interleave);
  - width: no line is wider than the width asked for (documents whose tables cannot fit are
    exempt: a cell is never narrower than its longest word);
  - links: the link numbers in the text are 1, 2, ... in order (with tables, in some order),
    one per link that shows a word (links with only <br> get no number), and the references
    list has one entry per such link;
  - controls: with control characters mixed into the text, none reaches the output.

  tests/run_layout_props.py [--runs N] [--seed S] [--binary PATH]
"""
import argparse
import random
import re
import subprocess
import sys

LETTERS = "abcdefghijklmnopqrstuvwxyz"
MARKER = re.compile(r"^(\*|o|\+|\d+\.|[a-z]+\.|[A-Z]+\.)$")
LINKNUM = re.compile(r"\[(\d+)\]")


class Gen:
    def __init__(self, rng, controls):
        self.rng = rng
        self.words = []
        self.links = 0
        self.controls = controls
        self.table_cols = 0

    def word(self):
        w = "".join(self.rng.choice(LETTERS) for _ in range(self.rng.randint(2, 12)))
        self.words.append(w)
        if self.controls and self.rng.random() < 0.3:
            c = self.rng.choice(["&#27;", "&#7;", "&#x9d;", "\x01", "\x1b", "&#127;", "\x7f"])
            i = self.rng.randint(0, len(w))
            return w[:i] + c + w[i:]
        return w

    def inline(self, depth):
        out = []
        for _ in range(self.rng.randint(1, 6)):
            r = self.rng.random()
            if r < 0.6 or depth > 2:
                out.append(self.word())
            elif r < 0.75:
                tag = self.rng.choice(["b", "i", "em", "span", "code"])
                out.append(f"<{tag}>{self.inline(depth + 1)}</{tag}>")
            elif r < 0.9:
                inner = self.inline(depth + 1)
                # A link is numbered only if it shows something: a word before any nested link
                # (which the parser makes a separate, sibling link).
                head = re.sub(r"<[^>]*>|&#x?[0-9a-fA-F]+;", "", inner.split("<a ")[0])
                if any(c in LETTERS for c in head):
                    self.links += 1
                out.append(f'<a href="/l{self.links}">{inner}</a>')
            else:
                out.append("<br>")
        sep = lambda: self.rng.choice([" ", "  ", "\n", " \t "])
        return sep().join(out)

    def table(self):
        rows = self.rng.randint(1, 3)
        cols = self.rng.randint(1, 3)
        self.table_cols = max(self.table_cols, cols)
        s = "<table>"
        for _ in range(rows):
            s += "<tr>" + "".join(f"<td>{self.inline(2)}</td>" for _ in range(cols))
        return s + "</table>"

    def blocks(self, depth):
        out = []
        for _ in range(self.rng.randint(1, 4)):
            r = self.rng.random()
            if depth >= 3 or r < 0.35:
                out.append(f"<p>{self.inline(0)}</p>")
            elif r < 0.5:
                tag = self.rng.choice(["div", "section", "blockquote", "h2"])
                inner = self.inline(0) if tag == "h2" else self.blocks(depth + 1)
                out.append(f"<{tag}>{inner}</{tag}>")
            elif r < 0.7:
                tag = self.rng.choice(["ul", "ol"])
                items = "".join(f"<li>{self.inline(0) if self.rng.random() < 0.6 else self.blocks(depth + 1)}</li>"
                                for _ in range(self.rng.randint(1, 4)))
                out.append(f"<{tag}>{items}</{tag}>")
            elif r < 0.8 and depth == 0:
                out.append(self.table())
            else:
                out.append(self.inline(0))
        return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--binary", default="bazel-bin/htmlrender/htmlrender")
    args = ap.parse_args()
    rng = random.Random(args.seed)
    failures = {"words": 0, "width": 0, "links": 0, "controls": 0, "exit": 0}
    shown = 0
    for run in range(args.runs):
        controls = rng.random() < 0.3
        g = Gen(rng, controls)
        doc = "<!DOCTYPE html><body>" + g.blocks(0)
        width = rng.randint(40, 100)
        p = subprocess.run([args.binary, "--width", str(width)], input=doc.encode(), capture_output=True)
        problems = []
        if p.returncode != 0:
            problems.append("exit")
        out = p.stdout
        text, _, refs = out.partition(b"\nReferences\n\n")
        if not g.links:
            text = out
        if any((b < 0x20 and b != 0x0a) or b == 0x7f for b in out) or re.search(rb"\xc2[\x80-\x9f]", out):
            problems.append("controls")
        lines = text.decode("utf-8", "replace").split("\n")
        # Links: numbers in order, one entry each.
        nums = [int(n) for n in LINKNUM.findall(text.decode("utf-8", "replace"))]
        ref_lines = [l for l in refs.decode().split("\n") if l.strip()] if g.links else []
        # Cells side by side interleave their lines, so with tables only the sets must agree.
        tables = g.table_cols > 0
        order = sorted if tables else list
        if order(nums) != list(range(1, g.links + 1)) or len(ref_lines) != g.links:
            problems.append("links")
        # Words.
        words = []
        for l in lines:
            for tok in LINKNUM.sub(" ", l).split():
                if not MARKER.match(tok):
                    words.append(tok)
        if order(words) != order(g.words):
            problems.append("words")
        # Width.
        fits = g.table_cols * 14 + 2 * g.table_cols <= width - 4
        if fits and any(len(l) > width for l in lines):
            problems.append("width")
        for k in problems:
            failures[k] += 1
        if problems and shown < 3:
            shown += 1
            print(f"FAIL run {run} {problems} width {width}\n--- doc\n{doc}\n--- out\n{out.decode('utf-8', 'replace')}")
    total = sum(failures.values())
    print(f"{args.runs} documents: " + ", ".join(f"{k} failures {v}" for k, v in failures.items()))
    sys.exit(0 if total == 0 else 1)


if __name__ == "__main__":
    main()
