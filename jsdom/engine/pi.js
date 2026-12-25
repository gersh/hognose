  // ---- Processing instruction attributes (DOM Standard, "ProcessingInstruction") -------------
  // A processing instruction's attribute map is what the rules for parsing pseudo-attributes
  // (xml-stylesheet §2) find in its data, or nothing if they fail. Setting one writes the data
  // from the map. Data written so parses back to the same map, so the map is always found
  // from the data here, rather than kept.

  // XML's Name and Char productions.
  const XML_NAME = /^[:A-Z_a-z\u00C0-\u00D6\u00D8-\u00F6\u00F8-\u02FF\u0370-\u037D\u037F-\u1FFF\u200C-\u200D\u2070-\u218F\u2C00-\u2FEF\u3001-\uD7FF\uF900-\uFDCF\uFDF0-\uFFFD\u{10000}-\u{EFFFF}][-.0-9:A-Z_a-z\u00B7\u00C0-\u00D6\u00D8-\u00F6\u00F8-\u037D\u037F-\u1FFF\u200C-\u200D\u203F-\u2040\u2070-\u218F\u2C00-\u2FEF\u3001-\uD7FF\uF900-\uFDCF\uFDF0-\uFFFD\u{10000}-\u{EFFFF}]*$/u;
  const XML_CHARS = /^[\t\n\r\u0020-\uD7FF\uE000-\uFFFD\u{10000}-\u{10FFFF}]*$/u;
  const isXmlChar = (cp) => cp === 9 || cp === 10 || cp === 13 || (cp >= 0x20 && cp <= 0xD7FF)
    || (cp >= 0xE000 && cp <= 0xFFFD) || (cp >= 0x10000 && cp <= 0x10FFFF);
  const PREDEFINED = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" };

  // The pseudo-attributes of `data`, in order, or null if it doesn't match PseudoAtts or a name
  // comes twice.
  function pseudoAttributes(data) {
    const cps = Array.from(data);
    const space = (c) => c === ' ' || c === '\t' || c === '\r' || c === '\n';
    const out = new Map();
    let i = 0;
    while (i < cps.length && space(cps[i])) i++;
    while (i < cps.length) {
      let j = i;
      while (j < cps.length && !space(cps[j]) && cps[j] !== '=') j++;
      const name = cps.slice(i, j).join('');
      if (!XML_NAME.test(name) || out.has(name)) return null;
      i = j;
      while (i < cps.length && space(cps[i])) i++;
      if (cps[i] !== '=') return null;
      i++;
      while (i < cps.length && space(cps[i])) i++;
      const quote = cps[i];
      if (quote !== '"' && quote !== "'") return null;
      i++;
      let value = '';
      for (;;) {
        if (i >= cps.length) return null;
        const c = cps[i];
        if (c === quote) { i++; break; }
        if (c === '<') return null;
        if (c === '&') {
          const end = cps.indexOf(';', i);
          if (end < 0) return null;
          const ref = cps.slice(i + 1, end).join('');
          let m;
          if ((m = /^#([0-9]+)$/.exec(ref)) || (m = /^#x([0-9A-Fa-f]+)$/.exec(ref))) {
            const cp = ref[1] === 'x' ? parseInt(m[1], 16) : parseInt(m[1], 10);
            if (!isXmlChar(cp)) return null;
            value += String.fromCodePoint(cp);
          } else if (Object.hasOwn(PREDEFINED, ref)) {
            value += PREDEFINED[ref];
          } else {
            return null;
          }
          i = end + 1;
          continue;
        }
        if (!isXmlChar(c.codePointAt(0))) return null;
        value += c;
        i++;
      }
      out.set(name, value);
      // Another pseudo-attribute needs white space before it.
      if (i < cps.length && !space(cps[i])) return null;
      while (i < cps.length && space(cps[i])) i++;
    }
    return out;
  }
  const piAttributes = (pi) => pseudoAttributes(pi.data) || new Map();
  // "Update data from attributes".
  function writeAttributes(pi, map) {
    const parts = [];
    for (const [k, v] of map) {
      parts.push(k + '="' + v.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;') + '"');
    }
    pi.data = parts.join(' ');
  }
  function checkPiName(name) {
    if (!XML_NAME.test(name)) fail('InvalidCharacterError', "'" + name + "' is not a valid attribute name");
  }
  Object.assign(ProcessingInstruction.prototype, {
    hasAttributes() { return piAttributes(this).size > 0; },
    getAttributeNames() { return [...piAttributes(this).keys()]; },
    getAttribute(name) { needArgs(arguments, 1); const v = piAttributes(this).get(String(name)); return v === undefined ? null : v; },
    hasAttribute(name) { needArgs(arguments, 1); return piAttributes(this).has(String(name)); },
    setAttribute(name, value) {
      needArgs(arguments, 2);
      name = String(name); value = String(value);
      checkPiName(name);
      if (!XML_CHARS.test(value)) fail('InvalidCharacterError', 'The value has characters XML does not allow');
      const map = piAttributes(this);
      map.set(name, value);
      writeAttributes(this, map);
    },
    removeAttribute(name) {
      needArgs(arguments, 1);
      const map = piAttributes(this);
      if (!map.delete(String(name))) return;
      writeAttributes(this, map);
    },
    toggleAttribute(name, force) {
      needArgs(arguments, 1);
      name = String(name);
      checkPiName(name);
      const map = piAttributes(this);
      if (!map.has(name)) {
        if (force === undefined || force) { map.set(name, ''); writeAttributes(this, map); return true; }
        return false;
      }
      if (force === undefined || !force) { map.delete(name); writeAttributes(this, map); return false; }
      return true;
    },
  });
