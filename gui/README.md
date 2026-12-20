# `gui`: the graphical browser, over VNC

```bash
bazel build -c opt //gui
bazel-bin/gui/gui https://example.com/
```

Then connect a VNC viewer to `127.0.0.1:5900`: on a Mac, Finder's Go, Connect to Server, and
`vnc://localhost:5900`; on Linux, for example, `vncviewer localhost:5900`. Options:

| | |
|---|---|
| `--listen ADDRESS:PORT` | where to listen (127.0.0.1:5900); `0.0.0.0:5900` lets other machines in |
| `--size WxH` | the window, 1024×768 unless told (at least 200×100, at most 4096×4096) |
| `--fonts DIR` | the DejaVu fonts: `third_party/dejavu` or `/usr/share/fonts/truetype/dejavu` unless told |
| `--engine FILE` / `--no-js` | the page engine for scripts (`HOGNOSE_ENGINE`, else `jsdom/engine/engine.wasm`), or none |
| `--helper DIR`, `--cookies FILE` | as `browse` has them: the https helper, and a file to keep cookies in |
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
- **History:** Alt+Left and Alt+Right (or Cmd+[ and Cmd+]), Backspace for back when no field has
  the keyboard; F5 or Ctrl+R reloads.
- **Scripts** run as in `browse --js`: the page's scripts load, then clicks and typing are
  their events (`click`, `input`, `change`, `submit`), and links and forms are followed through
  them, so `preventDefault()` works. Their timers keep running while nobody types: the server
  waits on the socket only until the next timer is due, and an update the viewer asked for is
  sent when the scripts change the page. `fetch` and `XMLHttpRequest` go to the page's origin.
- Without scripts (`--no-js`, or no engine), links are followed and fields can be typed in, but
  forms are not sent: that is the scripts' job here.

## How it works

Each step lays the page out as `boxdump` does: the `css` cascade, `visual`'s box properties,
`boxes::layout` and its display list, painted on a `raster::Canvas` with the page scrolled under
the bar; the bar is drawn over the top 36 rows. Images come from the loader's cache, and the
controls' values from the page's scripts (or what was typed, without them).

Pages load through `loader`, the crate `browse` uses too: it fetches, parses, runs the scripts
until they wait, answers their requests, and fetches the style sheets and images.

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

Four planted bugs check the new code: a scroll farther than the view that moves a negative
number of rows, taking a character off a field's text that never stops (both `shell`), a
textarea's lines split one byte past its value (`boxes`), and trimming the typed address past
its end (`gui`). All refused.

Not proved: that what is shown is what a browser would show. The tests check that.

## How it is tested

`tests/run_gui_tests.py` starts `gui` against a local site and drives it with the Python RFB
client in `tests/rfb.py`. Pages paint colours at known places, so each case checks pixels and
what the site was asked for. After every step, the framebuffer built from incremental updates
(CopyRect, ZRLE or Raw) must equal a full update of the same moment, which checks the damage and
the copies. 20 cases, all passing:

- the first frame; a link, back, forward, reload, Alt+Left; a link without scripts;
- the wheel (with a CopyRect), Page Down, Home, End, and no update when nothing moved; a
  `#fragment` link with no fetch;
- a GET form (typing with Backspace, a checkbox, a select's list, a submit button), Enter in a
  field, a POST form (Tab, a textarea with a new line, Enter on the submit button);
- scripts: a click that restyles, a timer that fires with no input, `fetch`, an `input`
  listener, a script that navigates and back again;
- the address bar (typing, Ctrl+L, Escape, a host without a scheme); an image; an error page and
  recovering from it;
- 16-bit, 8-bit and big-endian pixel formats, Raw only; viewers one after another, and one that
  sends junk; a password, wrong and right;
- with `--vncdo PATH`, [vncdotool](https://github.com/sibson/vncdotool), an independent client,
  clicks a link and captures the screen.

`--show DIR` saves each step's frame as a PNG.

## Limits

- One viewer at a time, and the window's size is fixed (no DesktopSize changes).
- The text caret is at the end of a field (no moving it, no selection), and there is no copying
  out to the viewer's clipboard.
- Layout's limits are `boxes`': no positioning, `overflow` clipping, grid or italics.
- Pages load while the viewer waits: a slow page freezes the window until it comes.
- macOS Screen Sharing has not been tried with it (only vncdotool, and the Python client).
