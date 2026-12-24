# `xml`: an XML parser, in Rattle

Parses XML 1.0 with namespaces into the `html` crate's `Dom`, for `DOMParser` and for frames that
load an XML document. It doesn't validate. The crate is `#![total]`: no panic, overflow or
out-of-bounds index, and every function returns, on any input.

```
parse(s) -> Parsed { dom, ok }      // s is UTF-8; ok is false for a parsererror document
```

What it reads:

- elements and attributes, with `xmlns` and `xmlns:p` declarations in scope. An element in the
  XHTML, SVG or MathML namespace with no prefix becomes an `html` element of that namespace; any
  other is `Ns::Other`, named `URI NUL QNAME`;
- `&lt;`, `&gt;`, `&amp;`, `&quot;`, `&apos;` and character references. White space in an
  attribute value becomes a space;
- comments, CDATA sections, processing instructions and the XML declaration;
- a document type declaration, with its public and system ids. An internal subset is skipped,
  and its entities aren't defined.

A document that isn't well-formed gives a document with one `parsererror` element, as browsers
do for `DOMParser`. The checks: one root element, end tags that match, no repeated attribute
(by name, or by namespace and local name), prefixes that are declared, the `xml` and `xmlns`
prefixes and namespaces used only for each other, no `--` in a comment, no `]]>` in text, no `<`
in an attribute value, references that are known and code points that are allowed, and a
declaration with a version.

The browser's tree has no node for a processing instruction or a CDATA section, so they are
comments: one with data `NUL TARGET NUL DATA` is a processing instruction, and one with data
`NUL NUL DATA` a CDATA section. The page engine's prelude turns them into its own nodes. The tree
keeps only attributes' qualified names, and the prelude works out their namespaces from the
declarations. Attributes are in the order browsers list them: the default namespace's
declaration, the prefixes' declarations, then the rest.

## Tests

`python3 tests/run_xml_tests.py [RANDOM [SEED]]` parses each case with `DOMParser`, in `jspage`
and in Chromium, and compares a dump of the documents: every node's type, name, namespace, prefix,
local name, attributes (with their namespaces) and data. A document that isn't well-formed counts
as one result, since the two error documents differ. The cases are 72 hand-made ones and RANDOM
random documents, a sixth of them broken on purpose.

| Run | Result |
|---|---|
| 1,000 random, seeds 1, 2 and 3 | **3,216/3,216** match Chromium |

## What's missing

- Entities declared in a DTD, and default attribute values from one. An internal subset is
  skipped, so a document that uses its entities isn't well-formed here.
- Encodings other than UTF-8: the text has been decoded before it gets here.
- Characters that XML forbids (most C0 controls, U+FFFE, U+FFFF) are accepted in text.
- Line and column numbers in the error document.
