#!/usr/bin/env python3
"""Plants bugs one at a time and checks that verification refuses each (test code).

Each bug is a one-line edit. The script runs `bazel build //tokenizer`, expects it to fail with an
unproved goal, and restores the file. Run it from the repository root, on a clean tree.

Usage: planted_bugs.py [BAZEL]
"""
import pathlib
import subprocess
import sys

BUGS = [
    ("comment end state reconsumes into itself (an infinite loop)",
     "tokenizer/src/comments.rt",
     "            self.comment.push(b'-');\n            self.comment.push(b'-');\n            self.state = State::Comment;\n            false",
     "            self.comment.push(b'-');\n            self.comment.push(b'-');\n            self.state = State::CommentEnd;\n            false"),
    ("before attribute name reconsumes into itself (an infinite loop)",
     "tokenizer/src/tags.rt",
     "self.state = State::AttributeName;\n            false",
     "self.state = State::BeforeAttributeName;\n            false"),
    ("a tag name byte is pushed without lowercasing",
     "tokenizer/src/name.rt",
     "        self.push(lower(c));",
     "        self.push(c);"),
    ("a lookahead keyword is compared one byte past its end",
     "tokenizer/src/lib.rt",
     "    while i < word.len() {",
     "    while i <= word.len() {"),
]


def main():
    bazel = sys.argv[1] if len(sys.argv) > 1 else "bazel"
    failures = 0
    for what, path, old, new in BUGS:
        file = pathlib.Path(path)
        text = file.read_text()
        if text.count(old) < 1:
            print(f"SKIP  {what}: pattern not found in {path}")
            failures += 1
            continue
        file.write_text(text.replace(old, new, 1))
        try:
            proc = subprocess.run([bazel, "build", "//tokenizer"], capture_output=True, text=True)
        finally:
            file.write_text(text)
        goals = [line.strip() for line in proc.stderr.splitlines() + proc.stdout.splitlines()
                 if line.strip().startswith("goal ")]
        if proc.returncode != 0 and goals:
            print(f"REFUSED  {what}\n         {goals[0][:110]}")
        else:
            print(f"ACCEPTED {what}  <-- the proofs missed this")
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
