# `gui`: the graphical browser, over VNC or in an X window

```bash
bazel build -c opt //gui
bazel-bin/gui/gui https://example.com/
```

On Linux with an X server, `bazel-bin/gui/gui --x11 https://example.com/` opens a window of its
own on `$DISPLAY` instead (`--display :N` for another), and ends when the window is closed (the
`x11` crate). Ctrl+C and Ctrl+V use the X clipboard, and the pointer is a hand over links and a text bar
over fields, or what the page's `cursor` says (`pointer`, `text`, `default`). Otherwise connect a VNC viewer to `127.0.0.1:5900`: on a Mac, Finder's Go, Connect to Server, and
`vnc://localhost:5900`; on Linux, for example, `vncviewer localhost:5900`. Options:

| | |
|---|---|
| `--listen ADDRESS:PORT` | where to listen (127.0.0.1:5900); `0.0.0.0:5900` lets other machines in |
| `--x11` / `--display :N` | a window on the X server (`$DISPLAY`, or `:N`), not VNC; the cookie from `XAUTHORITY` or `~/.Xauthority` |
| `--size WxH` | the window, 1024×768 unless told (at least 200×100, at most 4096×4096) |
| `--fonts DIR` | the DejaVu fonts: `third_party/dejavu` or `/usr/share/fonts/truetype/dejavu` unless told |
| `--engine FILE` / `--no-js` | the page engine for scripts (`HOGNOSE_ENGINE`, else `jsdom/engine/engine.wasm`), or none |
| `--cookies FILE` | as `browse` has it: a file to keep cookies in |
| `--downloads DIR` | where downloads are saved (without it, they are not) |
| `--bookmarks FILE` | a file to keep the bookmarks in (Ctrl+D), a line each: address, tab, title |
| `HOGNOSE_VNC_PASSWORD` | a password, with VNC Authentication (macOS's Screen Sharing asks for one) |

One client is served at a time; the window and its pages outlive a client, so the next one sees
the page the last one left.

## What you can do

- **The bar:** back, forward and reload buttons, and the address field. Click it (or Ctrl+L)
  and the address is selected; type a URL, a host and path (`example.com/a`, as `http:`), or a
  path (as `file:`), and Enter. Escape puts the page's address back.
- **The page:** click links; click buttons, checkboxes, radio buttons; click a select and pick
  from its list (or Up, Down and Enter). Click a text field or textarea and type: characters,
  Backspace, Enter (it sends a field's form, as browsers do; in a textarea it is a new line),
  Tab to the next control, Escape to leave it. A cut text from the viewer's clipboard is typed
  into the field.
- **Scrolling:** the wheel, Up and Down, Page Up and Page Down, Space and Shift+Space, Home and
  End. A `#fragment` link scrolls to its element without fetching the page again.
- **Typing:** a key in a text field, password or text area draws the page again on the layout it
  has (`page::repaint`), unless the page's scripts changed anything else as they heard of it (a
  checkbox or radio button they report checked is drawn the same way). With `HOGNOSE_TRACE_LAYOUT` set, the gui says
  `gui: laid out` on standard error each time it lays a page out, and `gui: kept its layout` when it
  draws one again on the layout it has for pictures that came.
- **Pages before their scripts and pictures:** a page shows as parsed as soon as its HTML and
  style sheets are in, while its scripts come and run (a `<noscript>` still shows nothing); then
  as the scripts leave it, at the same scroll; then its pictures (fetched six at a time) are
  added as they come. The scripted page waits up to 0.4 s for them, the page as parsed still
  showing, so that it is laid out once if they are quick. The blue strip under the bar runs until the page is drawn with all of it, and while
  a page takes more than 0.1 s to answer the user (a click, a key, pointing at something). A
  page that has neither pictures nor frames isn't laid out again for them. A page whose pictures turn
  out not to matter to its layout, as they failed or are backgrounds, masks or frames' documents, keeps its
  styles and its layout and is only drawn again (`work::kept`, below). What is typed and checked meanwhile
  is kept: the scripted page shows it, and its scripts hear of it once the load is done.
- **Resizing:** a viewer that takes ExtendedDesktopSize (TigerVNC, noVNC with "remote
  resizing") is told the window takes SetDesktopSize; asking for a size (kept within 200 × 100 and
  4096 × 4096) lays the page out again for it, and the viewer is told the size it got.
- **Downloads:** a link to a file the window can't show (not HTML, XML, text or an image it
  decodes), or one sent with `Content-Disposition: attachment`, is saved in the `--downloads`
  folder (`/root/Downloads` inside the installers' Linux system), and a page says where. The name
  is the header's `filename*` or `filename`, else the URL's last segment, made safe (no path
  separators or control characters, no leading dot) and numbered ` (1)`, ` (2)`… if taken. The
  page is in the history (Back returns to where you were); the file is in the VM, not on your
  computer's disk.
- **Bookmarks:** Ctrl+D bookmarks the page (a blue star shows in the address field), and again
  takes the bookmark away. Ctrl+Shift+O, or the address `about:bookmarks`, shows them all as a
  page of links, newest first. `--bookmarks FILE` keeps them between runs, a line each: the
  address, a tab, the title (the installers keep them in `/root/hognose-bookmarks.txt`).
- **Tabs:** Ctrl+T opens a tab with its address field ready; Ctrl+W closes one; Ctrl+Tab and
  Ctrl+Shift+Tab (or Ctrl+Page Down and Page Up) go to the next and the one before, Ctrl+1 to
  Ctrl+8 to that tab and Ctrl+9 to the last. A middle click (or a Ctrl+click) on a link opens it
  in a tab behind this one, which loads when you first show it. With two tabs or more, a strip
  under the bar shows them with their titles: click one to show it, its × to close it, `+` for
  a new one. Each tab has its own history, find, selection and zoom. A tab behind is paused (its
  scripts' timers wait), but its load goes on, and shows when the tab does. Tabs load side by
  side: each load has a fetcher of its own, over the same cookies, storage and cache
  (`loader::shared`). Closing a tab, or Escape, ends its load, scripts and all.
- **Find in page:** Ctrl+F (or Cmd+F) opens a field at the right of the bar. Type, and every
  match in the page's text is lit yellow and the current one orange, with "2 of 5" beside the
  query; Enter (or Ctrl+G) goes to the next, Shift+Enter (or Ctrl+Shift+G) to the one before,
  scrolling it into view. Matching ignores ASCII case and treats any run of spaces as one, as
  Chromium's does, and crosses elements (`a <b>bold</b>er` finds "bolder"). Escape closes it.
- **Selecting and copying:** press on the page and drag; the text between, to the character
  under the pointer, is lit blue. Ctrl+A selects the whole page, and Ctrl+C (or Cmd+C) puts the
  selection on the viewer's clipboard (RFB carries Latin-1, so other characters become `?`).
  Lines are copied as lines, one line break between paragraphs where Chromium puts a blank line.
  A press on a link follows it rather than starting a selection, and a click clears it.
- **Zoom:** Ctrl+plus (or Ctrl+=) and Ctrl+minus step through 25% to 300%, as Chromium's do,
  and Ctrl+0 goes back to 100%. The page is laid out at the window's size divided by the zoom
  (so media queries see the narrower width) and drawn scaled (`boxes::zoom`), with the same
  part of it kept at the top; clicks land on what is drawn under them. The bar shows the zoom
  while it isn't 100%.
- **History:** Alt+Left and Alt+Right (or Cmd+[ and Cmd+]), Backspace for back when no field has
  the keyboard; F5 or Ctrl+R reloads.
- **Scripts** run as in `browse --js`: the page's scripts load, then clicks and typing are
  their events (`click`, `input`, `change`, `submit`), and links and forms are followed through
  them, so `preventDefault()` works. Their timers keep running while nobody types: the server
  waits on the socket only until the next timer is due, and an update the viewer asked for is
  sent when the scripts change the page. `fetch` and `XMLHttpRequest` go to the page's origin.
- **Pages that run on** are stopped, and a notice along the lower edge says what was
  (`stopped.rt`):
  - scripts that never wait (a loop, promises that queue themselves, a regular expression, a
    worker): after 8 s of processor time that changes nothing on the page, or 10 s in all. The
    engine's memory is freed, and the page stays, its links and fields working as on a page
    without scripts;
  - a drawing that takes 8 s of processor time (`picture.rt`, `watch.rt`): what was drawn by then
    stays, and the page is drawn again when its tab is shown again or the window changes size;
  - a layout that takes 8 s of processor time (`watch.rt`), or that has more
    than 600,000 nodes to lay out, those scripts took out of the page among them: the page stays as
    it was last laid out, and is not laid out again until the window changes size;
  - a page that sends the browser on, to itself or to others, 20 times in a row, each within 10 s
    of the last and without the user doing anything.
- **Memory** (`room.rt`). All pages together take at most 780 MiB of an account
  ([budget](../budget/README.md)), so that the process stays under 1 GB. When what is left runs
  low (128 MiB, or 448 MiB as a page is about to load), the tabs behind give theirs up, the one
  shown the longest ago first: its page, engine, layout and pictures are dropped, its title,
  address and history kept, and it loads again when it is shown, at the place it was scrolled to.
  A tab still loading, one a form was sent for and one with something typed or chosen in it are
  left alone. A page that still doesn't fit is shown in part or as it was, with a notice.
- **What a page does by itself once it has loaded** (timers, animation frames, workers, the
  layouts and pictures they make, and loads it goes to) takes a share of the processor, about a
  fifth of a core (`share.rt`): endless timers and animations are not stopped, they are shown
  less often. What the user does is answered at once, at full speed, and so is what the page's
  scripts do about it after, for the next 3 s of processor time.
- Without scripts (`--no-js`, or no engine), links are followed and fields can be typed in, but
  forms are not sent: that is the scripts' job here.
- **View source:** Ctrl+U, or an address that starts `view-source:`, fetches the page again and
  shows its HTML, a numbered line each, with tags, attributes, values and comments coloured.
  It is a page in the history like any other (back returns; reload fetches it again), and the
  bar shows `view-source:` before its address.
- **The inspector:** F12 (or Ctrl+Shift+I) opens a panel along the bottom (the page's view is
  shorter by it) on the `<body>`. The element under the pointer is highlighted as Chrome
  highlights it, its margins orange, borders yellow, padding green and content blue, and the
  panel says what it is: its path, its border box, its box's used margins, borders and padding,
  its computed values, and the rules that match it with their declarations. A click pins an
  element; Up goes to its parent, Down to its first child, Left and Right to its siblings;
  Page Up, Page Down and the wheel over the panel scroll it; Escape or F12 closes it. The
  panel's text comes from the `devtools` crate, which `boxdump inspect` prints too.

## How it works

`:hover`, `:active`, `:focus`, `:focus-within`, `:focus-visible` and `:checked` (`acts.rt`):
the page keeps the element under the pointer, the one the primary button is held on and
whether Tab moved the focus last; laying out marks them, with the focused control and the
controls' checks, on the copy of the document it draws (`css::state`), for the style sheets that
name them. `:focus-visible` holds for a control the keyboard focused, and for one that takes
text however it was focused. A pointer move lays the page out again only if the element under it
or the one pressed changed and the page's sheets name `:hover` or `:active`; a page without
them doesn't even hit-test the move. Toggling a checkbox lays out again (instead of only
repainting) when the sheets name `:checked`.

CSS transitions (`moving.rt`): the page keeps when it was shown and what its last layout says of
its transitions, and is laid out again 16 ms later at the soonest while one runs, when its delay
ends, or never: a page at rest waits for its reader and its scripts only. Transitions stand still
while a script is in the middle of something, and go on while another tab loads.

Each step lays the page out as `boxdump` does: the `css` cascade, `visual`'s box properties,
`boxes::layout` and its display list, painted on a `raster::Canvas` with the page scrolled under
the bar; the bar is drawn over the top 36 rows. Images come from the loader's cache, and the
controls' values from the page's scripts (or what was typed, without them).

**The window always answers.** What takes a page long, its scripts and its layout, is done in a
thread of its own, a *turn* at a time (`turn.rt`, `work.rt`): the window hands the page's `Work`
over (its document or engine, fetcher, images, fonts) with all that was asked of it since the last
turn, and takes it back with the page as laid out. It waits up to 120 ms for that, so that most of
what the user does shows at once; after that it goes on, and draws, scrolls and switches tabs over
the page as last laid out. Pictures are drawn in a thread too (`picture.rt`); a scroll that comes
before its picture shows the last one moved. Fetches after the load, a script's or a frame's, are in
the turns. A page without scripts and event handlers starts no engine (`load.rt`), until a click
or a key might matter to one.

Pages load through `loader`, the crate `browse` uses too: it fetches, parses, runs the scripts
until they wait, answers their requests, and fetches the style sheets and images.

**A layout is kept when it would come out the same** (`work::kept`). Background images can only be
fetched once a page's styles are known, and the load's pictures come after the page is shown, so a page
was styled and laid out up to four times as it loaded. Now it is laid out again only if what it was made
from differs: what it reads of the pictures (`boxes::kept`, proved), its style sheets, its fonts, the
window's size and zoom, its controls' values, the focus, what the pointer does, or the document, which
its scripts say they changed. Otherwise the new pictures are drawn on the layout there is. A page with a
transition under way is laid out as it was. The layout made while a page might still get style sheets
starts no transitions; if it is kept, the first change after it starts from it.

**Pages load in the background.** A navigation starts a thread with a fetcher of its own, which
opens the page and puts it, with the fetcher, into a slot the window's loop looks at every
20 ms. Meanwhile the page shown stays and answers scrolling and the
keyboard, a blue strip runs along the bar's lower edge, and the reload button is a cross: it, or
Escape, stops the load (what comes back is dropped). Going somewhere else while a page loads
drops it too.

What goes to the viewer is what changed. The server keeps the frame it last sent and compares the
new one with it, row by row, and sends the bands of rows that differ, each as wide as its
changes. A scroll of the same page is a CopyRect first, the rows that stay moved within the
viewer's own framebuffer, so only the rows that come into view are sent. Rectangles go as ZRLE
if the viewer takes it, else Raw.

Click targets are `boxes::control::hit`: the last box painted under the pixel, as
`document.elementFromPoint` finds it (tested against Chromium: 98% of points agree on the
hand-written pages, see `boxes`).

## What is proved

- `gui` is `#![never_panics]`: no panic, overflow or out-of-bounds index, whatever a viewer
  sends or a page holds. It loops forever by design, waiting for viewers.
- The RFB protocol (`vnc`), layout and painting (`boxes`, `raster`), the bar, keys, text editing
  and frame differences (`shell`) are `#![total]`.

Planted bugs check the code: a scroll farther than the view that moves a negative
number of rows, taking a character off a field's text that never stops (both `shell`), a
textarea's lines split one byte past its value (`boxes`), and trimming the typed address past
its end (`gui`). Two more are in the share of the processor a page gets: its purse never holds
more than its brim (`share::filled`), and a page with something in its purse isn't made to wait
(`share::debt`). All refused. The developer tools' own four are in `devtools`.

Not proved: that what is shown is what a browser would show, and that the window answers in time.
Of memory, what is granted to the pages is proved to stay within its total
([budget/README.md](../budget/README.md)); that the process stays under 1 GB is measured.

## How it is tested

`tests/run_gui_light_tests.py` drives `gui` with pages that take a lot, 41 cases: scripts, promise
jobs, regular expressions, workers, navigations, layouts and drawings that never end, at load and after it
(the window must answer, stop them, say so and go on); endless timers and animations and busy
workers, which must leave the processor alone; loads side by side and behind another tab; a fetch
and a scroll while the page is busy; Escape; a click while the scripts are busy; pages of many
elements, whose time must grow with their size and not its square; and an image, canvases and
nodes that would fill the memory; and tabs that need more together than there is (the oldest
rests and comes back where it was; one typed in stays, and all share the browser's fonts); small pages that grow as they are styled. `tools/light.py` measures the window's memory, CPU and answers on the top sites and on
heavy pages, forty tabs among them. A click that waits for a slow layout shows the strip meanwhile, and a transition
that pointing at something starts is shown to its end at once.

`tests/run_gui_shared_tests.py` has a tab's scripts change cookies without end while another tab's
responses set the same ones: HttpOnly ones must stay, and no other is lost.

`tests/run_gui_kept_tests.py` opens 38 pages whose pictures come after they were laid out, one for each
kind of thing that can come late, and things the user or a script does meanwhile. It counts the layouts
each takes, and compares its frames, pixel for pixel, with those of a layout from scratch. With
`--sites all` it does the second for the top 100 sites' snapshots too.

`tests/run_gui_moving_tests.py` runs transitions in real time: a hovered box, a menu with a delay,
the focus, a script's class, and that a page at rest is not laid out and uses no processor time.

`tests/run_gui_tests.py` starts `gui` against a local site and drives it with the Python RFB
client in `tests/rfb.py`. Pages paint colours at known places, so each case checks pixels and
what the site was asked for. After every step, the framebuffer built from incremental updates
(CopyRect, ZRLE or Raw) must equal a full update of the same moment, which checks the damage and
the copies. 66 cases, all passing (the vncdotool one is skipped without `--vncdo`), among them:

- the first frame; a link, back, forward, reload, Alt+Left; a link without scripts;
- the wheel (with a CopyRect), Page Down, Home, End, and no update when nothing moved; a
  `#fragment` link with no fetch;
- a GET form (typing with Backspace, a checkbox, a select's list, a submit button), Enter in a
  field, a POST form (Tab, a textarea with a new line, Enter on the submit button);
- scripts: a click that restyles, a timer that fires with no input, `fetch`, an `input`
  listener, a script that navigates and back again;
- the address bar (typing, Ctrl+L, Escape, a host without a scheme); an image; an error page and
  recovering from it;
- view source by Ctrl+U (fetched again, tags in their colour), back, a typed `view-source:`
  address and reloading it; the inspector by F12: the body highlighted, the pointer picking an
  element whose margin, padding and content are checked pixel by pixel against the highlight's
  colours blended over the page, a click pinning it, Left to its sibling, Escape closing it;
- a `<noscript>` in the body, hidden while scripts run and shown with `--no-js`; an absolutely
  positioned box drawn over the block in flow beneath it;
- 16-bit, 8-bit and big-endian pixel formats, Raw only; viewers one after another, and one that
  sends junk; a password, wrong and right;
- a page that takes 2.5 s: frames keep coming with the strip and the old page meanwhile, and the
  keyboard works; Escape stops it, and it is dropped when it comes; a new address while it loads
  wins;
- frames, with scripts on and off: a `srcdoc` and a `src` drawn, and a document not drawn that
  refuses the page by `X-Frame-Options: DENY`, by `frame-ancestors 'none'`, by `SAMEORIGIN`
  from another origin, or by `frame-ancestors 'self'` from another origin (which wins over its
  `X-Frame-Options`);
- `:hover` on and off as the pointer enters and leaves, a parent's over its child, `:active`
  while the button is held; a move within one element, or on a page without `:hover`, laying
  nothing out again; `:focus` after a click and after Tab, `:focus-within` on the form,
  `:focus-visible` after Tab and not after a click, `:checked` as a box is toggled;
- frames in frames (src in src, srcdoc in src, src in srcdoc) drawn; a child the parent's own
  `frame-src` refuses, or whose `frame-ancestors 'self'` or `X-Frame-Options: SAMEORIGIN`
  the page fails, not drawn; three levels and no fourth; a document framing itself ends
  within 16 fetches; the 16-frame limit shared by every level; a link in a frame in a frame
  going in its frame (resolved against its URL), `_parent` sending the frame it is in, `_top`
  the window, and a new document refused by the outer frame's own `frame-src` (not fetched) or
  by `X-Frame-Options: SAMEORIGIN` under a page of another origin (not drawn);
- the wheel over a frame scrolling it, not the page; stopping at its end; then scrolling the
  page; a frame no taller than its box passing the wheel on; the offset kept when the page is
  laid out again and dropped when the frame goes to another document; a click in a scrolled
  frame landing on what is drawn there (with scripts and without);
- a link clicked in a frame: with no target it goes in the frame, resolved against the
  frame's own URL, and the page stays; a click beside it does nothing; `target=_top` and
  `<base target=_parent>` send the window; the frame's own name keeps it in the frame; a
  document that refuses to be framed leaves the frame empty (with scripts and without);
- a frame's own web font drawing its text, and not when its own `font-src 'none'` refuses it;
- a frame's own style sheet, image and background image drawn, and an image and a background
  its own `img-src 'none'` refuses not drawn, without that policy becoming the page's (an image a script adds afterwards shows);
  frames' images bounded together (one 4096 × 4096 image five times and as a background: four
  drawn);
- a frame whose document takes 2.5 s: the page shows first, as its scripts leave it or without
  scripts, and the frame's document comes after it, with the pictures;
- with `--vncdo PATH`, [vncdotool](https://github.com/sibson/vncdotool), an independent client,
  clicks a link and captures the screen.

`--show DIR` saves each step's frame as a PNG.

## Limits

- One viewer at a time. The window follows the viewer's size only for a viewer that sends
  SetDesktopSize (ExtendedDesktopSize): the Windows app does; the macOS app doesn't yet.
- The text caret is at the end of a field (no moving it, no selection in a field). Copying to
  the viewer's clipboard is Latin-1 only.
- Layout's limits are `boxes`': no partial opacity, italics or background images, and `fixed` boxes scroll with the page;
  [ROADMAP.md](../ROADMAP.md) has the full list.
- With scripts running, a `<noscript>` in `<body>` is hidden, but one in `<head>` isn't handled:
  the parser, written for a browser without scripts, ends it at its first body element, which
  then shows.
- A page shows once it has all come, with its style sheets and images, not as it arrives; and
  one page loads at a time (its resources one after another).
- macOS Screen Sharing has not been tried with it (only vncdotool, and the Python client).
