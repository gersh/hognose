# `budget`: one account for the memory the pages take

The graphical browser's pages share one `Account`: 780 MiB, so that the whole process stays
under 1 GB (10⁹ bytes) with the program, its fonts, the window's pictures, stacks and the
allocator beside them. Everything a page can make large holds a grant from it.

- `account.rt`: `Account` and `Grant`. `settle` makes a grant one of so many bytes, or of as many
  as there are; `close` takes it back. Total.
- `share.rt`: `Share`, a grant for the browser's threads: the account is behind a lock, and the
  grant is given back when what holds it is dropped.
- `room.rt`: `Room`, what the holders use: a share that grows as they do (`need`, `append`), or a
  bound that never changes, for the text browser and the tools, which have no account.

## What is proved

- **Grants and what is left add up to the total**, whatever is granted, settled and taken back:
  `Account::whole`, an invariant of every account, one behind the lock too. So no byte is granted
  twice or lost, and the grants together are never more than the total (`within`).
- **Settling or closing one grant leaves every other as it was** (`settle`, `close`).
- **A room is never of more than its grant** (`Room::granted`), and what `need` and `append` let
  a holder keep fits its room.
- **Each holder's bytes are bounded by its room**, in the holder's crate:

| Holder | Where | Proved |
|---|---|---|
| a response as it is read | `net::read_response`, `net::https::request` | its length is at most its room |
| the HTTP cache | `loader::shared` | what it is given back with is at most its room; `cache` proves that it stays under `MAX_BYTES` |
| the pictures a page shows | `loader::Pictures` | the bytes of their pixels, all together, are at most their room (an invariant) |
| pixels of scripts' images and canvases | `jsdom::images::add`, `jsdom::canvas` | an image or a resized canvas that is let in leaves them within `Page::pixel_room` |
| nodes, text and attributes | `html::Dom::try_add`, `jsdom::room::charge` | no node is added past `Dom::limit`; what is charged stays within `Page::room` |
| the page engine's memory | `wasm::runtime::grow` | a memory is never grown past the limit the embedder set |

## What isn't proved, only measured

- That the process stays under 1 GB. `tools/light.py` measures it.
- **What a layout takes.** Before it, an estimate for the document (`boxes::room::estimate`); as it
  goes, what it makes besides is counted: generated content, declared properties, custom
  properties, computed values that no other element has, what is drawn, frames
  (`css::stop::Stop::take`). Without room for more it ends, as one that takes too long does.
- **What a node, an attribute and those take** (`html::NODE`, `html::ATTRIBUTE`, `boxes::room`'s
  costs and the like): estimates, set about what was measured. The bytes of a node's text
  are counted, what the allocator rounds them up to isn't.
- **That a share's own number is its grant's**: `Share` keeps what `settle` answered, and the
  account is behind a lock, where no contract of a share can speak of it.
- **That a holder asks at all**: the glue in `loader::memory` and `gui::room` that hands rooms to
  the holders waits on locks and threads, so it is `#[unconfined]`, and only what is said above
  is stated of it. A script's step runs in the script engine, which asks no one: it is
  lent room before the step, and what it didn't use is taken back after. Only the proved interpreter
  makes the engine's memory larger, up to the limit it is given; native code can't (`wasm::native`).
- **What no grant counts**: the program and its fonts, web fonts once decoded, stacks, the
  window's own pictures, glyph caches, and the allocator's own overhead and free lists.

## When there is no more

| What | What happens |
|---|---|
| nodes, text or attributes by a script | the call throws `InternalError: out of memory`, which can be caught |
| the engine's memory | QuickJS's own out-of-memory error, which ends the script |
| a canvas | it draws nothing, as one that is too large |
| a picture | it is shown as one that didn't load |
| a response | the fetch fails (`TooLarge`) |
| the HTML | the parser adds no more nodes, and a notice says that part of the page is left out |
| a layout | the page stays as it was last laid out, with a notice, and is tried again when it changes |

Before that, tabs behind give back what they hold, the one shown the longest ago first
(`gui::room`, in [gui/README.md](../gui/README.md)).

Planted bugs (`tests/planted_bugs.py`): a grant taken back that the account doesn't get, an
account that grants a byte more than it has, a grant settled that swaps the bytes of two others,
a room of more than its grant, holders that ask for
less than they keep (a response, a page's pictures), and one for each of the other holders above.
All refused.
