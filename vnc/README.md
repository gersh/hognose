# `vnc`: the server side of RFB, in Rattle

The protocol VNC viewers speak (RFB 3.3, 3.7 and 3.8, [RFC 6143](https://www.rfc-editor.org/rfc/rfc6143)),
from the server's side, for the graphical browser (`gui`). The crate does no I/O and is
`#![total]`: it reads the bytes a client sent and writes the bytes to answer with.

```
let mut s = proto::new(width, height, name, password, challenge);   // password b"" for none
socket.write(proto::greeting());                     // "RFB 003.008\n"
s.feed(bytes_read, &mut answer, &mut events);        // as bytes arrive, in any pieces
// events: Ready, Update { incremental, x, y, w, h }, Key { down, sym }, Pointer { buttons, x, y }, Cut(text)
update(&mut out, count);                             // a FramebufferUpdate of `count` rectangles:
raw(&mut out, pixels, width, height, rect, s.state.format);
copy_rect(&mut out, rect, src_x, src_y, width, height);
zrle::zrle(&mut out, pixels, width, height, rect, s.state.format, &mut s.state.zlib_started);
```

Pixels are `0x00RRGGBB`, as `raster` paints them; each encoder converts them to the pixel format
the client set (any true-colour format of 8, 16 or 32 bits a pixel, either byte order).

## What it does

- The handshake: versions 3.3, 3.7 and 3.8 (a client asking for a later minor version is served
  3.8, as the RFC says), security type None, or VNC Authentication when there is a password
  (`des.rt`: DES on the 16-byte challenge, with the key's bits mirrored as VNC does), and the
  reasons for a refusal in 3.8.
- The client's messages: SetPixelFormat, SetEncodings (which of ZRLE, CopyRect, DesktopSize and
  ExtendedDesktopSize it takes), FramebufferUpdateRequest, KeyEvent, PointerEvent, ClientCutText
  and SetDesktopSize (the client's window size, with its screens skipped). Messages are
  buffered until whole, whatever pieces they arrive in.
- Updates in Raw, CopyRect and ZRLE. ZRLE tiles of 64×64 pick the smallest of raw, solid,
  packed palette (2 to 16 colours), plain RLE and palette RLE; compact pixels (CPIXEL) when the
  format allows; and the zlib stream is stored blocks (no compression), one stream for the
  connection as ZRLE requires. Also DesktopSize, ExtendedDesktopSize (one screen; reason and
  status as the extension defines), Bell and ServerCutText.
- A malformed or unsupported message (a colour-map pixel format, an unknown message type) closes
  the session rather than misreading the bytes after it. The buffer is bounded: the longest
  message kept is `MAX_MESSAGE` bytes (a SetEncodings of 65,535 encodings), and a cut text longer
  than 64 KiB is skipped as it arrives.

Not supported: colour-map formats, Hextile, RRE, Tight and the other encodings, and the
protocol's extensions. The zlib stream isn't compressed, so ZRLE saves only what its tiles
save (on a page, mostly solid and palette tiles, so a lot).

## What is proved

Totality: no panic, no overflow, no index out of bounds, and termination, whatever a client sends
and in whatever pieces; rectangles are clipped to the framebuffer (`clip` ensures it).

Not proved: that the bytes are RFB's. The tests check that. VNC Authentication is weak (DES, an
8-character password) and only keeps out the casual: `gui` listens on 127.0.0.1 unless told
otherwise.

Two planted bugs in `tests/planted_bugs.py`, SetPixelFormat read before its 20 bytes have come
and a ZRLE run measured one past the tile, are both refused.

## How it is tested

`vncdump` is a CLI that plays the server's side of a session from a script on stdin (a line
`WIDTH HEIGHT CHUNK PASSWORD`, then the client's bytes, fed `CHUNK` bytes at a time) and prints
what the server sends: a test pattern for each update request, and each key, pointer or cut text
echoed back as a ServerCutText.

`tests/rfb.py` is an RFB client in Python, written from the RFC: the handshake (DES with the
`cryptography` package), pixel formats, and the Raw, CopyRect, ZRLE and DesktopSize decoders.
`tests/run_vnc_tests.py` drives `vncdump` with it, 901 cases with `--fuzz 600`, all passing:

- the handshake for 4 client versions × 3 passwords; a wrong password, a bad security type, a
  client that isn't RFB, a colour-map format, an unknown message;
- 9 pixel formats × 4 encoding sets × several chunk sizes, every pixel decoded and compared
  with the pattern;
- a large ZRLE update, a cut text too long to keep, and 600 random scripts and junk inputs
  (the server answers, or closes, and never stops).

`tests/run_gui_tests.py` then drives the real browser over a socket with the same client, and
one case uses [vncdotool](https://github.com/sibson/vncdotool), an independent client.
