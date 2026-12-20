# `shell`: the graphical browser's own parts, in Rattle

What `gui` needs besides the page, all pure and `#![total]`:

- `key_of(sym)`: what an X11 keysym (RFB's KeyEvent) means: a character (Latin-1, Unicode
  keysyms, the keypad), editing and moving keys, modifiers.
- `push_char`, `pop_char`: typing into a field's UTF-8 text and taking the last character off.
- `draw(canvas, fonts, cache, advances, bar)`: the bar across the top 36 rows: back, forward and
  reload buttons, and the address field with its focus ring, selection and caret (a long address
  shows its end while typing). `part_at(x, y, width)` says which part a click is in.
- `damage(old, new, width, height)`: the bands of rows that differ between two frames, each as
  wide as its changes. `shift(frame, width, top, bottom, dy)` moves rows as a CopyRect would.
- `clamp_scroll`: the scroll kept between the page's top and its bottom.

Two planted bugs check the proofs (`tests/planted_bugs.py`): `pop_char` with no fuel, and
`shift` without the check that a scroll moves fewer rows than the view has. Both refused.
`tests/run_gui_tests.py` checks them through `gui`, comparing every incremental frame with a
full one.
