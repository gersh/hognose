// The DOM for page scripts, over the browser's document.
//
// A node is a number, the index of the node in the browser's document (jsdom/src/lib.rt). Every
// read and change of the document is one host call: __dom gives a number, __doms a string,
// __doml a list of nodes. The browser checks each change, so whatever this file does, the
// document stays a tree. This file only gives the numbers their DOM shape: wrapper objects,
// events, collections.
//
// Every change to the document goes through this file (the browser never changes it on its own
// while a script runs), so a counter of changes, `version`, tells when cached answers are stale.
(function (global) {
  'use strict';
  const dom = global.__dom, doms = global.__doms, doml = global.__doml, print = global.__print;
  const drainJobs = global.__drain;
  delete global.__dom; delete global.__doms; delete global.__doml; delete global.__print;
  delete global.__drain;
  // The engine's own eval and Function, kept from a page whose policy takes them away.
  const realEval = global.eval, RealFunction = Function;
  // The document's URL: where it was loaded from, then where pushState or a fragment moved it.
  // Set when the engine binds to its page (`__bind`): nothing before that may ask the browser.
  let pageURL = 'about:blank';

  const TYPE = 1, PARENT = 2, CHILDREN = 3, NAME = 4, NS = 5, DATA = 6, SET_DATA = 7,
    ATTR_COUNT = 8, ATTR_NAME = 9, ATTR_VALUE = 10, GET_ATTR = 11, SET_ATTR = 12, REMOVE_ATTR = 13,
    CREATE_ELEMENT = 14, CREATE_TEXT = 15, CREATE_COMMENT = 16, CREATE_FRAGMENT = 17, INSERT = 18,
    REMOVE = 19, CLONE = 20, INNER_HTML = 21, OUTER_HTML = 22, SET_INNER_HTML = 23, QUERY = 24,
    MATCHES = 25, BY_ID = 26, CONTENT = 27, TEXT_CONTENT = 28, SYSTEM_ID = 29,
    CREATE_DOCUMENT = 30, PARSE_DOCUMENT = 31, PARSE_FRAGMENT = 32, PARSE_URL = 33,
    CREATE_DOCTYPE = 34, NS_URI = 35, EVENT = 37, FETCH = 38, NAVIGATE = 39, CLICKABLE = 40,
    CONTROL = 41, LAST = 42, COOKIE = 43, DECODE = 44, PARSE_XML = 45, STORAGE = 46, POLICY = 48, DECODE_BYTES = 50, SHADOW = 51, ASSIGN = 52, SHADOW_CSS = 53;

  const HTML_NS = 'http://www.w3.org/1999/xhtml', SVG_NS = 'http://www.w3.org/2000/svg',
    MATHML_NS = 'http://www.w3.org/1998/Math/MathML';
  const NAMESPACES = [HTML_NS, SVG_NS, MATHML_NS];

  let version = 0;
  // A change to the tree; `n` is the node whose children or attributes changed, for slots.
  const changed = (n) => { version++; if (hostOf.size && n !== undefined) slotsChanged(n); };

  // Processing instructions are comment nodes to the browser, and CDATA sections text nodes;
  // these say which.
  const piTargets = new Map(), cdata = new Set();
  const xmlDocs = new Set();
  // A processing instruction is a comment in the host whose data is NUL, the target, NUL and the
  // data, as the HTML parser makes one (html/src/lib.rt) and the serializers print one. The
  // comments known not to be one: those looked at, and those of scripts that start with NUL.
  const plainComments = new Set(), nulComments = new Set();
  function typeOf(n) {
    const t = dom(TYPE, n);
    if (t === 8 && piTargets.has(n)) return 7;
    if (t === 8 && !plainComments.has(n)) {
      const d = doms(DATA, n);
      const i = d.charCodeAt(0) === 0 && !nulComments.has(n) ? d.indexOf('\0', 1) : -1;
      if (i > 1) {
        piTargets.set(n, d.slice(1, i));
        return 7;
      }
      plainComments.add(n);
    }
    if (t === 3 && cdata.has(n)) return 4;
    return t;
  }
  const isCharData = (t) => t === 3 || t === 4 || t === 7 || t === 8;

  // ---- Exceptions --------------------------------------------------------------------------

  const CODES = {
    IndexSizeError: 1, HierarchyRequestError: 3, WrongDocumentError: 4, InvalidCharacterError: 5,
    NoModificationAllowedError: 7, NotFoundError: 8, NotSupportedError: 9, InUseAttributeError: 10, InvalidStateError: 11,
    SyntaxError: 12, InvalidModificationError: 13, NamespaceError: 14, InvalidAccessError: 15,
    ValidationError: 16, TypeMismatchError: 17, SecurityError: 18, NetworkError: 19, AbortError: 20, QuotaExceededError: 22,
    URLMismatchError: 21, TimeoutError: 23, InvalidNodeTypeError: 24, DataCloneError: 25,
  };
  class DOMException extends Error {
    constructor(message = '', name = 'Error') {
      super(message);
      Object.defineProperty(this, 'name', { value: name, configurable: true, writable: true });
    }
    get code() { return CODES[this.name] || 0; }
  }
  for (const k in CODES) {
    const c = { InUseAttributeError: 'INUSE_ATTRIBUTE_ERR', URLMismatchError: 'URL_MISMATCH_ERR' }[k]
      || k.replace(/[A-Z]/g, (m, i) => (i ? '_' : '') + m).toUpperCase().replace(/_ERROR$/, '_ERR');
    DOMException[c] = DOMException.prototype[c] = CODES[k];
  }
  const fail = (name, message) => { throw new DOMException(message || name, name); };
  // QuotaExceededError (WebIDL): a DOMException with what was asked for and the quota, if known.
  class QuotaExceededError extends DOMException {
    constructor(message = '', options = {}) {
      super(message, 'QuotaExceededError');
      const num = (v, what) => {
        if (v === undefined || v === null) return null;
        v = Number(v);
        if (!Number.isFinite(v) || v < 0) throw new RangeError(what + ' must be a finite number, 0 or more');
        return v;
      };
      const q = num(options?.quota, 'quota'), r = num(options?.requested, 'requested');
      if (q !== null && r !== null && r < q) throw new RangeError('requested must be the quota or more');
      Object.defineProperty(this, '_q', { value: [q, r] });
    }
    get quota() { return this._q[0]; }
    get requested() { return this._q[1]; }
  }

  // ---- Wrappers ----------------------------------------------------------------------------

  const wrappers = [];
  const hostOf = new Map(), shadowOf = new Map(); // a shadow root's host, and a host's shadow root
  const owners = [];        // owners[n]: the document node that made node n, where it isn't its tree's
  const priv = new WeakMap();  // wrapper -> per-node JS state (listeners, caches)

  function state(o) {
    let s = priv.get(o);
    if (!s) { s = {}; priv.set(o, s); }
    return s;
  }

  const ELEMENT_CLASSES = {};   // local name -> HTML element class

  function wrap(n) {
    if (n === null || n === undefined || n < 0) return null;
    let w = wrappers[n];
    if (w) return w;
    const t = typeOf(n);
    let proto;
    switch (t) {
      case 1: {
        const ns = dom(NS, n);
        if (ns === 0) proto = (ELEMENT_CLASSES[prefixed.has(n) ? localName(n) : doms(NAME, n)] || HTMLUnknownElement).prototype;
        else if (ns === 1) proto = SVGElement.prototype;
        else proto = Element.prototype;
        break;
      }
      case 3: proto = Text.prototype; break;
      case 4: proto = CDATASection.prototype; break;
      case 7: proto = ProcessingInstruction.prototype; break;
      case 8: proto = Comment.prototype; break;
      case 9: proto = n === 0 ? HTMLDocument.prototype : Document.prototype; break;
      case 10: proto = DocumentType.prototype; break;
      case 11: proto = DocumentFragment.prototype; break;
      default: return null;
    }
    w = Object.create(proto);
    priv.set(w, { id: n });
    wrappers[n] = w;
    return w;
  }
  const id = (o) => {
    const s = o && priv.get(o);
    return s && s.id !== undefined ? s.id : -1;
  };
  function nodeId(o, what) {
    const n = id(o);
    if (n < 0) throw new TypeError((what || 'argument') + ' is not a Node');
    return n;
  }

  // The cached children of node n.
  function kids(n) {
    const w = wrappers[n];
    const s = w ? state(w) : null;
    if (s && s.kv === version) return s.kids;
    const k = doml(CHILDREN, n) || [];
    if (s) { s.kids = k; s.kv = version; }
    return k;
  }
  function parentOf(n) {
    const p = dom(PARENT, n);
    return p < 0 ? -1 : p;
  }
  // The root of n's tree: the furthest ancestor.
  function rootOf(n) {
    let r = n;
    for (let p = parentOf(r); p >= 0; p = parentOf(r)) r = p;
    return r;
  }
  function ownerOf(n) {
    const r = rootOf(n);
    if (typeOf(r) === 9 && r !== n) return r;
    if (typeOf(n) === 9) return -1;
    return owners[n] !== undefined ? owners[n] : (owners[r] !== undefined ? owners[r] : 0);
  }
  function adopt(n, doc) {
    // A node keeps a note of its document only while it is out of that document's tree.
    owners[n] = doc;
  }

  const isElement = (n) => typeOf(n) === 1;
  const local = (n) => doms(NAME, n);
  const nsOf = (n) => { const c = dom(NS, n); return c === 3 ? (doms(NS_URI, n) || null) : NAMESPACES[c] || null; };

  // ---- Mutation observers -------------------------------------------------------------------

  const observers = [];
  let observersQueued = false;
  class MutationRecord {
    constructor(o) { Object.assign(this, o); }
  }
  class MutationObserver {
    constructor(callback) {
      if (typeof callback !== 'function') throw new TypeError('callback is not a function');
      const s = state(this);
      s.callback = callback; s.targets = []; s.records = [];
    }
    observe(target, options = {}) {
      const n = nodeId(target, 'target');
      const o = Object.assign({}, options);
      if ((o.attributeOldValue || o.attributeFilter) && o.attributes === undefined) o.attributes = true;
      if (o.characterDataOldValue && o.characterData === undefined) o.characterData = true;
      if (!o.childList && !o.attributes && !o.characterData)
        throw new TypeError('The options must ask for childList, attributes or characterData');
      if (o.attributeOldValue && !o.attributes) throw new TypeError('attributeOldValue needs attributes');
      if (o.attributeFilter && !o.attributes) throw new TypeError('attributeFilter needs attributes');
      if (o.characterDataOldValue && !o.characterData) throw new TypeError('characterDataOldValue needs characterData');
      const s = state(this);
      const t = s.targets.find((x) => x.n === n);
      if (t) {
        t.o = o;
        // Its transient registrations go, and those made from them.
        const gone = new Set([t]);
        let changedSet = true;
        while (changedSet && s.transients) {
          changedSet = false;
          for (const x of s.transients) if (!gone.has(x) && gone.has(x.source)) { gone.add(x); changedSet = true; }
        }
        if (s.transients) s.transients = s.transients.filter((x) => !gone.has(x));
      } else s.targets.push({ n, o });
      if (!observers.includes(this)) observers.push(this);
    }
    disconnect() {
      const s = state(this);
      s.targets = []; s.records = []; s.transients = [];
      const i = observers.indexOf(this);
      if (i >= 0) observers.splice(i, 1);
    }
    takeRecords() {
      const s = state(this);
      const r = s.records; s.records = [];
      return r;
    }
  }
  function notify() {
    observersQueued = false;
    for (const mo of observers.slice()) {
      const s = state(mo);
      const records = s.records; s.records = [];
      // An observer notified loses its transient registrations (DOM §4.3.2).
      if (records.length || s.pending) { s.pending = false; s.transients = []; }
      if (records.length) {
        try { s.callback.call(mo, records, mo); } catch (e) { reportError(e); }
      }
    }
  }
  // Queues a record of `type` on node n for the observers that want it.
  function record(type, n, extra) {
    if (!observers.length) return;
    const path = [];
    for (let a = n; a >= 0; a = parentOf(a)) path.push(a);
    for (const mo of observers) {
      const s = state(mo);
      let interested = null, oldValue = false;
      for (const t of s.transients && s.transients.length ? s.targets.concat(s.transients) : s.targets) {
        const k = path.indexOf(t.n);
        if (k < 0 || (k > 0 && !t.o.subtree)) continue;
        const o = t.o;
        if (type === 'childList' && o.childList) interested = true;
        if (type === 'attributes' && o.attributes &&
            (!o.attributeFilter || o.attributeFilter.includes(extra.attributeName))) {
          interested = true; oldValue = oldValue || !!o.attributeOldValue;
        }
        if (type === 'characterData' && o.characterData) {
          interested = true; oldValue = oldValue || !!o.characterDataOldValue;
        }
      }
      if (!interested) continue;
      s.records.push(new MutationRecord({
        type, target: wrap(n),
        addedNodes: extra.addedNodes || makeStatic([]), removedNodes: extra.removedNodes || makeStatic([]),
        previousSibling: extra.previousSibling || null, nextSibling: extra.nextSibling || null,
        attributeName: extra.attributeName === undefined ? null : extra.attributeName,
        attributeNamespace: extra.attributeNamespace === undefined ? null : extra.attributeNamespace,
        oldValue: oldValue && extra.oldValue !== undefined ? extra.oldValue : null,
      }));
      if (!observersQueued) { observersQueued = true; queueMicrotask(notify); }
    }
  }

  // The removing steps' transient registered observers (DOM §4.2.3): an observer of the subtree
  // `node` is leaving keeps observing it until it is next notified.
  function transient(node, parent) {
    rangesRemove(node, parent);
    if (!observers.length) return;
    const path = [];
    for (let a = parent; a >= 0; a = parentOf(a)) path.push(a);
    for (const mo of observers) {
      const s = state(mo);
      const regs = s.transients && s.transients.length ? s.targets.concat(s.transients) : s.targets;
      for (const t of regs) {
        if (!t.o.subtree || !path.includes(t.n)) continue;
        (s.transients = s.transients || []).push({ n: node, o: t.o, source: t });
        s.pending = true;
        if (!observersQueued) { observersQueued = true; queueMicrotask(notify); }
      }
    }
  }

  // ---- Changing the tree --------------------------------------------------------------------

  // Inserts node `node` into `parent` before `before` (-1 for at the end), as the DOM's
  // "pre-insert": the browser checks that the result is still a valid tree.
  function insert(parent, node, before, quiet) {
    // A host into its own shadow tree (the browser sees only each tree's parents).
    if (hostOf.size && shadowIncludingAncestor(node, parent)) fail('HierarchyRequestError');
    const isFrag = typeOf(node) === 11;
    const moved = isFrag ? kids(node).slice() : [node];
    const oldParent = isFrag ? -1 : parentOf(node);
    let prevSib = -1;
    if (observers.length && oldParent >= 0) {
      const ok = kids(oldParent), i = ok.indexOf(node);
      record('childList', oldParent, {
        removedNodes: makeStatic([node]),
        previousSibling: wrap(i > 0 ? ok[i - 1] : -1), nextSibling: wrap(i + 1 < ok.length ? ok[i + 1] : -1),
      });
    }
    if (observers.length) {
      const pk = kids(parent);
      const at = before < 0 ? pk.length : pk.indexOf(before);
      prevSib = at > 0 ? pk[at - 1] : -1;
      if (prevSib === node) prevSib = at > 1 ? pk[at - 2] : -1;
    }
    // The live ranges follow the insertion (DOM §4.2.3 "insert"), put back if it is refused.
    const saved = liveRanges.size ? saveRanges() : null;
    if (saved) {
      if (isFrag) for (const m of moved) rangesRemove(m, node);
      if (before >= 0 && parentOf(before) === parent) rangesInsert(parent, kids(parent).indexOf(before), moved.length);
    }
    if (oldParent >= 0) transient(node, oldParent);
    const r = dom(INSERT, parent, node, before);
    if (r < 0 && saved) restoreRanges(saved);
    if (r === -3) fail('HierarchyRequestError', "This node can't go there");
    if (r === -8) fail('NotFoundError', 'The reference node is not a child of this node');
    if (r < 0) fail('HierarchyRequestError');
    changed(parent);
    const doc = ownerOf(parent) < 0 ? parent : ownerOf(parent);
    for (const m of moved) owners[m] = doc;
    if (isFrag && observers.length && moved.length) {
      record('childList', node, { removedNodes: makeStatic(moved.map(wrap)) });
    }
    if (observers.length && moved.length && !quiet) {
      record('childList', parent, {
        addedNodes: makeStatic(moved.map(wrap)), previousSibling: wrap(prevSib), nextSibling: wrap(before),
      });
    }
    for (const m of moved) connected(m);
    return node;
  }
  function remove(node) {
    const p = parentOf(node);
    if (p < 0) return;
    if (observers.length) {
      const pk = kids(p), i = pk.indexOf(node);
      record('childList', p, {
        removedNodes: makeStatic([wrap(node)]),
        previousSibling: wrap(i > 0 ? pk[i - 1] : -1), nextSibling: wrap(i + 1 < pk.length ? pk[i + 1] : -1),
      });
    }
    const doc = ownerOf(node);
    transient(node, p);
    dom(REMOVE, node);
    changed(p);
    owners[node] = doc;
  }
  // Whether the page's Content Security Policy lets inline code run: with `nonce`, a script
  // carrying it; without, an event handler attribute, a `javascript:` URL, an inserted script.
  let inlineOK = null;
  const inlineAllowed = (nonce = '') => (nonce
    ? dom(POLICY, 0, 0, 0, nonce) === 1
    : (inlineOK === null ? (inlineOK = dom(POLICY, 0, 0, 0, '') === 1) : inlineOK));
  // Without 'unsafe-eval' in the page's policy, code isn't made from strings: the page's eval,
  // Function and the async and generator function constructors throw, and a timer given a
  // string does nothing.
  let evalAllowed = true;
  function lockEval() {
    evalAllowed = dom(POLICY, 0, 1, 0, '') === 1;
    if (evalAllowed) return;
    const refuse = () => { throw new EvalError("Refused to make code from a string: the page's Content Security Policy has no 'unsafe-eval'"); };
    const stub = function Function() { refuse(); };
    stub.prototype = RealFunction.prototype;
    Object.defineProperty(global, 'eval', { value: function refusedEval() { refuse(); }, writable: true, configurable: true });
    Object.defineProperty(global, 'Function', { value: stub, writable: true, configurable: true });
    for (const f of [function () {}, async function () {}, function* () {}, async function* () {}]) {
      Object.defineProperty(Object.getPrototypeOf(f), 'constructor', { value: stub, writable: true, configurable: true });
    }
  }
  // Scripts inserted into a document run when they are connected: here, inline ones do (those
  // the policy allows).
  function connected(n) {
    if (!running || typeOf(n) !== 1) return;
    if (rootOf(n) !== 0) return;
    frameLoaded(n);
    const scripts = local(n) === 'script' && dom(NS, n) === 0 ? [n] : (doml(QUERY, n, 1, 0, 'script') || []);
    for (const s of scripts) {
      const w = wrap(s), st = state(w);
      if (st.started || doms(GET_ATTR, s, 0, 0, 'src') !== null) continue;
      if (!inlineAllowed(doms(GET_ATTR, s, 0, 0, 'nonce') || '')) { st.started = true; continue; }
      const type = (doms(GET_ATTR, s, 0, 0, 'type') || '').trim().toLowerCase();
      if (type && !JS_TYPES.includes(type)) continue;
      st.started = true;
      const text = doms(TEXT_CONTENT, s) || '';
      const prev = document.currentScript;
      currentScript = w;
      try { (0, realEval)(text); } catch (e) { reportError(e); }
      currentScript = prev;
    }
  }
  const JS_TYPES = ['text/javascript', 'application/javascript', 'application/ecmascript', 'text/ecmascript',
    'text/jscript', 'text/livescript', 'module'];

  // Turns the arguments of append(), prepend() and the like into one node.
  function nodesToNode(args, doc) {
    const ns = args.map((x) => (id(x) >= 0 ? id(x) : createText(String(x), doc)));
    if (ns.length === 1) return ns[0];
    const f = dom(CREATE_FRAGMENT);
    owners[f] = doc;
    for (const n of ns) insert(f, n, -1);
    return f;
  }
  function createText(s, doc) {
    const n = dom(CREATE_TEXT, 0, 0, 0, s);
    owners[n] = doc;
    return n;
  }

  // ---- Collections --------------------------------------------------------------------------

  const isIndex = (k) => typeof k === 'string' && /^(0|[1-9][0-9]*)$/.test(k) && +k < 4294967295;
  function indexed(obj, get, names) {
    return new Proxy(obj, {
      get(t, k, r) {
        if (isIndex(k)) { const x = get()[+k]; return x === undefined ? undefined : wrap(x); }
        if (names && typeof k === 'string' && !(k in t)) { const x = names(k); if (x !== null) return x; }
        return Reflect.get(t, k, r);
      },
      has(t, k) {
        if (isIndex(k)) return +k < get().length;
        if (names && typeof k === 'string' && !(k in t) && names(k) !== null) return true;
        return Reflect.has(t, k);
      },
      set(t, k, v, r) {
        if (isIndex(k)) return true;
        return Reflect.set(t, k, v, r);
      },
      defineProperty(t, k, d) {
        if (isIndex(k)) return false;
        return Reflect.defineProperty(t, k, d);
      },
      getOwnPropertyDescriptor(t, k) {
        if (isIndex(k)) {
          const x = get()[+k];
          return x === undefined ? undefined : { value: wrap(x), writable: false, enumerable: true, configurable: true };
        }
        return Reflect.getOwnPropertyDescriptor(t, k);
      },
      ownKeys(t) {
        const n = get().length, keys = [];
        for (let i = 0; i < n; i++) keys.push(String(i));
        return keys.concat(Reflect.ownKeys(t));
      },
    });
  }
  class NodeList {
    constructor() { throw new TypeError('Illegal constructor'); }
    get length() { return state(this).get().length; }
    item(i) { const x = state(this).get()[i >>> 0]; return x === undefined ? null : wrap(x); }
    forEach(f, thisArg) { const l = state(this).get(); for (let i = 0; i < l.length; i++) f.call(thisArg, wrap(l[i]), i, this); }
    *keys() { const l = state(this).get(); for (let i = 0; i < l.length; i++) yield i; }
    *values() { const l = state(this).get(); for (let i = 0; i < l.length; i++) yield wrap(l[i]); }
    *entries() { const l = state(this).get(); for (let i = 0; i < l.length; i++) yield [i, wrap(l[i])]; }
    [Symbol.iterator]() { return this.values(); }
  }
  function makeList(cls, get, names) {
    const o = Object.create(cls.prototype);
    const p = indexed(o, get, names);
    priv.set(o, { get });
    priv.set(p, { get });
    return p;
  }
  function makeStatic(nodes) {
    const ids = nodes.map((x) => (typeof x === 'number' ? x : id(x)));
    return makeList(NodeList, () => ids);
  }
  class HTMLCollection {
    constructor() { throw new TypeError('Illegal constructor'); }
    get length() { return state(this).get().length; }
    item(i) { const x = state(this).get()[i >>> 0]; return x === undefined ? null : wrap(x); }
    namedItem(name) {
      name = String(name);
      if (name === '') return null;
      for (const n of state(this).get()) {
        if (doms(GET_ATTR, n, 0, 0, 'id') === name) return wrap(n);
        if (dom(NS, n) === 0 && doms(GET_ATTR, n, 0, 0, 'name') === name) return wrap(n);
      }
      return null;
    }
    [Symbol.iterator]() { const l = state(this).get(); let i = 0; return { next: () => (i < l.length ? { value: wrap(l[i++]), done: false } : { value: undefined, done: true }), [Symbol.iterator]() { return this; } }; }
  }
  function collection(get) {
    let cache = null, at = -1;
    const cached = () => { if (at !== version) { cache = get(); at = version; } return cache; };
    let p;
    const names = (k) => (k === '' ? null : HTMLCollection.prototype.namedItem.call(p, k));
    p = makeList(HTMLCollection, cached, names);
    return p;
  }
  // The elements under `root` (not root itself), in tree order.
  const descendants = (root, sel) => {
    const r = doml(QUERY, root, 1, 0, sel);
    return r || [];
  };
  function cachedCollection(owner, key, get) {
    const s = state(owner);
    s.colls = s.colls || {};
    return s.colls[key] || (s.colls[key] = collection(get));
  }
  function byTagName(root, name, doc) {
    name = String(name);
    return cachedCollection(wrap(root), 'tag:' + name, () => {
      const all = descendants(root, '*');
      if (name === '*') return all;
      const lower = name.toLowerCase();
      return all.filter((n) => {
        const q = qualified(n);
        return dom(NS, n) === 0 ? q === lower : q === name;
      });
    });
  }
  function byTagNameNS(root, ns, name) {
    ns = ns === null || ns === undefined || ns === '' ? null : String(ns); name = String(name);
    return cachedCollection(wrap(root), 'tagns:' + ns + ' ' + name, () =>
      descendants(root, '*').filter((n) => (ns === '*' || nsOf(n) === ns) && (name === '*' || localName(n) === name)));
  }
  function byClassName(root, names) {
    names = String(names);
    return cachedCollection(wrap(root), 'class:' + names, () => {
      const want = tokens(names);
      if (!want.length) return [];
      const quirks = false;
      return descendants(root, '*').filter((n) => {
        const have = tokens(doms(GET_ATTR, n, 0, 0, 'class') || '');
        return want.every((c) => have.includes(c));
      });
    });
  }
  const tokens = (s) => s.split(/[\t\n\f\r ]+/).filter((x) => x);

  // ---- Events ------------------------------------------------------------------------------

  class Event {
    constructor(type, init) {
      init = init == null ? {} : init;
      if (arguments.length === 0) throw new TypeError('Event needs a type');
      const s = state(this);
      s.type = String(type);
      s.bubbles = !!init.bubbles; s.cancelable = !!init.cancelable; s.composed = !!init.composed;
      s.target = null; s.currentTarget = null; s.phase = 0; s.stop = false; s.stopNow = false;
      s.canceled = false; s.dispatching = false; s.initialized = true; s.isTrusted = false;
      s.time = now(); s.passive = false; s.path = [];
      Object.defineProperty(this, 'isTrusted', { get() { return state(this).isTrusted; }, enumerable: true });
    }
    get type() { return state(this).type; }
    get target() { return state(this).target; }
    get srcElement() { return state(this).target; }
    get currentTarget() { return state(this).currentTarget; }
    get eventPhase() { return state(this).phase; }
    get bubbles() { return state(this).bubbles; }
    get cancelable() { return state(this).cancelable; }
    get composed() { return state(this).composed; }
    get defaultPrevented() { return state(this).canceled; }
    get returnValue() { return !state(this).canceled; }
    set returnValue(v) { if (!v) this.preventDefault(); }
    get cancelBubble() { return state(this).stop; }
    set cancelBubble(v) { if (v) state(this).stop = true; }
    get timeStamp() { return state(this).time; }
    composedPath() { const s = state(this); return s.dispatching ? composedPathOf(s) : []; }
    stopPropagation() { state(this).stop = true; }
    stopImmediatePropagation() { const s = state(this); s.stop = true; s.stopNow = true; }
    preventDefault() { const s = state(this); if (s.cancelable && !s.passive) s.canceled = true; }
    initEvent(type, bubbles = false, cancelable = false) {
      const s = state(this);
      if (s.dispatching) return;
      s.type = String(type); s.bubbles = !!bubbles; s.cancelable = !!cancelable;
      s.stop = false; s.stopNow = false; s.canceled = false; s.target = null; s.initialized = true;
    }
  }
  Event.NONE = Event.prototype.NONE = 0; Event.CAPTURING_PHASE = Event.prototype.CAPTURING_PHASE = 1;
  Event.AT_TARGET = Event.prototype.AT_TARGET = 2; Event.BUBBLING_PHASE = Event.prototype.BUBBLING_PHASE = 3;
  class CustomEvent extends Event {
    constructor(type, init) {
      init = init == null ? {} : init; super(type, init); state(this).detail = init.detail === undefined ? null : init.detail; }
    get detail() { return state(this).detail; }
    initCustomEvent(type, bubbles, cancelable, detail) {
      if (state(this).dispatching) return;
      this.initEvent(type, bubbles, cancelable); state(this).detail = detail === undefined ? null : detail;
    }
  }
  class UIEvent extends Event {
    constructor(type, init) {
      init = init == null ? {} : init;
      if (init.view !== undefined && init.view !== null && init.view !== global) throw new TypeError("UIEvent's view is not a Window");
      super(type, init); state(this).view = init.view || null; state(this).uidetail = init.detail | 0; }
    get view() { return state(this).view; }
    get detail() { return state(this).uidetail; }
  }
  class FocusEvent extends UIEvent {
    constructor(type, init) {
      init = init == null ? {} : init; super(type, init); state(this).related = init.relatedTarget || null; }
    get relatedTarget() { return state(this).related; }
  }
  const MOUSE = ['screenX', 'screenY', 'clientX', 'clientY', 'button', 'buttons'];
  const KEYS = ['ctrlKey', 'shiftKey', 'altKey', 'metaKey'];
  class MouseEvent extends UIEvent {
    constructor(type, init) {
      init = init == null ? {} : init;
      super(type, init);
      const s = state(this);
      for (const k of MOUSE) s[k] = init[k] | 0;
      for (const k of KEYS) s[k] = !!init[k];
      s.related = init.relatedTarget || null;
    }
    get relatedTarget() { return state(this).related; }
    get pageX() { return state(this).clientX; }
    get pageY() { return state(this).clientY; }
    get x() { return state(this).clientX; }
    get y() { return state(this).clientY; }
    getModifierState(k) { return !!state(this)[k.toLowerCase() + 'Key']; }
  }
  for (const k of MOUSE.concat(KEYS)) Object.defineProperty(MouseEvent.prototype, k, { get() { return state(this)[k]; }, configurable: true });
  class SubmitEvent extends Event {
    constructor(type, init) {
      init = init == null ? {} : init;
      super(type, init);
      const v = init.submitter;
      if (v !== undefined && v !== null && !(v instanceof HTMLElement)) throw new TypeError("SubmitEvent's submitter is not an HTMLElement");
      state(this).submitter = v || null;
    }
    get submitter() { return state(this).submitter; }
  }
  class WheelEvent extends MouseEvent {
    constructor(type, init) {
      init = init == null ? {} : init;
      super(type, init);
      const s = state(this);
      for (const k of ['deltaX', 'deltaY', 'deltaZ']) s[k] = init[k] === undefined ? 0 : +init[k];
      s.deltaMode = init.deltaMode >>> 0;
    }
    get deltaX() { return state(this).deltaX; }
    get deltaY() { return state(this).deltaY; }
    get deltaZ() { return state(this).deltaZ; }
    get deltaMode() { return state(this).deltaMode; }
  }
  Object.assign(WheelEvent, { DOM_DELTA_PIXEL: 0, DOM_DELTA_LINE: 1, DOM_DELTA_PAGE: 2 });
  class KeyboardEvent extends UIEvent {
    constructor(type, init) {
      init = init == null ? {} : init;
      super(type, init);
      const s = state(this);
      s.key = init.key === undefined ? '' : String(init.key); s.code = init.code === undefined ? '' : String(init.code);
      s.repeat = !!init.repeat; s.location = init.location >>> 0; s.isComposing = !!init.isComposing;
      s.charCode = init.charCode >>> 0; s.keyCode = init.keyCode >>> 0;
      for (const k of KEYS) s[k] = !!init[k];
    }
    get key() { return state(this).key; }
    get code() { return state(this).code; }
    get repeat() { return state(this).repeat; }
    get location() { return state(this).location; }
    get isComposing() { return state(this).isComposing; }
    get charCode() { return state(this).charCode; }
    get keyCode() { return state(this).keyCode; }
    get which() { return state(this).keyCode || state(this).charCode; }
    getModifierState(k) { return !!state(this)[k.toLowerCase() + 'Key']; }
  }
  for (const k of KEYS) Object.defineProperty(KeyboardEvent.prototype, k, { get() { return state(this)[k]; }, configurable: true });
  class InputEvent extends UIEvent {
    constructor(type, init) {
      init = init == null ? {} : init; super(type, init);
      const s = state(this);
      s.data = init.data === undefined || init.data === null ? null : String(init.data);
      s.inputType = init.inputType === undefined ? '' : String(init.inputType);
      s.isComposing = !!init.isComposing;
    }
    get data() { return state(this).data; }
    get inputType() { return state(this).inputType; }
    get isComposing() { return state(this).isComposing; }
    get dataTransfer() { return null; }
    getTargetRanges() { return []; }
  }
  class ErrorEvent extends Event {
    constructor(type, init) {
      init = init == null ? {} : init; super(type, init); Object.assign(state(this), { message: init.message || '', filename: init.filename || '', lineno: init.lineno | 0, colno: init.colno | 0, error: init.error }); }
    get message() { return state(this).message; }
    get filename() { return state(this).filename; }
    get lineno() { return state(this).lineno; }
    get colno() { return state(this).colno; }
    get error() { return state(this).error; }
  }
  class PopStateEvent extends Event {
    constructor(type, init) {
      init = init == null ? {} : init; super(type, init); state(this).st = init.state === undefined ? null : init.state; }
    get state() { return state(this).st; }
  }
  class HashChangeEvent extends Event {
    constructor(type, init) {
      init = init == null ? {} : init; super(type, init); state(this).o = init.oldURL || ''; state(this).nu = init.newURL || ''; }
    get oldURL() { return state(this).o; }
    get newURL() { return state(this).nu; }
  }
  // Events of interfaces the browser never fires, for pages and `createEvent`.
  class BeforeUnloadEvent extends Event {
    get returnValue() { return state(this).rv || ''; }
    set returnValue(v) { state(this).rv = String(v); }
  }
  class CompositionEvent extends UIEvent {
    constructor(type, init) {
      init = init == null ? {} : init; super(type, init); state(this).data = init.data === undefined ? '' : String(init.data); }
    get data() { return state(this).data; }
    initCompositionEvent(type, bubbles, cancelable, view, data) { this.initEvent(type, bubbles, cancelable); state(this).data = String(data === undefined ? '' : data); }
  }
  class TextEvent extends UIEvent {
    get data() { return state(this).data || ''; }
    initTextEvent(type, bubbles, cancelable, view, data) { this.initEvent(type, bubbles, cancelable); state(this).data = String(data === undefined ? '' : data); }
  }
  class DragEvent extends MouseEvent {
    get dataTransfer() { return null; }
  }
  class MessageEvent extends Event {
    constructor(type, init) {
      init = init == null ? {} : init;
      super(type, init);
      Object.assign(state(this), { data: init.data === undefined ? null : init.data, origin: String(init.origin || ''),
        lastEventId: String(init.lastEventId || ''), source: init.source || null, ports: Object.freeze(Array.from(init.ports || [])) });
    }
    get data() { return state(this).data === undefined ? null : state(this).data; }
    get origin() { return state(this).origin || ''; }
    get lastEventId() { return state(this).lastEventId || ''; }
    get source() { return state(this).source || null; }
    get ports() { return state(this).ports || []; }
    initMessageEvent(type, bubbles, cancelable, data, origin, lastEventId, source, ports) {
      needArgs(arguments, 1);
      this.initEvent(type, bubbles, cancelable);
      Object.assign(state(this), { data, origin: String(origin || ''), lastEventId: String(lastEventId || ''), source: source || null, ports: Object.freeze(Array.from(ports || [])) });
    }
  }
  class StorageEvent extends Event {
    constructor(type, init = undefined) {
      if (arguments.length < 1) throw new TypeError('StorageEvent needs a type');
      init = init == null ? {} : init;
      super(type, init);
      const str = (v) => (v === undefined || v === null ? null : String(v));
      Object.assign(state(this), { key: str(init.key), oldValue: str(init.oldValue), newValue: str(init.newValue),
        url: init.url === undefined ? '' : String(init.url), storageArea: init.storageArea || null });
    }
    initStorageEvent(type, bubbles = false, cancelable = false, key = null, oldValue = null, newValue = null, url = '', storageArea = null) {
      if (arguments.length < 1) throw new TypeError('initStorageEvent needs a type');
      if (state(this).dispatching) return;
      this.initEvent(type, bubbles, cancelable);
      const str = (v) => (v === null ? null : String(v));
      Object.assign(state(this), { key: str(key), oldValue: str(oldValue), newValue: str(newValue), url: String(url), storageArea: storageArea || null });
    }
    get key() { const v = state(this).key; return v === undefined ? null : v; }
    get oldValue() { const v = state(this).oldValue; return v === undefined ? null : v; }
    get newValue() { const v = state(this).newValue; return v === undefined ? null : v; }
    get url() { return state(this).url || ''; }
    get storageArea() { return state(this).storageArea || null; }
  }
  class DeviceMotionEvent extends Event {
    get acceleration() { return null; }
    get accelerationIncludingGravity() { return null; }
    get rotationRate() { return null; }
    get interval() { return 0; }
  }
  class DeviceOrientationEvent extends Event {
    get alpha() { return null; }
    get beta() { return null; }
    get gamma() { return null; }
    get absolute() { return false; }
  }
  class ProgressEvent extends Event {
    constructor(type, init) {
      init = init == null ? {} : init; super(type, init); Object.assign(state(this), { lc: !!init.lengthComputable, ld: +init.loaded || 0, tt: +init.total || 0 }); }
    get lengthComputable() { return state(this).lc; }
    get loaded() { return state(this).ld; }
    get total() { return state(this).tt; }
  }

  function listenerOptions(o) {
    if (typeof o === 'boolean' || o === undefined || o === null) return { capture: !!o, once: false, passive: false };
    return { capture: !!o.capture, once: !!o.once, passive: !!o.passive, passiveGiven: o.passive === undefined ? undefined : !!o.passive, signal: o.signal };
  }
  // Tells the browser that an element has a click listener, so the pager can number it.
  const marked = new Set();
  function markClickable(t) {
    const n = id(t);
    if (n > 0 && !marked.has(n) && typeOf(n) === 1) { marked.add(n); dom(CLICKABLE, n); }
  }
  // Adds a listener without telling the browser (the handler properties' own listener).
  function addListener(t, type, callback) {
    const s = state(t);
    (s.listeners || (s.listeners = [])).push({ type, callback, capture: false, once: false, passive: false, removed: false });
  }
  class EventTarget {
    constructor() { state(this).listeners = []; }
    addEventListener(type, callback, options) {
      if (callback === null || callback === undefined) return;
      const o = listenerOptions(options);
      if (o.signal && o.signal.aborted) return;
      const s = state(this);
      const ls = s.listeners || (s.listeners = []);
      type = String(type);
      if (ls.some((l) => l.type === type && l.callback === callback && l.capture === o.capture && !l.removed)) return;
      // Touch and wheel listeners on the window, the document, its element and its body are
      // passive unless asked not to be.
      let passive = o.passive;
      if (o.passiveGiven === undefined && ['touchstart', 'touchmove', 'wheel', 'mousewheel'].includes(type)) {
        passive = this === global || this === document || this === document.documentElement || this === document.body;
      }
      const l = { type, callback, capture: o.capture, once: o.once, passive, removed: false };
      ls.push(l);
      if (type === 'click') markClickable(this);
      if (o.signal) o.signal.addEventListener('abort', () => this.removeEventListener(type, callback, o.capture));
    }
    removeEventListener(type, callback, options) {
      const o = listenerOptions(options);
      const s = state(this);
      const ls = s.listeners || [];
      type = String(type);
      const i = ls.findIndex((l) => l.type === type && l.callback === callback && l.capture === o.capture);
      if (i >= 0) { ls[i].removed = true; ls.splice(i, 1); }
    }
    dispatchEvent(event) {
      if (!(event instanceof Event)) throw new TypeError('Not an Event');
      const es = state(event);
      if (es.dispatching || !es.initialized) fail('InvalidStateError', 'The event is already being dispatched');
      es.isTrusted = false;
      return dispatch(this, event);
    }
  }

  // The event path: the target and its ancestors, then the window for a node in the document.
  function eventParent(t, event) {
    const n = id(t);
    if (n < 0) return null;
    if (n === 0) return event.type === 'load' ? null : global;
    const p = parentOf(n);
    return p < 0 ? null : wrap(p);
  }
  let currentEvent = undefined;
  function dispatch(target, event) {
    const es = state(event);
    es.dispatching = true;
    es.target = target;
    // A click's activation target (DOM §2.9): the target, or the nearest in its path with an
    // activation behavior, if it bubbles.
    const activating = event instanceof MouseEvent && es.type === 'click';
    let activation = null;
    const structs = eventPath(target, event), path = structs.map((x) => x.item);
    for (const t of path) {
      if (activating && !activation && (t === target || es.bubbles) && hasActivation(t)) activation = t;
    }
    es.path = path; es.structs = structs;
    const related = es.related;
    const undo = activation ? preActivate(activation) : null;
    // Each struct's target (its own, or the nearest before it that has one) and related target.
    const at = (i) => { let j = i; while (structs[j].target === null) j--; es.target = structs[j].target; es.related = structs[i].related; };
    for (let i = path.length - 1; i >= 0 && !es.stop; i--) {
      at(i); es.phase = structs[i].target !== null ? 2 : 1; invoke(path[i], event, 'capture');
    }
    for (let i = 0; i < path.length && !es.stop; i++) {
      at(i);
      if (structs[i].target !== null) es.phase = 2;
      else if (!es.bubbles) continue;
      else es.phase = 3;
      invoke(path[i], event, 'bubble');
    }
    // The last struct with a target of its own; a target or related target of it in a shadow
    // tree is hidden afterwards ("clearTargets").
    const last = structs.filter((x) => x.target !== null).pop();
    const hidden = (x) => x instanceof Node && inShadowTree(id(x));
    if (last) { es.target = last.target; es.related = last.related; } else es.related = related;
    if (last && (hidden(last.target) || hidden(last.related))) { es.target = null; es.related = null; }
    es.phase = 0; es.currentTarget = null; es.dispatching = false; es.stop = false; es.stopNow = false;
    es.path = []; es.structs = [];
    if (activation) {
      if (es.canceled) { if (undo) undo(); } else activationBehavior(activation, event, target);
    }
    return !es.canceled;
  }
  // ---- Activation behavior (HTML's, for the elements that have one) ----
  function hasActivation(t) {
    if (!(t instanceof Element)) return false;
    if (t instanceof HTMLAnchorElement || t instanceof HTMLAreaElement || t instanceof HTMLInputElement
      || t instanceof HTMLButtonElement || t instanceof classes.HTMLLabelElement) return true;
    return t instanceof classes.HTMLElement && t.localName === 'summary' && summaryOf(t) !== null;
  }
  // The details element a summary opens and closes: its parent's first summary child.
  function summaryOf(t) {
    const p = t.parentElement;
    if (!p || p.localName !== 'details' || dom(NS, id(p)) !== 0) return null;
    for (const c of p.children) if (c.localName === 'summary') return c === t ? p : null;
    return null;
  }
  // A checkbox or radio button changes before the listeners run (legacy-pre-activation);
  // the returned function puts it back if the click is canceled.
  function preActivate(t) {
    // A disabled one too: only a user's clicks on it are dropped.
    if (!(t instanceof HTMLInputElement)) return null;
    if (t.type === 'checkbox') {
      const was = t.checked, ind = t.indeterminate;
      t.checked = !was; t.indeterminate = false;
      return () => { t.checked = was; t.indeterminate = ind; };
    }
    if (t.type === 'radio') {
      const group = radioGroup(t);
      const was = group.find((r) => r.checked) || null;
      t.checked = true;
      return () => { if (was) was.checked = true; else t.checked = false; };
    }
    return null;
  }
  function radioGroup(t) {
    if (!t.name) return [t];
    const root = t.form || (t.isConnected ? document : null);
    if (!root) return [t];
    return Array.from(root.querySelectorAll('input[type=radio i]')).filter((r) => r.name === t.name && r.form === t.form);
  }
  function activationBehavior(t, event, target) {
    if (t instanceof HTMLInputElement) {
      if (t.type === 'checkbox' || t.type === 'radio') {
        if (!t.isConnected) return;
        dispatch(t, new Event('input', { bubbles: true, composed: true }));
        dispatch(t, new Event('change', { bubbles: true }));
        return;
      }
      if (t.disabled || t.readOnly) return;
      if (t.type === 'submit' || t.type === 'image') {
        if (t.form) submitForm(t.form, t, true);
      } else if (t.type === 'reset') {
        if (t.form) t.form.reset();
      }
    } else if (t instanceof HTMLButtonElement) {
      if (t.disabled || !t.form) return;
      if (t.type === 'submit') submitForm(t.form, t, true);
      else if (t.type === 'reset') t.form.reset();
    } else if (t instanceof HTMLAnchorElement || t instanceof HTMLAreaElement) {
      if (t.hasAttribute('href')) navigateTo(t.href);
    } else if (t instanceof classes.HTMLLabelElement) {
      // A click on interactive content in the label is that content's own.
      for (let x = target; x && x !== t; x = x.parentElement) if (interactive(x)) return;
      const c = t.control;
      if (c && !c.contains(target)) c.click();
    } else {
      const d = summaryOf(t);
      if (d) d.open = !d.open;
    }
  }
  function interactive(x) {
    if (!(x instanceof Element)) return false;
    const n = x.localName;
    if (['button', 'select', 'textarea', 'iframe', 'embed', 'label', 'details'].includes(n)) return true;
    if (n === 'input') return x.type !== 'hidden';
    if ((n === 'a' || n === 'area') && x.hasAttribute('href')) return true;
    return false;
  }
  function invoke(t, event, phase) {
    const es = state(event);
    es.currentTarget = t;
    const ts = state(t);
    // An element's handler content attribute (`onload="..."` from the parser, say) listens
    // from the first event it could answer.
    if (!(ts.handlers && ts.handlers[es.type]) && HANDLER_SET.has(es.type)) {
      const n = id(t);
      if (n >= 0 && typeOf(n) === 1 && doms(GET_ATTR, n, 0, 0, 'on' + es.type) !== null) handlerFor(t, es.type);
    }
    const ls = (ts.listeners || []).slice();
    for (const l of ls) {
      if (l.removed || l.type !== es.type) continue;
      if (es.phase !== 2 && (phase === 'capture') !== l.capture) continue;
      if (es.phase === 2 && (phase === 'capture') !== l.capture) continue;
      if (l.once) t.removeEventListener(l.type, l.callback, l.capture);
      es.passive = l.passive;
      const before = currentEvent;
      currentEvent = event;
      // A listener the browser called (no script below it) is followed by a microtask
      // checkpoint, as HTML's "clean up after running script" says; one a script's
      // dispatchEvent called is not.
      const top = browserTask;
      browserTask = false;
      try {
        if (typeof l.callback === 'function') l.callback.call(t, event);
        else if (l.callback && typeof l.callback.handleEvent === 'function') l.callback.handleEvent(event);
      } catch (e) { reportError(e); }
      if (top) drainJobs();
      browserTask = top;
      currentEvent = before;
      es.passive = false;
      if (es.stopNow) break;
    }
  }
  // Event handler properties (onclick and so on), and their content attributes.
  const HANDLERS = ['abort', 'blur', 'change', 'click', 'close', 'contextmenu', 'dblclick', 'error', 'focus',
    'input', 'keydown', 'keypress', 'keyup', 'load', 'mousedown', 'mouseenter', 'mouseleave', 'mousemove',
    'mouseout', 'mouseover', 'mouseup', 'reset', 'resize', 'scroll', 'select', 'submit', 'toggle', 'wheel',
    'pointerdown', 'pointerup', 'pointermove', 'touchstart', 'touchend', 'touchmove', 'animationend',
    'transitionend', 'focusin', 'focusout', 'beforeunload', 'unload', 'hashchange', 'popstate', 'message',
    'messageerror', 'readystatechange', 'DOMContentLoaded', 'visibilitychange'];
  const HANDLER_SET = new Set(HANDLERS);
  function handlerFor(t, type) {
    const s = state(t);
    s.handlers = s.handlers || {};
    let h = s.handlers[type];
    if (h) return h;
    h = s.handlers[type] = { value: null, attr: undefined };
    addListener(t, type, function (e) {
      const f = handlerValue(t, type);
      if (typeof f !== 'function') return;
      const r = type === 'error' && t === global && e instanceof ErrorEvent
        ? f.call(t, e.message, e.filename, e.lineno, e.colno, e.error) : f.call(t, e);
      if (type === 'beforeunload' ? r !== undefined && r !== null : r === false) e.preventDefault();
    });
    return h;
  }
  // The handlers a body or frameset element forwards to its window.
  const WINDOW_FORWARDED = new Set(['blur', 'error', 'focus', 'load', 'resize', 'scroll', 'afterprint', 'beforeprint',
    'beforeunload', 'hashchange', 'languagechange', 'message', 'messageerror', 'offline', 'online', 'pagehide',
    'pageshow', 'popstate', 'rejectionhandled', 'storage', 'unhandledrejection', 'unload']);
  const forwards = (n) => n >= 0 && typeOf(n) === 1 && dom(NS, n) === 0 && (local(n) === 'body' || local(n) === 'frameset');
  // The source of a handler content attribute: the element's own, or, for the window, the one
  // last set on a body (or the document's body's).
  function handlerSource(t, type, h) {
    if (t === global) {
      if (h.src !== undefined) return h.src;
      const b = document.body;
      return b && WINDOW_FORWARDED.has(type) ? doms(GET_ATTR, id(b), 0, 0, 'on' + type) : null;
    }
    const n = id(t);
    return n >= 0 && typeOf(n) === 1 && attrNSOf(n, 'on' + type) === null ? doms(GET_ATTR, n, 0, 0, 'on' + type) : null;
  }
  // A handler's value: what was set by script, else its content attribute, compiled.
  function handlerValue(t, type) {
    const h = handlerFor(t, type);
    if (h.value !== null) return h.value;
    const src = handlerSource(t, type, h);
    if (src === null) return null;
    if (h.attr !== src) {
      if (!inlineAllowed()) h.compiled = null;
      else try { h.compiled = new RealFunction('event', src); } catch (err) { reportError(err); h.compiled = null; }
      h.attr = src;
    }
    return h.compiled;
  }
  function defineHandlers(proto, types) {
    for (const type of types) {
      Object.defineProperty(proto, 'on' + type.toLowerCase(), {
        get() { return handlerValue(this, type); },
        set(v) { handlerFor(this, type).value = typeof v === 'function' || (v && typeof v === 'object') ? v : null; if (type === 'click' && v) markClickable(this); },
        configurable: true, enumerable: true,
      });
    }
  }

  // ---- Nodes -------------------------------------------------------------------------------

  function qualified(n) {
    return local(n);
  }
  // HTML elements made by createElementNS with a prefix: the parser's HTML elements have no
  // prefix, even with a colon in their name.
  const prefixed = new Set();
  // An element createElement made in an XML document has its whole name as its local name.
  const unprefixed = new Set();
  const hasPrefix = (n) => (dom(NS, n) !== 0 && !unprefixed.has(n)) || prefixed.has(n);
  function localName(n) {
    const q = local(n);
    const i = !hasPrefix(n) ? -1 : q.indexOf(':');
    return i < 0 ? q : q.slice(i + 1);
  }
  function tagName(n) {
    const q = qualified(n);
    return dom(NS, n) === 0 && ownerIsHTML(n) ? q.replace(/[a-z]+/g, (m) => m.toUpperCase()) : q;
  }
  const ownerIsHTML = (n) => !xmlDocs.has(docFor(n));

  class Node extends EventTarget {
    constructor() { super(); throw new TypeError('Illegal constructor'); }
    get nodeType() { return typeOf(id(this)); }
    get nodeName() {
      const n = id(this);
      switch (typeOf(n)) {
        case 1: return tagName(n);
        case 3: return '#text';
        case 4: return '#cdata-section';
        case 7: return piTargets.get(n);
        case 8: return '#comment';
        case 9: return '#document';
        case 10: return doms(NAME, n);
        case 11: return '#document-fragment';
      }
      return '';
    }
    get baseURI() { return document.URL; }
    get isConnected() { return composedRootOf(id(this)) === 0; }
    get ownerDocument() { return wrap(ownerOf(id(this))); }
    getRootNode(options) { return wrap(options && options.composed ? composedRootOf(id(this)) : rootOf(id(this))); }
    get assignedSlot() { return assignedSlotOf(this); }
    get parentNode() { return wrap(parentOf(id(this))); }
    get parentElement() { const p = parentOf(id(this)); return p >= 0 && isElement(p) ? wrap(p) : null; }
    hasChildNodes() { return kids(id(this)).length > 0; }
    get childNodes() {
      const s = state(this), n = id(this);
      return s.childNodes || (s.childNodes = makeList(NodeList, () => kids(n)));
    }
    get firstChild() { const k = kids(id(this)); return k.length ? wrap(k[0]) : null; }
    get lastChild() { const k = kids(id(this)); return k.length ? wrap(k[k.length - 1]) : null; }
    get previousSibling() {
      const n = id(this), p = parentOf(n);
      if (p < 0) return null;
      const k = kids(p), i = k.indexOf(n);
      return i > 0 ? wrap(k[i - 1]) : null;
    }
    get nextSibling() {
      const n = id(this), p = parentOf(n);
      if (p < 0) return null;
      const k = kids(p), i = k.indexOf(n);
      return i >= 0 && i + 1 < k.length ? wrap(k[i + 1]) : null;
    }
    get nodeValue() {
      const t = typeOf(id(this));
      return isCharData(t) ? dataOf(id(this)) : null;
    }
    set nodeValue(v) {
      const t = typeOf(id(this));
      if (isCharData(t)) setData(id(this), v === null ? '' : String(v));
    }
    get textContent() {
      const n = id(this), t = typeOf(n);
      if (t === 9 || t === 10) return null;
      if (isCharData(t)) return dataOf(n);
      return doms(TEXT_CONTENT, n);
    }
    set textContent(v) {
      const n = id(this), t = typeOf(n);
      if (t === 9 || t === 10) return;
      if (isCharData(t)) { setData(n, v === null ? '' : String(v)); return; }
      replaceAll(n, v === null || v === '' ? -1 : createText(String(v), ownerOf(n) < 0 ? n : ownerOf(n)));
    }
    appendChild(c) { return wrap(insert(id(this), nodeId(c, 'node'), -1)); }
    insertBefore(c, ref) {
      const r = ref === null || ref === undefined ? -1 : nodeId(ref, 'child');
      const nn = nodeId(c, 'node');
      if (r === nn) { const nx = this.childNodes; const k = kids(id(this)); const i = k.indexOf(r); return wrap(insert(id(this), nn, i >= 0 && i + 1 < k.length ? k[i + 1] : -1)); }
      return wrap(insert(id(this), nn, r));
    }
    removeChild(c) {
      const n = nodeId(c, 'child');
      if (parentOf(n) !== id(this)) fail('NotFoundError', 'The node to remove is not a child of this node');
      remove(n);
      return c;
    }
    replaceChild(node, child) {
      const p = id(this), nn = nodeId(node, 'node'), c = nodeId(child, 'child');
      const pt = typeOf(p);
      if (pt !== 1 && pt !== 9 && pt !== 11) fail('HierarchyRequestError');
      if (shadowIncludingAncestor(nn, p)) fail('HierarchyRequestError');
      if (parentOf(c) !== p) fail('NotFoundError', 'The node to replace is not a child of this node');
      const nt = typeOf(nn);
      if (nt === 9 || (nt === 10 && pt !== 9) || ((nt === 3 || nt === 4) && pt === 9)) fail('HierarchyRequestError');
      if (pt === 9) checkDocumentReplace(p, nn, c);
      const k = kids(p), i = k.indexOf(c);
      let ref = i + 1 < k.length ? k[i + 1] : -1;
      if (ref === nn) { const j = k.indexOf(nn); ref = j + 1 < k.length ? k[j + 1] : -1; }
      let prev = i > 0 ? k[i - 1] : -1;
      if (prev === nn) { const j = k.indexOf(nn); prev = j > 0 ? k[j - 1] : -1; }
      const added = nt === 11 ? kids(nn).slice() : [nn];
      // DOM §4.2.3 "replace": the node leaves its old place first (a record of its own), then
      // the child goes, without one.
      if (nt !== 11 && parentOf(nn) >= 0) remove(nn);
      const removedNodes = parentOf(c) === p ? [c] : [];
      const doc = ownerOf(c);
      if (removedNodes.length) {
        transient(c, p);
        dom(REMOVE, c);
        changed(p);
        owners[c] = doc;
      }
      try { insert(p, nn, ref, true); } catch (e) { if (removedNodes.length) { dom(INSERT, p, c, ref); changed(); } throw e; }
      record('childList', p, { addedNodes: makeStatic(added), removedNodes: makeStatic(removedNodes), previousSibling: wrap(prev), nextSibling: wrap(ref) });
      return child;
    }
    cloneNode(deep = false) {
      const n = id(this);
      if (typeOf(n) === 9 && n === 0 && false) fail('NotSupportedError');
      const c = dom(CLONE, n, deep ? 1 : 0);
      if (c < 0) fail('NotSupportedError', "This node can't be cloned");
      owners[c] = typeOf(n) === 9 ? -1 : ownerOf(n);
      copyMarks(n, c, deep);
      if (shadowOf.size) cloneShadows(n, c, deep);
      return wrap(c);
    }
    normalize() {
      const n = id(this);
      // DOM §4.4, with the live ranges in the merged nodes moving into the first.
      const nextOf = (x) => { const k = kids(parentOf(x)), i = k.indexOf(x); return i + 1 < k.length ? k[i + 1] : -1; };
      for (const t of descendantsAll(n)) {
        if (typeOf(t) !== 3 || parentOf(t) < 0) continue;
        let length = dataOf(t).length;
        if (length === 0) { remove(t); continue; }
        const merged = [];
        for (let x = nextOf(t); x >= 0 && typeOf(x) === 3; x = nextOf(x)) merged.push(x);
        // Each sibling's data is appended (if any) just before it is removed.
        for (const x of merged) {
          const d = dataOf(x);
          if (d !== '') {
            replaceDataSteps(t, length, 0, d);
            rangesMerge(t, x, length);
            length += d.length;
          }
          remove(x);
        }
      }
    }
    contains(o) {
      if (o === null || o === undefined) return false;
      return inclusiveAncestor(id(this), nodeId(o));
    }
    isSameNode(o) { return o === this; }
    isEqualNode(o) {
      if (o === null || o === undefined) return false;
      return equalNodes(id(this), nodeId(o));
    }
    compareDocumentPosition(o) {
      const a = nodeId(o), b = id(this);
      if (a === b) return 0;
      const ra = rootOf(a), rb = rootOf(b);
      if (ra !== rb) return 1 | 32 | (ra < rb ? 2 : 4);
      if (inclusiveAncestor(a, b)) return 8 | 2;
      if (inclusiveAncestor(b, a)) return 16 | 4;
      const order = [ra].concat(descendantsAll(ra));
      return order.indexOf(a) < order.indexOf(b) ? 2 : 4;
    }
    // DOM §4.4 "locate a namespace".
    lookupNamespaceURI(prefix) {
      if (prefix === '' || prefix === undefined) prefix = null;
      let n;
      if (this instanceof Attr) n = state(this).element;
      else {
        n = id(this);
        const t = typeOf(n);
        if (t === 9) n = kids(n).find(isElement);
        else if (t === 10 || t === 11) return null;
        else if (t !== 1) { n = parentOf(n); if (n !== undefined && n >= 0 && !isElement(n)) return null; }
      }
      if (n === undefined || n < 0) return null;
      if (prefix === 'xml') return 'http://www.w3.org/XML/1998/namespace';
      if (prefix === 'xmlns') return 'http://www.w3.org/2000/xmlns/';
      const XMLNS = 'http://www.w3.org/2000/xmlns/';
      for (; n !== undefined && n >= 0 && isElement(n); n = parentOf(n)) {
        const w = wrap(n), ns = nsOf(n);
        if (ns !== null && w.prefix === prefix) return ns;
        for (let i = 0, c = dom(ATTR_COUNT, n); i < c; i++) {
          const q = doms(ATTR_NAME, n, i);
          if (attrNSOf(n, q) !== XMLNS) continue;
          const p = attrPrefix(n, q), l = p === null ? q : q.slice(p.length + 1);
          if ((prefix !== null && p === 'xmlns' && l === prefix) || (prefix === null && p === null && l === 'xmlns')) {
            const v = doms(ATTR_VALUE, n, i);
            return v === '' ? null : v;
          }
        }
      }
      return null;
    }
    lookupPrefix(ns) { return null; }
    isDefaultNamespace(ns) { return (ns === '' ? null : ns) === this.lookupNamespaceURI(null); }
  }
  const NODE_TYPES = ['ELEMENT_NODE', 'ATTRIBUTE_NODE', 'TEXT_NODE', 'CDATA_SECTION_NODE', 'ENTITY_REFERENCE_NODE',
    'ENTITY_NODE', 'PROCESSING_INSTRUCTION_NODE', 'COMMENT_NODE', 'DOCUMENT_NODE', 'DOCUMENT_TYPE_NODE',
    'DOCUMENT_FRAGMENT_NODE', 'NOTATION_NODE'];
  NODE_TYPES.forEach((k, i) => { Node[k] = Node.prototype[k] = i + 1; });
  const POSITIONS = { DOCUMENT_POSITION_DISCONNECTED: 1, DOCUMENT_POSITION_PRECEDING: 2, DOCUMENT_POSITION_FOLLOWING: 4,
    DOCUMENT_POSITION_CONTAINS: 8, DOCUMENT_POSITION_CONTAINED_BY: 16, DOCUMENT_POSITION_IMPLEMENTATION_SPECIFIC: 32 };
  for (const k in POSITIONS) Node[k] = Node.prototype[k] = POSITIONS[k];

  // A copy's processing instructions and CDATA sections are marked as the original's are.
  function copyMarks(from, to, deep) {
    if (!piTargets.size && !cdata.size && !xmlDocs.size && !attrNS.size && !prefixed.size && !nulComments.size && !unprefixed.size) return;
    const a = [from].concat(deep ? descendantsAll(from) : []), b = [to].concat(deep ? descendantsAll(to) : []);
    for (let i = 0; i < a.length && i < b.length; i++) {
      if (piTargets.has(a[i])) piTargets.set(b[i], piTargets.get(a[i]));
      if (cdata.has(a[i])) cdata.add(b[i]);
      if (nulComments.has(a[i])) nulComments.add(b[i]);
      if (attrNS.has(a[i])) attrNS.set(b[i], new Map(attrNS.get(a[i])));
      if (prefixed.has(a[i])) prefixed.add(b[i]);
      if (unprefixed.has(a[i])) unprefixed.add(b[i]);
    }
    if (xmlDocs.has(from)) xmlDocs.add(to);
  }
  function inclusiveAncestor(a, n) {
    for (let x = n; x >= 0; x = parentOf(x)) if (x === a) return true;
    return false;
  }
  function descendantsAll(n) {
    const out = [];
    const stack = kids(n).slice().reverse();
    while (stack.length) {
      const x = stack.pop();
      out.push(x);
      const k = kids(x);
      for (let i = k.length - 1; i >= 0; i--) stack.push(k[i]);
    }
    return out;
  }
  function equalNodes(a, b) {
    const t = typeOf(a);
    if (t !== typeOf(b)) return false;
    if (t === 10) return doms(NAME, a) === doms(NAME, b) && doms(DATA, a) === doms(DATA, b) && doms(SYSTEM_ID, a) === doms(SYSTEM_ID, b);
    if (t === 1) {
      if (local(a) !== local(b) || dom(NS, a) !== dom(NS, b)) return false;
      const na = dom(ATTR_COUNT, a);
      if (na !== dom(ATTR_COUNT, b)) return false;
      for (let i = 0; i < na; i++) {
        const v = doms(GET_ATTR, b, 0, 0, doms(ATTR_NAME, a, i));
        if (v === null || v !== doms(ATTR_VALUE, a, i)) return false;
      }
    }
    if (isCharData(t) && dataOf(a) !== dataOf(b)) return false;
    if (t === 7 && piTargets.get(a) !== piTargets.get(b)) return false;
    const ka = kids(a), kb = kids(b);
    if (ka.length !== kb.length) return false;
    for (let i = 0; i < ka.length; i++) if (!equalNodes(ka[i], kb[i])) return false;
    return true;
  }
  function replaceAll(n, node) {
    const removed = kids(n).slice();
    const added = node < 0 ? [] : typeOf(node) === 11 ? kids(node).slice() : [node];
    const saved = observers;
    if (node >= 0) {
      // Check first, so that a refused node leaves the children as they were.
      const t = typeOf(node);
      if (t === 9 || (t === 10 && typeOf(n) !== 9)) fail('HierarchyRequestError');
      if (shadowIncludingAncestor(node, n)) fail('HierarchyRequestError');
    }
    const doc = ownerOf(n) < 0 ? n : ownerOf(n);
    for (const k of removed) { transient(k, n); dom(REMOVE, k); owners[k] = doc; }
    changed(n);
    if (node >= 0 && typeOf(node) === 11) for (const m of added) rangesRemove(m, node);
    if (node >= 0) {
      const obs = observers.length;
      const r = dom(INSERT, n, node, -1);
      if (r < 0) fail('HierarchyRequestError');
      changed(n);
      for (const m of added) owners[m] = doc;
      if (obs && typeOf(node) === 11 && added.length) record('childList', node, { removedNodes: makeStatic(added) });
    }
    if (removed.length || added.length) record('childList', n, { addedNodes: makeStatic(added), removedNodes: makeStatic(removed) });
    for (const m of added) connected(m);
  }
  // A character data node's data, without a processing instruction's mark.
  function dataOf(n) {
    const d = doms(DATA, n);
    return piTargets.has(n) ? d.slice(d.indexOf('\0', 1) + 1) : d;
  }
  function writeData(n, s) {
    if (piTargets.has(n)) s = '\0' + piTargets.get(n) + '\0' + s;
    else if (s.charCodeAt(0) === 0) nulComments.add(n);
    dom(SET_DATA, n, 0, 0, s);
  }
  // "Replace data" (DOM §4.10), with the live ranges in the node following.
  function replaceDataSteps(n, offset, count, s) {
    const d = dataOf(n);
    if (offset > d.length) fail('IndexSizeError');
    count = Math.min(count, d.length - offset);
    writeData(n, d.slice(0, offset) + s + d.slice(offset + count));
    changed(n);
    record('characterData', n, { oldValue: d });
    rangesReplaceData(n, offset, count, s.length);
  }
  function setData(n, s) { replaceDataSteps(n, 0, dataOf(n).length, s); }
  function checkDocumentReplace(doc, node, child) {
    const t = typeOf(node);
    const others = kids(doc).filter((k) => k !== child);
    const elements = others.filter(isElement).length;
    const doctypes = others.filter((k) => typeOf(k) === 10).length;
    if (t === 3) fail('HierarchyRequestError');
    if (t === 11) {
      const fk = kids(node);
      const fe = fk.filter(isElement).length;
      if (fe > 1 || fk.some((k) => typeOf(k) === 3)) fail('HierarchyRequestError');
      if (fe === 1 && elements > 0) fail('HierarchyRequestError');
      if (fe === 1 && followingDoctype(doc, child)) fail('HierarchyRequestError');
    }
    if (t === 1) {
      if (elements > 0) fail('HierarchyRequestError');
      if (followingDoctype(doc, child)) fail('HierarchyRequestError');
    }
    if (t === 10) {
      if (doctypes > 0) fail('HierarchyRequestError');
      const k = kids(doc), i = k.indexOf(child);
      if (k.slice(0, i).some(isElement)) fail('HierarchyRequestError');
    }
  }
  function followingDoctype(doc, child) {
    const k = kids(doc), i = k.indexOf(child);
    return k.slice(i + 1).some((x) => typeOf(x) === 10);
  }

  // Mixins.
  function parentNodeMixin(cls) {
    Object.defineProperties(cls.prototype, Object.getOwnPropertyDescriptors({
      get children() {
        const n = id(this);
        return cachedCollection(this, 'children', () => kids(n).filter(isElement));
      },
      get firstElementChild() { return wrap(kids(id(this)).find(isElement)); },
      get lastElementChild() { const k = kids(id(this)).filter(isElement); return k.length ? wrap(k[k.length - 1]) : null; },
      get childElementCount() { return kids(id(this)).filter(isElement).length; },
      append(...nodes) { const n = id(this); insert(n, nodesToNode(nodes, docFor(n)), -1); },
      prepend(...nodes) { const n = id(this); const k = kids(n); insert(n, nodesToNode(nodes, docFor(n)), k.length ? k[0] : -1); },
      replaceChildren(...nodes) {
        const n = id(this);
        const node = nodesToNode(nodes, docFor(n));
        if (typeOf(n) === 9) {
          const t = typeOf(node);
          const fk = t === 11 ? kids(node) : [node];
          if (fk.filter(isElement).length > 1 || fk.some((k) => typeOf(k) === 3)) fail('HierarchyRequestError');
        }
        replaceAll(n, nodes.length ? node : -1);
      },
      querySelector(s) { needArgs(arguments, 1); const r = query(id(this), s, 0); return r.length ? wrap(r[0]) : null; },
      querySelectorAll(s) { needArgs(arguments, 1); return makeStatic(query(id(this), s, 1)); },
      getElementsByTagName(name) { return byTagName(id(this), name); },
      getElementsByTagNameNS(ns, name) { return byTagNameNS(id(this), ns, name); },
      getElementsByClassName(names) { return byClassName(id(this), names); },
    }));
  }
  function childNodeMixin(cls) {
    Object.defineProperties(cls.prototype, Object.getOwnPropertyDescriptors({
      before(...nodes) {
        const n = id(this), p = parentOf(n);
        if (p < 0) return;
        const k = kids(p);
        let i = k.indexOf(n);
        while (i > 0 && nodes.some((x) => id(x) === k[i - 1])) i--;
        const ref = i > 0 ? k[i - 1] : -1;
        const node = nodesToNode(nodes, docFor(n));
        const k2 = kids(p);
        insert(p, node, ref < 0 ? (k2.length ? k2[0] : -1) : (k2[k2.indexOf(ref) + 1] === undefined ? -1 : k2[k2.indexOf(ref) + 1]));
      },
      after(...nodes) {
        const n = id(this), p = parentOf(n);
        if (p < 0) return;
        const k = kids(p);
        let i = k.indexOf(n) + 1;
        while (i < k.length && nodes.some((x) => id(x) === k[i])) i++;
        const ref = i < k.length ? k[i] : -1;
        insert(p, nodesToNode(nodes, docFor(n)), ref);
      },
      replaceWith(...nodes) {
        const n = id(this), p = parentOf(n);
        if (p < 0) return;
        const k = kids(p);
        let i = k.indexOf(n) + 1;
        while (i < k.length && nodes.some((x) => id(x) === k[i])) i++;
        const ref = i < k.length ? k[i] : -1;
        const node = nodesToNode(nodes, docFor(n));
        if (parentOf(n) === p) {
          // Check first by inserting before n, then take n out.
          insert(p, node, n);
          remove(n);
        } else insert(p, node, ref);
      },
      remove() { remove(id(this)); },
    }));
  }
  function elementSiblingMixin(cls) {
    Object.defineProperties(cls.prototype, Object.getOwnPropertyDescriptors({
      get previousElementSibling() {
        const n = id(this), p = parentOf(n);
        if (p < 0) return null;
        const k = kids(p);
        for (let i = k.indexOf(n) - 1; i >= 0; i--) if (isElement(k[i])) return wrap(k[i]);
        return null;
      },
      get nextElementSibling() {
        const n = id(this), p = parentOf(n);
        if (p < 0) return null;
        const k = kids(p);
        for (let i = k.indexOf(n) + 1; i < k.length; i++) if (isElement(k[i])) return wrap(k[i]);
        return null;
      },
    }));
  }
  const docFor = (n) => (typeOf(n) === 9 ? n : ownerOf(n));

  function query(root, s, all) {
    s = String(s);
    const r = doml(QUERY, root, all, 0, s);
    if (r === null) fail('SyntaxError', "'" + s + "' is not a valid selector");
    return r;
  }

  // ---- Character data ----------------------------------------------------------------------

  class CharacterData extends Node {
    get data() { return dataOf(id(this)); }
    set data(v) { setData(id(this), v === null ? '' : String(v)); }
    get length() { return this.data.length; }
    substringData(offset, count) {
      const d = this.data; offset >>>= 0; count >>>= 0;
      if (offset > d.length) fail('IndexSizeError');
      return d.substring(offset, offset + count);
    }
    appendData(s) { needArgs(arguments, 1); replaceDataSteps(id(this), this.length, 0, String(s)); }
    insertData(offset, s) { needArgs(arguments, 2); replaceDataSteps(id(this), offset >>> 0, 0, String(s)); }
    deleteData(offset, count) { needArgs(arguments, 2); replaceDataSteps(id(this), offset >>> 0, count >>> 0, ''); }
    replaceData(offset, count, s) { needArgs(arguments, 3); replaceDataSteps(id(this), offset >>> 0, count >>> 0, String(s)); }
  }
  childNodeMixin(CharacterData);
  elementSiblingMixin(CharacterData);
  class Text extends CharacterData {
    constructor(data = '') {
      return wrap(createText(String(data), 0));
    }
    splitText(offset) {
      const d = this.data; offset >>>= 0;
      if (offset > d.length) fail('IndexSizeError');
      const n = id(this);
      // DOM §4.11 "split a Text node".
      const t = createText(d.slice(offset), ownerOf(n));
      const p = parentOf(n);
      if (p >= 0) {
        const k = kids(p);
        insert(p, t, k[k.indexOf(n) + 1] === undefined ? -1 : k[k.indexOf(n) + 1]);
        rangesSplit(n, t, offset, p);
      }
      replaceDataSteps(n, offset, d.length - offset, '');
      return wrap(t);
    }
    get wholeText() {
      const n = id(this), p = parentOf(n);
      if (p < 0) return this.data;
      const k = kids(p);
      let i = k.indexOf(n), j = i;
      while (i > 0 && typeOf(k[i - 1]) === 3) i--;
      while (j + 1 < k.length && typeOf(k[j + 1]) === 3) j++;
      return k.slice(i, j + 1).map((x) => doms(DATA, x)).join('');
    }
  }
  class CDATASection extends Text {}
  class Comment extends CharacterData {
    constructor(data = '') {
      const n = dom(CREATE_COMMENT, 0, 0, 0, String(data));
      plainComments.add(n);
      if (String(data).charCodeAt(0) === 0) nulComments.add(n);
      owners[n] = 0;
      return wrap(n);
    }
  }
  class ProcessingInstruction extends CharacterData {
    get target() { return piTargets.get(id(this)); }
  }

  // @include pi.js

  class DocumentType extends Node {
    get name() { return doms(NAME, id(this)); }
    get publicId() { return doms(DATA, id(this)); }
    get systemId() { return doms(SYSTEM_ID, id(this)); }
  }
  childNodeMixin(DocumentType);

  class DocumentFragment extends Node {
    constructor() {
      const n = dom(CREATE_FRAGMENT);
      owners[n] = 0;
      return wrap(n);
    }
    getElementById(v) { const r = dom(BY_ID, id(this), 0, 0, String(v)); return wrap(r); }
  }
  parentNodeMixin(DocumentFragment);

  // ---- Elements ----------------------------------------------------------------------------

  class Attr extends Node {
    get name() { return state(this).name; }
    get localName() { const s = state(this); return s.element === undefined ? (s.local || s.name) : attrLocal(s.element, s.name); }
    get namespaceURI() { const s = state(this); return s.element === undefined ? (s.ns || null) : attrNSOf(s.element, s.name); }
    get prefix() { const s = state(this); return s.element === undefined ? (s.prefix || null) : attrPrefix(s.element, s.name); }
    get specified() { return true; }
    get ownerElement() { const e = state(this).element; return e === undefined ? null : wrap(e); }
    get value() {
      const s = state(this);
      if (s.element === undefined) return s.value;
      const v = doms(GET_ATTR, s.element, 0, 0, s.name);
      return v === null ? s.value : (s.value = v);
    }
    set value(v) {
      const s = state(this);
      if (s.element === undefined) s.value = String(v); else setAttribute(s.element, s.name, String(v));
    }
    get nodeType() { return 2; }
    get nodeName() { return this.name; }
    get nodeValue() { return this.value; }
    set nodeValue(v) { this.value = v; }
    get textContent() { return this.value; }
    set textContent(v) { this.value = v; }
    get ownerDocument() { return document; }
    get parentNode() { return null; }
    get childNodes() { return makeStatic([]); }
    get firstChild() { return null; }
    get lastChild() { return null; }
    get previousSibling() { return null; }
    get nextSibling() { return null; }
    hasChildNodes() { return false; }
    cloneNode() {
      const a = makeAttr(undefined, this.name, this.value);
      if (this.namespaceURI !== null) Object.assign(state(a), { ns: this.namespaceURI, prefix: this.prefix, local: this.localName });
      return a;
    }
  }
  function makeAttr(element, name, value) {
    const a = Object.create(Attr.prototype);
    priv.set(a, { element, name, value });
    return a;
  }
  function attrNode(element, name) {
    const w = wrap(element), s = state(w);
    s.attrs = s.attrs || {};
    return s.attrs[name] || (s.attrs[name] = makeAttr(element, name, ''));
  }
  class NamedNodeMap {
    constructor() { throw new TypeError('Illegal constructor'); }
    get length() { return dom(ATTR_COUNT, state(this).n); }
    item(i) { const n = state(this).n; i >>>= 0; return i < dom(ATTR_COUNT, n) ? attrNode(n, doms(ATTR_NAME, n, i)) : null; }
    getNamedItem(name) { const n = state(this).n; name = attrName(n, name); return doms(GET_ATTR, n, 0, 0, name) === null ? null : attrNode(n, name); }
    getNamedItemNS(ns, name) { const n = state(this).n; const q = findAttrNS(n, normNS(ns), String(name)); return q === null ? null : attrNode(n, q); }
    removeNamedItemNS(ns, name) {
      const n = state(this).n; const q = findAttrNS(n, normNS(ns), String(name));
      if (q === null) fail('NotFoundError');
      const a = attrNode(n, q); a.value; removeAttribute(n, q); detachAttr(n, q);
      return a;
    }
    // DOM §4.9.2 "set an attribute".
    setNamedItem(a) {
      if (!(a instanceof Attr)) throw new TypeError("parameter 1 is not of type 'Attr'");
      const n = state(this).n, as = state(a);
      if (as.element !== undefined && as.element !== n) fail('InUseAttributeError');
      const ns = as.element === undefined ? (as.ns || null) : attrNSOf(as.element, as.name);
      const q = findAttrNS(n, ns, a.localName);
      if (q !== null && as.element === n && q === as.name) return a;
      const value = a.value, prefix = a.prefix, name = a.name;
      let old = null;
      if (q !== null) {
        old = attrNode(n, q);
        old.value;
        if (q !== name) removeAttribute(n, q);
        detachAttr(n, q);
      }
      if (ns !== null) setAttrInfo(n, name, ns, prefix);
      setAttribute(n, name, value);
      as.element = n; as.value = value;
      const es = state(wrap(n));
      es.attrs = es.attrs || {};
      es.attrs[name] = a;
      return old;
    }
    removeNamedItem(name) {
      const n = state(this).n; const a = this.getNamedItem(name);
      if (!a) fail('NotFoundError');
      a.value; removeAttribute(n, attrName(n, name)); detachAttr(n, a.name);
      return a;
    }
    [Symbol.iterator]() { const l = []; for (let i = 0; i < this.length; i++) l.push(this.item(i)); return l[Symbol.iterator](); }
  }
  function detachAttr(n, name) {
    const s = state(wrap(n));
    if (s.attrs && s.attrs[name]) { const a = s.attrs[name]; const as = state(a); as.element = undefined; delete s.attrs[name]; }
  }
  // A name given to the attribute methods: lowercased on an HTML element in an HTML document.
  const attrName = (n, name) => (dom(NS, n) === 0 && ownerIsHTML(n) ? String(name).toLowerCase() : String(name));
  const VALID_NAME = /^[A-Za-z_:\u00C0-\u00D6\u00D8-\u00F6\u00F8-\u02FF\u0370-\u037D\u037F-\u1FFF\u200C-\u200D\u2070-\u218F\u2C00-\u2FEF\u3001-\uD7FF\uF900-\uFDCF\uFDF0-\uFFFD\uD800-\uDFFF][A-Za-z0-9_:.\-\u00B7\u00C0-\u00D6\u00D8-\u00F6\u00F8-\u037D\u037F-\u1FFF\u200C-\u200D\u203F\u2040\u2070-\u218F\u2C00-\u2FEF\u3001-\uD7FF\uF900-\uFDCF\uFDF0-\uFFFD\uD800-\uDFFF]*$/;
  // A method called with fewer arguments than it requires throws, as Web IDL says.
  function needArgs(args, n) {
    if (args.length < n) throw new TypeError(n + ' argument' + (n > 1 ? 's' : '') + ' required, but only ' + args.length + ' present.');
  }
  function checkName(name) {
    if (!VALID_NAME.test(name)) fail('InvalidCharacterError', "'" + name + "' is not a valid name");
  }
  // The DOM Standard's names (§1.6 "Namespaces"): an element's local name starts with a letter
  // and has no white space, NUL, `/` or `>`, or else is made of name characters; an
  // attribute's local name and a prefix only lack those (and `=`, for an attribute).
  const validElementLocal = (n) => n !== '' && (/^[A-Za-z]/.test(n) ? !/[\t\n\f\r \0\/>]/.test(n)
    : /^[:_\u0080-\u{10FFFF}][A-Za-z0-9\-.:_\u0080-\u{10FFFF}]*$/u.test(n));
  const validAttrLocal = (n) => n !== '' && !/[\t\n\f\r \0\/=>]/.test(n);
  const validPrefix = (n) => n !== '' && !/[\t\n\f\r \0\/>]/.test(n);
  function checkElementName(n) { if (!validElementLocal(n)) fail('InvalidCharacterError', "'" + n + "' is not a valid element name"); }
  function checkAttrName(n) { if (!validAttrLocal(n)) fail('InvalidCharacterError', "'" + n + "' is not a valid attribute name"); }
  // "Validate and extract": the namespace, prefix and local name of a qualified name.
  function extract(ns, qname, attr) {
    ns = ns === null || ns === undefined || ns === '' ? null : String(ns);
    qname = String(qname);
    const i = qname.indexOf(':');
    const prefix = i < 0 ? null : qname.slice(0, i), local = i < 0 ? qname : qname.slice(i + 1);
    if (prefix !== null && !validPrefix(prefix)) fail('InvalidCharacterError');
    if (attr ? !validAttrLocal(local) : !validElementLocal(local)) fail('InvalidCharacterError');
    if (prefix !== null && ns === null) fail('NamespaceError');
    if (prefix === 'xml' && ns !== 'http://www.w3.org/XML/1998/namespace') fail('NamespaceError');
    if ((qname === 'xmlns' || prefix === 'xmlns') !== (ns === 'http://www.w3.org/2000/xmlns/')) fail('NamespaceError');
    return { ns, prefix, local, qname };
  }
  function setAttribute(n, name, value) {
    const old = doms(GET_ATTR, n, 0, 0, name);
    const r = dom(SET_ATTR, n, 0, 0, name, value);
    if (r < 0) fail('InvalidStateError');
    changed(n);
    record('attributes', n, { attributeName: attrLocal(n, name), attributeNamespace: attrNSOf(n, name), oldValue: old });
    attributeChanged(n, name, attrNSOf(n, name));
  }
  function removeAttribute(n, name) {
    const old = doms(GET_ATTR, n, 0, 0, name);
    if (old === null) return;
    const local = attrLocal(n, name), ns = attrNSOf(n, name);
    dom(REMOVE_ATTR, n, 0, 0, name);
    const m = attrNS.get(n);
    if (m) m.delete(name);
    changed(n);
    record('attributes', n, { attributeName: local, attributeNamespace: ns, oldValue: old });
    attributeChanged(n, name, ns);
  }
  // Attributes' namespaces and prefixes: the host keeps only an attribute's qualified name, so
  // those with a namespace are listed here, by element and qualified name.
  const attrNS = new Map();
  const attrInfo = (n, q) => { const m = attrNS.get(n); return (m && m.get(q)) || null; };
  const attrNSOf = (n, q) => { const i = attrInfo(n, q); return i ? i.ns : null; };
  const attrPrefix = (n, q) => { const i = attrInfo(n, q); return i ? i.prefix : null; };
  const attrLocal = (n, q) => { const p = attrPrefix(n, q); return p === null ? q : q.slice(p.length + 1); };
  function setAttrInfo(n, q, ns, prefix) {
    let m = attrNS.get(n);
    if (ns === null) { if (m) m.delete(q); return; }
    if (!m) attrNS.set(n, (m = new Map()));
    m.set(q, { ns, prefix });
  }
  // The qualified name of element n's attribute in namespace ns with local name `local`.
  function findAttrNS(n, ns, local) {
    for (let i = 0, c = dom(ATTR_COUNT, n); i < c; i++) {
      const q = doms(ATTR_NAME, n, i);
      if (attrNSOf(n, q) === ns && attrLocal(n, q) === local) return q;
    }
    return null;
  }
  const normNS = (ns) => (ns === null || ns === undefined || ns === '' ? null : String(ns));
  function attributeChanged(n, name, ns = null) {
    // A handler content attribute (in no namespace) replaces what a script set; a body's or
    // frameset's own window handlers go to the window.
    if (ns === null && name.startsWith('on') && n >= 0) {
      const type = name.slice(2);
      if (forwards(n) && WINDOW_FORWARDED.has(type)) {
        const h = handlerFor(global, type);
        h.value = null;
        h.src = doms(GET_ATTR, n, 0, 0, name);
      } else if (wrappers[n]) {
        const hs = state(wrappers[n]).handlers;
        if (hs && hs[type]) hs[type].value = null;
      }
    }
    // A connected frame given a new `src` loads it.
    if (name === 'src' && running && rootOf(n) === 0 && dom(NS, n) === 0 && ['iframe', 'frame'].includes(local(n))) loadFrame(n);
    if (ns === null && dom(NS, n) === 0 && local(n) === 'img') imageChanged(n, name);
    const w = wrappers[n];
    if (!w) return;
    const s = state(w);
    if (name === 'class' && s.classList) s.classList._sync && s.classList._sync();
    // A details element opened or closed fires `toggle` after.
    if (name === 'open' && dom(NS, n) === 0 && local(n) === 'details') {
      const open = doms(GET_ATTR, n, 0, 0, 'open') !== null;
      if (s.wasOpen === undefined) s.wasOpen = !open;
      if (!s.toggleQueued) {
        s.toggleQueued = true;
        setTimer(() => {
          s.toggleQueued = false;
          const now = doms(GET_ATTR, n, 0, 0, 'open') !== null;
          if (now === s.wasOpen) return;
          const old = s.wasOpen ? 'open' : 'closed';
          s.wasOpen = now;
          const ev = new Event('toggle');
          Object.assign(state(ev), { oldState: old, newState: now ? 'open' : 'closed' });
          dispatch(w, ev);
        }, 0, [], false);
      }
    }
  }

  class DOMTokenList {
    constructor() { throw new TypeError('Illegal constructor'); }
    get _tokens() { const s = state(this); const v = doms(GET_ATTR, s.n, 0, 0, s.attr); return v === null ? [] : [...new Set(tokens(v))]; }
    // DOM §7.1's update steps: with no attribute and no tokens, nothing changes.
    _set(t) {
      const s = state(this);
      if (!t.length && doms(GET_ATTR, s.n, 0, 0, s.attr) === null) return;
      setAttribute(s.n, s.attr, t.join(' '));
    }
    get length() { return this._tokens.length; }
    item(i) { const t = this._tokens; i >>>= 0; return i < t.length ? t[i] : null; }
    contains(t) { return this._tokens.includes(String(t)); }
    add(...ts) {
      ts = ts.map(String); ts.forEach(checkToken);
      const t = this._tokens;
      for (const x of ts) if (!t.includes(x)) t.push(x);
      this._set(t);
    }
    remove(...ts) {
      ts = ts.map(String); ts.forEach(checkToken);
      const s = state(this);
      if (doms(GET_ATTR, s.n, 0, 0, s.attr) === null && !ts.length) return;
      this._set(this._tokens.filter((x) => !ts.includes(x)));
    }
    toggle(t, force) {
      t = String(t); checkToken(t);
      const has = this.contains(t);
      if (has && force !== true) { this.remove(t); return false; }
      if (!has && force !== false) { this.add(t); return true; }
      return has;
    }
    replace(a, b) {
      a = String(a); b = String(b);
      if (a === '' || b === '') fail('SyntaxError', 'The token is empty');
      checkToken(a); checkToken(b);
      const t = this._tokens;
      const i = t.indexOf(a);
      if (i < 0) return false;
      const out = [];
      t.forEach((x, j) => { if (j === i) { if (!out.includes(b)) out.push(b); } else if (x !== b || j < i) { if (!out.includes(x)) out.push(x); } });
      this._set(out);
      return true;
    }
    supports() { throw new TypeError('This token list has no supported tokens'); }
    get value() { const s = state(this); return doms(GET_ATTR, s.n, 0, 0, s.attr) || ''; }
    set value(v) { const s = state(this); setAttribute(s.n, s.attr, String(v)); }
    toString() { return this.value; }
    forEach(f, thisArg) { this._tokens.forEach((x, i) => f.call(thisArg, x, i, this)); }
    keys() { return this._tokens.keys(); }
    values() { return this._tokens.values(); }
    entries() { return this._tokens.entries(); }
    [Symbol.iterator]() { return this._tokens[Symbol.iterator](); }
  }
  function checkToken(t) {
    if (t === '') fail('SyntaxError', 'The token is empty');
    if (/[\t\n\f\r ]/.test(t)) fail('InvalidCharacterError', 'The token has a space in it');
  }
  function tokenList(n, attr) {
    const o = Object.create(DOMTokenList.prototype);
    priv.set(o, { n, attr });
    const p = new Proxy(o, {
      get(t, k, r) { if (isIndex(k)) { const x = t._tokens[+k]; return x; } return Reflect.get(t, k, r); },
      has(t, k) { if (isIndex(k)) return +k < t._tokens.length; return Reflect.has(t, k); },
    });
    priv.set(p, { n, attr });
    return p;
  }

  // A style attribute as an object, read and written through the attribute.
  function cssName(k) { return k.replace(/[A-Z]/g, (m) => '-' + m.toLowerCase()).replace(/^webkit-/, '-webkit-'); }
  function parseStyle(s) {
    const out = [];
    for (const part of (s || '').split(';')) {
      const i = part.indexOf(':');
      if (i < 0) continue;
      const k = part.slice(0, i).trim().toLowerCase(), v = part.slice(i + 1).trim();
      if (!k) continue;
      const imp = /!\s*important$/i.test(v);
      const val = imp ? v.replace(/!\s*important$/i, '').trim() : v;
      const j = out.findIndex((x) => x[0] === k);
      if (j >= 0) out.splice(j, 1);
      out.push([k, val, imp ? 'important' : '']);
    }
    return out;
  }
  const writeStyle = (d) => d.map(([k, v, p]) => k + ': ' + v + (p ? ' !important' : '') + ';').join(' ');
  class CSSStyleDeclaration {
    constructor() { throw new TypeError('Illegal constructor'); }
    get _decls() { return parseStyle(doms(GET_ATTR, state(this).n, 0, 0, 'style')); }
    _write(d) { setAttribute(state(this).n, 'style', writeStyle(d)); }
    get cssText() { return writeStyle(this._decls); }
    set cssText(v) { this._write(parseStyle(String(v))); }
    get length() { return this._decls.length; }
    item(i) { const d = this._decls[i >>> 0]; return d ? d[0] : ''; }
    getPropertyValue(k) { const d = this._decls.find((x) => x[0] === String(k).toLowerCase()); return d ? d[1] : ''; }
    getPropertyPriority(k) { const d = this._decls.find((x) => x[0] === String(k).toLowerCase()); return d ? d[2] : ''; }
    setProperty(k, v, p = '') {
      k = String(k).toLowerCase();
      const d = this._decls.filter((x) => x[0] !== k);
      if (v !== null && v !== undefined && String(v) !== '') d.push([k, String(v), p === 'important' ? 'important' : '']);
      this._write(d);
    }
    removeProperty(k) { const old = this.getPropertyValue(k); this.setProperty(k, ''); return old; }
  }
  function styleObject(n) {
    const o = Object.create(CSSStyleDeclaration.prototype);
    priv.set(o, { n });
    const p = new Proxy(o, {
      get(t, k, r) {
        if (typeof k === 'string' && !(k in t)) { if (isIndex(k)) return t.item(+k) || undefined; return t.getPropertyValue(k === 'cssFloat' ? 'float' : cssName(k)); }
        return Reflect.get(t, k, r);
      },
      set(t, k, v, r) {
        if (typeof k === 'string' && !(k in t)) { t.setProperty(k === 'cssFloat' ? 'float' : cssName(k), v); return true; }
        return Reflect.set(t, k, v, r);
      },
    });
    priv.set(p, { n });
    return p;
  }

  function camel(k) { return k.replace(/-([a-z])/g, (m, c) => c.toUpperCase()); }
  function datasetObject(n) {
    return new Proxy({}, {
      get(t, k) {
        if (typeof k !== 'string') return undefined;
        const v = doms(GET_ATTR, n, 0, 0, 'data-' + k.replace(/[A-Z]/g, (m) => '-' + m.toLowerCase()));
        return v === null ? undefined : v;
      },
      set(t, k, v) {
        if (typeof k !== 'string') return false;
        if (/-[a-z]/.test(k)) fail('SyntaxError');
        setAttribute(n, 'data-' + k.replace(/[A-Z]/g, (m) => '-' + m.toLowerCase()), String(v));
        return true;
      },
      deleteProperty(t, k) {
        if (typeof k === 'string') removeAttribute(n, 'data-' + k.replace(/[A-Z]/g, (m) => '-' + m.toLowerCase()));
        return true;
      },
      has(t, k) { return typeof k === 'string' && doms(GET_ATTR, n, 0, 0, 'data-' + k.replace(/[A-Z]/g, (m) => '-' + m.toLowerCase())) !== null; },
      ownKeys() {
        const out = [];
        for (let i = 0, c = dom(ATTR_COUNT, n); i < c; i++) {
          const a = doms(ATTR_NAME, n, i);
          if (a.startsWith('data-')) out.push(camel(a.slice(5)));
        }
        return out;
      },
      getOwnPropertyDescriptor(t, k) {
        const v = typeof k === 'string' ? doms(GET_ATTR, n, 0, 0, 'data-' + k.replace(/[A-Z]/g, (m) => '-' + m.toLowerCase())) : null;
        return v === null ? undefined : { value: v, writable: true, enumerable: true, configurable: true };
      },
    });
  }

  class Element extends Node {
    get namespaceURI() { return nsOf(id(this)); }
    get prefix() { const q = local(id(this)); const i = !hasPrefix(id(this)) ? -1 : q.indexOf(':'); return i < 0 ? null : q.slice(0, i); }
    get localName() { return localName(id(this)); }
    get tagName() { return tagName(id(this)); }
    get id() { return this.getAttribute('id') || ''; }
    set id(v) { this.setAttribute('id', v); }
    get className() { return this.getAttribute('class') || ''; }
    set className(v) { this.setAttribute('class', v); }
    get classList() { const s = state(this); return s.classList || (s.classList = tokenList(id(this), 'class')); }
    set classList(v) { this.classList.value = v; }
    get slot() { return this.getAttribute('slot') || ''; }
    set slot(v) { this.setAttribute('slot', v); }
    get attributes() {
      const s = state(this);
      if (s.attributes) return s.attributes;
      const o = Object.create(NamedNodeMap.prototype);
      const n = id(this);
      priv.set(o, { n });
      const p = new Proxy(o, {
        get(t, k, r) {
          if (isIndex(k)) return t.item(+k) || undefined;
          if (typeof k === 'string' && !(k in t)) { const a = t.getNamedItem(k); if (a) return a; }
          return Reflect.get(t, k, r);
        },
        has(t, k) { if (isIndex(k)) return +k < t.length; return Reflect.has(t, k) || (typeof k === 'string' && t.getNamedItem(k) !== null); },
        // The indices, then the qualified names (without those with an uppercase letter on an
        // HTML element in an HTML document), which are not enumerable.
        ownKeys(t) {
          const keys = [], c = dom(ATTR_COUNT, n), html = dom(NS, n) === 0 && ownerIsHTML(n);
          for (let i = 0; i < c; i++) keys.push(String(i));
          for (let i = 0; i < c; i++) {
            const q = doms(ATTR_NAME, n, i);
            if (!(html && /[A-Z]/.test(q)) && !keys.includes(q) && !(q in t)) keys.push(q);
          }
          return keys.concat(Reflect.ownKeys(t));
        },
        getOwnPropertyDescriptor(t, k) {
          if (isIndex(k)) {
            const a = t.item(+k);
            return a ? { value: a, writable: false, enumerable: true, configurable: true } : undefined;
          }
          if (typeof k === 'string' && !Reflect.getOwnPropertyDescriptor(t, k) && !(k in t)) {
            const a = t.getNamedItem(k);
            if (a) return { value: a, writable: false, enumerable: false, configurable: true };
          }
          return Reflect.getOwnPropertyDescriptor(t, k);
        },
      });
      priv.set(p, { n });
      return (s.attributes = p);
    }
    hasAttributes() { return dom(ATTR_COUNT, id(this)) > 0; }
    getAttributeNames() { const n = id(this), out = []; for (let i = 0, c = dom(ATTR_COUNT, n); i < c; i++) out.push(doms(ATTR_NAME, n, i)); return out; }
    getAttribute(name) { const n = id(this); return doms(GET_ATTR, n, 0, 0, attrName(n, name)); }
    getAttributeNS(ns, name) { const n = id(this); const q = findAttrNS(n, normNS(ns), String(name)); return q === null ? null : doms(GET_ATTR, n, 0, 0, q); }
    hasAttribute(name) { return this.getAttribute(name) !== null; }
    hasAttributeNS(ns, name) { return findAttrNS(id(this), normNS(ns), String(name)) !== null; }
    setAttribute(name, value) {
      name = String(name); checkAttrName(name);
      const n = id(this);
      setAttribute(n, attrName(n, name), String(value));
    }
    setAttributeNS(ns, name, value) {
      const e = extract(ns, name, true);
      const n = id(this);
      const q = findAttrNS(n, e.ns, e.local);
      if (q !== null) { setAttribute(n, q, String(value)); return; }
      setAttrInfo(n, e.qname, e.ns, e.prefix);
      setAttribute(n, e.qname, String(value));
    }
    removeAttribute(name) { const n = id(this); const k = attrName(n, name); detachAttrValue(n, k); removeAttribute(n, k); }
    removeAttributeNS(ns, name) { const n = id(this); const q = findAttrNS(n, normNS(ns), String(name)); if (q !== null) { detachAttrValue(n, q); removeAttribute(n, q); } }
    toggleAttribute(name, force) {
      name = String(name); checkAttrName(name);
      const n = id(this), k = attrName(n, name);
      const has = doms(GET_ATTR, n, 0, 0, k) !== null;
      if (has && force !== true) { removeAttribute(n, k); return false; }
      if (!has && force !== false) { setAttribute(n, k, ''); return true; }
      return has;
    }
    getAttributeNode(name) { return this.attributes.getNamedItem(name); }
    getAttributeNodeNS(ns, name) { return this.attributes.getNamedItemNS(ns, name); }
    setAttributeNode(a) { return this.attributes.setNamedItem(a); }
    setAttributeNodeNS(a) { return this.attributes.setNamedItem(a); }
    removeAttributeNode(a) {
      if (!a || state(a).element !== id(this)) fail('NotFoundError');
      const name = a.name; a.value; removeAttribute(id(this), name); detachAttr(id(this), name);
      return a;
    }
    setHTMLUnsafe(v) { this.innerHTML = v; const n = id(this); declarativeShadow(isTemplate(n) ? dom(CONTENT, n) : n); }
    getHTML() { return this.innerHTML; }
    get innerHTML() {
      const n = id(this);
      return doms(INNER_HTML, n) || '';
    }
    set innerHTML(v) {
      const n = id(this);
      const target = isTemplate(n) ? dom(CONTENT, n) : n;
      const f = dom(PARSE_FRAGMENT, n, 0, 0, v === null ? '' : String(v));
      if (f < 0) fail('SyntaxError');
      owners[f] = docFor(n);
      replaceAll(target, kids(f).length ? f : -1);
    }
    get outerHTML() { return doms(OUTER_HTML, id(this)) || ''; }
    set outerHTML(v) {
      const n = id(this), p = parentOf(n);
      if (p < 0) return;
      if (typeOf(p) === 9) fail('NoModificationAllowedError');
      const ctx = typeOf(p) === 11 ? dom(CREATE_ELEMENT, 0, 0, 0, 'body') : p;
      const f = dom(PARSE_FRAGMENT, ctx, 0, 0, String(v));
      owners[f] = docFor(n);
      // "Replace this with fragment within this's parent": one record.
      wrap(p).replaceChild(wrap(f), this);
    }
    insertAdjacentHTML(where, html) {
      const n = id(this);
      where = String(where).toLowerCase();
      let ctx;
      if (where === 'beforebegin' || where === 'afterend') {
        ctx = parentOf(n);
        if (ctx < 0 || typeOf(ctx) === 9) fail('NoModificationAllowedError');
        if (typeOf(ctx) === 11) ctx = dom(CREATE_ELEMENT, 0, 0, 0, 'body');
      } else if (where === 'afterbegin' || where === 'beforeend') ctx = n;
      else fail('SyntaxError', 'Bad position');
      const f = dom(PARSE_FRAGMENT, ctx, 0, 0, String(html));
      owners[f] = docFor(n);
      adjacent(n, where, f);
    }
    insertAdjacentElement(where, el) { const r = adjacent(id(this), String(where).toLowerCase(), nodeId(el)); return r < 0 ? null : el; }
    insertAdjacentText(where, text) { adjacent(id(this), String(where).toLowerCase(), createText(String(text), docFor(id(this)))); }
    matches(s) {
      needArgs(arguments, 1);
      s = String(s);
      const r = dom(MATCHES, id(this), 0, 0, s);
      if (r < 0) fail('SyntaxError', "'" + s + "' is not a valid selector");
      return r === 1;
    }
    webkitMatchesSelector(s) { needArgs(arguments, 1); return this.matches(s); }
    closest(s) {
      needArgs(arguments, 1);
      for (let n = id(this); n >= 0 && isElement(n); n = parentOf(n)) if (wrap(n).matches(s)) return wrap(n);
      return null;
    }
    getBoundingClientRect() { return new DOMRect(0, 0, 0, 0); }
    getClientRects() { return []; }
    get clientWidth() { return 0; }
    get clientHeight() { return 0; }
    get scrollWidth() { return 0; }
    get scrollHeight() { return 0; }
    get scrollTop() { return 0; }
    set scrollTop(v) {}
    get scrollLeft() { return 0; }
    set scrollLeft(v) {}
    scrollIntoView() {}
    scrollTo() {}
    scrollBy() {}
    attachShadow(init) { return attachShadowTo(this, init); }
    get shadowRoot() { const r = shadowOf.get(id(this)); return r !== undefined && shadowState(r).mode === 'open' ? wrap(r) : null; }
  }
  function detachAttrValue(n, name) {
    const s = state(wrap(n));
    if (s.attrs && s.attrs[name]) { s.attrs[name].value; detachAttr(n, name); }
  }
  parentNodeMixin(Element);
  childNodeMixin(Element);
  elementSiblingMixin(Element);
  function adjacent(n, where, node) {
    const p = parentOf(n);
    if (where === 'beforebegin') { if (p < 0) return -1; insert(p, node, n); }
    else if (where === 'afterbegin') { const k = kids(n); insert(n, node, k.length ? k[0] : -1); }
    else if (where === 'beforeend') insert(n, node, -1);
    else if (where === 'afterend') { if (p < 0) return -1; const k = kids(p); const r = k[k.indexOf(n) + 1]; insert(p, node, r === undefined ? -1 : r); }
    else fail('SyntaxError', 'Bad position');
    return node;
  }
  const isTemplate = (n) => dom(NS, n) === 0 && local(n) === 'template';

  class DOMRect {
    constructor(x = 0, y = 0, width = 0, height = 0) { Object.assign(this, { x, y, width, height }); }
    get top() { return Math.min(this.y, this.y + this.height); }
    get left() { return Math.min(this.x, this.x + this.width); }
    get bottom() { return Math.max(this.y, this.y + this.height); }
    get right() { return Math.max(this.x, this.x + this.width); }
    toJSON() { return { x: this.x, y: this.y, width: this.width, height: this.height, top: this.top, left: this.left, bottom: this.bottom, right: this.right }; }
  }

  class HTMLElement extends Element {
    get style() { const s = state(this); return s.style || (s.style = styleObject(id(this))); }
    set style(v) { this.style.cssText = v; }
    get dataset() { const s = state(this); return s.dataset || (s.dataset = datasetObject(id(this))); }
    get innerText() { return this.textContent; }
    set innerText(v) { this.textContent = v; }
    get outerText() { return this.textContent; }
    get hidden() { return this.hasAttribute('hidden'); }
    set hidden(v) { this.toggleAttribute('hidden', !!v); }
    click() {
      if (this.disabled && (this instanceof HTMLInputElement || this instanceof HTMLButtonElement || this instanceof HTMLSelectElement || this instanceof HTMLTextAreaElement)) return;
      const s = state(this);
      if (s.clicking) return;
      s.clicking = true;
      try {
        dispatch(this, new MouseEvent('click', { bubbles: true, cancelable: true, composed: true }));
      } finally { s.clicking = false; }
    }
    get offsetParent() { return null; }
    get offsetTop() { return 0; }
    get offsetLeft() { return 0; }
    get offsetWidth() { return 0; }
    get offsetHeight() { return 0; }
  }
  defineHandlers(HTMLElement.prototype, HANDLERS);
  function reflect(cls, names, kind) {
    for (const k of names) {
      const attr = k.toLowerCase();
      let d;
      if (kind === 'bool') d = { get() { return this.hasAttribute(attr); }, set(v) { this.toggleAttribute(attr, !!v); } };
      else if (kind === 'long') d = { get() { const v = parseInt(this.getAttribute(attr), 10); return isNaN(v) ? 0 : v; }, set(v) { this.setAttribute(attr, String(v | 0)); } };
      else if (kind === 'url') d = { get() { const v = this.getAttribute(attr); if (v === null) return ''; const u = resolveURL(v, document.baseURI); return u === null ? v : u; }, set(v) { this.setAttribute(attr, String(v)); } };
      else d = { get() { const v = this.getAttribute(attr); return v === null ? '' : v; }, set(v) { this.setAttribute(attr, String(v)); } };
      Object.defineProperty(cls.prototype, k, Object.assign(d, { configurable: true, enumerable: true }));
    }
  }
  reflect(HTMLElement, ['title', 'lang', 'dir', 'accessKey']);
  reflect(HTMLElement, ['tabIndex'], 'long');
  reflect(HTMLElement, ['draggable', 'spellcheck', 'inert'], 'bool');

  const HTML_CLASSES = {
    HTMLAnchorElement: { tags: ['a'], strings: ['target', 'download', 'rel', 'hreflang', 'type', 'referrerPolicy', 'ping', 'name', 'coords', 'shape', 'charset', 'rev'], urls: ['href'] },
    HTMLAreaElement: { tags: ['area'], strings: ['alt', 'coords', 'shape', 'target', 'download', 'rel'], urls: ['href'] },
    HTMLAudioElement: { tags: ['audio'], urls: ['src'], bools: ['autoplay', 'loop', 'muted', 'controls'] },
    HTMLBRElement: { tags: ['br'], strings: ['clear'] },
    HTMLBaseElement: { tags: ['base'], strings: ['target'], urls: ['href'] },
    HTMLBodyElement: { tags: ['body'], strings: ['text', 'link', 'vLink', 'aLink', 'bgColor', 'background'] },
    HTMLButtonElement: { tags: ['button'], strings: ['name', 'value', 'formAction', 'formMethod', 'formTarget'], bools: ['disabled', 'autofocus', 'formNoValidate'] },
    HTMLCanvasElement: { tags: ['canvas'], longs: ['width', 'height'] },
    HTMLDListElement: { tags: ['dl'], bools: ['compact'] },
    HTMLDataElement: { tags: ['data'], strings: ['value'] },
    HTMLDataListElement: { tags: ['datalist'] },
    HTMLDetailsElement: { tags: ['details'], bools: ['open'], strings: ['name'] },
    HTMLDialogElement: { tags: ['dialog'], bools: ['open'] },
    HTMLDirectoryElement: { tags: ['dir'], bools: ['compact'] },
    HTMLDivElement: { tags: ['div'], strings: ['align'] },
    HTMLEmbedElement: { tags: ['embed'], urls: ['src'], strings: ['type', 'width', 'height', 'align', 'name'] },
    HTMLFieldSetElement: { tags: ['fieldset'], bools: ['disabled'], strings: ['name'] },
    HTMLFontElement: { tags: ['font'], strings: ['color', 'face', 'size'] },
    HTMLFormElement: { tags: ['form'], strings: ['name', 'target', 'acceptCharset', 'autocomplete', 'enctype', 'method', 'rel'], urls: ['action'], bools: ['noValidate'] },
    HTMLFrameElement: { tags: ['frame'], strings: ['name', 'scrolling', 'frameBorder'], urls: ['src', 'longDesc'], bools: ['noResize'] },
    HTMLFrameSetElement: { tags: ['frameset'], strings: ['cols', 'rows'] },
    HTMLHRElement: { tags: ['hr'], strings: ['align', 'color', 'size', 'width'], bools: ['noShade'] },
    HTMLHeadElement: { tags: ['head'] },
    HTMLHeadingElement: { tags: ['h1', 'h2', 'h3', 'h4', 'h5', 'h6'], strings: ['align'] },
    HTMLHtmlElement: { tags: ['html'], strings: ['version'] },
    HTMLIFrameElement: { tags: ['iframe'], strings: ['name', 'srcdoc', 'width', 'height', 'allow', 'referrerPolicy', 'loading', 'align', 'scrolling', 'frameBorder'], urls: ['src'], bools: ['allowFullscreen'] },
    HTMLImageElement: { tags: ['img'], strings: ['alt', 'srcset', 'sizes', 'crossOrigin', 'useMap', 'referrerPolicy', 'decoding', 'loading', 'name', 'align', 'border'], urls: ['src', 'lowsrc', 'longDesc'], bools: ['isMap'], longs: ['width', 'height', 'hspace', 'vspace'] },
    HTMLInputElement: { tags: ['input'], strings: ['accept', 'alt', 'autocomplete', 'dirName', 'max', 'min', 'name', 'pattern', 'placeholder', 'step', 'align', 'useMap', 'formAction', 'formMethod', 'formTarget', 'inputMode'], urls: ['src'], bools: ['autofocus', 'defaultChecked', 'disabled', 'multiple', 'readOnly', 'required', 'formNoValidate'], longs: ['size', 'maxLength', 'minLength'] },
    HTMLLIElement: { tags: ['li'], strings: ['type'], longs: ['value'] },
    HTMLLabelElement: { tags: ['label'], strings: ['htmlFor'] },
    HTMLLegendElement: { tags: ['legend'], strings: ['align'] },
    HTMLLinkElement: { tags: ['link'], strings: ['rel', 'media', 'hreflang', 'type', 'sizes', 'crossOrigin', 'as', 'integrity', 'referrerPolicy', 'charset', 'rev', 'target', 'imageSrcset', 'imageSizes'], urls: ['href'], bools: ['disabled'] },
    HTMLMapElement: { tags: ['map'], strings: ['name'] },
    HTMLMarqueeElement: { tags: ['marquee'] },
    HTMLMenuElement: { tags: ['menu'], bools: ['compact'] },
    HTMLMetaElement: { tags: ['meta'], strings: ['name', 'content', 'httpEquiv', 'media', 'scheme'] },
    HTMLMeterElement: { tags: ['meter'] },
    HTMLModElement: { tags: ['ins', 'del'], strings: ['dateTime'], urls: ['cite'] },
    HTMLOListElement: { tags: ['ol'], strings: ['type'], bools: ['reversed', 'compact'], longs: ['start'] },
    HTMLObjectElement: { tags: ['object'], strings: ['type', 'name', 'useMap', 'width', 'height', 'align', 'archive', 'code', 'standby', 'codeType'], urls: ['data', 'codeBase'], bools: ['declare'] },
    HTMLOptGroupElement: { tags: ['optgroup'], strings: ['label'], bools: ['disabled'] },
    HTMLOptionElement: { tags: ['option'], bools: ['disabled', 'defaultSelected'] },
    HTMLOutputElement: { tags: ['output'], strings: ['name'] },
    HTMLParagraphElement: { tags: ['p'], strings: ['align'] },
    HTMLParamElement: { tags: ['param'], strings: ['name', 'value', 'type', 'valueType'] },
    HTMLPictureElement: { tags: ['picture'] },
    HTMLPreElement: { tags: ['pre', 'listing', 'xmp'], longs: ['width'] },
    HTMLProgressElement: { tags: ['progress'] },
    HTMLQuoteElement: { tags: ['q', 'blockquote'], urls: ['cite'] },
    HTMLScriptElement: { tags: ['script'], strings: ['type', 'charset', 'crossOrigin', 'integrity', 'referrerPolicy', 'event', 'htmlFor'], urls: ['src'], bools: ['noModule', 'defer'] },
    HTMLSelectElement: { tags: ['select'], strings: ['name', 'autocomplete'], bools: ['autofocus', 'disabled', 'multiple', 'required'], longs: ['size'] },
    HTMLSlotElement: { tags: ['slot'], strings: ['name'] },
    HTMLSourceElement: { tags: ['source'], strings: ['type', 'srcset', 'sizes', 'media'], urls: ['src'] },
    HTMLSpanElement: { tags: ['span'] },
    HTMLStyleElement: { tags: ['style'], strings: ['media', 'type'] },
    HTMLTableCaptionElement: { tags: ['caption'], strings: ['align'] },
    HTMLTableCellElement: { tags: ['td', 'th'], strings: ['headers', 'scope', 'abbr', 'align', 'axis', 'height', 'width', 'ch', 'chOff', 'vAlign', 'bgColor'], bools: ['noWrap'] },
    HTMLTableColElement: { tags: ['col', 'colgroup'], strings: ['align', 'ch', 'chOff', 'vAlign', 'width'] },
    HTMLTableElement: { tags: ['table'], strings: ['align', 'border', 'frame', 'rules', 'summary', 'width', 'bgColor', 'cellPadding', 'cellSpacing'] },
    HTMLTableRowElement: { tags: ['tr'], strings: ['align', 'ch', 'chOff', 'vAlign', 'bgColor'] },
    HTMLTableSectionElement: { tags: ['thead', 'tbody', 'tfoot'], strings: ['align', 'ch', 'chOff', 'vAlign'] },
    HTMLTemplateElement: { tags: ['template'] },
    HTMLTextAreaElement: { tags: ['textarea'], strings: ['autocomplete', 'dirName', 'name', 'placeholder', 'wrap', 'inputMode'], bools: ['autofocus', 'disabled', 'readOnly', 'required'], longs: ['cols', 'rows', 'maxLength', 'minLength'] },
    HTMLTimeElement: { tags: ['time'], strings: ['dateTime'] },
    HTMLTitleElement: { tags: ['title'] },
    HTMLTrackElement: { tags: ['track'], strings: ['kind', 'srclang', 'label'], urls: ['src'], bools: ['default'] },
    HTMLUListElement: { tags: ['ul'], strings: ['type'], bools: ['compact'] },
    HTMLVideoElement: { tags: ['video'], urls: ['src', 'poster'], bools: ['autoplay', 'loop', 'muted', 'controls', 'playsInline'], longs: ['width', 'height'] },
  };
  const ATTR_NAMES = { htmlFor: 'for', httpEquiv: 'http-equiv', acceptCharset: 'accept-charset', defaultChecked: 'checked', defaultSelected: 'selected', className: 'class' };
  const classes = {};
  class HTMLUnknownElement extends HTMLElement {}
  classes.HTMLUnknownElement = HTMLUnknownElement;
  classes.HTMLElement = HTMLElement;
  for (const name in HTML_CLASSES) {
    const spec = HTML_CLASSES[name];
    const cls = { [name]: class extends HTMLElement {} }[name];
    classes[name] = cls;
    for (const t of spec.tags) ELEMENT_CLASSES[t] = cls;
    const mk = (list, kind) => {
      for (const k of list || []) {
        const attr = ATTR_NAMES[k] || k.toLowerCase();
        let d;
        if (kind === 'bool') d = { get() { return this.hasAttribute(attr); }, set(v) { this.toggleAttribute(attr, !!v); } };
        else if (kind === 'long') d = { get() { const v = parseInt(this.getAttribute(attr), 10); return isNaN(v) ? 0 : v; }, set(v) { this.setAttribute(attr, String(v | 0)); } };
        else if (kind === 'url') d = { get() { const v = this.getAttribute(attr); if (v === null) return ''; const u = resolveURL(v, document.baseURI); return u === null ? v : u; }, set(v) { this.setAttribute(attr, String(v)); } };
        else d = { get() { const v = this.getAttribute(attr); return v === null ? '' : v; }, set(v) { this.setAttribute(attr, String(v)); } };
        Object.defineProperty(cls.prototype, k, Object.assign(d, { configurable: true, enumerable: true }));
      }
    };
    mk(spec.strings, 'string'); mk(spec.bools, 'bool'); mk(spec.longs, 'long'); mk(spec.urls, 'url');
  }
  for (const t of ['abbr', 'address', 'article', 'aside', 'b', 'bdi', 'bdo', 'cite', 'code', 'dd', 'dfn', 'dt', 'em',
    'figcaption', 'figure', 'footer', 'header', 'hgroup', 'i', 'kbd', 'main', 'mark', 'nav', 'noscript', 'rp', 'rt',
    'ruby', 's', 'samp', 'search', 'section', 'small', 'strong', 'sub', 'summary', 'sup', 'u', 'var', 'wbr',
    'acronym', 'basefont', 'big', 'center', 'nobr', 'noembed', 'noframes', 'plaintext', 'rb', 'rtc', 'strike', 'tt'])
    ELEMENT_CLASSES[t] = HTMLElement;
  // URL parts of links: a.hostname and the like.
  for (const cls of [classes.HTMLAnchorElement, classes.HTMLAreaElement]) {
    for (const part of ['protocol', 'host', 'hostname', 'port', 'pathname', 'search', 'hash', 'origin', 'username', 'password']) {
      Object.defineProperty(cls.prototype, part, {
        get() { try { return new URL(this.href)[part]; } catch (e) { return ''; } },
        set(v) { try { const u = new URL(this.href); u[part] = v; this.href = u.href; } catch (e) {} },
        configurable: true,
      });
    }
    cls.prototype.toString = function () { return this.href; };
  }
  Object.defineProperties(classes.HTMLAnchorElement.prototype, {
    text: { get() { return this.textContent; }, set(v) { this.textContent = v; }, configurable: true },
    relList: { get() { const s = state(this); return s.relList || (s.relList = tokenList(id(this), 'rel')); }, configurable: true },
  });
  // An iframe holds an empty HTML document until the document of its `src` comes, when that is
  // on the page's own origin (`loadFrame`); its scripts run then (frames.js).
  function frameDocument(f) {
    if (rootOf(id(f)) !== 0) return null;
    const s = state(f);
    if (!s.doc) {
      const d = dom(CREATE_DOCUMENT);
      const html = dom(CREATE_ELEMENT, 0, 0, 0, 'html'), head = dom(CREATE_ELEMENT, 0, 0, 0, 'head'), body = dom(CREATE_ELEMENT, 0, 0, 0, 'body');
      dom(INSERT, d, html, -1); dom(INSERT, html, head, -1); dom(INSERT, html, body, -1);
      changed();
      frameWindow(f, d, 'about:blank', 'UTF-8');
    }
    return s.doc;
  }
  function frameWindow(f, d, url, charset, xml) {
    const s = state(f);
    s.doc = wrap(d);
    if (!xml) Object.setPrototypeOf(s.doc, HTMLDocument.prototype);
    const w = Object.create(global);
    Object.defineProperties(w, {
      document: { value: s.doc }, window: { get() { return w; } }, self: { get() { return w; } },
      parent: { value: global }, top: { value: global }, frameElement: { value: f },
      location: { value: { href: url, toString() { return url; } } },
      // Its own, so that setting it doesn't reach the page's.
      onerror: { value: null, writable: true, configurable: true },
    });
    s.win = w;
    Object.assign(state(s.doc), { win: w, url, charset });
  }
  // Asks for the document of frame `f`'s `src`, if it is on the page's origin; says whether it
  // will come. When it comes, it is decoded as the host finds (`DECODE`), and parsed into the
  // frame, and the frame fires load.
  function loadFrame(f) {
    const u = frameURL(f);
    if (u === null) return false;
    const w = wrap(f);
    // With the browser's requests all taken, it waits for one to be answered.
    if (!askFrame(f, u) && !waitingFrames.includes(f)) waitingFrames.push(f);
    // Until the window's load, a loading frame holds it back (HTML's "delay the load event").
    if (!loaded && !state(w).delays) { state(w).delays = true; framesDelaying++; }
    state(w).asked = true;
    state(w).loading = true;
    return true;
  }
  const waitingFrames = [];
  let framesDelaying = 0, loadStarted = false;
  function frameDone(w) {
    if (!state(w).delays) return;
    state(w).delays = false;
    framesDelaying--;
    if (framesDelaying === 0 && loadStarted && !loaded) setTimer(finishLoad, 0, [], false);
  }
  function frameURL(f) {
    const src = doms(GET_ATTR, f, 0, 0, 'src');
    if (src === null || src === '') return null;
    const u = resolveURL(src, document.baseURI || pageURL);
    return u === null || !sameOrigin(u, pageURL) ? null : u;
  }
  function askFrame(f, u) {
    const w = wrap(f);
    // The fragment stays here: it isn't sent.
    return request('GET', u.replace(/#.*$/, ''), '', '', (status, type, url) => {
      const t = doms(DECODE);
      const i = t.indexOf('\0');
      state(w).loading = false;
      // A frame that waited for room asks now.
      while (waitingFrames.length && askFrame(waitingFrames[0], frameURL(waitingFrames[0]) || 'about:blank')) waitingFrames.shift();
      if (rootOf(f) !== 0) return frameDone(w);
      if (status >= 200 && status < 300) {
        const kind = String(type).split(';')[0].trim().toLowerCase();
        const xml = /^(text|application)\/xml$|\+xml$/.test(kind);
        const d = xml ? id(xmlDocument(t.slice(i + 1), kind)) : dom(PARSE_DOCUMENT, 0, 0, 0, t.slice(i + 1));
        changed();
        frameWindow(w, d, u, t.slice(0, i), xml ? kind : null);
        if (!xml) {
          runFrameScripts(state(w).win, u, (onload) => {
            if (onload) onload();
            if (rootOf(f) === 0) dispatch(w, new Event('load'));
            frameDone(w);
          });
          return;
        }
      }
      dispatch(w, new Event('load'));
      frameDone(w);
    });
  }
  // @include frames.js
  function sameOrigin(a, b) {
    try { const x = new URL(a), y = new URL(b); return x.origin === y.origin && x.origin !== 'null'; } catch (e) { return false; }
  }
  for (const name of ['HTMLIFrameElement', 'HTMLFrameElement', 'HTMLObjectElement']) {
    Object.defineProperties(classes[name].prototype, {
      contentDocument: { get() { return frameDocument(this); }, configurable: true },
      contentWindow: { get() { return frameDocument(this) ? state(this).win : null; }, configurable: true },
    });
  }
  function frameLoaded(n) {
    for (const f of [n].concat(descendantsAll(n))) {
      if (isElement(f) && dom(NS, f) === 0 && ['iframe', 'frame'].includes(local(f))) {
        const w = wrap(f);
        if (loadFrame(f) || !loaded) continue;
        setTimer(() => { if (rootOf(f) === 0) dispatch(w, new Event('load')); }, 0, [], false);
      }
    }
  }
  Object.defineProperty(classes.HTMLTemplateElement.prototype, 'content', { get() { return wrap(dom(CONTENT, id(this))); }, configurable: true });
  Object.defineProperties(classes.HTMLScriptElement.prototype, {
    text: { get() { return this.textContent; }, set(v) { this.textContent = v; }, configurable: true },
    async: { get() { return this.hasAttribute('async'); }, set(v) { this.toggleAttribute('async', !!v); }, configurable: true },
  });
  Object.defineProperties(classes.HTMLTitleElement.prototype, {
    text: { get() { return this.textContent; }, set(v) { this.textContent = v; }, configurable: true },
  });
  Object.defineProperties(classes.HTMLOptionElement.prototype, {
    text: { get() { return this.textContent.replace(/[\t\n\f\r ]+/g, ' ').trim(); }, set(v) { this.textContent = v; }, configurable: true },
    value: { get() { const v = this.getAttribute('value'); return v === null ? this.text : v; }, set(v) { this.setAttribute('value', v); }, configurable: true },
    label: { get() { const v = this.getAttribute('label'); return v === null ? this.text : v; }, set(v) { this.setAttribute('label', v); }, configurable: true },
    selected: { get() { const s = state(this); return s.selected === undefined ? this.hasAttribute('selected') : s.selected; }, set(v) { state(this).selected = !!v; const sel = this.closest('select'); if (sel) reportControl(sel); }, configurable: true },
    index: { get() { const s = this.closest('select'); return s ? Array.prototype.indexOf.call(s.options, this) : 0; }, configurable: true },
  });
  Object.defineProperties(classes.HTMLSelectElement.prototype, {
    options: { get() { const n = id(this); return cachedCollection(this, 'options', () => descendants(n, 'option')); }, configurable: true },
    length: { get() { return this.options.length; }, configurable: true },
    selectedIndex: {
      get() { const o = Array.from(this.options); let i = o.findIndex((x) => x.selected); if (i < 0 && !this.multiple && o.length) i = 0; return i; },
      set(v) { Array.from(this.options).forEach((x, i) => { x.selected = i === v; }); },
      configurable: true,
    },
    value: {
      get() { const o = this.options[this.selectedIndex]; return o ? o.value : ''; },
      set(v) { Array.from(this.options).forEach((x) => { x.selected = x.value === String(v); }); },
      configurable: true,
    },
    type: { get() { return this.multiple ? 'select-multiple' : 'select-one'; }, configurable: true },
    item: { value(i) { return this.options.item(i); }, configurable: true },
    add: { value(o, before) { this.insertBefore(o, typeof before === 'number' ? this.options[before] || null : before || null); }, configurable: true },
    remove: { value(i) { if (i === undefined) Element.prototype.remove.call(this); else { const o = this.options[i]; if (o) o.remove(); } }, configurable: true },
  });
  // Form controls keep their value in the script's state, starting from the attribute.
  for (const name of ['HTMLInputElement', 'HTMLTextAreaElement']) {
    Object.defineProperties(classes[name].prototype, {
      value: {
        get() { const s = state(this); if (s.value !== undefined) return s.value; return name === 'HTMLTextAreaElement' ? this.textContent : (this.getAttribute('value') ?? (this.type === 'checkbox' || this.type === 'radio' ? 'on' : '')); },
        set(v) { state(this).value = v === null ? '' : String(v); reportControl(this); },
        configurable: true,
      },
      defaultValue: {
        get() { return name === 'HTMLTextAreaElement' ? this.textContent : this.getAttribute('value') || ''; },
        set(v) { if (name === 'HTMLTextAreaElement') this.textContent = v; else this.setAttribute('value', v); },
        configurable: true,
      },
      select: { value() {}, configurable: true },
      setSelectionRange: { value() {}, configurable: true },
      checkValidity: { value() { return true; }, configurable: true },
      reportValidity: { value() { return true; }, configurable: true },
      setCustomValidity: { value() {}, configurable: true },
    });
  }
  Object.defineProperties(classes.HTMLInputElement.prototype, {
    type: {
      get() {
        const t = (this.getAttribute('type') || '').toLowerCase();
        return ['hidden', 'text', 'search', 'tel', 'url', 'email', 'password', 'date', 'month', 'week', 'time',
          'datetime-local', 'number', 'range', 'color', 'checkbox', 'radio', 'file', 'submit', 'image', 'reset', 'button'].includes(t) ? t : 'text';
      },
      set(v) { this.setAttribute('type', v); },
      configurable: true,
    },
    checked: {
      get() { const s = state(this); return s.checked === undefined ? this.hasAttribute('checked') : s.checked; },
      set(v) {
        state(this).checked = !!v;
        // A radio button checked unchecks the others of its group.
        if (v && this.type === 'radio' && this.name) {
          const scope = this.form || document;
          for (const r of scope.querySelectorAll('input[type=radio i]')) if (r !== this && r.name === this.name && state(r).checked !== false && r.checked) { state(r).checked = false; reportControl(r); }
        }
        reportControl(this);
      },
      configurable: true,
    },
  });
  Object.defineProperty(classes.HTMLTextAreaElement.prototype, 'type', { get() { return 'textarea'; }, configurable: true });
  Object.defineProperties(classes.HTMLFormElement.prototype, {
    elements: { get() { const n = id(this); return cachedCollection(this, 'elements', () => descendants(n, 'input,select,textarea,button,fieldset,output,object')); }, configurable: true },
    length: { get() { return this.elements.length; }, configurable: true },
    submit: { value() { submitForm(this, null, false); }, configurable: true },
    requestSubmit: { value(submitter) { submitForm(this, submitter || null, true); }, configurable: true },
    reset: { value() {
      if (!dispatch(this, new Event('reset', { bubbles: true, cancelable: true }))) return;
      for (const c of this.elements) {
        const s = state(c);
        if (c instanceof HTMLInputElement || c instanceof HTMLTextAreaElement) { s.value = undefined; s.checked = undefined; reportControl(c); }
        if (c instanceof HTMLSelectElement) { for (const o of c.options) state(o).selected = undefined; reportControl(c); }
      }
    }, configurable: true },
    action: { get() { const a = this.getAttribute('action'); return a ? resolveURL(a, document.baseURI || pageURL) || '' : document.URL; }, set(v) { this.setAttribute('action', v); }, configurable: true },
    method: { get() { return (this.getAttribute('method') || '').toLowerCase() === 'post' ? 'post' : 'get'; }, set(v) { this.setAttribute('method', v); }, configurable: true },
    checkValidity: { value() { return true; }, configurable: true },
  });
  // A control's form: its form attribute's, or its nearest form ancestor.
  for (const name of ['HTMLButtonElement', 'HTMLSelectElement', 'HTMLFieldSetElement', 'HTMLOutputElement', 'HTMLInputElement', 'HTMLTextAreaElement', 'HTMLObjectElement']) {
    if (!classes[name]) continue;
    Object.defineProperty(classes[name].prototype, 'form', {
      get() { const f = this.getAttribute('form'); if (f !== null) { const e = document.getElementById(f); return e instanceof HTMLFormElement ? e : null; } return this.closest('form'); },
      configurable: true,
    });
  }
  Object.defineProperty(classes.HTMLButtonElement.prototype, 'type', {
    get() { const t = (this.getAttribute('type') || '').toLowerCase(); return t === 'reset' || t === 'button' ? t : 'submit'; },
    set(v) { this.setAttribute('type', v); }, configurable: true,
  });
  Object.defineProperties(classes.HTMLTableElement.prototype, {
    rows: { get() { const n = id(this); return cachedCollection(this, 'rows', () => descendants(n, 'tr').filter((r) => { const p = parentOf(r); return p === n || parentOf(p) === n; })); }, configurable: true },
    tBodies: { get() { const n = id(this); return cachedCollection(this, 'tbodies', () => kids(n).filter((k) => isElement(k) && local(k) === 'tbody')); }, configurable: true },
    caption: { get() { return wrap(kids(id(this)).find((k) => isElement(k) && local(k) === 'caption')); }, configurable: true },
    tHead: { get() { return wrap(kids(id(this)).find((k) => isElement(k) && local(k) === 'thead')); }, configurable: true },
    tFoot: { get() { return wrap(kids(id(this)).find((k) => isElement(k) && local(k) === 'tfoot')); }, configurable: true },
  });
  Object.defineProperties(classes.HTMLTableRowElement.prototype, {
    cells: { get() { const n = id(this); return cachedCollection(this, 'cells', () => kids(n).filter((k) => isElement(k) && (local(k) === 'td' || local(k) === 'th'))); }, configurable: true },
    insertCell: { value(i = -1) { const c = document.createElement('td'); const cells = this.cells; this.insertBefore(c, i < 0 || i >= cells.length ? null : cells[i]); return c; }, configurable: true },
  });
  Object.defineProperties(classes.HTMLTableSectionElement.prototype, {
    rows: { get() { const n = id(this); return cachedCollection(this, 'rows', () => kids(n).filter((k) => isElement(k) && local(k) === 'tr')); }, configurable: true },
    insertRow: { value(i = -1) { const r = document.createElement('tr'); const rows = this.rows; this.insertBefore(r, i < 0 || i >= rows.length ? null : rows[i]); return r; }, configurable: true },
  });
  Object.defineProperties(classes.HTMLDialogElement.prototype, {
    show: { value() { this.open = true; }, configurable: true },
    showModal: { value() { this.open = true; }, configurable: true },
    close: { value(r) { this.open = false; if (r !== undefined) this.returnValue = String(r); dispatch(this, new Event('close')); }, configurable: true },
  });
  // @include canvas.js
  for (const name of ['HTMLAudioElement', 'HTMLVideoElement']) {
    Object.defineProperties(classes[name].prototype, {
      play: { value() { return Promise.reject(new DOMException('Media is not supported', 'NotSupportedError')); }, configurable: true },
      pause: { value() {}, configurable: true },
      load: { value() {}, configurable: true },
      canPlayType: { value() { return ''; }, configurable: true },
      paused: { get() { return true; }, configurable: true },
    });
  }
  // @include images.js
  for (const C of [classes.HTMLBodyElement, classes.HTMLFrameSetElement]) {
    for (const type of WINDOW_FORWARDED) {
      Object.defineProperty(C.prototype, 'on' + type, {
        get() { return handlerValue(global, type); },
        set(v) { const h = handlerFor(global, type); h.value = typeof v === 'function' || (v && typeof v === 'object') ? v : null; h.src = null; },
        configurable: true, enumerable: true,
      });
    }
  }
  Object.defineProperty(classes.HTMLLabelElement.prototype, 'control', {
    get() { const f = this.htmlFor; return f ? document.getElementById(f) : this.querySelector('input,select,textarea,button'); }, configurable: true,
  });
  class SVGElement extends Element {
    get style() { const s = state(this); return s.style || (s.style = styleObject(id(this))); }
    get dataset() { const s = state(this); return s.dataset || (s.dataset = datasetObject(id(this))); }
  }
  defineHandlers(SVGElement.prototype, HANDLERS);

  // ---- Documents ---------------------------------------------------------------------------

  let activeElement = null, currentScript = null, readyState = 'loading', running = false, loaded = false;
  class Document extends Node {
    constructor() {
      const n = dom(CREATE_DOCUMENT);
      const w = wrap(n);
      Object.setPrototypeOf(w, new.target.prototype);
      xmlDocs.add(n);
      state(w).contentType = 'application/xml';
      return w;
    }
    get implementation() { const s = state(this); return s.impl || (s.impl = makeImplementation(id(this))); }
    get URL() { return id(this) === 0 ? pageURL : state(this).url || 'about:blank'; }
    get documentURI() { return this.URL; }
    get baseURI() {
      const b = id(this) === 0 ? this.querySelector('base[href]') : null;
      if (b) { const u = resolveURL(b.getAttribute('href'), pageURL); if (u !== null) return u; }
      return this.URL;
    }
    get compatMode() { return 'CSS1Compat'; }
    get characterSet() { return state(this).charset || 'UTF-8'; }
    get charset() { return this.characterSet; }
    get inputEncoding() { return this.characterSet; }
    get contentType() { return state(this).contentType || 'text/html'; }
    get doctype() { return wrap(kids(id(this)).find((k) => typeOf(k) === 10)); }
    get documentElement() { return wrap(kids(id(this)).find(isElement)); }
    get head() { const h = this.documentElement; return h && h.localName === 'html' ? wrap(kids(id(h)).find((k) => isElement(k) && local(k) === 'head' && dom(NS, k) === 0)) : null; }
    get body() {
      const h = this.documentElement;
      return h && h.localName === 'html' ? wrap(kids(id(h)).find((k) => isElement(k) && dom(NS, k) === 0 && (local(k) === 'body' || local(k) === 'frameset'))) : null;
    }
    set body(b) {
      const h = this.documentElement;
      if (!b || !(b instanceof HTMLElement) || !['body', 'frameset'].includes(b.localName)) fail('HierarchyRequestError');
      const old = this.body;
      if (old === b) return;
      if (old) h.replaceChild(b, old); else if (h) h.appendChild(b); else fail('HierarchyRequestError');
    }
    get title() {
      const t = this.querySelector('title');
      return t ? t.textContent.replace(/[\t\n\f\r ]+/g, ' ').trim() : '';
    }
    set title(v) {
      let t = this.querySelector('title');
      if (!t) {
        const h = this.head;
        if (!h) return;
        t = this.createElement('title');
        h.appendChild(t);
      }
      t.textContent = v;
    }
    get readyState() { return id(this) === 0 ? readyState : 'complete'; }
    get currentScript() { return id(this) === 0 ? currentScript : null; }
    get activeElement() { return activeElement && activeElement.isConnected ? activeElement : this.body; }
    get defaultView() { return id(this) === 0 ? global : (state(this).win || null); }
    get location() { return id(this) === 0 ? location : null; }
    get referrer() { return ''; }
    get domain() { try { return new URL(pageURL).hostname; } catch (e) { return ''; } }
    // The browser's cookie jar, as RFC 6265bis has scripts see it: no HttpOnly cookie, only those
    // of this page's host and path.
    get cookie() { return id(this) === 0 ? (doms(COOKIE, 0, 0, 0, '') || '') : ''; }
    set cookie(v) { if (id(this) === 0) dom(COOKIE, 0, 1, 0, String(v)); }
    get hidden() { return false; }
    get visibilityState() { return 'visible'; }
    get images() { return this._coll('images', 'img'); }
    get links() { return this._coll('links', 'a[href],area[href]'); }
    get forms() { return this._coll('forms', 'form'); }
    get scripts() { return this._coll('scripts', 'script'); }
    get embeds() { return this._coll('embeds', 'embed'); }
    get plugins() { return this.embeds; }
    get anchors() { return this._coll('anchors', 'a[name]'); }
    get all() { return this._coll('all', '*'); }
    _coll(key, sel) { const n = id(this); return cachedCollection(this, key, () => descendants(n, sel)); }
    hasFocus() { return true; }
    getElementById(v) { const r = dom(BY_ID, id(this), 0, 0, String(v)); return wrap(r); }
    getElementsByName(v) { const n = id(this); v = String(v); return cachedCollection(this, 'name:' + v, () => descendants(n, '*').filter((e) => dom(NS, e) === 0 && doms(GET_ATTR, e, 0, 0, 'name') === v)); }
    createElement(name, options) {
      name = String(name); checkElementName(name);
      const xml = xmlDocs.has(id(this));
      const html = !xml || state(this).contentType === 'application/xhtml+xml';
      const n = html ? dom(CREATE_ELEMENT, 0, 0, 0, xml ? name : name.replace(/[A-Z]+/g, (m) => m.toLowerCase()))
        : dom(CREATE_ELEMENT, 3, 0, 0, '\0' + name);
      if (!html && name.includes(':')) unprefixed.add(n);
      owners[n] = id(this);
      if (options && typeof options === 'object' && options.is) setAttribute(n, 'is', String(options.is));
      return wrap(n);
    }
    createElementNS(ns, qname) {
      const e = extract(ns, qname, false);
      ({ ns, qname } = e);
      const code = ns === HTML_NS ? 0 : ns === SVG_NS ? 1 : ns === MATHML_NS ? 2 : 3;
      const n = dom(CREATE_ELEMENT, code, 0, 0, code === 3 ? (ns === null ? '' : ns) + '\0' + qname : qname);
      if (n < 0) fail('NotSupportedError');
      if (code === 0 && e.prefix !== null) prefixed.add(n);
      owners[n] = id(this);
      return wrap(n);
    }
    createTextNode(s) { return wrap(createText(String(s), id(this))); }
    createComment(s) {
      const n = dom(CREATE_COMMENT, 0, 0, 0, String(s));
      plainComments.add(n);
      if (String(s).charCodeAt(0) === 0) nulComments.add(n);
      owners[n] = id(this);
      return wrap(n);
    }
    createCDATASection(data) {
      if (!xmlDocs.has(id(this))) fail('NotSupportedError', 'CDATA sections are only for XML documents');
      data = String(data);
      if (data.includes(']]>')) fail('InvalidCharacterError');
      const n = createText(data, id(this));
      cdata.add(n);
      return wrap(n);
    }
    createProcessingInstruction(target, data) {
      target = String(target); data = String(data);
      checkName(target);
      if (data.includes('?>')) fail('InvalidCharacterError');
      const n = dom(CREATE_COMMENT, 0, 0, 0, '\0' + target + '\0' + data);
      owners[n] = id(this);
      piTargets.set(n, target);
      return wrap(n);
    }
    createDocumentFragment() { const n = dom(CREATE_FRAGMENT); owners[n] = id(this); return wrap(n); }
    createAttribute(name) { name = String(name); checkAttrName(name); return makeAttr(undefined, name.toLowerCase(), ''); }
    createAttributeNS(ns, name) {
      const e = extract(ns, name, true);
      const a = makeAttr(undefined, e.qname, '');
      Object.assign(state(a), { ns: e.ns, prefix: e.prefix, local: e.local });
      return a;
    }
    createEvent(kind) {
      const k = String(kind).toLowerCase();
      const map = { event: Event, events: Event, htmlevents: Event, customevent: CustomEvent, uievent: UIEvent, uievents: UIEvent,
        mouseevent: MouseEvent, mouseevents: MouseEvent, keyboardevent: KeyboardEvent, focusevent: FocusEvent, svgevents: Event,
        hashchangeevent: HashChangeEvent, errorevent: ErrorEvent, popstateevent: PopStateEvent, progressevent: ProgressEvent,
        beforeunloadevent: BeforeUnloadEvent, compositionevent: CompositionEvent, devicemotionevent: DeviceMotionEvent,
        deviceorientationevent: DeviceOrientationEvent, dragevent: DragEvent, messageevent: MessageEvent,
        storageevent: StorageEvent, textevent: TextEvent };
      const C = map[k];
      if (!C) fail('NotSupportedError', 'Unknown event interface ' + kind);
      const e = new C('');
      state(e).initialized = false;
      return e;
    }
    createRange() { return newRange(id(this)); }
    createTreeWalker(root, whatToShow = 0xffffffff, filter = null) { return new TreeWalker(root, whatToShow, filter); }
    createNodeIterator(root, whatToShow = 0xffffffff, filter = null) { return new NodeIterator(root, whatToShow, filter); }
    importNode(node, deep = false) {
      if (node instanceof Document) fail('NotSupportedError');
      const c = node.cloneNode(deep);
      owners[id(c)] = id(this);
      return c;
    }
    adoptNode(node) {
      if (node instanceof Document) fail('NotSupportedError');
      remove(nodeId(node));
      owners[id(node)] = id(this);
      return node;
    }
    open() { return this; }
    close() {}
    write(...s) { writeLater(this, s.join('')); }
    writeln(...s) { writeLater(this, s.join('') + '\n'); }
    execCommand() { return false; }
    queryCommandSupported() { return false; }
    elementFromPoint() { return null; }
    getSelection() { return this.defaultView ? selectionOf(id(this)) : null; }
  }
  parentNodeMixin(Document);
  defineHandlers(Document.prototype, HANDLERS);
  class HTMLDocument extends Document {}
  class XMLDocument extends Document {}
  // document.write after parsing would replace the document; here, what is written goes at the
  // end of the body, which is what pages that use it usually mean.
  function writeLater(doc, html) {
    const b = doc.body || doc.documentElement;
    if (!b) return;
    if (currentScript && currentScript.parentNode && doc === document) {
      const f = dom(PARSE_FRAGMENT, id(currentScript.parentNode), 0, 0, html);
      owners[f] = 0;
      const s = id(currentScript), p = parentOf(s), k = kids(p);
      const r = k[k.indexOf(s) + 1];
      insert(p, f, r === undefined ? -1 : r);
      return;
    }
    b.insertAdjacentHTML('beforeend', html);
  }
  function makeImplementation(doc) {
    return {
      createHTMLDocument(title) {
        const d = dom(CREATE_DOCUMENT);
        const dt = dom(CREATE_DOCTYPE, 0, 0, 0, 'html\0\0');
        dom(INSERT, d, dt, -1);
        const html = dom(CREATE_ELEMENT, 0, 0, 0, 'html'), head = dom(CREATE_ELEMENT, 0, 0, 0, 'head'), body = dom(CREATE_ELEMENT, 0, 0, 0, 'body');
        dom(INSERT, d, html, -1); dom(INSERT, html, head, -1);
        if (title !== undefined) {
          const t = dom(CREATE_ELEMENT, 0, 0, 0, 'title');
          dom(INSERT, head, t, -1);
          dom(INSERT, t, dom(CREATE_TEXT, 0, 0, 0, String(title)), -1);
        }
        dom(INSERT, html, body, -1);
        changed();
        const w = wrap(d);
        Object.setPrototypeOf(w, HTMLDocument.prototype);
        return w;
      },
      createDocument(ns, qname, doctype) {
        const d = dom(CREATE_DOCUMENT);
        const w = wrap(d);
        Object.setPrototypeOf(w, XMLDocument.prototype);
        xmlDocs.add(d);
        state(w).contentType = ns === HTML_NS ? 'application/xhtml+xml' : ns === SVG_NS ? 'image/svg+xml' : 'application/xml';
        qname = qname === null || qname === undefined ? '' : String(qname);
        if (doctype) insert(d, nodeId(doctype), -1);
        if (qname) insert(d, nodeId(w.createElementNS(ns, qname)), -1);
        return w;
      },
      createDocumentType(name, pub, sys) {
        // A valid doctype name has no ASCII white space, NUL or `>`.
        name = String(name);
        if (/[\t\n\f\r \0>]/.test(name)) fail('InvalidCharacterError', "'" + name + "' is not a valid doctype name");
        const n = dom(CREATE_DOCTYPE, 0, 0, 0, name + '\0' + String(pub) + '\0' + String(sys));
        owners[n] = doc;
        return wrap(n);
      },
      hasFeature() { return true; },
    };
  }
  class DOMParser {
    parseFromString(s, type) {
      if (!['text/html', 'text/xml', 'application/xml', 'application/xhtml+xml', 'image/svg+xml'].includes(type)) throw new TypeError('Unsupported type ' + type);
      if (type !== 'text/html') return xmlDocument(String(s), type);
      const d = dom(PARSE_DOCUMENT, 0, 0, 0, String(s));
      changed();
      return wrap(d);
    }
  }
  // A document parsed from XML text by the host (`PARSE_XML`): its processing instructions come
  // as comments whose data is NUL TARGET NUL DATA.
  function xmlDocument(text, type) {
    const d = dom(PARSE_XML, 0, 0, 0, text);
    changed();
    xmlDocs.add(d);
    const stack = [[d, { xml: 'http://www.w3.org/XML/1998/namespace' }]];
    while (stack.length) {
      let [n, scope] = stack.pop();
      if (typeOf(n) === 1) {
        // Its attributes' namespaces, from the bindings in scope.
        const names = [];
        for (let i = 0, c = dom(ATTR_COUNT, n); i < c; i++) names.push(doms(ATTR_NAME, n, i));
        for (const q of names) {
          if (q === 'xmlns') scope = Object.assign({}, scope, { '': doms(GET_ATTR, n, 0, 0, q) });
          else if (q.startsWith('xmlns:')) scope = Object.assign({}, scope, { [q.slice(6)]: doms(GET_ATTR, n, 0, 0, q) });
        }
        for (const q of names) {
          if (q === 'xmlns') setAttrInfo(n, q, 'http://www.w3.org/2000/xmlns/', null);
          else if (q.startsWith('xmlns:')) setAttrInfo(n, q, 'http://www.w3.org/2000/xmlns/', 'xmlns');
          else if (q.includes(':')) { const p = q.slice(0, q.indexOf(':')); if (scope[p]) setAttrInfo(n, q, scope[p], p); }
        }
      }
      if (typeOf(n) === 8) {
        const t = doms(DATA, n);
        if (t.charCodeAt(0) === 0 && t.charCodeAt(1) === 0) {
          // A CDATA section.
          const c = createText(t.slice(2), d);
          cdata.add(c);
          dom(INSERT, parentOf(n), c, n);
          dom(REMOVE, n);
        }
      }
      for (const k of kids(n)) stack.push([k, scope]);
    }
    const w = wrap(d);
    Object.setPrototypeOf(w, type === 'application/xhtml+xml' ? Document.prototype : XMLDocument.prototype);
    state(w).contentType = type;
    return w;
  }
  class XMLSerializer {
    serializeToString(n) {
      const i = nodeId(n);
      const t = typeOf(i);
      if (t === 1) return doms(OUTER_HTML, i);
      if (t === 3) return dataOf(i).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
      if (t === 8) return '<!--' + dataOf(i) + '-->';
      if (t === 7) return '<?' + piTargets.get(i) + ' ' + dataOf(i) + '?>';
      return doms(INNER_HTML, i) || '';
    }
  }

  // ---- Ranges and traversal (the parts pages use) ------------------------------------------

  // @include range.js
  // @include shadowdom.js
  const SHOW = (n, what) => (what >>> (typeOf(n) - 1)) & 1;
  class TreeWalker {
    constructor(root, what, filter) { this.root = root; this.whatToShow = what >>> 0; this.filter = filter; this.currentNode = root; }
    _accept(n) {
      if (!SHOW(id(n), this.whatToShow)) return 3;
      if (!this.filter) return 1;
      const f = typeof this.filter === 'function' ? this.filter : this.filter.acceptNode.bind(this.filter);
      return f(n);
    }
    _walk(next) {
      let n = this.currentNode;
      for (;;) {
        n = next(n);
        if (!n) return null;
        if (this._accept(n) === 1) return (this.currentNode = n);
      }
    }
    _following(n) {
      if (n.firstChild) return n.firstChild;
      for (let x = n; x && x !== this.root; x = x.parentNode) if (x.nextSibling) return x.nextSibling;
      return null;
    }
    _preceding(n) {
      if (n === this.root) return null;
      let p = n.previousSibling;
      if (!p) return n.parentNode;
      while (p.lastChild) p = p.lastChild;
      return p;
    }
    nextNode() { return this._walk((n) => this._following(n)); }
    previousNode() { return this._walk((n) => this._preceding(n)); }
    parentNode() { for (let n = this.currentNode; n && n !== this.root;) { n = n.parentNode; if (n && this._accept(n) === 1) return (this.currentNode = n); } return null; }
    firstChild() { for (let c = this.currentNode.firstChild; c; c = c.nextSibling) if (this._accept(c) === 1) return (this.currentNode = c); return null; }
    lastChild() { for (let c = this.currentNode.lastChild; c; c = c.previousSibling) if (this._accept(c) === 1) return (this.currentNode = c); return null; }
    nextSibling() { for (let c = this.currentNode.nextSibling; c; c = c.nextSibling) if (this._accept(c) === 1) return (this.currentNode = c); return null; }
    previousSibling() { for (let c = this.currentNode.previousSibling; c; c = c.previousSibling) if (this._accept(c) === 1) return (this.currentNode = c); return null; }
  }
  class NodeIterator {
    constructor(root, what, filter) { this.root = root; this.whatToShow = what >>> 0; this.filter = filter; this.referenceNode = root; this.pointerBeforeReferenceNode = true; }
    _list() { return [this.root].concat(descendantsAll(id(this.root)).map(wrap)); }
    _accept(n) {
      if (!SHOW(id(n), this.whatToShow)) return 3;
      if (!this.filter) return 1;
      const f = typeof this.filter === 'function' ? this.filter : this.filter.acceptNode.bind(this.filter);
      return f(n);
    }
    nextNode() {
      const l = this._list();
      let i = l.indexOf(this.referenceNode);
      if (!this.pointerBeforeReferenceNode) i++;
      for (; i < l.length; i++) {
        this.referenceNode = l[i]; this.pointerBeforeReferenceNode = false;
        if (this._accept(l[i]) === 1) return l[i];
      }
      return null;
    }
    previousNode() {
      const l = this._list();
      let i = l.indexOf(this.referenceNode);
      if (this.pointerBeforeReferenceNode) i--;
      for (; i >= 0; i--) {
        this.referenceNode = l[i]; this.pointerBeforeReferenceNode = true;
        if (this._accept(l[i]) === 1) return l[i];
      }
      return null;
    }
    detach() {}
  }
  const NodeFilter = { FILTER_ACCEPT: 1, FILTER_REJECT: 2, FILTER_SKIP: 3, SHOW_ALL: 0xffffffff, SHOW_ELEMENT: 1,
    SHOW_ATTRIBUTE: 2, SHOW_TEXT: 4, SHOW_CDATA_SECTION: 8, SHOW_ENTITY_REFERENCE: 16, SHOW_ENTITY: 32,
    SHOW_PROCESSING_INSTRUCTION: 64, SHOW_COMMENT: 128, SHOW_DOCUMENT: 256, SHOW_DOCUMENT_TYPE: 512,
    SHOW_DOCUMENT_FRAGMENT: 1024, SHOW_NOTATION: 2048 };

  // ---- URLs, through the browser's URL parser ----------------------------------------------

  function resolveURL(s, base) {
    // With no base, c is -1: the host splits the string at c, where a base follows.
    const none = base === undefined || base === null;
    const r = doms(PARSE_URL, 0, 0, none ? -1 : 0, String(s), none ? undefined : '\0' + String(base));
    return r;
  }
  const SPECIAL = { 'ftp:': '21', 'file:': '', 'http:': '80', 'https:': '443', 'ws:': '80', 'wss:': '443' };
  function urlParts(href) {
    const m = /^([^:]+:)(\/\/(?:([^:@/]*)(?::([^@/]*))?@)?(\[[^\]]*\]|[^:/?#]*)(?::(\d*))?)?([^?#]*)(\?[^#]*)?(#.*)?$/.exec(href);
    if (!m) return { protocol: '', username: '', password: '', hostname: '', port: '', pathname: href, search: '', hash: '' };
    return { protocol: m[1], username: m[3] || '', password: m[4] || '', hostname: m[5] || '', port: m[6] || '', pathname: m[7] || '', search: m[8] && m[8] !== '?' ? m[8] : '', hash: m[9] && m[9] !== '#' ? m[9] : '' };
  }
  class URLSearchParams {
    constructor(init = '') {
      const s = state(this);
      s.list = [];
      if (init && typeof init === 'object') {
        if (typeof init[Symbol.iterator] === 'function') for (const [k, v] of init) s.list.push([String(k), String(v)]);
        else for (const k of Object.keys(init)) s.list.push([k, String(init[k])]);
      } else {
        let q = String(init);
        if (q.startsWith('?')) q = q.slice(1);
        for (const part of q.split('&')) {
          if (!part) continue;
          const i = part.indexOf('=');
          const dec = (x) => { try { return decodeURIComponent(x.replace(/\+/g, ' ')); } catch (e) { return x; } };
          s.list.push(i < 0 ? [dec(part), ''] : [dec(part.slice(0, i)), dec(part.slice(i + 1))]);
        }
      }
    }
    _update() { const u = state(this).url; if (u) { const q = this.toString(); state(u).search = q ? '?' + q : ''; } }
    append(k, v) { state(this).list.push([String(k), String(v)]); this._update(); }
    delete(k) { state(this).list = state(this).list.filter((x) => x[0] !== String(k)); this._update(); }
    get(k) { const x = state(this).list.find((x) => x[0] === String(k)); return x ? x[1] : null; }
    getAll(k) { return state(this).list.filter((x) => x[0] === String(k)).map((x) => x[1]); }
    has(k) { return state(this).list.some((x) => x[0] === String(k)); }
    set(k, v) {
      k = String(k); v = String(v);
      const l = state(this).list, i = l.findIndex((x) => x[0] === k);
      if (i < 0) l.push([k, v]); else { l[i][1] = v; state(this).list = l.filter((x, j) => j <= i || x[0] !== k); }
      this._update();
    }
    sort() { state(this).list.sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0)); this._update(); }
    get size() { return state(this).list.length; }
    forEach(f, t) { for (const [k, v] of state(this).list) f.call(t, v, k, this); }
    keys() { return state(this).list.map((x) => x[0])[Symbol.iterator](); }
    values() { return state(this).list.map((x) => x[1])[Symbol.iterator](); }
    entries() { return state(this).list.map((x) => x.slice())[Symbol.iterator](); }
    [Symbol.iterator]() { return this.entries(); }
    toString() {
      const enc = (x) => encodeURIComponent(x).replace(/%20/g, '+').replace(/[!'()~]/g, (c) => '%' + c.charCodeAt(0).toString(16).toUpperCase());
      return state(this).list.map(([k, v]) => enc(k) + '=' + enc(v)).join('&');
    }
  }
  class URL {
    constructor(url, base) {
      const href = resolveURL(url, base === undefined ? undefined : String(base));
      if (href === null) throw new TypeError("Invalid URL '" + url + "'");
      Object.assign(state(this), urlParts(href));
    }
    static canParse(url, base) { return resolveURL(url, base === undefined ? undefined : String(base)) !== null; }
    static parse(url, base) { try { return new URL(url, base); } catch (e) { return null; } }
    get href() {
      const s = state(this);
      const auth = s.username || s.password ? s.username + (s.password ? ':' + s.password : '') + '@' : '';
      const host = s.hostname + (s.port ? ':' + s.port : '');
      const slashes = s.protocol in SPECIAL || s.hostname || s.protocol === 'file:' ? '//' : '';
      return s.protocol + slashes + auth + host + s.pathname + s.search + s.hash;
    }
    set href(v) { const h = resolveURL(String(v)); if (h === null) throw new TypeError('Invalid URL'); Object.assign(state(this), urlParts(h)); }
    get protocol() { return state(this).protocol; }
    set protocol(v) { v = String(v).replace(/:.*$/, '') + ':'; this._reparse(v + this.href.slice(this.protocol.length)); }
    get username() { return state(this).username; }
    set username(v) { state(this).username = encodeURIComponent(String(v)); }
    get password() { return state(this).password; }
    set password(v) { state(this).password = encodeURIComponent(String(v)); }
    get host() { const s = state(this); return s.hostname + (s.port ? ':' + s.port : ''); }
    set host(v) { const s = state(this); const m = /^([^:/?#]*)(?::(\d*))?/.exec(String(v)); this._reparse(s.protocol + '//' + m[0] + s.pathname + s.search + s.hash); }
    get hostname() { return state(this).hostname; }
    set hostname(v) { const s = state(this); this._reparse(s.protocol + '//' + String(v) + (s.port ? ':' + s.port : '') + s.pathname + s.search + s.hash); }
    get port() { return state(this).port; }
    set port(v) { const s = state(this); const p = /^\d*/.exec(String(v))[0]; s.port = p === SPECIAL[s.protocol] ? '' : p; }
    get pathname() { return state(this).pathname; }
    set pathname(v) { const s = state(this); this._reparse(s.protocol + '//' + this.host + (String(v).startsWith('/') ? '' : '/') + String(v) + s.search + s.hash); }
    get search() { return state(this).search; }
    set search(v) { v = String(v); const s = state(this); s.search = v === '' || v === '?' ? '' : (v.startsWith('?') ? v : '?' + v); const sp = s.params; if (sp) state(sp).list = state(new URLSearchParams(s.search)).list; }
    get hash() { return state(this).hash; }
    set hash(v) { v = String(v); state(this).hash = v === '' || v === '#' ? '' : (v.startsWith('#') ? v : '#' + v); }
    get origin() { const s = state(this); return s.protocol in SPECIAL && s.protocol !== 'file:' ? s.protocol + '//' + this.host : 'null'; }
    get searchParams() { const s = state(this); if (!s.params) { s.params = new URLSearchParams(s.search); state(s.params).url = this; } return s.params; }
    _reparse(h) { const r = resolveURL(h); if (r !== null) { const sp = state(this).params; Object.assign(state(this), urlParts(r)); if (sp) state(sp).list = state(new URLSearchParams(state(this).search)).list; } }
    toString() { return this.href; }
    toJSON() { return this.href; }
    static createObjectURL() { return 'blob:null/0'; }
    static revokeObjectURL() {}
  }

  // ---- The window --------------------------------------------------------------------------

  // When the page started: set as the engine binds to it.
  let t0 = Date.now();
  const now = () => Date.now() - t0;
  const performance = { now, timeOrigin: t0, mark() {}, measure() {}, getEntriesByName() { return []; }, getEntriesByType() { return []; } };

  // Timers, on the browser's clock: `clock` is the time since the page started, in milliseconds,
  // as the browser last said. Each step of the engine's loop runs the timer due first, if it is
  // due; when none is, the engine tells the browser when the next one is and waits.
  const timers = new Map();
  let timerSeq = 0, clock = 0;
  // Whether the browser itself is running (a task of its own, no page script on the stack).
  let browserTask = false;
  // `page`: the timer runs the page's own code (setTimeout and the rest), not the browser's.
  function setTimer(f, ms, args, repeat, page = false) {
    const i = ++timerSeq;
    ms = Math.max(0, +ms || 0);
    timers.set(i, { f, at: clock + ms, ms, args, repeat, seq: i, page });
    return i;
  }
  function nextTimer() {
    let next = null, key = 0;
    for (const [k, t] of timers) if (!next || t.at < next.at || (t.at === next.at && t.seq < next.seq)) { next = t; key = k; }
    return [next, key];
  }
  function runTimer() {
    const [next, key] = nextTimer();
    if (!next || next.at > clock) return false;
    if (next.repeat) { next.at = clock + Math.max(next.ms, 1); next.seq = ++timerSeq; } else timers.delete(key);
    browserTask = !next.page;
    try {
      if (typeof next.f === 'function') next.f(...next.args); else if (evalAllowed) (0, realEval)(String(next.f));
    } catch (e) { reportError(e); }
    browserTask = false;
    return true;
  }
  const dueTime = () => { const [next] = nextTimer(); return next ? Math.min(Math.ceil(next.at), 0x7fffffff) : -1; };

  // @include storage.js

  const parts = urlParts('about:blank');
  const location = {
    get href() { return currentURL(); },
    set href(v) { navigateTo(v); },
    get protocol() { return parts.protocol; },
    get host() { return parts.hostname + (parts.port ? ':' + parts.port : ''); },
    get hostname() { return parts.hostname; },
    get port() { return parts.port; },
    get pathname() { return parts.pathname; },
    get search() { return parts.search; },
    get hash() { return parts.hash; },
    set hash(v) { v = String(v); fragmentTo(v ? (v.startsWith('#') ? v : '#' + v) : ''); },
    get origin() { return parts.protocol in SPECIAL && parts.protocol !== 'file:' ? parts.protocol + '//' + this.host : 'null'; },
    assign(v) { navigateTo(v); },
    replace(v) { navigateTo(v); },
    reload() { navigateTo(pageURL); },
    toString() { return pageURL; },
  };
  // The document's URL moves (a fragment, or the History API): location follows.
  function setURL(u) { pageURL = u; Object.assign(parts, urlParts(u)); }
  // Going to another page: the browser does it once the scripts wait.
  function navigateTo(v, method = 'GET', type = '', body = '') {
    const u = resolveURL(String(v), document.baseURI || pageURL);
    if (u === null) return;
    // A javascript: URL runs its script, in a task, in the page.
    if (/^javascript:/i.test(u)) {
      if (!inlineAllowed()) return;
      let src = u.slice(11);
      try { src = decodeURIComponent(src); } catch (e) { /* kept as it is */ }
      setTimer(() => { try { (0, realEval)(src); } catch (e) { reportError(e); } }, 0, [], false);
      return;
    }
    // Only the fragment differs: the same document, scrolled, and `hashchange` after.
    const here = currentURL();
    const strip = (x) => x.replace(/#.*$/, '');
    if (method === 'GET' && u.includes('#') && strip(u) === strip(here)) {
      fragmentTo(u.slice(u.indexOf('#')));
    }
    dom(NAVIGATE, 0, 0, -1, method + '\0' + u + '\0' + type + '\0' + body);
  }
  const currentURL = () => pageURL;
  // A fragment navigation: a new history entry, and hashchange in a task.
  function fragmentTo(hash) {
    if (hash === '#') hash = '';
    const oldURL = pageURL;
    if (hash === parts.hash && hash !== '') return;
    const newURL = pageURL.replace(/#.*$/, '') + (hash === '' ? '#' : hash);
    if (oldURL === newURL) return;
    pushEntry(newURL, null);
    setURL(newURL);
    setTimer(() => dispatch(global, new HashChangeEvent('hashchange', { oldURL, newURL })), 0, [], false);
  }
  // @include history.js
  // @include messaging.js

  function format(x, depth = 0) {
    if (typeof x === 'string') return depth ? JSON.stringify(x) : x;
    if (x instanceof Error) return x.name + ': ' + x.message;
    if (x instanceof Node) return '[' + x.nodeName + ']';
    if (typeof x === 'function') return '[Function ' + (x.name || 'anonymous') + ']';
    if (typeof x === 'symbol') return x.toString();
    if (x && typeof x === 'object') {
      if (depth > 2) return Array.isArray(x) ? '[Array]' : '[Object]';
      try {
        if (Array.isArray(x)) return '[ ' + x.map((v) => format(v, depth + 1)).join(', ') + ' ]';
        const keys = Object.keys(x);
        return '{ ' + keys.map((k) => k + ': ' + format(x[k], depth + 1)).join(', ') + ' }';
      } catch (e) { return '[Object]'; }
    }
    return String(x);
  }
  function out(fd, args) {
    let s = args.length && typeof args[0] === 'string' && /%[sdifoOc]/.test(args[0]) ? null : args.map((a) => format(a)).join(' ');
    if (s === null) {
      let i = 1;
      s = args[0].replace(/%[sdifoOc%]/g, (m) => {
        if (m === '%%') return '%';
        if (i >= args.length) return m;
        const a = args[i++];
        if (m === '%c') return '';
        if (m === '%d' || m === '%i') return String(parseInt(a, 10));
        if (m === '%f') return String(+a);
        return format(a);
      });
      if (i < args.length) s += ' ' + args.slice(i).map((a) => format(a)).join(' ');
    }
    print(fd, s);
  }
  const counts = {}, times = {};
  const console = {
    log: (...a) => out(1, a), info: (...a) => out(1, a), debug: (...a) => out(1, a),
    warn: (...a) => out(2, a), error: (...a) => out(2, a), trace: (...a) => out(2, a),
    dir: (x) => out(1, [x]), dirxml: (x) => out(1, [x]), table: (x) => out(1, [x]),
    assert: (c, ...a) => { if (!c) out(2, ['Assertion failed:'].concat(a)); },
    count: (l = 'default') => { counts[l] = (counts[l] || 0) + 1; out(1, [l + ': ' + counts[l]]); },
    countReset: (l = 'default') => { counts[l] = 0; },
    time: (l = 'default') => { times[l] = now(); },
    timeEnd: (l = 'default') => { out(1, [l + ': ' + (now() - (times[l] || 0)) + 'ms']); delete times[l]; },
    timeLog: (l = 'default') => { out(1, [l + ': ' + (now() - (times[l] || 0)) + 'ms']); },
    group: (...a) => { if (a.length) out(1, a); }, groupCollapsed: (...a) => { if (a.length) out(1, a); }, groupEnd: () => {},
    clear: () => {},
  };
  // Reports an uncaught exception to the window whose script threw: the page's, or a frame's
  // (`win`), which has only its own `onerror`.
  function reportError(e, win) {
    let s = 'Uncaught ' + (e && e.name ? e.name + ': ' + e.message : String(e));
    if (e && e.stack) s += '\n' + e.stack;
    if (win) {
      // A handler that returns true cancels the error: it isn't reported.
      const h = Object.getOwnPropertyDescriptor(win, 'onerror');
      let cancelled = false;
      try { if (h && typeof h.value === 'function') cancelled = h.value.call(win, e && e.message ? e.message : String(e), '', 0, 0, e) === true; } catch (x) {}
      if (!cancelled) print(2, s.replace(/\n$/, ''));
      return;
    }
    print(2, s.replace(/\n$/, ''));
    try {
      const ev = new ErrorEvent('error', { message: e && e.message ? e.message : String(e), error: e, cancelable: true });
      dispatch(global, ev);
    } catch (x) {}
  }

  const B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
  function btoa(s) {
    s = String(s);
    if (/[^\x00-\xff]/.test(s)) fail('InvalidCharacterError', 'btoa takes Latin-1 only');
    let o = '';
    for (let i = 0; i < s.length; i += 3) {
      const a = s.charCodeAt(i), b = s.charCodeAt(i + 1), c = s.charCodeAt(i + 2);
      o += B64[a >> 2] + B64[((a & 3) << 4) | (b >> 4 || 0)] + (i + 1 < s.length ? B64[((b & 15) << 2) | (c >> 6 || 0)] : '=') + (i + 2 < s.length ? B64[c & 63] : '=');
    }
    return o;
  }
  function atob(s) {
    s = String(s).replace(/[\t\n\f\r ]/g, '');
    if (s.length % 4 === 0) s = s.replace(/==?$/, '');
    if (s.length % 4 === 1 || /[^A-Za-z0-9+/]/.test(s)) fail('InvalidCharacterError', 'Not base64');
    let o = '', bits = 0, acc = 0;
    for (const ch of s) {
      acc = (acc << 6) | B64.indexOf(ch); bits += 6;
      if (bits >= 8) { bits -= 8; o += String.fromCharCode((acc >> bits) & 255); }
    }
    return o;
  }
  class TextEncoder {
    get encoding() { return 'utf-8'; }
    encode(s = '') {
      const u = unescape(encodeURIComponent(String(s).replace(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(^|[^\uD800-\uDBFF])[\uDC00-\uDFFF]/g, (m) => m.replace(/[\uD800-\uDFFF]/, '\uFFFD'))));
      const a = new Uint8Array(u.length);
      for (let i = 0; i < u.length; i++) a[i] = u.charCodeAt(i);
      return a;
    }
  }
  // TextDecoder (Encoding Standard §7.1): the bytes are decoded by the browser's decoders
  // (`DECODE_BYTES`, web::encoding), which know every single-byte encoding, UTF-8, UTF-16 and
  // x-user-defined; the multi-byte East Asian ones it decodes as UTF-8.
  const latin1Of = (a) => { let s = ''; for (let i = 0; i < a.length; i += 8192) s += String.fromCharCode.apply(null, a.subarray(i, i + 8192)); return s; };
  // [name, text] for bytes `a` in the encoding labelled `label`, without its byte order mark;
  // null for a label of no encoding.
  function decodeBytes(label, a) {
    if (String(label).includes('\0')) return null;
    const r = doms(DECODE_BYTES, 0, 0, 0, String(label) + '\0' + latin1Of(a));
    if (r === null || r === undefined) return null;
    const i = r.indexOf('\0');
    return [r.slice(0, i).toLowerCase(), r.slice(i + 1)];
  }
  const BOMS = { 'utf-8': [0xef, 0xbb, 0xbf], 'utf-16be': [0xfe, 0xff], 'utf-16le': [0xff, 0xfe] };
  const startsWith = (a, b) => b.every((x, i) => a[i] === x);
  // How many bytes at the end of `a` start a sequence the next chunk may finish.
  function unfinished(enc, a) {
    const n = a.length;
    if (enc === 'utf-8') {
      for (let k = 1; k <= 3 && k <= n; k++) {
        const c = a[n - k];
        if (c < 0x80) return 0;
        if (c >= 0xc0) { const need = c >= 0xf0 ? 4 : c >= 0xe0 ? 3 : 2; return need > k ? k : 0; }
      }
      return 0;
    }
    if (enc === 'utf-16be' || enc === 'utf-16le') {
      let k = n % 2;
      const hi = enc === 'utf-16be' ? a[n - k - 2] : a[n - k - 1];
      if (n - k >= 2 && hi >= 0xd8 && hi <= 0xdb) k += 2;
      return k;
    }
    return 0;
  }
  // How many U+FFFD the bytes themselves encode (to tell them from errors, when fatal).
  function literalReplacements(enc, a) {
    let k = 0;
    if (enc === 'utf-8') { for (let i = 0; i + 2 < a.length; i++) if (a[i] === 0xef && a[i + 1] === 0xbf && a[i + 2] === 0xbd) k++; }
    else if (enc === 'utf-16be' || enc === 'utf-16le') { for (let i = 0; i + 1 < a.length; i += 2) if ((enc === 'utf-16be' ? a[i] : a[i + 1]) === 0xff && (enc === 'utf-16be' ? a[i + 1] : a[i]) === 0xfd) k++; }
    return k;
  }
  const bufferBytes = (b) => {
    if (b === undefined) return new Uint8Array(0);
    if (b instanceof ArrayBuffer || (typeof SharedArrayBuffer !== 'undefined' && b instanceof SharedArrayBuffer)) return new Uint8Array(b);
    if (ArrayBuffer.isView(b)) return new Uint8Array(b.buffer, b.byteOffset, b.byteLength);
    throw new TypeError('The input is not a BufferSource');
  };
  class TextDecoder {
    constructor(label = 'utf-8', options = undefined) {
      const o = options == null ? {} : options;
      const d = decodeBytes(String(label).replace(/^[\t\n\f\r ]+|[\t\n\f\r ]+$/g, ''), new Uint8Array(0));
      if (d === null || d[0] === 'replacement') throw new RangeError("The encoding label '" + label + "' is not supported");
      Object.assign(state(this), { enc: d[0], fatal: !!o.fatal, ignoreBOM: !!o.ignoreBOM, pending: new Uint8Array(0), started: false });
    }
    get encoding() { return state(this).enc; }
    get fatal() { return state(this).fatal; }
    get ignoreBOM() { return state(this).ignoreBOM; }
    decode(input = undefined, options = undefined) {
      const s = state(this), stream = !!(options != null && options.stream);
      const fresh = bufferBytes(input);
      let a = new Uint8Array(s.pending.length + fresh.length);
      a.set(s.pending); a.set(fresh, s.pending.length);
      const bom = BOMS[s.enc];
      // A byte order mark may yet come whole.
      if (stream && !s.started && bom && a.length < bom.length && startsWith(bom, Array.from(a))) { s.pending = a; return ''; }
      const keep = stream ? unfinished(s.enc, a) : 0;
      s.pending = a.slice(a.length - keep);
      a = a.subarray(0, a.length - keep);
      // The byte order mark is dropped only at the start of the stream, unless asked to keep it.
      const kept = bom && startsWith(a, bom) && (s.ignoreBOM || s.started);
      if (a.length) s.started = true;
      if (!stream) s.started = false;
      let text = decodeBytes(s.enc, a)[1];
      if (kept) text = '\ufeff' + text;
      if (s.fatal && (text.split('\ufffd').length - 1) > literalReplacements(s.enc, a)) {
        s.pending = new Uint8Array(0); s.started = false;
        throw new TypeError('The data is not valid ' + s.enc);
      }
      return text;
    }
  }
  class AbortSignal extends EventTarget {
    constructor() { super(); state(this).aborted = false; }
    get aborted() { return state(this).aborted; }
    get reason() { return state(this).reason; }
    throwIfAborted() { if (this.aborted) throw this.reason; }
    static abort(r) { const c = new AbortController(); c.abort(r); return c.signal; }
    static timeout(ms) { const c = new AbortController(); setTimer(() => c.abort(new DOMException('Timed out', 'TimeoutError')), ms, [], false); return c.signal; }
  }
  class AbortController {
    constructor() { this.signal = new AbortSignal(); }
    abort(reason) {
      const s = state(this.signal);
      if (s.aborted) return;
      s.aborted = true; s.reason = reason === undefined ? new DOMException('Aborted', 'AbortError') : reason;
      dispatch(this.signal, new Event('abort'));
    }
  }
  // The network: a request goes to the browser, which sends it when the scripts wait, and queues
  // the response as an event: one from another origin only if it allows the page's (CORS), else a
  // network error. `how` is the credentials mode (0 same-origin, 1 include, 2 omit), plus 4 for
  // the same-origin request mode.
  const pending = new Map();
  function request(method, url, type, body, done, how = 0) {
    const u = resolveURL(String(url), document.baseURI || pageURL);
    if (u === null) return false;
    const n = dom(FETCH, 0, how, -1, method + '\0' + u + '\0' + type + '\0' + body);
    if (n < 0) return false;
    pending.set(n, done);
    return true;
  }
  function respond(n, text) {
    const done = pending.get(n);
    if (!done) return;
    pending.delete(n);
    const a = text.indexOf('\0'), b = text.indexOf('\0', a + 1), c = text.indexOf('\0', b + 1);
    done(+text.slice(0, a), text.slice(a + 1, b), text.slice(b + 1, c), text.slice(c + 1));
  }
  // @include fetch.js
  // @include filereader.js
  class XMLHttpRequest extends EventTarget {
    constructor() {
      super();
      Object.assign(this, { readyState: 0, status: 0, statusText: '', responseText: '', response: '', responseURL: '', responseType: '', timeout: 0, withCredentials: false });
      state(this).headers = new Headers();
    }
    open(method, url) {
      Object.assign(state(this), { method: String(method).toUpperCase(), url: String(url), type: '', sent: 0 });
      state(this).headers = new Headers();
      this.readyState = 1; this.status = 0; this.responseText = ''; this.response = '';
      this.fire('readystatechange');
    }
    setRequestHeader(k, v) { state(this).headers.append(k, v); }
    fire(type) {
      const e = type === 'readystatechange' ? new Event(type) : new ProgressEvent(type);
      dispatch(this, e);
      const f = this['on' + type];
      if (typeof f === 'function') { try { f.call(this, e); } catch (err) { reportError(err); } }
    }
    send(b) {
      const s = state(this);
      const [body, type] = bodyOf(b);
      const sent = ++s.sent;
      this.fire('loadstart');
      const ok = request(s.method, s.url, s.headers.get('content-type') || type, s.method === 'GET' || s.method === 'HEAD' ? '' : body, (status, ct, u, text) => {
        if (s.sent !== sent) return;
        s.ct = ct;
        this.readyState = 4;
        if (!status) { this.fire('readystatechange'); this.fire('error'); this.fire('loadend'); return; }
        this.status = status; this.statusText = status === 200 ? 'OK' : ''; this.responseURL = u; this.responseText = text;
        if (this.responseType === 'json') { try { this.response = JSON.parse(text); } catch (e) { this.response = null; } } else this.response = text;
        this.fire('readystatechange'); this.fire('load'); this.fire('loadend');
      }, this.withCredentials ? 1 : 0);
      if (!ok) setTimer(() => { if (s.sent !== sent) return; this.readyState = 4; this.fire('readystatechange'); this.fire('error'); this.fire('loadend'); }, 0, [], false);
    }
    abort() { const s = state(this); s.sent++; if (this.readyState !== 0 && this.readyState !== 4) { this.readyState = 4; this.fire('abort'); } this.readyState = 0; }
    getAllResponseHeaders() { const ct = state(this).ct; return ct ? 'content-type: ' + ct + '\r\n' : ''; }
    getResponseHeader(k) { return String(k).toLowerCase() === 'content-type' ? state(this).ct || null : null; }
  }
  XMLHttpRequest.UNSENT = 0; XMLHttpRequest.OPENED = 1; XMLHttpRequest.HEADERS_RECEIVED = 2; XMLHttpRequest.LOADING = 3; XMLHttpRequest.DONE = 4;
  class IntersectionObserver { constructor() {} observe() {} unobserve() {} disconnect() {} takeRecords() { return []; } }
  class ResizeObserver { constructor() {} observe() {} unobserve() {} disconnect() {} }

  const customElementRegistry = new Map();
  const customElements = {
    define(name, cls) { customElementRegistry.set(String(name), cls); },
    get(name) { return customElementRegistry.get(String(name)); },
    whenDefined() { return Promise.resolve(); },
    upgrade() {},
  };

  // Node 0 is the page's document: made here without asking the browser, which can't be asked
  // until the engine binds to the page.
  const document = Object.create(HTMLDocument.prototype);
  priv.set(document, { id: 0 });
  wrappers[0] = document;
  owners[0] = -1;

  // @include input.js

  const win = {
    window: global, self: global, globalThis: global, top: global, parent: global, frames: global,
    document, location, console, performance, customElements,
    navigator: { userAgent: 'Mozilla/5.0 (hognose; text) hognose/0.5', language: 'en-US', languages: ['en-US', 'en'],
      platform: '', vendor: '', cookieEnabled: true, onLine: true, hardwareConcurrency: 1, maxTouchPoints: 0,
      webdriver: false, doNotTrack: '1', userAgentData: undefined, sendBeacon: () => false, clipboard: undefined,
      serviceWorker: undefined, mediaDevices: undefined, permissions: undefined },
    screen: { width: 640, height: 400, availWidth: 640, availHeight: 400, colorDepth: 8, pixelDepth: 8 },
    history, History,
    innerWidth: 640, innerHeight: 400, outerWidth: 640, outerHeight: 400, devicePixelRatio: 1,
    scrollX: 0, scrollY: 0, pageXOffset: 0, pageYOffset: 0, name: '', closed: false, opener: null, frameElement: null,
    origin: location.origin, isSecureContext: parts.protocol === 'https:',
    localStorage, sessionStorage, Storage, QuotaExceededError,
    CanvasRenderingContext2D, CanvasGradient, CanvasPattern, ImageData, Path2D, TextMetrics,
    Node, Element, HTMLElement, SVGElement, CharacterData, Text, Comment, CDATASection, ProcessingInstruction,
    Document, HTMLDocument, XMLDocument, DocumentType, DocumentFragment, Attr, NamedNodeMap, NodeList,
    HTMLCollection, DOMTokenList, CSSStyleDeclaration, DOMException, DOMRect, DOMParser, XMLSerializer,
    Event, CustomEvent, UIEvent, FocusEvent, MouseEvent, WheelEvent, PointerEvent, SubmitEvent, KeyboardEvent, InputEvent, ErrorEvent, PopStateEvent,
    HashChangeEvent, ProgressEvent, BeforeUnloadEvent, CompositionEvent, TextEvent, DragEvent, MessageEvent, MessageChannel, MessagePort, FileReader, ShadowRoot,
    StorageEvent, DeviceMotionEvent, DeviceOrientationEvent, EventTarget, MutationObserver, MutationRecord, Range, AbstractRange, StaticRange, Selection, TreeWalker,
    NodeIterator, NodeFilter, URL, URLSearchParams, TextEncoder, TextDecoder, AbortController, AbortSignal,
    XMLHttpRequest, IntersectionObserver, ResizeObserver, Window: function Window() { throw new TypeError('Illegal constructor'); },
    setTimeout: (f, ms, ...args) => setTimer(f, ms, args, false, true),
    setInterval: (f, ms, ...args) => setTimer(f, ms, args, true, true),
    clearTimeout: (i) => { timers.delete(i); },
    clearInterval: (i) => { timers.delete(i); },
    requestAnimationFrame: (f) => setTimer(() => f(now()), 16, [], false, true),
    cancelAnimationFrame: (i) => { timers.delete(i); },
    requestIdleCallback: (f) => setTimer(() => f({ didTimeout: false, timeRemaining: () => 50 }), 1, [], false, true),
    cancelIdleCallback: (i) => { timers.delete(i); },
    queueMicrotask: (f) => { Promise.resolve().then(f); },
    structuredClone: function structuredClone(x, options) { needArgs(arguments, 1); return cloneWithTransfer(x, options == null ? undefined : options.transfer, null).data; },
    reportError,
    atob, btoa,
    fetch, Headers, Request, Response, FormData, Blob, File, ReadableStream, ReadableStreamDefaultReader,
    ReadableStreamDefaultController,
    alert: (m) => print(1, '[alert] ' + (m === undefined ? '' : String(m))),
    confirm: (m) => { print(1, '[confirm] ' + String(m)); return false; },
    prompt: (m) => { print(1, '[prompt] ' + String(m)); return null; },
    print: () => {},
    open: () => null, close: () => {}, focus: () => {}, blur: () => {}, stop: () => {},
    scroll: () => {}, scrollTo: () => {}, scrollBy: () => {}, moveTo: () => {}, resizeTo: () => {},
    postMessage: function postMessage(...a) { windowPostMessage(this === undefined || this === null ? global : this, a); },
    getComputedStyle: (e) => e.style,
    matchMedia: (q) => ({ matches: /print/.test(q) ? false : /prefers-reduced-motion|max-width/.test(q), media: String(q), onchange: null,
      addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {}, dispatchEvent() { return true; } }),
    getSelection: () => selectionOf(id(document)),
  };
  for (const k in classes) win[k] = classes[k];
  for (const k of Object.keys(win)) {
    const d = Object.getOwnPropertyDescriptor(win, k);
    Object.defineProperty(global, k, { value: d.value, writable: true, configurable: true, enumerable: false });
  }
  const queueMicrotask = global.queueMicrotask;
  // The window is an event target too.
  state(global).listeners = [];
  for (const k of ['addEventListener', 'removeEventListener', 'dispatchEvent']) {
    const f = EventTarget.prototype[k];
    Object.defineProperty(global, k, { value: { [k](...a) { return f.apply(this === undefined || this === null ? global : this, a); } }[k], writable: true, configurable: true });
  }
  defineHandlers(global, HANDLERS);
  // The event being handled (window.event), replaceable by the page.
  Object.defineProperty(global, 'event', { get() { return currentEvent; }, set(v) { Object.defineProperty(global, 'event', { value: v, writable: true, configurable: true, enumerable: true }); }, configurable: true, enumerable: true });
  const frameList = () => descendants(0, 'iframe, frame').map((f) => (frameDocument(wrap(f)), state(wrap(f)).win));
  Object.defineProperty(global, 'frames', { get() { const l = frameList(); return Object.assign(l, { window: global }); }, configurable: true });
  Object.defineProperty(global, 'length', { get() { return frameList().length; }, configurable: true });
  for (let i = 0; i < 8; i++) Object.defineProperty(global, i, { get() { return frameList()[i]; }, configurable: true });
  // Elements with an id are window properties, as in every browser (named access). QuickJS has
  // no hook for unknown globals, so before each script, and when the page loads, each id in the
  // document that names nothing yet becomes a getter on the window. Ids added later are seen
  // from the next script on.
  const named = new Set();
  function defineNamed() {
    const list = doml(QUERY, 0, 1, 0, '[id]') || [];
    for (const n of list) {
      const name = doms(GET_ATTR, n, 0, 0, 'id');
      if (!name || named.has(name) || !/^[A-Za-z_$][\w$]*$/.test(name) || name in global) continue;
      named.add(name);
      Object.defineProperty(global, name, {
        get() { return document.getElementById(name); },
        set(v) { Object.defineProperty(global, name, { value: v, writable: true, configurable: true, enumerable: true }); },
        configurable: true,
      });
    }
  }

  // ---- Clicks, typing and forms -----------------------------------------------------------

  // What the pager shows for a form control, when the script has changed it.
  function reportControl(c) {
    const n = id(c);
    if (n < 0) return;
    if (c instanceof HTMLInputElement && (c.type === 'checkbox' || c.type === 'radio')) dom(CONTROL, n, c.checked ? 2 : 1, -1, '');
    else if (c instanceof HTMLSelectElement) { const o = c.options[c.selectedIndex]; dom(CONTROL, n, 0, -1, o ? o.text : ''); }
    else if (c instanceof HTMLInputElement && c.type === 'password') dom(CONTROL, n, 0, -1, '*'.repeat(c.value.length));
    else if (c instanceof HTMLInputElement || c instanceof HTMLTextAreaElement) dom(CONTROL, n, 0, -1, c.value);
  }
  const isSubmit = (e) => (e instanceof HTMLButtonElement && e.type === 'submit') || (e instanceof HTMLInputElement && (e.type === 'submit' || e.type === 'image'));
  // The pager's click: the event, then what the element does if no listener cancels it.
  // The browser's click: the mouse events, the focus, then what the element (or the nearest
  // with an activation behavior) does, unless a listener cancels it (`dispatch` does that).
  function activate(el) {
    if (!el || !(el instanceof Element) || el.disabled) return;
    userClick(el);
  }
  // Text the pager typed into a control: a new value, then input and change. For a select it
  // picks the option with that text or value, or that number (from 1).
  function typeInto(el, text) {
    if (!el || el.disabled || el.readOnly) return;
    focusTo(el);
    if (el instanceof HTMLSelectElement) {
      const os = Array.from(el.options);
      let i = os.findIndex((o) => o.text === text || o.value === text);
      if (i < 0) i = os.findIndex((o) => o.text.toLowerCase().startsWith(text.toLowerCase()));
      if (i < 0 && /^\d+$/.test(text)) i = +text - 1;
      if (i < 0 || i >= os.length) return;
      el.selectedIndex = i;
    } else if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
      el.value = text;
      dispatch(el, new InputEvent('input', { bubbles: true, data: text, inputType: 'insertText' }));
    } else return;
    dispatch(el, new Event('change', { bubbles: true }));
    // The pager's line ends in Enter, which submits a form that has one text field and no
    // submit button (implicit submission). With a button, the pager clicks it instead.
    if (el instanceof HTMLInputElement && el.form && !['checkbox', 'radio', 'button', 'submit', 'reset', 'file', 'hidden'].includes(el.type)) {
      const all = Array.from(el.form.elements);
      const fields = all.filter((c) => c instanceof HTMLInputElement && !['hidden', 'checkbox', 'radio', 'button', 'submit', 'reset', 'image', 'file'].includes(c.type));
      if (!all.some(isSubmit) && fields.length === 1) submitForm(el.form, null, true);
    }
  }
  // A graphical browser's typing, a key at a time: the control's new value and an input event
  // (a select's option picked by its text, and change), but no submission.
  function edit(el, text) {
    if (!el || el.disabled || el.readOnly) return;
    focusTo(el);
    if (el instanceof HTMLSelectElement) { typeInto(el, text); return; }
    if (!(el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement)) return;
    // A key at a time: keydown, keypress, beforeinput, the value, input, keyup.
    typeValue(el, text);
  }
  // Enter in a text field (§4.10.21.2, implicit submission): change, then the form's default
  // button is clicked, or, with none, a form with only this field is sent.
  function enter(el) {
    if (!el || el.disabled || !(el instanceof HTMLInputElement)) return;
    focusTo(el);
    // The Enter key: a listener that cancels its keydown keeps the form from being sent.
    let go = false;
    press(el, 'Enter', () => { go = true; });
    if (!go) return;
    dispatch(el, new Event('change', { bubbles: true }));
    const form = el.form;
    if (!form || ['checkbox', 'radio', 'button', 'submit', 'reset', 'file', 'hidden'].includes(el.type)) return;
    const all = Array.from(form.elements);
    const button = all.find(isSubmit);
    if (button) { if (!button.disabled) activate(button); return; }
    const fields = all.filter((c) => c instanceof HTMLInputElement && !['hidden', 'checkbox', 'radio', 'button', 'submit', 'reset', 'image', 'file'].includes(c.type));
    if (fields.length <= 1) submitForm(form, null, true);
  }
  // A form's entries (§4.10.21.4), as [name, value] pairs.
  function formEntries(form, submitter) {
    const list = [];
    for (const c of form.elements) {
      const name = c.getAttribute('name');
      if (!name || c.disabled || c.closest('datalist')) continue;
      if (c instanceof HTMLButtonElement || (c instanceof HTMLInputElement && ['submit', 'image', 'reset', 'button'].includes(c.type))) {
        if (c === submitter && isSubmit(c)) list.push([name, c.value]);
        continue;
      }
      if (c instanceof HTMLInputElement) {
        if ((c.type === 'checkbox' || c.type === 'radio') && !c.checked) continue;
        if (c.type === 'file') continue;
        list.push([name, c.value]);
      } else if (c instanceof HTMLSelectElement) {
        for (const o of c.options) if (o.selected || (!c.multiple && o.index === c.selectedIndex)) { list.push([name, o.value]); if (!c.multiple) break; }
      } else if (c instanceof HTMLTextAreaElement) list.push([name, c.value]);
    }
    return list;
  }
  function submitForm(form, submitter, events) {
    if (events && !dispatch(form, new SubmitEvent('submit', { bubbles: true, cancelable: true, submitter }))) return;
    const list = formEntries(form, submitter);
    const pick = (attr) => (submitter && submitter.hasAttribute('form' + attr) ? submitter.getAttribute('form' + attr) : form.getAttribute(attr));
    const action = resolveURL(pick('action') || pageURL, document.baseURI || pageURL);
    if (action === null) return;
    const method = (pick('method') || 'get').toLowerCase();
    if (method === 'dialog') return;
    const query = urlencode(list);
    if (method === 'post') navigateTo(action, 'POST', 'application/x-www-form-urlencoded', query);
    else navigateTo(action.replace(/[?#].*$/, '') + '?' + query);
  }

  // ---- The page's life --------------------------------------------------------------------

  global.__before_script = (i) => {
    defineNamed();
    running = true;
    const s = i >= 0 ? wrap(i) : null;
    currentScript = s && s.nodeType === 1 ? s : null;
    if (currentScript) state(currentScript).started = true;
  };
  global.__after_script = () => { currentScript = null; };
  global.__loaded = () => {
    currentScript = null;
    readyState = 'interactive';
    dispatch(document, new Event('readystatechange'));
    dispatch(document, new Event('DOMContentLoaded', { bubbles: true }));
    // An image the parser made with a load or error handler attribute loads now.
    for (const n of descendants(0, 'img[onload], img[onerror]')) touchImage(wrap(n));
    // A frame the parser made loads its document now; the rest fire load.
    for (const f of descendants(0, 'iframe, frame')) {
      const w = wrap(f);
      if (state(w).loading || (state(w).asked === undefined && loadFrame(f))) continue;
      dispatch(w, new Event('load'));
    }
    loadStarted = true;
    if (framesDelaying === 0) finishLoad();
  };
  function finishLoad() {
    if (loaded) return;
    loaded = true;
    readyState = 'complete';
    dispatch(document, new Event('readystatechange'));
    const body = document.body;
    // A body's onload content attribute is the window's load handler.
    if (body && body.hasAttribute('onload')) handlerFor(global, 'load');
    dispatch(global, new Event('load'));
  }
  // Binds the engine to its page. Everything above defines things and asks the browser nothing,
  // so the engine can be saved in that state once and started from it for every page.
  global.__bind = (url) => {
    delete global.__bind;
    t0 = Date.now();
    performance.timeOrigin = t0;
    setURL(url);
    entries[0].url = url;
    declarativeShadow(0);
    bindStorage();
    lockEval();
  };
  global.__timer = runTimer;
  global.__due = dueTime;
  global.__wake = (t) => { if (t > clock) clock = t; };
  // Handles the next event from the browser; returns whether there was one.
  global.__event = () => {
    const r = dom(EVENT);
    if (!(r > 0)) return false;
    const kind = r % 16, x = Math.floor(r / 16);
    const text = kind === 1 ? '' : doms(LAST);
    browserTask = true;
    try {
      if (kind === 1) activate(wrap(x));
      else if (kind === 2) typeInto(wrap(x), text);
      else if (kind === 3) respond(x, text);
      else if (kind === 4) edit(wrap(x), text);
      else if (kind === 5) enter(wrap(x));
    } catch (e) { reportError(e); }
    browserTask = false;
    return true;
  };

})(globalThis);
