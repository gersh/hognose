# `csp`: Content Security Policy, in Rattle

What a page's Content Security Policy (CSP Level 3) lets it load and run. The loader keeps the
top-level page's policies (its `Content-Security-Policy` headers and `<meta http-equiv>`
elements; `loader/src/policy.rt`) and asks this crate before:

- each external script (`script-src-elem`, `script-src`, `default-src`), style sheet
  (`style-src-elem`, `style-src`, `default-src`), image, `data:` included (`img-src`), and
  script request (`connect-src`);
- each frame's `src` (`frame-src`, `child-src`, `default-src`), and whether the document a
  frame fetched agrees to be shown in this page: its own policies' `frame-ancestors`
  (`ancestors`; no fallback, and `'none'` refuses every page), and without one its
  `X-Frame-Options` (`loader/src/frames.rt`);
- each of the page's inline scripts and `<style>` elements, by its nonce or `'unsafe-inline'`;
- the page's `style` attributes (`style-src-attr`, `style-src`, `default-src`), by
  `'unsafe-inline'` alone: where they're blocked the loader marks the document
  (`Dom::inline_styles`), and every reader of `style` attributes (the cascades, SVG, the
  inspector) asks `Dom::style_attribute`, which then gives nothing. As in Chromium, the
  attribute stays in the document for scripts, `setAttribute('style', ...)` is blocked too, and
  a script's changes through `element.style` still apply (`Dom::cssom_styles`);
- and, through the page engine (the `POLICY` call), each inline script a script inserts, each
  event handler attribute, each `javascript:` URL, and code made from strings: without
  `'unsafe-eval'`, the page's `eval`, `Function` and the async and generator function
  constructors throw an `EvalError`, and a timer given a string does nothing. Event handler
  attributes are checked against `script-src-attr`, then `script-src` and `default-src`.

Every policy must allow a load. `add` parses a header's value (several policies, apart by
commas; a directive named twice counts once). Sources: `'self'`, `*`, schemes (`https:`), hosts
(`example.com`, `*.example.com`, a port or `*`, a path), `'unsafe-inline'`, nonces; `'none'`
is no source at all. A hash source turns `'unsafe-inline'` off but matches no inline code.

The crate is `#![total]`. Proved:

- a directive with no sources (`'none'`) allows no load, no inline code and no `eval`
  (`list_allows`, `inline_allows`, `eval_allows`);
- `'self'` lets in only the page's scheme, or `https:` for an `http:` page (`source::matches`);
- `*` lets in only `http:`, `https:` and the page's own scheme, so never `data:` or `blob:` on
  a web page;
- `'unsafe-inline'`, `'unsafe-eval'`, nonces, hashes and keywords this doesn't know match no URL.
- `allows` keeps the spec in `specs/Lib.antt`, written from CSP §6.6.2 and §6.7.2: it lets a URL
  in only if, for every policy, the directive that governs the kind (`governing`, the first of
  §6.8.3's fallback list that the policy has, each named by `fallback`) has a source that
  `Matches` the URL, or the policy has none of those directives. `Matches` is §6.7.2.5–9: a
  scheme source by scheme (`http:` lets in `https:`), `'self'` by origin (or the `https:`
  upgrade of the page's own host), a host source by scheme, host (`*` any, `*.example.com`
  only hosts under it), port (the scheme's default when none is written, `*` any) and path
  (a prefix ending in `/`, else the whole path). Origins are `cors::specs::SameOrigin`.

`gate` is what a script's request goes through, on every hop, from `net::send` (`net::Origin`'s
`gate`): `hop` says whether the request may go to a URL and whether its cookies go with it. Proved:
it lets a hop through only if `allows` does for the gate's kind, a `same-origin` mode request
only to the page's own origin, and cookies only with the `include` credentials mode or with
`same-origin` to the page's own origin. A `Gate` is made only by `gate::gate` (its fields are
the crate's). Before it, a script's request was checked at its first URL only: a fetch the
policy allowed could be redirected anywhere, a `same-origin` mode request could be redirected to
another origin, and a same-origin request took its cookies along (the live tests' three
redirect cases).

Eleven planted bugs check that the prover bites (`tests/planted_bugs.py csp`).

Not done: `'unsafe-hashes'` (a hash for an attribute's code), `WebAssembly` compiling isn't refused (the engine
has none), media isn't loaded so its directives don't come up, there are no
reports (`report-uri`, `report-to`), `Content-Security-Policy-Report-Only` is ignored, and
`'strict-dynamic'` is a source that matches nothing. Scripts that scripts insert with a `src`
aren't loaded at all.
