  // Web Storage, put into dom.js by build.sh. localStorage is the browser's (STORAGE, on the page's
  // origin's area, kept between pages), or, with none, one in memory like sessionStorage.
  const STORAGE_QUOTA = 5000000;
  function memoryBackend() {
    const m = new Map();
    let used = 0;
    return {
      length: () => m.size,
      key: (i) => (i < m.size ? [...m.keys()][i] : null),
      get: (k) => (m.has(k) ? m.get(k) : null),
      set(k, v) {
        const now = used - (m.has(k) ? k.length + m.get(k).length : 0) + k.length + v.length;
        if (now > STORAGE_QUOTA) return false;
        used = now; m.set(k, v); return true;
      },
      remove(k) { if (m.has(k)) { used -= k.length + m.get(k).length; m.delete(k); } },
      clear() { m.clear(); used = 0; },
    };
  }
  const hostBackend = {
    length: () => dom(STORAGE, 0, 0, 0, ''),
    key: (i) => doms(STORAGE, 0, 1, i, ''),
    get: (k) => doms(STORAGE, 0, 2, 0, k),
    set: (k, v) => dom(STORAGE, 0, 3, utf8Encode(k).length, k + v) === 0,
    remove(k) { dom(STORAGE, 0, 4, 0, k); },
    clear() { dom(STORAGE, 0, 5, 0, ''); },
  };
  class Storage {
    constructor() { throw new TypeError('Illegal constructor'); }
    get length() { return state(this).b.length(); }
    key(i) { if (arguments.length < 1) throw new TypeError('key needs an index'); i = i >>> 0; return state(this).b.key(i); }
    getItem(k) { if (arguments.length < 1) throw new TypeError('getItem needs a key'); return state(this).b.get(String(k)); }
    setItem(k, v) {
      if (arguments.length < 2) throw new TypeError('setItem needs a key and a value');
      if (!state(this).b.set(String(k), String(v))) overQuota();
    }
    removeItem(k) { if (arguments.length < 1) throw new TypeError('removeItem needs a key'); state(this).b.remove(String(k)); }
    clear() { state(this).b.clear(); }
  }
  Object.defineProperty(Storage.prototype, Symbol.toStringTag, { value: 'Storage', configurable: true });
  const overQuota = () => { throw new QuotaExceededError('The quota has been exceeded.'); };
  // A Storage object whose items are also its properties, by WebIDL's rules for named properties
  // without [LegacyOverrideBuiltIns]: setting a string-named property sets the item, but an item
  // is visible as a property only when neither the object nor its prototypes have one so named.
  function makeStorage(b) {
    const o = Object.create(Storage.prototype);
    state(o).b = b;
    const visible = (t, k) => typeof k === 'string' && !Reflect.has(t, k) && b.get(k) !== null;
    const p = new Proxy(o, {
      get(t, k, r) { return visible(t, k) ? b.get(k) : Reflect.get(t, k, r); },
      set(t, k, v) { if (typeof k === 'string') { if (!b.set(k, String(v))) overQuota(); return true; } return Reflect.set(t, k, v); },
      has(t, k) { return Reflect.has(t, k) || visible(t, k); },
      deleteProperty(t, k) {
        if (visible(t, k)) { b.remove(k); return true; }
        return Reflect.deleteProperty(t, k);
      },
      ownKeys(t) {
        const n = b.length(), ks = [];
        for (let i = 0; i < n; i++) { const k = b.key(i); if (k !== null && !Reflect.has(t, k)) ks.push(k); }
        return ks.concat(Reflect.ownKeys(t));
      },
      getOwnPropertyDescriptor(t, k) {
        if (visible(t, k)) return { value: b.get(k), writable: true, enumerable: true, configurable: true };
        return Reflect.getOwnPropertyDescriptor(t, k);
      },
      defineProperty(t, k, d) {
        if (typeof k === 'string' && !Reflect.has(t, k)) {
          if (!('value' in d)) return false;
          if (!b.set(k, String(d.value))) overQuota();
          return true;
        }
        return Reflect.defineProperty(t, k, d);
      },
    });
    state(p).b = b;
    return p;
  }
  // The browser keeps the page's local storage if it has one for the page's origin; which is
  // known only when the engine binds to the page.
  let localBackend = memoryBackend();
  const localStorage = makeStorage({
    length: () => localBackend.length(),
    key: (i) => localBackend.key(i),
    get: (k) => localBackend.get(k),
    set: (k, v) => localBackend.set(k, v),
    remove(k) { localBackend.remove(k); },
    clear() { localBackend.clear(); },
  });
  function bindStorage() { localBackend = dom(STORAGE, 0, 0, 0, '') >= 0 ? hostBackend : memoryBackend(); }
  const sessionStorage = makeStorage(memoryBackend());
