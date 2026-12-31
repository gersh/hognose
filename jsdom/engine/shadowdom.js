  // ---- Shadow DOM (DOM §4.2.2, §4.8; HTML's slot element) --------------------------------------
  // A shadow root is a document fragment of the host's DOM, the root of a tree of its own: it has
  // no parent, and `hostOf` and `shadowOf` (declared with `version`) tie it to its host. Slots
  // are found when asked, from the host's children and the shadow tree (named, or assigned by
  // `assign()` when the root's slotAssignment is "manual"); a slot whose assigned nodes changed
  // gets `slotchange` with the mutation observers' microtask.

  // The custom element names and the elements that can have a shadow root (DOM §4.9 attachShadow).
  const SHADOW_HOSTS = new Set(['article', 'aside', 'blockquote', 'body', 'div', 'footer', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
    'header', 'main', 'nav', 'p', 'section', 'span']);
  const RESERVED_CUSTOM = new Set(['annotation-xml', 'color-profile', 'font-face', 'font-face-src', 'font-face-uri',
    'font-face-format', 'font-face-name', 'missing-glyph']);
  const validCustomName = (n) => /^[a-z][^A-Z\t\n\f\r \/>\0]*-[^A-Z\t\n\f\r \/>\0]*$/.test(n) && !RESERVED_CUSTOM.has(n);

  // n's shadow-including root: its root, and its host's, up to a tree that isn't a shadow tree.
  function composedRootOf(n) {
    let r = rootOf(n);
    while (hostOf.has(r)) r = rootOf(hostOf.get(r));
    return r;
  }
  // The parent of n, or the host of a shadow root.
  const shadowParent = (n) => { const p = parentOf(n); return p >= 0 ? p : hostOf.has(n) ? hostOf.get(n) : -1; };
  // Whether a is a shadow-including inclusive ancestor of b (and host-including, for insertion).
  function shadowIncludingAncestor(a, b) {
    for (let x = b; x >= 0; x = shadowParent(x)) if (x === a) return true;
    return false;
  }
  const inShadowTree = (n) => n >= 0 && hostOf.size > 0 && hostOf.has(rootOf(n));
  const shadowState = (r) => state(wrap(r)).shadow;

  function attachShadowTo(el, init) {
    if (init === undefined || init === null || typeof init !== 'object') throw new TypeError('attachShadow needs a ShadowRootInit');
    const mode = String(init.mode);
    if (init.mode === undefined || (mode !== 'open' && mode !== 'closed')) throw new TypeError("The mode must be 'open' or 'closed'");
    const h = id(el);
    if (dom(NS, h) !== 0) fail('NotSupportedError', 'Only HTML elements can have a shadow root');
    const name = localName(h);
    if (!SHADOW_HOSTS.has(name) && !validCustomName(name)) fail('NotSupportedError', `<${name}> cannot have a shadow root`);
    if (shadowOf.has(h)) {
      const old = shadowState(shadowOf.get(h));
      if (old.declarative && old.mode === mode) {
        replaceAll(shadowOf.get(h), -1);
        old.declarative = false;
        return wrap(shadowOf.get(h));
      }
      fail('NotSupportedError', 'The element already has a shadow root');
    }
    const assignment = init.slotAssignment === undefined ? 'named' : String(init.slotAssignment);
    if (assignment !== 'named' && assignment !== 'manual') throw new TypeError("slotAssignment must be 'named' or 'manual'");
    const r = makeShadowRoot(h, { mode, delegatesFocus: !!init.delegatesFocus, slotAssignment: assignment,
      clonable: !!init.clonable, serializable: !!init.serializable, declarative: false });
    return wrap(r);
  }
  function makeShadowRoot(h, props) {
    const r = dom(CREATE_FRAGMENT);
    owners[r] = ownerOf(h) < 0 ? h : ownerOf(h);
    hostOf.set(r, h);
    shadowOf.set(h, r);
    const w = wrap(r);
    Object.setPrototypeOf(w, ShadowRoot.prototype);
    state(w).shadow = props;
    // The browser lays the shadow tree out in its host's place.
    dom(SHADOW, h, r, props.slotAssignment === 'manual' ? 1 : 0);
    return r;
  }

  // Declarative shadow roots (HTML §13.2.6.4.1, done after the parse here): each
  // <template shadowrootmode> under n whose parent can have a shadow root becomes its shadow root.
  function declarativeShadow(n) {
    for (const t of descendants(n, 'template[shadowrootmode]')) {
      if (dom(NS, t) !== 0 || localName(t) !== 'template') continue;
      const mode = (doms(GET_ATTR, t, 0, 0, 'shadowrootmode') || '').toLowerCase();
      const h = parentOf(t);
      if ((mode !== 'open' && mode !== 'closed') || h < 0 || typeOf(h) !== 1 || dom(NS, h) !== 0 || shadowOf.has(h)) continue;
      const name = localName(h);
      if (!SHADOW_HOSTS.has(name) && !validCustomName(name)) continue;
      const has = (a) => doms(GET_ATTR, t, 0, 0, a) !== null;
      const r = makeShadowRoot(h, { mode, delegatesFocus: has('shadowrootdelegatesfocus'), slotAssignment: 'named',
        clonable: has('shadowrootclonable'), serializable: has('shadowrootserializable'), declarative: true });
      for (const k of kids(dom(CONTENT, t)).slice()) insert(r, k, -1);
      remove(t);
      declarativeShadow(r);
    }
  }
  // The clone of a host gets a copy of its shadow root, if that root is clonable (DOM §4.5).
  function cloneShadows(from, to, deep) {
    const a = [from].concat(deep ? descendantsAll(from) : []), b = [to].concat(deep ? descendantsAll(to) : []);
    for (let i = 0; i < a.length && i < b.length; i++) {
      const r = shadowOf.get(a[i]);
      if (r === undefined || !shadowState(r).clonable || shadowOf.has(b[i])) continue;
      const c = makeShadowRoot(b[i], Object.assign({}, shadowState(r), { declarative: false }));
      for (const k of kids(r)) insert(c, id(wrap(k).cloneNode(true)), -1);
    }
  }

  class ShadowRoot extends DocumentFragment {
    constructor() { throw new TypeError('Illegal constructor'); }
    get mode() { return shadowState(id(this)).mode; }
    get host() { return wrap(hostOf.get(id(this))); }
    get delegatesFocus() { return shadowState(id(this)).delegatesFocus; }
    get slotAssignment() { return shadowState(id(this)).slotAssignment; }
    get clonable() { return shadowState(id(this)).clonable; }
    get serializable() { return shadowState(id(this)).serializable; }
    get innerHTML() { return kids(id(this)).map((k) => outerOf(k)).join(''); }
    set innerHTML(v) {
      const r = id(this), h = hostOf.get(r);
      const f = parseInto(h, v === null ? '' : String(v));
      if (f < 0) fail('SyntaxError');
      owners[f] = ownerOf(r);
      replaceAll(r, kids(f).length ? f : -1);
    }
    getHTML() { return this.innerHTML; }
    setHTMLUnsafe(v) { this.innerHTML = v; declarativeShadow(id(this)); }
    get activeElement() {
      const a = document.activeElement;
      if (!a) return null;
      // The focused element, retargeted against this root: itself or the host in this tree it is in.
      for (let n = id(a); n >= 0; n = hostOf.has(rootOf(n)) ? hostOf.get(rootOf(n)) : -1) if (rootOf(n) === id(this)) return wrap(n);
      return null;
    }
    get styleSheets() { return []; }
    get adoptedStyleSheets() { return state(this).adopted || []; }
    set adoptedStyleSheets(v) { state(this).adopted = Array.from(v); }
    get fullscreenElement() { return null; }
    get pointerLockElement() { return null; }
    get pictureInPictureElement() { return null; }
    elementFromPoint() { return null; }
    elementsFromPoint() { return []; }
    getAnimations() { return []; }
  }
  defineHandlers(ShadowRoot.prototype, ['slotchange']);
  Object.defineProperty(ShadowRoot.prototype, Symbol.toStringTag, { value: 'ShadowRoot', configurable: true });
  const outerOf = (k) => {
    const t = typeOf(k);
    if (t === 1) return doms(OUTER_HTML, k) || '';
    const w = wrap(k);
    if (t === 3) return String(w.data).replace(/&/g, '&amp;').replace(/\u00a0/g, '&nbsp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    if (t === 8) return '<!--' + w.data + '-->';
    return '';
  };

  // ---- Slots ----
  const isSlot = (n) => n >= 0 && typeOf(n) === 1 && dom(NS, n) === 0 && localName(n) === 'slot';
  const isSlottable = (n) => n >= 0 && (typeOf(n) === 1 || typeOf(n) === 3);
  const manual = new Map(); // slot id -> the nodes assign() gave it
  const slotName = (n) => doms(GET_ATTR, n, 0, 0, 'name') || '';
  const slottableName = (n) => (typeOf(n) === 1 ? doms(GET_ATTR, n, 0, 0, 'slot') || '' : '');
  // "Find a slot" for slottable n (only one in an open shadow root, if `open`).
  function findSlot(n, open) {
    const p = parentOf(n);
    if (p < 0 || !shadowOf.has(p)) return -1;
    const r = shadowOf.get(p), s = shadowState(r);
    if (open && s.mode !== 'open') return -1;
    const slots = descendantsAll(r).filter(isSlot);
    if (s.slotAssignment === 'manual') {
      for (const slot of slots) if ((manual.get(slot) || []).includes(n)) return slot;
      return -1;
    }
    const name = slottableName(n);
    for (const slot of slots) if (slotName(slot) === name) return slot;
    return -1;
  }
  // "Find slottables" for slot n.
  function findSlottables(n) {
    const r = rootOf(n);
    if (!hostOf.has(r)) return [];
    const h = hostOf.get(r);
    if (shadowState(r).slotAssignment === 'manual') {
      return (manual.get(n) || []).filter((c) => parentOf(c) === h && findSlot(c, false) === n);
    }
    return kids(h).filter((c) => isSlottable(c) && findSlot(c, false) === n);
  }
  // "Find flattened slottables".
  function flattened(n) {
    const out = [];
    let list = findSlottables(n);
    if (!list.length) list = kids(n).filter(isSlottable);
    for (const c of list) {
      if (isSlot(c) && hostOf.has(rootOf(c))) out.push(...flattened(c)); else out.push(c);
    }
    return out;
  }
  const slotMethods = {
    assignedNodes(options) {
      const n = id(this);
      return (options && options.flatten ? flattened(n) : findSlottables(n)).map(wrap);
    },
    assignedElements(options) {
      return this.assignedNodes(options).filter((x) => x instanceof Element);
    },
    assign(...nodes) {
      const n = id(this), list = [];
      for (const x of nodes) {
        const k = nodeId(x, 'node');
        if (!isSlottable(k)) throw new TypeError('Only elements and text can be assigned to a slot');
        for (const [s, l] of manual) if (s !== n && l.includes(k)) manual.set(s, l.filter((y) => y !== k));
        if (!list.includes(k)) list.push(k);
      }
      manual.set(n, list);
      dom(ASSIGN, n, 0, 0, list.join(','));
      slotsChanged(hostOf.get(rootOf(n)) !== undefined ? rootOf(n) : n);
    },
  };
  for (const k of Object.keys(slotMethods)) Object.defineProperty(classes.HTMLSlotElement.prototype, k, { value: slotMethods[k], writable: true, configurable: true });

  // The slots' assigned nodes (and, for one with none, its children) as last seen, compared
  // after each change to the tree; those that changed get slotchange in a microtask, in the order
  // they changed, even if they have left the tree since.
  // seen: shadow root -> (slot -> { a: its assigned nodes, fallback: its children if none }).
  const seen = new Map();
  let signalled = [], slotTask = false;
  const sameList = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
  // The slots of shadow root r with their assigned nodes, found in one pass.
  function assignments(r) {
    const h = hostOf.get(r), out = new Map(), slots = descendantsAll(r).filter(isSlot);
    for (const slot of slots) out.set(slot, { a: [], fallback: [] });
    if (shadowState(r).slotAssignment === 'manual') {
      const taken = new Set();
      for (const slot of slots) {
        for (const c of manual.get(slot) || []) if (parentOf(c) === h && !taken.has(c)) { taken.add(c); out.get(slot).a.push(c); }
      }
    } else {
      const byName = new Map();
      for (const slot of slots) { const nm = slotName(slot); if (!byName.has(nm)) byName.set(nm, slot); }
      for (const c of kids(h)) {
        if (!isSlottable(c)) continue;
        const slot = byName.get(slottableName(c));
        if (slot !== undefined) out.get(slot).a.push(c);
      }
    }
    for (const [slot, v] of out) if (!v.a.length) v.fallback = kids(slot).filter(isSlottable);
    return out;
  }
  // After node n's children or attributes changed: the trees whose slots that can change (n's
  // own tree if a shadow tree, and the shadow trees of n and of its parent, as hosts).
  function slotsChanged(n) {
    const roots = new Set();
    const r = rootOf(n);
    if (hostOf.has(r)) { roots.add(r); styleChanged(r); }
    if (shadowOf.has(n)) roots.add(shadowOf.get(n));
    const p = parentOf(n);
    if (p >= 0 && shadowOf.has(p)) roots.add(shadowOf.get(p));
    for (const root of roots) {
      const was = seen.get(root) || new Map(), now = assignments(root);
      for (const [slot, v] of now) {
        const w = was.get(slot);
        if (w ? !sameList(w.a, v.a) || (!v.a.length && !w.a.length && !sameList(w.fallback, v.fallback)) : v.a.length > 0) signal(slot);
      }
      for (const [slot, w] of was) if (!now.has(slot) && w.a.length) signal(slot);
      seen.set(root, now);
    }
  }
  function signal(slot) {
    if (!signalled.includes(slot)) signalled.push(slot);
    if (!slotTask) { slotTask = true; queueMicrotask(fireSlotchange); }
  }
  function fireSlotchange() {
    slotTask = false;
    const list = signalled; signalled = [];
    for (const slot of list) dispatch(wrap(slot), new Event('slotchange', { bubbles: true }));
  }
  function assignedSlotOf(node) {
    const s = findSlot(id(node), true);
    return s < 0 ? null : wrap(s);
  }

  // ---- Style sheets of shadow trees ----
  // The browser's cascade knows no shadow trees, so each <style> in one is sent to it rewritten
  // (SHADOW_CSS), its rules scoped by the marks the browser gives the tree it lays out
  // (jsdom::composed): `:host` and `:host(X)` match the host, `::slotted(X)` the nodes assigned to
  // the tree's slots, and any other selector's subject only elements of the tree.
  const cssDirty = new Set();
  let cssTask = false;
  function styleChanged(r) {
    cssDirty.add(r);
    if (!cssTask) { cssTask = true; queueMicrotask(sendSheets); }
  }
  function sendSheets() {
    cssTask = false;
    for (const r of cssDirty) {
      for (const n of descendantsAll(r)) {
        if (typeOf(n) === 1 && dom(NS, n) === 0 && localName(n) === 'style') {
          dom(SHADOW_CSS, n, 0, 0, scopeSheet(kids(n).filter((k) => typeOf(k) === 3).map((k) => wrap(k).data).join(''), r));
        }
      }
    }
    cssDirty.clear();
  }
  // Splits s at top-level occurrences of the characters in `at` (outside strings, parentheses
  // and brackets).
  function splitTop(s, at) {
    const out = []; let depth = 0, q = '', start = 0;
    for (let i = 0; i < s.length; i++) {
      const c = s[i];
      if (q) { if (c === '\\') i++; else if (c === q) q = ''; continue; }
      if (c === '"' || c === "'") q = c;
      else if (c === '(' || c === '[') depth++;
      else if (c === ')' || c === ']') depth--;
      else if (depth === 0 && at.includes(c)) { out.push(s.slice(start, i)); start = i + 1; }
    }
    out.push(s.slice(start));
    return out;
  }
  // The argument of `name(` at i in s, and where it ends.
  function argAt(s, i) {
    let depth = 0;
    for (let j = i; j < s.length; j++) {
      if (s[j] === '(') depth++;
      else if (s[j] === ')' && --depth === 0) return [s.slice(i + 1, j), j + 1];
    }
    return [s.slice(i + 1), s.length];
  }
  function scopeSelector(sel, r) {
    const host = `[hognose-host="${r}"]`, scope = `[hognose-scope="${r}"]`, slot = `[hognose-slot="${r}"]`;
    sel = sel.trim();
    if (!sel) return sel;
    let out = '', i = 0;
    // Rewrite :host, :host(...), :host-context(...) and ::slotted(...) where they appear.
    while (i < sel.length) {
      if (sel.startsWith('::slotted(', i)) {
        const [arg, end] = argAt(sel, i + 9);
        const before = out.trimEnd();
        out = (before && !/[\s>+~]$/.test(out) ? before + ' > ' : out) + arg.trim() + slot;
        i = end; continue;
      }
      if (sel.startsWith(':host-context(', i)) {
        const [arg, end] = argAt(sel, i + 13);
        out += arg.trim() + ' ' + host; i = end; continue;
      }
      if (sel.startsWith(':host(', i)) {
        const [arg, end] = argAt(sel, i + 5);
        out += arg.trim() + host; i = end; continue;
      }
      if (sel.startsWith(':host', i) && !/[\w-]/.test(sel[i + 5] || '')) { out += host; i += 5; continue; }
      out += sel[i++];
    }
    // Every compound of the tree gets its mark: those after the last one that is the host (a
    // compound before it is outside the tree, as in :host-context), and not one that ::slotted
    // made (an assigned node is outside it too).
    const parts = compounds(out);
    let from = 0;
    parts.forEach((c, k) => { if (c.text.includes(host)) from = k + 1; });
    return parts.map((c, k) => {
      if (k < from || !c.text || c.text.includes(slot)) return c.text + c.comb;
      const pe = c.text.indexOf('::');
      return (pe < 0 ? c.text + scope : c.text.slice(0, pe) + scope + c.text.slice(pe)) + c.comb;
    }).join('');
  }
  // Selector sel as its compounds, each with the combinator after it (' ', ' > ' and so on):
  // brackets, parentheses and strings are kept whole.
  function compounds(sel) {
    const out = [];
    let cur = '', comb = '', depth = 0, quote = '';
    for (let i = 0; i < sel.length; i++) {
      const ch = sel[i];
      if (quote) { cur += ch; if (ch === '\\') cur += sel[++i] || ''; else if (ch === quote) quote = ''; continue; }
      if (ch === '"' || ch === "'") { quote = ch; cur += ch; continue; }
      if (ch === '\\') { cur += ch + (sel[++i] || ''); continue; }
      if (ch === '(' || ch === '[') depth++;
      if (ch === ')' || ch === ']') depth--;
      if (depth === 0 && /[\s>+~]/.test(ch)) { comb += ch; continue; }
      if (comb) { out.push({ text: cur, comb: comb.trim() ? ' ' + comb.trim() + ' ' : ' ' }); cur = ''; comb = ''; }
      cur += ch;
    }
    out.push({ text: cur, comb: '' });
    return out;
  }
  // Sheet css with every style rule's selectors scoped to shadow root r, inside @media,
  // @supports, @layer and @container too; other at-rules are kept as they are.
  function scopeSheet(css, r) {
    css = css.replace(/\/\*[\s\S]*?\*\//g, '');
    let out = '', i = 0;
    while (i < css.length) {
      const open = css.indexOf('{', i);
      if (open < 0) { out += css.slice(i); break; }
      const semi = css.indexOf(';', i);
      if (semi >= 0 && semi < open && css.slice(i, semi).trim().startsWith('@')) { out += css.slice(i, semi + 1); i = semi + 1; continue; }
      let depth = 0, close = open;
      for (; close < css.length; close++) {
        if (css[close] === '{') depth++;
        else if (css[close] === '}' && --depth === 0) break;
      }
      const prelude = css.slice(i, open).trim(), body = css.slice(open + 1, close);
      if (prelude.startsWith('@')) {
        const nested = /^@(media|supports|layer|container)\b/i.test(prelude);
        out += prelude + '{' + (nested ? scopeSheet(body, r) : body) + '}';
      } else {
        out += splitTop(prelude, ',').map((x) => scopeSelector(x, r)).join(', ') + '{' + body + '}';
      }
      i = close + 1;
    }
    return out;
  }

  // ---- Events across shadow boundaries (DOM §2.9, §2.5) ----
  // "Retarget" a against b: a, or the host of a shadow tree it is in that b is not.
  function retarget(a, b) {
    for (;;) {
      if (!(a instanceof Node)) return a;
      const r = rootOf(id(a));
      if (!hostOf.has(r)) return a;
      if (b instanceof Node && shadowIncludingAncestor(r, id(b))) return a;
      a = wrap(hostOf.get(r));
    }
  }
  // An event's parent of t ("get the parent"): a slotted node's slot, a shadow root's host
  // (unless the event isn't composed and the root is the one the event started in), a node's
  // parent, the document's window.
  function shadowEventParent(t, event, first) {
    const n = id(t);
    if (n >= 0 && hostOf.has(n)) {
      if (!state(event).composed && first instanceof Node && rootOf(id(first)) === n) return null;
      return wrap(hostOf.get(n));
    }
    if (n >= 0 && isSlottable(n) && parentOf(n) >= 0 && shadowOf.has(parentOf(n))) {
      const s = findSlot(n, false);
      if (s >= 0) return wrap(s);
    }
    return eventParent(t, event);
  }
  // The event path ("dispatch" steps 5.4–5.9): each item with its shadow-adjusted target (null
  // for one between), related target, and whether it is the root of a closed tree or a slot in
  // one, for composedPath().
  function eventPath(target, event) {
    const es = state(event), related = es.related || null;
    const path = [];
    if (hostOf.size === 0) {
      // With no shadow trees it is the target and what is around it.
      path.push({ item: target, target, related, closedRoot: false, closedSlot: false });
      for (let p = eventParent(target, event); p; p = eventParent(p, event)) path.push({ item: p, target: null, related, closedRoot: false, closedSlot: false });
      return path;
    }
    let rel = retarget(related, target);
    if (target === rel && target !== related) return path;
    const closedRoot = (t) => t instanceof Node && hostOf.has(id(t)) && shadowState(id(t)).mode === 'closed';
    path.push({ item: target, target, related: rel, closedRoot: closedRoot(target), closedSlot: false });
    let slottable = target instanceof Node && isSlottable(id(target)) && findSlot(id(target), false) >= 0 ? target : null;
    let slotInClosed = false;
    let parent = shadowEventParent(target, event, target), t = target;
    while (parent) {
      if (slottable) {
        slottable = null;
        const r = rootOf(id(parent));
        if (hostOf.has(r) && shadowState(r).mode === 'closed') slotInClosed = true;
      }
      if (parent instanceof Node && isSlottable(id(parent)) && findSlot(id(parent), false) >= 0) slottable = parent;
      rel = retarget(related, parent);
      if (!(parent instanceof Node) || (t instanceof Node && shadowIncludingAncestor(rootOf(id(t)), id(parent)))) {
        path.push({ item: parent, target: null, related: rel, closedRoot: closedRoot(parent), closedSlot: slotInClosed });
      } else if (parent === rel) {
        break;
      } else {
        t = parent;
        path.push({ item: parent, target: parent, related: rel, closedRoot: closedRoot(parent), closedSlot: slotInClosed });
      }
      parent = shadowEventParent(parent, event, target);
      slotInClosed = false;
    }
    return path;
  }
  // composedPath() (DOM §2.2), hiding what is inside closed trees from where the event is now.
  function composedPathOf(es) {
    const path = es.structs || [];
    if (!path.length) return [];
    const out = [es.currentTarget];
    let at = 0, level = 0;
    for (let i = path.length - 1; i >= 0; i--) {
      if (path[i].closedRoot) level++;
      if (path[i].item === es.currentTarget) { at = i; break; }
      if (path[i].closedSlot) level--;
    }
    let cur = level, max = level;
    for (let i = at - 1; i >= 0; i--) {
      if (path[i].closedRoot) cur++;
      if (cur <= max) out.unshift(path[i].item);
      if (path[i].closedSlot) { cur--; if (cur < max) max = cur; }
    }
    cur = level; max = level;
    for (let i = at + 1; i < path.length; i++) {
      if (path[i].closedSlot) cur++;
      if (cur <= max) out.push(path[i].item);
      if (path[i].closedRoot) { cur--; if (cur < max) max = cur; }
    }
    return out;
  }
