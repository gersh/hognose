# GNU FreeFont

The browser's fallback fonts: FreeSans and FreeSerif, regular, unmodified (as Debian ships them,
version 20211204+svn4273). A character that none of the DejaVu faces has (Bengali or Devanagari, say)
is measured and drawn in the first of these that has it, FreeSans first for sans-serif and
monospace text, FreeSerif first for serif text, as Chromium falls back to them on a machine
with both installed.

GNU FreeFont is under the GPL, version 3 or later, with the Special Font Exception; Debian's
copyright file, which carries both notices, is in [LICENSE](LICENSE). The fonts are separate
files that Hognose reads at run time, distributed beside it. Source:
https://savannah.gnu.org/projects/freefont/
