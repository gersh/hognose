#!/usr/bin/env python3
"""Checks that page scripts stay in their box, as far as the build's shape shows it.

Scripts run only in QuickJS compiled to WebAssembly (jsdom/engine/engine.wasm), on the proved
interpreter (wasm) and in the Rattle code that wasm/aot translates that module to, over an
in-memory WASI world (wasi). What Rattle proves of those crates holds
only while they stay total: a total function makes no system call, so whatever a script does is
a change to the jsdom::Page it was given, and its requests are data that the loader sends
through csp::gate. This checks what keeps that so:

- the crates a script's reach goes through are `#![total]`, with no `#[unconfined]` function;
- so are the crates that wasm/aot/translate.py writes, and it writes no attribute that sets a
  function free of that or takes it on trust;
- the repository builds no C or C++ (no rule for it), so there is no other JavaScript
  engine to run a script in;
- the engine's only import beside WASI is `dom.call`;
- every script request the loader sends carries its gate (`origin.gate = Some(...)`).

`--plants` also runs each check on a copy of the tree with a planted break, and fails unless the
check catches every one.
"""

import pathlib
import re
import shutil
import sys
import tempfile

BOXED = ["wasm", "wasm/aot/ops", "wasm/aot/exact", "wasi", "jsdom", "csp", "cors", "cookie", "storage"]


def problems(root):
    root = pathlib.Path(root)
    out = []
    for crate in BOXED:
        lib = root / crate / "src" / "lib.rt"
        if "#![total]" not in lib.read_text():
            out.append(f"{crate} is not #![total]")
        for f in sorted((root / crate / "src").rglob("*.rt")):
            if "#[unconfined]" in f.read_text():
                out.append(f"{f.relative_to(root)} has an #[unconfined] function")
    translate = (root / "wasm" / "aot" / "translate.py").read_text()
    if translate.count("#![total]") != 2 or re.search(r"unconfined|trusted|\bunsafe\b", translate):
        out.append("wasm/aot/translate.py writes crates that aren't total, or trusts some of their code")
    for f in sorted(root.rglob("BUILD*")):
        rel = f.relative_to(root)
        if rel.parts[0].startswith("bazel-"):
            continue
        if re.search(r"\bcc_(library|binary)\s*\(", f.read_text()):
            out.append(f"{rel} builds native code")
    jsdom = (root / "jsdom" / "src" / "lib.rt").read_text()
    m = re.search(r"pub const IMPORTS: \[Import; (\d+)\] = \[(.*?)\];", jsdom, re.S)
    if not m or m.group(1) != "1" or 'module: b"dom"' not in m.group(2) or 'name: b"call"' not in m.group(2):
        out.append("the engine imports more than dom.call")
    loader = (root / "loader" / "src" / "lib.rt").read_text()
    for fn, gates in (("script_fetch", 2), ("image_fetch", 1)):
        body = re.search(rf"pub fn {fn}\(.*?\n}}\n", loader, re.S)
        if not body or body.group(0).count(".gate = Some(policy::gate(") < gates:
            out.append(f"loader's {fn} sends a request without its gate")
    net = (root / "net" / "src" / "lib.rt").read_text()
    if "csp::gate::hop(g, &current)" not in net:
        out.append("net sends a hop without asking the gate")
    return out


PLANTS = [
    ("a boxed crate stops being total", "wasi/src/lib.rt", "#![total]", "#![partial]"),
    ("the interpreter gets an unconfined function", "wasm/src/lib.rt", "#![total]",
     "#![total]\n\n#[unconfined]\nfn leak() {}"),
    ("the translated engine stops being total", "wasm/aot/translate.py", "#![total]", "#![never_panics]"),
    ("a native JavaScript engine is built", "jsdom/BUILD.bazel", "load(", 'cc_library(name = "qjs")\nload('),
    ("the engine gets a second import", "jsdom/src/lib.rt", "pub const IMPORTS: [Import; 1]", "pub const IMPORTS: [Import; 2]"),
    ("a script's request goes out with no gate", "loader/src/lib.rt",
     "    origin.gate = Some(policy::gate(f, csp::CONNECT, page, r.credentials, r.same_origin_only));\n", ""),
    ("an image request goes out with no gate", "loader/src/lib.rt",
     "    origin.gate = Some(policy::gate(f, csp::IMG, page, mode, false));\n", ""),
    ("redirects skip the gate", "net/src/lib.rt", "csp::gate::hop(g, &current)", "Some(true)"),
]


def plants(root):
    failed = 0
    for what, path, old, new in PLANTS:
        with tempfile.TemporaryDirectory() as tmp:
            for crate in {c.split("/")[0] for c in BOXED} | {"loader", "net"}:
                shutil.copytree(pathlib.Path(root) / crate, pathlib.Path(tmp) / crate,
                                ignore=shutil.ignore_patterns("engine*", "*.wasm", "*.snap"))
            f = pathlib.Path(tmp) / path
            text = f.read_text()
            if old not in text:
                print(f"SKIP     {what}: pattern not found in {path}")
                failed += 1
                continue
            f.write_text(text.replace(old, new, 1))
            if problems(tmp):
                print(f"CAUGHT   {what}")
            else:
                print(f"MISSED   {what}")
                failed += 1
    return failed


def main():
    root = pathlib.Path(__file__).resolve().parent.parent
    found = problems(root)
    for p in found:
        print(f"FAIL  {p}")
    failed = len(found)
    if "--plants" in sys.argv:
        failed += plants(root)
    print("box checks: " + ("all hold" if failed == 0 else f"{failed} failed"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
