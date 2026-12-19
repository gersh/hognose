#!/usr/bin/env python3
"""Plants bugs one at a time and checks that verification refuses each (test code).

Each bug is a one-line edit. The script builds the bug's target (`//tokenizer` unless it says),
expects the build to fail with an unproved goal, and restores the file. Run it from the repository root, on a clean tree.

Usage: planted_bugs.py [BAZEL] [WORD]   (WORD: only the bugs whose description has it)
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
    ("the URL parser's main loop burns no fuel (it may not end)",
     "web/src/url.rt",
     "        fuel -= 1;\n        // `c` is",
     "        // `c` is",
     "//web"),
    ("an HTTP status line of 11 bytes is read as if it had 12",
     "web/src/http.rt",
     "if l.len() < 12 || &l[..7]",
     "if l.len() < 11 || &l[..7]",
     "//web"),
    ("finding a line's end never moves on (an infinite loop)",
     "web/src/http.rt",
     "            return j;\n        }\n        j += 1;",
     "            return j;\n        }\n        j += 0;",
     "//web"),
    ("a UTF-8 continuation byte is read one past the input",
     "web/src/encoding.rt",
     "while k <= need && k < s.len() - i {",
     "while k <= need && k <= s.len() - i {",
     "//web"),
    ("an IPv6 host loses a byte too many from its front (and `[]` panics)",
     "net/src/lib.rt",
     "{ &h[1..h.len() - 1] }",
     "{ &h[2..h.len() - 1] }",
     "//net"),
    ("the pager follows link N + 1 of N links (one past the list)",
     "ui/src/lib.rt",
     "if k == 0 || k > links {",
     "if k == 0 || k > links + 1 {",
     "//ui"),
    ("Punycode decoding inserts a code point one place past the end",
     "web/src/idna.rt",
     "        i = i % points;",
     "        i = i % (points + 1);",
     "//web"),
    ("opening at a #fragment skips blank lines past the last line",
     "ui/src/lib.rt",
     "while top < p.plain.len() && trim(p.plain[top].as_slice()).len() == 0 {",
     "while top <= p.plain.len() && trim(p.plain[top].as_slice()).len() == 0 {",
     "//ui"),
    ("finding text never moves to the next line (an infinite loop)",
     "ui/src/lib.rt",
     "            return;\n        }\n        i += 1;\n    }\n    say(s, b\"(not found",
     "            return;\n        }\n        i += 0;\n    }\n    say(s, b\"(not found",
     "//ui"),
    ("the Wasm validator pops past the top control frame",
     "wasm/src/code.rt",
     "    let h = v.heights[n - 1];\n    if v.stack.len() <= h {",
     "    let h = v.heights[n];\n    if v.stack.len() <= h {",
     "//wasm"),
    ("a Wasm branch may name a label one past the outermost frame",
     "wasm/src/code.rt",
     "    if d >= n {\n        return None;\n    }\n    let f = n - 1 - d;",
     "    if d > n {\n        return None;\n    }\n    let f = n - 1 - d;",
     "//wasm"),
    ("the Wasm instruction loop may not move forward (it may not end)",
     "wasm/src/code.rt",
     "        p = step(at, next)?;\n    }\n    Err(malformed(b\"unexpected end\", p))",
     "        p = next;\n    }\n    Err(malformed(b\"unexpected end\", p))",
     "//wasm"),
    ("local.get may push one past the end of the Wasm stack",
     "wasm/src/exec.rt",
     "            if i >= base || sp >= ns {\n                return with(trap(BAD), left);\n            }\n            stack[sp] = stack[i];",
     "            if i >= base || sp > ns {\n                return with(trap(BAD), left);\n            }\n            stack[sp] = stack[i];",
     "//wasm"),
    ("the Wasm interpreter's loop burns no fuel (it may not end)",
     "wasm/src/exec.rt",
     "    while left > 0 {\n        left -= 1;\n        if pc >= code.len()",
     "    while left > 0 {\n        if pc >= code.len()",
     "//wasm"),
    ("a Wasm call doesn't check its frame fits the stack",
     "wasm/src/exec.rt",
     "if g.locals < g.params || g.locals > ns || nfp > ns - g.locals {",
     "if g.locals < g.params || nfp > ns - g.locals {",
     "//wasm"),
    ("a WASI write into the program's memory doesn't check its end",
     "wasi/src/lib.rt",
     "    if at > len || n > len - at {\n        return false;\n    }\n    let mut k: usize = 0;\n    while k < bytes.len() {\n        let i = at as usize + k;\n        if i < mem.len() {",
     "    if at > len || n > len - at {\n        return false;\n    }\n    let mut k: usize = 0;\n    while k < bytes.len() {\n        let i = at as usize + k;\n        if i <= mem.len() {",
     "//wasi"),
    ("a WASI path loop may not move past a `/` (it may not end)",
     "wasi/src/lib.rt",
     "        i = j + 1;\n    }\n    Some(out)",
     "        i = j;\n    }\n    Some(out)",
     "//wasi"),
    ("serializing markup pushes a child before the first (the index wraps)",
     "jsdom/src/markup.rt",
     "    let mut k = kids.len();\n    while k > 0 {\n        k -= 1;\n        stack.push(Item::Open(kids[k]));",
     "    let mut k = kids.len();\n    while k >= 0 {\n        k -= 1;\n        stack.push(Item::Open(kids[k]));",
     "//jsdom"),
    ("copying a subtree walks without a budget (with a cycle it may not end)",
     "jsdom/src/edit.rt",
     "    let mut budget = dom.len();\n    while budget > 0 {\n        budget -= 1;\n        let Some(mut s) = stack.pop()",
     "    let mut budget = dom.len();\n    while budget > 0 {\n        let Some(mut s) = stack.pop()",
     "//jsdom"),
    ("setAttribute splits its bytes one past their end",
     "jsdom/src/lib.rt",
     "        if at > s.len() {\n            return NO;\n        }\n        let name = s[..at].to_vec();",
     "        if at > s.len() + 1 {\n            return NO;\n        }\n        let name = s[..at].to_vec();",
     "//jsdom"),
    ("a live page's host call costs no fuel (a script calling the host may never pause)",
     "jsdom/src/lib.rt",
     "        left = if r.left < left { r.left } else { left - 1 };\n        if r.how == RETURNED {\n            live.ended",
     "        left = r.left;\n        if r.how == RETURNED {\n            live.ended",
     "//jsdom"),
    ("finding a form control's state reads one past the list",
     "jsdom/src/lib.rt",
     "        while i < count && i < p.controls.len() {",
     "        while i <= count {",
     "//jsdom"),
    ("an event's code can overflow when its node number is large",
     "jsdom/src/lib.rt",
     "let x = if e.x < 0x0800_0000 { e.x as u64 } else { 0 };",
     "let x = e.x as u64;",
     "//jsdom"),
    ("a cookie is sent without matching the request's host",
     "cookie/src/lib.rt",
     "    if !domain_match(c.domain.as_slice(), r.host.as_slice(), c.host_only) {\n        return false;\n    }\n    if !path_match(c.path",
     "    if !path_match(c.path",
     "//cookie"),
    ("a Secure cookie is sent over http",
     "cookie/src/lib.rt",
     "    if c.secure && !r.secure {\n        return false;\n    }\n    if c.http_only && !r.http {",
     "    if c.http_only && !r.http {",
     "//cookie"),
    ("a SameSite=Strict cookie is sent on a cross-site navigation",
     "cookie/src/lib.rt",
     "        if c.same_site == STRICT {",
     "        if c.same_site == LAX {",
     "//cookie"),
    ("a script may set an HttpOnly cookie (store's early check is only a shortcut: this is the guard)",
     "cookie/src/lib.rt",
     "(!c.secure || r.secure) && (!c.http_only || r.http)",
     "(!c.secure || r.secure) && (!c.http_only || true)",
     "//cookie"),
    ("the public suffix list's rule table is read one rule past its end",
     "cookie/src/psl.rt",
     "    if i >= o.len() / 3 {",
     "    if i > o.len() / 3 {",
     "//cookie"),
]

def main():
    bazel = sys.argv[1] if len(sys.argv) > 1 else "bazel"
    only = sys.argv[2] if len(sys.argv) > 2 else ""
    failures = 0
    for what, path, old, new, *target in BUGS:
        if only not in what and only not in path:
            continue
        target = target[0] if target else "//tokenizer"
        file = pathlib.Path(path)
        text = file.read_text()
        if text.count(old) < 1:
            print(f"SKIP  {what}: pattern not found in {path}")
            failures += 1
            continue
        file.write_text(text.replace(old, new, 1))
        try:
            proc = subprocess.run([bazel, "build", target], capture_output=True, text=True)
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
