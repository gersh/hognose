# `x11`: the client side of the X protocol, in Rattle

What the graphical browser (`gui --x11`) needs of the X Window System core protocol to show
itself in a window of its own on Linux: the connection setup, a window with a title and a close
button, pictures put into it, and the server's events. The crate does no I/O and is `#![total]`:
it builds the bytes of requests and reads the bytes the server sends.

```
x11::setup_request(&mut out, cookie);            // little-endian, 11.0, MIT-MAGIC-COOKIE-1 if any
match x11::setup_reply(bytes) { Done(setup, used) => .., Refused(why) => .., More => .. }
x11::create_window(&mut out, id, setup.root, setup.visual, w, h);
x11::put_image(&mut out, window, gc, pixels, width, (x, y, w, h), setup.max_request);
client.feed(bytes, &mut events);                 // Key { down, sym }, Button, Motion, Expose, Size, Close, Error
```

Pixels are `0x00RRGGBB`, as `raster` paints them, sent as ZPixmap images of depth 24 at 32 bits a
pixel, least significant byte first, in strips that fit the server's longest request.

## What it does

- The setup: the display number from `DISPLAY` (`:N`, `:N.S`, `host:N`), the MIT-MAGIC-COOKIE-1
  for it from an Xauthority file (one for that display, or for any), the reply's resource IDs,
  root window and visual, longest request and key codes, and the server's reason when it refuses.
- Requests: CreateWindow (white, with key, button, motion, exposure and structure events),
  ChangeProperty (the title, and WM_PROTOCOLS so the window manager's close button asks rather
  than cuts the connection), InternAtom, GetKeyboardMapping, CreateGC, MapWindow, PutImage, and
  for the clipboard SetSelectionOwner, ConvertSelection, GetProperty and SendEvent (a
  SelectionNotify); for the pointer's shape OpenFont, CreateGlyphCursor (the cursor font's arrow,
  hand and text bar) and ChangeWindowAttributes.
- The server's messages, buffered until whole: key presses and releases turned into keysyms by
  the keyboard map (the second keysym with Shift, or a letter's capital), button presses and
  releases (the wheel is buttons 4 and 5), motion, the last of a run of exposures, a new size
  (ConfigureNotify), the window manager's WM_DELETE_WINDOW, errors, the selection's events
  (SelectionRequest, SelectionNotify, SelectionClear), and the replies awaited, in the order their
  requests were sent (atoms, the keyboard map, the pasted property).

## What is proved

- Totality: no panic, no overflow, no index out of bounds, termination, whatever the server or
  the Xauthority file sends. A reply is kept whole only up to `MAX_REPLY` bytes; a longer one
  ends the session rather than growing the buffer.

Not proved: that the requests are the ones the protocol describes. The tests check them against
a real server.

## How it is tested

`tests/run_x11_tests.py` runs `gui --x11` on Xvfb and acts on it with XTEST through python-xlib,
reading pixels back from the server: the page is drawn under the bar, typing shows in a field, a
click follows a link, the wheel scrolls both ways, a new window size lays the page out again, the
window manager's close ends the browser, and a server that wants a cookie is answered with the
Xauthority file's and refuses a client without one, Ctrl+V pastes another client's clipboard
into a field, another client pastes what Ctrl+C copied, and the pointer is a hand over a link
and a text bar over a field and the address (its image read back with XFixes). Seven planted bugs are caught: buttons
numbered one off (typing, the link and the wheel fail), ConfigureNotify ignored (the resize
fails), the cookie not sent (the server refuses), the close ignored, Ctrl+V not asking for the
clipboard, requests for it answered with nothing, and the shape never changed.

## Not yet

The PRIMARY selection (middle-button paste), clipboard text longer than about 64 KB (INCR), `cursor`'s images
and its rarer shapes (shown as the arrow), keyboards with more than Shift's level (AltGr),
input methods, and servers whose screens have no 24-bit TrueColor visual stored in 32 bits.
