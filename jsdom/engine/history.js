  // ---- Session history (HTML §7.4): the document's entries, pushState and replaceState, and
  // traversal with popstate and hashchange. build.sh puts this file into dom.js where
  // `@include history.js` is. The entries are the document's own: the browser's back button
  // knows only the pages it loaded.

  // StructuredSerialize and StructuredDeserialize, in one step: a deep copy that keeps cycles,
  // and refuses what can't be copied (functions, symbols, DOM nodes) with a DataCloneError.
  function cloneValue(v, seen = new Map()) {
    if (v === null || (typeof v !== 'object' && typeof v !== 'function' && typeof v !== 'symbol')) return v;
    if (typeof v === 'function' || typeof v === 'symbol') throw new DOMException(String(typeof v) + ' cannot be cloned', 'DataCloneError');
    if (seen.has(v)) return seen.get(v);
    const put = (c) => { seen.set(v, c); return c; };
    if (v instanceof Boolean || v instanceof Number || v instanceof String || v instanceof BigInt) return put(Object(v.valueOf()));
    if (v instanceof Date) return put(new Date(v.getTime()));
    if (v instanceof RegExp) return put(new RegExp(v.source, v.flags));
    if (v instanceof ArrayBuffer) return put(v.slice(0));
    if (ArrayBuffer.isView(v)) {
      const buffer = cloneValue(v.buffer, seen);
      return put(v instanceof DataView ? new DataView(buffer, v.byteOffset, v.byteLength) : new v.constructor(buffer, v.byteOffset, v.length));
    }
    if (v instanceof Blob) { const b = new Blob([v], { type: v.type }); return put(v instanceof File ? new File([b], v.name, { type: v.type, lastModified: v.lastModified }) : b); }
    if (v instanceof Error) {
      const names = ['Error', 'EvalError', 'RangeError', 'ReferenceError', 'SyntaxError', 'TypeError', 'URIError'];
      const C = global[names.includes(v.name) ? v.name : 'Error'];
      const e = put(new C(v.message));
      if (v.stack !== undefined) e.stack = String(v.stack);
      return e;
    }
    if (v instanceof Map) { const m = put(new Map()); for (const [k, x] of v) m.set(cloneValue(k, seen), cloneValue(x, seen)); return m; }
    if (v instanceof Set) { const s = put(new Set()); for (const x of v) s.add(cloneValue(x, seen)); return s; }
    if (v instanceof Node || v instanceof EventTarget || v instanceof Promise || v instanceof WeakMap || v instanceof WeakSet) {
      throw new DOMException((v.constructor && v.constructor.name) + ' cannot be cloned', 'DataCloneError');
    }
    const out = put(Array.isArray(v) ? new Array(v.length) : {});
    for (const k of Object.keys(v)) out[k] = cloneValue(v[k], seen);
    return out;
  }

  const entries = [{ url: pageURL, state: null }];
  let entryAt = 0;
  // A new entry after the current one, which drops those that were ahead.
  function pushEntry(url, data) {
    entries.splice(entryAt + 1);
    entries.push({ url, state: data });
    entryAt = entries.length - 1;
  }
  const sameOriginURL = (u) => {
    try { const a = new URL(u), b = new URL(pageURL); return a.origin === b.origin && a.username === b.username && a.password === b.password && (a.origin !== 'null' || a.protocol === b.protocol); } catch (e) { return false; }
  };
  // pushState's and replaceState's URL: resolved, and on this document's origin.
  function stateURL(url) {
    if (url === undefined || url === null) return pageURL;
    const u = resolveURL(String(url), document.baseURI || pageURL);
    if (u === null) throw new DOMException('Invalid URL ' + JSON.stringify(String(url)), 'SecurityError');
    if (!sameOriginURL(u)) throw new DOMException('A history entry must be on the document\'s origin', 'SecurityError');
    return u;
  }
  class History {
    constructor() { throw new TypeError('Illegal constructor'); }
    get length() { return entries.length; }
    get state() { return entries[entryAt].state; }
    get scrollRestoration() { return state(this).scroll || 'auto'; }
    set scrollRestoration(v) { if (v === 'auto' || v === 'manual') state(this).scroll = v; }
    pushState(data, unused, url) {
      if (arguments.length < 2) throw new TypeError('pushState needs a state and a title');
      const copy = cloneValue(data);
      const u = stateURL(url);
      pushEntry(u, copy);
      setURL(u);
    }
    replaceState(data, unused, url) {
      if (arguments.length < 2) throw new TypeError('replaceState needs a state and a title');
      const copy = cloneValue(data);
      const u = stateURL(url);
      entries[entryAt] = { url: u, state: copy };
      setURL(u);
    }
    // Traversal happens in a task: popstate, then hashchange if only the fragment changed.
    go(delta) {
      delta = Math.trunc(+delta) || 0;
      if (delta === 0) { location.reload(); return; }
      setTimer(() => {
        const to = entryAt + delta;
        if (to < 0 || to >= entries.length) return;
        const oldURL = pageURL;
        entryAt = to;
        const e = entries[to];
        setURL(e.url);
        dispatch(global, new PopStateEvent('popstate', { state: e.state }));
        const strip = (x) => x.replace(/#.*$/, '');
        if (strip(oldURL) === strip(e.url) && oldURL !== e.url) dispatch(global, new HashChangeEvent('hashchange', { oldURL, newURL: e.url }));
      }, 0, [], false);
    }
    back() { this.go(-1); }
    forward() { this.go(1); }
  }
  Object.defineProperty(History.prototype, Symbol.toStringTag, { value: 'History', configurable: true });
  const history = Object.create(History.prototype);
