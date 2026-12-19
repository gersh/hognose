# `ui`: the browser's pager, in Rattle

The interactive part of `browse`, as a state machine with no I/O. `parse_command` reads a command
line, `step` does it and says what `browse` must do next (`Show`, `Load(url, reload)` or `Quit`),
and `screen` draws a screenful and the status line. `browse` does the reading, fetching and
writing around it.

**Proved:** the crate is `#![total]`. No command, page, history or screen size can make it panic,
index out of bounds, overflow or loop forever. There are no assumptions.

## Commands

A command is a line: the terminal stays in line mode, because Rattle's standard library can read
a terminal's settings (`TCGETS`) but not change them, so it can't turn on raw mode.

| Command | Does |
|---|---|
| Enter | next screen |
| `b` / `-` | previous screen |
| `t` / `e` | top / end of the page |
| NUMBER | follow link NUMBER. On a live page (`--js`), click it: a link, a button, a field or an element with a click listener |
| NUMBER TEXT | on a live page, type TEXT into field NUMBER (for a menu, pick the option by its text, value or position) |
| `w MS` / `w` | on a live page, wait MS milliseconds (1000 for `w`), so the timers can run |
| `l` | the page's list of links (its numbered references) |
| `u` / `f` | back / forward in the history (it keeps each page's position) |
| `g URL` | go to URL. A relative URL is resolved against the page (`g /wiki/X`, `g next.html`). A name with a dot and no scheme is a host, for `http:` (`g example.com`). |
| `/TEXT`, `n` | find TEXT (ignoring ASCII case) below the top line; find it again |
| `r` | reload, keeping the position |
| `=` | show the page's URL |
| `?` | help |
| `q` | quit (so does the end of input) |

The history keeps 100 pages. Following a link drops the pages ahead of this one, as in a browser.
A URL with a `#fragment` opens at the element with that `id` (or the `a` with that `name`), the
first non-blank line at or after it; if there is none, the page opens at its top and the status
line says so. A link to the same page (differing only by fragment) doesn't load: it's a history
step to the same page at another position, so `u` goes back to where you were. A page that fails to load
leaves the current page on screen, with the reason in the status line. Only a failed first page
is shown as an error page.

## The screen

`screen` shows `rows - 1` lines of the page from its top line, then a status line, which is
also the prompt: `-- TITLE -- 42% -- ? help > `. On a terminal, `browse` clears the screen first
and pads the page, so the status line stays at the bottom. Off a terminal (a script reading the
output), it doesn't. The status line is cut to the width, and the position always fits, so the
title or message gets whatever room is left.

**Terminal safety.** Page lines come from `layout`, which removes control characters. Everything
else in the status line (title, messages, URLs) goes through `layout::line::sanitize`, and then
drops every byte below 0x20. So the only escape sequences on the screen are the clear and the
attributes `layout::dump` writes. The tests check this.

## Tests

| What | Result |
|---|---|
| `tests/run_ui_tests.py`: scripted sessions against a loopback site, and one in a pseudo-terminal | **32/32** |
| random sessions: random commands and bytes, screen sizes 0–60 × 0–300 | 400/400 clean exits |

The pseudo-terminal check runs `browse` at 10 × 50. It checks that the screen is cleared, that
every row fits, that the only escapes are the ones listed above, and that `q` exits 0.

Three planted bugs were refused by the prover: following link N + 1 of N, a find loop that
doesn't advance, and opening at a `#fragment` with a blank-line skip that can run past the last
line.

## Limits

- Line mode: every command needs Enter, and there is no line editing beyond the terminal's own.
- The screen size is read once, at the start.
- No forms: inputs are shown but can't be filled in or submitted.
