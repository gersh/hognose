# `storage`: `localStorage`, in Rattle

Each origin's Web Storage (HTML §12.2): its items in the order they were first set, and the bytes
they take. The browser keeps a `Store` of areas, lends a page its own origin's `Area` while the
page's scripts run (`take`, then `put`), and writes the store to a file with `--storage FILE`
(`to_text`, `from_text`: a line an item, `ORIGIN TAB KEY TAB VALUE`, key and value in hex).

The crate is `#![total]`: no panic, overflow or out-of-bounds index, and every function returns,
on any input. Proved: an area's byte count stays within `QUOTA` (5,000,000) through `set`,
`remove`, `clear` and `from_text`, and `set` refuses what would go past it, so the page sees a
`QuotaExceededError`. Not proved, but held by the code's shape: a page reaches only the area it
was lent, the one for its own origin (`origin_key` of its URL).

Limits: an origin's key is its URL's scheme, host and port, so every `file:` page shares one
area; at most 1,024 origins are kept, and the one used longest ago goes first.
