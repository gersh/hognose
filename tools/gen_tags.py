#!/usr/bin/env python3
"""Generates html/src/tags.rt: the tag names the tree builder knows, and the name tables of §13.2.6.

The tables are from the WHATWG HTML Living Standard, © WHATWG (Apple, Google, Mozilla, Microsoft),
licensed under CC BY 4.0.
"""

import sys

TAGS = """a abbr address annotation-xml applet area article aside audio b base basefont bdi bdo bgsound big
blockquote body br button canvas caption center cite code col colgroup data datalist dd del desc details
dfn dialog dir div dl dt em embed fieldset figcaption figure font footer foreignobject form frame frameset
h1 h2 h3 h4 h5 h6 head header hgroup hr html i iframe image img input ins kbd keygen label legend li link
listing main malignmark map mark marquee math menu meta meter mglyph mi mn mo ms mtext nav nobr noembed
noframes noscript object ol optgroup option output p param picture plaintext pre progress q rb rp rt rtc
ruby s samp script search section select selectedcontent slot small source span strike strong style sub
summary sup svg table tbody td template textarea tfoot th thead time title tr track tt u ul var video wbr
xmp""".split()

SVG_TAGS = """altGlyph altGlyphDef altGlyphItem animateColor animateMotion animateTransform clipPath feBlend
feColorMatrix feComponentTransfer feComposite feConvolveMatrix feDiffuseLighting feDisplacementMap
feDistantLight feDropShadow feFlood feFuncA feFuncB feFuncG feFuncR feGaussianBlur feImage feMerge
feMergeNode feMorphology feOffset fePointLight feSpecularLighting feSpotLight feTile feTurbulence
foreignObject glyphRef linearGradient radialGradient textPath""".split()

SVG_ATTRS = """attributeName attributeType baseFrequency baseProfile calcMode clipPathUnits diffuseConstant
edgeMode filterUnits glyphRef gradientTransform gradientUnits kernelMatrix kernelUnitLength keyPoints
keySplines keyTimes lengthAdjust limitingConeAngle markerHeight markerUnits markerWidth maskContentUnits
maskUnits numOctaves pathLength patternContentUnits patternTransform patternUnits pointsAtX pointsAtY
pointsAtZ preserveAlpha preserveAspectRatio primitiveUnits refX refY repeatCount repeatDur
requiredExtensions requiredFeatures specularConstant specularExponent spreadMethod startOffset
stdDeviation stitchTiles surfaceScale systemLanguage tableValues targetX targetY textLength viewBox
viewTarget xChannelSelector yChannelSelector zoomAndPan""".split()

# How html5lib-tests prints a namespaced attribute: prefix, a space, the local name.
FOREIGN_ATTRS = {
    "xlink:actuate": "xlink actuate", "xlink:arcrole": "xlink arcrole", "xlink:href": "xlink href",
    "xlink:role": "xlink role", "xlink:show": "xlink show", "xlink:title": "xlink title",
    "xlink:type": "xlink type", "xml:lang": "xml lang", "xml:space": "xml space", "xmlns": "xmlns",
    "xmlns:xlink": "xmlns xlink",
}

QUIRKY_PREFIXES = """+//Silmaril//dtd html Pro v0r11 19970101//
-//AS//DTD HTML 3.0 asWedit + extensions//
-//AdvaSoft Ltd//DTD HTML 3.0 asWedit + extensions//
-//IETF//DTD HTML 2.0 Level 1//
-//IETF//DTD HTML 2.0 Level 2//
-//IETF//DTD HTML 2.0 Strict Level 1//
-//IETF//DTD HTML 2.0 Strict Level 2//
-//IETF//DTD HTML 2.0 Strict//
-//IETF//DTD HTML 2.0//
-//IETF//DTD HTML 2.1E//
-//IETF//DTD HTML 3.0//
-//IETF//DTD HTML 3.2 Final//
-//IETF//DTD HTML 3.2//
-//IETF//DTD HTML 3//
-//IETF//DTD HTML Level 0//
-//IETF//DTD HTML Level 1//
-//IETF//DTD HTML Level 2//
-//IETF//DTD HTML Level 3//
-//IETF//DTD HTML Strict Level 0//
-//IETF//DTD HTML Strict Level 1//
-//IETF//DTD HTML Strict Level 2//
-//IETF//DTD HTML Strict Level 3//
-//IETF//DTD HTML Strict//
-//IETF//DTD HTML//
-//Metrius//DTD Metrius Presentational//
-//Microsoft//DTD Internet Explorer 2.0 HTML Strict//
-//Microsoft//DTD Internet Explorer 2.0 HTML//
-//Microsoft//DTD Internet Explorer 2.0 Tables//
-//Microsoft//DTD Internet Explorer 3.0 HTML Strict//
-//Microsoft//DTD Internet Explorer 3.0 HTML//
-//Microsoft//DTD Internet Explorer 3.0 Tables//
-//Netscape Comm. Corp.//DTD HTML//
-//Netscape Comm. Corp.//DTD Strict HTML//
-//O'Reilly and Associates//DTD HTML 2.0//
-//O'Reilly and Associates//DTD HTML Extended 1.0//
-//O'Reilly and Associates//DTD HTML Extended Relaxed 1.0//
-//SQ//DTD HTML 2.0 HoTMetaL + extensions//
-//SoftQuad Software//DTD HoTMetaL PRO 6.0::19990601::extensions to HTML 4.0//
-//SoftQuad//DTD HoTMetaL PRO 4.0::19971010::extensions to HTML 4.0//
-//Spyglass//DTD HTML 2.0 Extended//
-//Sun Microsystems Corp.//DTD HotJava HTML//
-//Sun Microsystems Corp.//DTD HotJava Strict HTML//
-//W3C//DTD HTML 3 1995-03-24//
-//W3C//DTD HTML 3.2 Draft//
-//W3C//DTD HTML 3.2 Final//
-//W3C//DTD HTML 3.2//
-//W3C//DTD HTML 3.2S Draft//
-//W3C//DTD HTML 4.0 Frameset//
-//W3C//DTD HTML 4.0 Transitional//
-//W3C//DTD HTML Experimental 19960712//
-//W3C//DTD HTML Experimental 970421//
-//W3C//DTD W3 HTML//
-//W3O//DTD W3 HTML 3.0//
-//WebTechs//DTD Mozilla HTML 2.0//
-//WebTechs//DTD Mozilla HTML//""".split("\n")

QUIRKY_PUBLIC = ["-//W3O//DTD W3 HTML Strict 3.0//EN//", "-/W3C/DTD HTML 4.0 Transitional/EN", "HTML"]


def variant(name):
    return "".join(part.capitalize() for part in name.replace("-", " ").split())


def lit(s):
    out = 'b"'
    for ch in s.encode():
        if ch in (0x22, 0x5c):
            out += "\\" + chr(ch)
        elif 32 <= ch < 127:
            out += chr(ch)
        else:
            out += "\\x%02x" % ch
    return out + '"'


def main():
    w = []
    p = w.append
    p("//! The tag names the tree builder knows, and the name tables of §13.2.6. Generated by")
    p("//! tools/gen_tags.py; do not edit. The tables are from the WHATWG HTML Living Standard,")
    p("//! © WHATWG (Apple, Google, Mozilla, Microsoft), licensed under CC BY 4.0.")
    p("")
    p("/// A lowercase tag name that some rule names; `Other` for the rest.")
    p("#[derive(Clone, Copy, Drop, PartialEq)]")
    p("pub enum Tag {")
    for t in TAGS:
        p("    %s," % variant(t))
    p("    Other,")
    p("}")
    p("")
    p("/// The tag a lowercase name stands for.")
    p("pub fn tag_of(name: &[u8]) -> Tag {")
    p("    match name {")
    for t in TAGS:
        p("        %s => Tag::%s," % (lit(t), variant(t)))
    p("        _ => Tag::Other,")
    p("    }")
    p("}")
    p("")
    p("/// The lowercase name of a tag, empty for `Other`.")
    p("pub fn name_of(tag: Tag) -> &'static [u8] {")
    p("    match tag {")
    for t in TAGS:
        p("        Tag::%s => %s," % (variant(t), lit(t)))
    p('        Tag::Other => b"",')
    p("    }")
    p("}")
    p("")
    p("/// The SVG element name for a lowercase tag name, where the case differs.")
    p("pub fn svg_tag(name: &[u8]) -> Option<&'static [u8]> {")
    p("    match name {")
    for t in SVG_TAGS:
        p("        %s => Some(%s)," % (lit(t.lower()), lit(t)))
    p("        _ => None,")
    p("    }")
    p("}")
    p("")
    p("/// The SVG attribute name for a lowercase attribute name, where the case differs.")
    p("pub fn svg_attribute(name: &[u8]) -> Option<&'static [u8]> {")
    p("    match name {")
    for t in SVG_ATTRS:
        p("        %s => Some(%s)," % (lit(t.lower()), lit(t)))
    p("        _ => None,")
    p("    }")
    p("}")
    p("")
    p("/// A namespaced attribute of foreign content, as `prefix local-name`.")
    p("pub fn foreign_attribute(name: &[u8]) -> Option<&'static [u8]> {")
    p("    match name {")
    for k, v in FOREIGN_ATTRS.items():
        p("        %s => Some(%s)," % (lit(k), lit(v)))
    p("        _ => None,")
    p("    }")
    p("}")
    p("")
    p("/// The public identifiers (lowercase) whose prefix puts a document in quirks mode.")
    p("pub fn quirky_prefixes() -> &'static [&'static [u8]] {")
    p("    &[")
    for t in QUIRKY_PREFIXES:
        p("        %s," % lit(t.lower()))
    p("    ]")
    p("}")
    p("")
    p("/// The public identifiers (lowercase) that put a document in quirks mode.")
    p("pub fn quirky_public_ids() -> &'static [&'static [u8]] {")
    p("    &[")
    for t in QUIRKY_PUBLIC:
        p("        %s," % lit(t.lower()))
    p("    ]")
    p("}")
    sys.stdout.write("\n".join(w) + "\n")


main()
