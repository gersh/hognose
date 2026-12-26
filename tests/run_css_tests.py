#!/usr/bin/env python3
"""Differential test of selector matching: cssdump --match against cssselect + lxml.

Generates random well-formed documents (tags whose nesting the HTML parser keeps as written)
and random selectors, and compares the elements each matches, by position in tree order.

  tests/run_css_tests.py [--runs N] [--seed S] [--binary PATH]
"""
import argparse
import random
import subprocess
import sys

from cssselect import GenericTranslator, HTMLTranslator, SelectorError
from lxml import etree

TAGS = ["div", "span", "section", "article", "em", "b", "i", "aside"]
# "a" is a class too, so a selector by id meets elements with that class.
IDS = ["x", "y", "a"]
CLASSES = ["a", "b", "c", "d"]
VALUES = ["foo", "foo-bar", "bar foo", "Foo", "", "xfoox"]
LANGS = ["en", "en-US", "EN-gb", "fr", "", "english"]


def gen_tree(rng, depth):
    """A list of children: ("text", s) or (tag, attrs, children)."""
    out = []
    for _ in range(rng.randint(0, 5 if depth < 4 else 0)):
        if rng.random() < 0.2:
            out.append(("text", rng.choice(["t", "u v"])))
            continue
        attrs = []
        if rng.random() < 0.2:
            attrs.append(("id", rng.choice(IDS)))
        if rng.random() < 0.5:
            attrs.append(("class", " ".join(rng.sample(CLASSES, rng.randint(1, 3)))))
        if rng.random() < 0.3:
            attrs.append(("data-x", rng.choice(VALUES)))
        if rng.random() < 0.15:
            attrs.append(("lang", rng.choice(LANGS)))
        out.append((rng.choice(TAGS), attrs, gen_tree(rng, depth + 1)))
    return out


def html_of(children):
    s = []
    for c in children:
        if c[0] == "text":
            s.append(c[1])
        else:
            tag, attrs, kids = c
            a = "".join(f' {k}="{v}"' for k, v in attrs)
            s.append(f"<{tag}{a}>{html_of(kids)}</{tag}>")
    return "".join(s)


def lxml_of(parent, children):
    last = None
    for c in children:
        if c[0] == "text":
            if last is None:
                parent.text = (parent.text or "") + c[1]
            else:
                last.tail = (last.tail or "") + c[1]
        else:
            tag, attrs, kids = c
            el = etree.SubElement(parent, tag)
            for k, v in attrs:
                el.set(k, v)
            lxml_of(el, kids)
            last = el


def gen_compound(rng, nested=False):
    parts = []
    r = rng.random()
    tag = None
    if r < 0.5:
        tag = rng.choice(TAGS)
        parts.append(tag)
    elif r < 0.6:
        parts.append("*")
    n = rng.randint(0 if parts else 1, 2 if rng.random() < 0.3 else 1)
    for _ in range(n):
        k = rng.random()
        if k < 0.2:
            parts.append("#" + rng.choice(IDS))
        elif k < 0.5:
            parts.append("." + rng.choice(CLASSES))
        elif k < 0.7:
            op = rng.choice(["", "=", "~=", "|=", "^=", "$=", "*="])
            if op:
                parts.append(f'[data-x{op}"{rng.choice(VALUES)}"]')
            else:
                parts.append("[data-x]")
        elif k < 0.75 and rng.random() < 0.3:
            parts.append(":lang(%s)" % rng.choice(["en", "en-us", "fr", "e"]))
        elif k < 0.85:
            pseudo = ["first-child", "last-child", "only-child", "empty", "root"]
            if tag:
                pseudo += ["first-of-type", "last-of-type", "only-of-type"]
            parts.append(":" + rng.choice(pseudo))
        elif not nested:
            f = rng.choice(["not", "is", "where"])
            alts = ", ".join(gen_compound(rng, True) for _ in range(rng.randint(1, 2)))
            parts.append(f":{f}({alts})")
    if not parts:
        parts.append("*")
    # A type selector must come first; the rest may be in any order.
    head = [parts[0]] if parts[0] in TAGS or parts[0] == "*" else []
    rest = parts[len(head):]
    rng.shuffle(rest)
    return "".join(head + rest)


def gen_selector(rng):
    s = gen_compound(rng)
    for _ in range(rng.choice([0, 0, 1, 1, 2, 3])):
        s += rng.choice([" ", " > ", " + ", " ~ ", ">", "~"]) + gen_compound(rng)
    return s


def expected(root, selector):
    # HTMLTranslator's :lang() reads the lang attribute (GenericTranslator's reads xml:lang).
    xpath = (HTMLTranslator() if ":lang(" in selector else GenericTranslator()).css_to_xpath(selector)
    elements = [e for e in root.iter() if isinstance(e.tag, str)]
    position = {id(e): i for i, e in enumerate(elements)}
    return sorted(position[id(e)] for e in root.xpath(xpath))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--binary", default="bazel-bin/cssdump/cssdump")
    ap.add_argument("--failures", type=int, default=5)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    passed = failed = skipped = nonempty = 0
    for run in range(args.runs):
        children = gen_tree(rng, 0)
        doc = "<!DOCTYPE html><html><head></head><body>" + html_of(children) + "</body></html>"
        root = etree.Element("html")
        etree.SubElement(root, "head")
        body = etree.SubElement(root, "body")
        lxml_of(body, children)
        selector = ", ".join(gen_selector(rng) for _ in range(rng.randint(1, 2)))
        try:
            want = expected(root, selector)
        except SelectorError:
            skipped += 1
            continue
        out = subprocess.run([args.binary, "--match", selector], input=doc.encode(),
                             capture_output=True)
        got_text = out.stdout.decode()
        got = None if got_text.strip() == "invalid" else [int(x) for x in got_text.split()]
        if out.returncode == 0 and got == want:
            passed += 1
            nonempty += bool(want)
        else:
            failed += 1
            if failed <= args.failures:
                print(f"FAIL run {run}: {selector!r}\n  doc: {doc}\n  want {want}\n  got  {got_text.split()}")
    total = passed + failed
    print(f"{nonempty} of {passed} passing cases match at least one element")
    print(f"{passed}/{total} passed ({100.0 * passed / max(total, 1):.1f}%), {skipped} skipped "
          f"(cssselect refused)")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
