# GNU FreeFont

The browser's fallback fonts: FreeSans and FreeSerif, regular, unmodified (as Debian ships them,
version 20211204+svn4273, and Ubuntu 24.04: fonts-freefont-ttf 20211204+svn4273-2). A character that none of the DejaVu faces has (Bengali or Devanagari, say)
is measured and drawn in the first of these that has it, FreeSans first for sans-serif and
monospace text, FreeSerif first for serif text, as Chromium falls back to them on a machine
with both installed.

GNU FreeFont is under the GPL, version 3 or later, with the Special Font Exception; Debian's
copyright file, which carries both notices, is in [LICENSE](LICENSE). The fonts are separate
files that Hognose reads at run time, distributed beside it. Source:
https://savannah.gnu.org/projects/freefont/

| File | SHA-256 |
|---|---|
| `FreeSans.ttf` | `350badd6ab6a58e7fd7a0ea2ae0c10174941a08e1cd06b3c6010e10b3d5ae319` |
| `FreeSerif.ttf` | `c57bf5de095af4e070c2acb5bce634316409ed4203b5098f4fdadb691dc7b3d2` |
