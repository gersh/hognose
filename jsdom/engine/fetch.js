  // ---- The Fetch Standard's objects: Headers, Request, Response, their bodies, Blob, and a
  // small ReadableStream. build.sh puts this file into dom.js where `@include fetch.js` is, so
  // it shares dom.js's scope (state, dispatch, request, resolveURL …).

  // UTF-8 (the Encoding Standard's encoder and decoder, with replacement characters).
  function utf8Encode(s) {
    s = String(s);
    const out = [];
    for (let i = 0; i < s.length; i++) {
      let c = s.charCodeAt(i);
      if (c >= 0xd800 && c <= 0xdbff && i + 1 < s.length) {
        const d = s.charCodeAt(i + 1);
        if (d >= 0xdc00 && d <= 0xdfff) { c = 0x10000 + ((c - 0xd800) << 10) + (d - 0xdc00); i++; }
      }
      if (c >= 0xd800 && c <= 0xdfff) c = 0xfffd;
      if (c < 0x80) out.push(c);
      else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 63));
      else if (c < 0x10000) out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
      else out.push(0xf0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    }
    return new Uint8Array(out);
  }
  function utf8Decode(a, keepBOM) {
    let s = '', i = 0;
    if (!keepBOM && a.length >= 3 && a[0] === 0xef && a[1] === 0xbb && a[2] === 0xbf) i = 3;
    const parts = [];
    while (i < a.length) {
      const b = a[i];
      let need = 0, cp = 0, lo = 0x80, hi = 0xbf;
      if (b < 0x80) { s += String.fromCharCode(b); i++; if (s.length > 4096) { parts.push(s); s = ''; } continue; }
      if (b >= 0xc2 && b <= 0xdf) { need = 1; cp = b & 0x1f; }
      else if (b >= 0xe0 && b <= 0xef) { need = 2; cp = b & 0xf; if (b === 0xe0) lo = 0xa0; if (b === 0xed) hi = 0x9f; }
      else if (b >= 0xf0 && b <= 0xf4) { need = 3; cp = b & 7; if (b === 0xf0) lo = 0x90; if (b === 0xf4) hi = 0x8f; }
      else { s += '\uFFFD'; i++; continue; }
      let j = 1;
      for (; j <= need; j++) {
        const c = a[i + j];
        if (c === undefined || c < lo || c > hi) break;
        lo = 0x80; hi = 0xbf;
        cp = (cp << 6) | (c & 63);
      }
      if (j <= need) { s += '\uFFFD'; i += j; continue; }
      s += String.fromCodePoint(cp);
      i += need + 1;
    }
    parts.push(s);
    return parts.join('');
  }
  const bytesOf = (x) => (x instanceof ArrayBuffer ? new Uint8Array(x.slice(0))
    : new Uint8Array(x.buffer.slice(x.byteOffset, x.byteOffset + x.byteLength)));
  const isBufferSource = (x) => x instanceof ArrayBuffer || ArrayBuffer.isView(x);
  function concatBytes(chunks) {
    let n = 0;
    for (const c of chunks) n += c.length;
    const out = new Uint8Array(n);
    let at = 0;
    for (const c of chunks) { out.set(c, at); at += c.length; }
    return out;
  }
  // WebIDL's ByteString: a string with no code unit above 0xFF.
  function byteString(v) {
    const s = String(v);
    for (let i = 0; i < s.length; i++) if (s.charCodeAt(i) > 255) throw new TypeError('Not a ByteString: ' + JSON.stringify(s));
    return s;
  }
  const IteratorPrototype = Object.getPrototypeOf(Object.getPrototypeOf([][Symbol.iterator]()));
  // A WebIDL pair iterator over `pairs()` (read again at each step), with `kind` keys, values
  // or entries.
  function pairIterator(tag, pairs, kind) {
    let i = 0;
    const it = Object.create(iteratorProtos[tag] || (iteratorProtos[tag] = Object.create(IteratorPrototype, {
      next: { value() { return state(this).step(); }, writable: true, configurable: true, enumerable: true },
      [Symbol.toStringTag]: { value: tag + ' Iterator', configurable: true },
    })));
    state(it).step = () => {
      const ps = pairs();
      if (i >= ps.length) return { value: undefined, done: true };
      const p = ps[i++];
      return { value: kind === 'key' ? p[0] : kind === 'value' ? p[1] : [p[0], p[1]], done: false };
    };
    return it;
  }
  const iteratorProtos = {};

  // ---- Headers ----
  const TOKEN = /^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$/;
  const trimHTTP = (s) => s.replace(/^[\t\n\r ]+|[\t\n\r ]+$/g, '');
  const FORBIDDEN_REQUEST = new Set(['accept-charset', 'accept-encoding', 'access-control-request-headers',
    'access-control-request-method', 'connection', 'content-length', 'cookie', 'cookie2', 'date', 'dnt', 'expect',
    'host', 'keep-alive', 'origin', 'referer', 'set-cookie', 'te', 'trailer', 'transfer-encoding', 'upgrade', 'via']);
  const FORBIDDEN_METHODS = ['CONNECT', 'TRACE', 'TRACK'];
  function forbiddenRequestHeader(name, value) {
    const n = name.toLowerCase();
    if (FORBIDDEN_REQUEST.has(n) || n.startsWith('proxy-') || n.startsWith('sec-')) return true;
    if (n === 'x-http-method' || n === 'x-http-method-override' || n === 'x-method-override') {
      return value.split(',').map(trimHTTP).some((m) => FORBIDDEN_METHODS.includes(m.toUpperCase()));
    }
    return false;
  }
  const forbiddenResponseHeader = (name) => ['set-cookie', 'set-cookie2'].includes(name.toLowerCase());
  const SAFE_TYPES = ['application/x-www-form-urlencoded', 'multipart/form-data', 'text/plain'];
  const unsafeByte = (c) => (c < 0x20 && c !== 9) || c === 0x7f || '"():<>?@[\\]{}'.includes(String.fromCharCode(c));
  // A CORS-safelisted request header (Fetch §2.2.2).
  function safelisted(name, value) {
    if (value.length > 128) return false;
    switch (name.toLowerCase()) {
      case 'accept':
        for (let i = 0; i < value.length; i++) if (unsafeByte(value.charCodeAt(i))) return false;
        return true;
      case 'accept-language': case 'content-language':
        return /^[0-9A-Za-z *,\-.;=]*$/.test(value);
      case 'content-type': {
        for (let i = 0; i < value.length; i++) if (unsafeByte(value.charCodeAt(i))) return false;
        const m = mimeEssence(value);
        return m !== null && SAFE_TYPES.includes(m);
      }
      case 'range':
        return /^bytes=\d*-\d*$/.test(value) && value !== 'bytes=-' && (() => {
          const [a, b] = value.slice(6).split('-');
          return a !== '' && (b === '' || +a <= +b);
        })();
      default: return false;
    }
  }
  const NO_CORS_NAMES = ['accept', 'accept-language', 'content-language', 'content-type'];
  // A MIME type's essence ("type/subtype", lowercased), or null if it doesn't parse.
  function mimeEssence(s) {
    const m = /^[\t\n\r ]*([^/;]+)\/([^;]*?)[\t\n\r ]*(;|$)/.exec(s);
    if (!m || !TOKEN.test(m[1]) || !TOKEN.test(m[2])) return null;
    return (m[1] + '/' + m[2]).toLowerCase();
  }
  // A MIME type with its type, subtype and parameter names lowercased, and its values kept.
  const mimeLower = (s) => (mimeEssence(s) === null ? '' : s.replace(/^[^;]*/, (e) => e.trim().toLowerCase()).replace(/;\s*([^=;]+)=/g, (m, n) => ';' + n.toLowerCase() + '='));
  function checkHeader(name, value) {
    name = byteString(name);
    if (!TOKEN.test(name)) throw new TypeError('Invalid header name: ' + JSON.stringify(name));
    if (value === undefined) return [name];
    value = trimHTTP(byteString(value));
    if (/[\0\r\n]/.test(value)) throw new TypeError('Invalid header value');
    return [name, value];
  }
  class Headers {
    constructor(init) {
      const s = state(this);
      s.list = []; s.guard = 'none';
      if (init !== undefined) fillHeaders(this, init);
    }
    append(name, value) {
      [name, value] = checkHeader(name, value === undefined ? 'undefined' : value);
      appendHeader(this, name, value);
    }
    delete(name) {
      [name] = checkHeader(name);
      const s = state(this);
      if (s.guard === 'immutable') throw new TypeError('Headers are immutable');
      if (s.guard === 'request' && forbiddenRequestHeader(name, '')) return;
      const n = name.toLowerCase();
      if (s.guard === 'request-no-cors' && !NO_CORS_NAMES.includes(n) && n !== 'range') return;
      if (s.guard === 'response' && forbiddenResponseHeader(name)) return;
      if (!s.list.some((h) => h[0] === n)) return;
      s.list = s.list.filter((h) => h[0] !== n);
      if (s.guard === 'request-no-cors') removePrivileged(this);
    }
    get(name) {
      [name] = checkHeader(name);
      const n = name.toLowerCase();
      const vs = state(this).list.filter((h) => h[0] === n).map((h) => h[1]);
      return vs.length ? vs.join(', ') : null;
    }
    getSetCookie() { return state(this).list.filter((h) => h[0] === 'set-cookie').map((h) => h[1]); }
    has(name) { [name] = checkHeader(name); const n = name.toLowerCase(); return state(this).list.some((h) => h[0] === n); }
    set(name, value) {
      [name, value] = checkHeader(name, value === undefined ? 'undefined' : value);
      const s = state(this);
      if (s.guard === 'immutable') throw new TypeError('Headers are immutable');
      if (s.guard === 'request' && forbiddenRequestHeader(name, value)) return;
      if (s.guard === 'request-no-cors' && !safelisted(name, value)) return;
      if (s.guard === 'response' && forbiddenResponseHeader(name)) return;
      const n = name.toLowerCase();
      const i = s.list.findIndex((h) => h[0] === n);
      if (i < 0) s.list.push([n, value]);
      else { s.list[i] = [n, value]; s.list = s.list.filter((h, j) => j <= i || h[0] !== n); }
      if (s.guard === 'request-no-cors') removePrivileged(this);
    }
    forEach(f, self) {
      if (typeof f !== 'function') throw new TypeError('forEach needs a function');
      for (let i = 0, ps = sortCombine(this); i < ps.length; i++, ps = sortCombine(this)) f.call(self, ps[i][1], ps[i][0], this);
    }
    keys() { return pairIterator('Headers', () => sortCombine(this), 'key'); }
    values() { return pairIterator('Headers', () => sortCombine(this), 'value'); }
    entries() { return pairIterator('Headers', () => sortCombine(this), 'entry'); }
  }
  Headers.prototype[Symbol.iterator] = Headers.prototype.entries;
  Object.defineProperty(Headers.prototype, Symbol.toStringTag, { value: 'Headers', configurable: true });
  function appendHeader(h, name, value) {
    const s = state(h);
    if (s.guard === 'immutable') throw new TypeError('Headers are immutable');
    if (s.guard === 'request' && forbiddenRequestHeader(name, value)) return;
    const n = name.toLowerCase();
    if (s.guard === 'request-no-cors') {
      const old = s.list.filter((x) => x[0] === n).map((x) => x[1]);
      const combined = old.length ? old.join(', ') + ', ' + value : value;
      if (!safelisted(name, combined)) return;
    }
    if (s.guard === 'response' && forbiddenResponseHeader(name)) return;
    s.list.push([n, value]);
    if (s.guard === 'request-no-cors') removePrivileged(h);
  }
  function removePrivileged(h) { const s = state(h); s.list = s.list.filter((x) => x[0] !== 'range'); }
  function fillHeaders(h, init) {
    if (init === null || (typeof init !== 'object' && typeof init !== 'function')) throw new TypeError('Headers init must be an object');
    const it = init[Symbol.iterator];
    if (it !== undefined && it !== null) {
      if (typeof it !== 'function') throw new TypeError('Headers init is not iterable');
      for (const pair of init) {
        if (pair === null || typeof pair !== 'object' && typeof pair !== 'function') throw new TypeError('Each header must be a pair');
        const p = Array.from(pair);
        if (p.length !== 2) throw new TypeError('Each header must be a name and a value');
        const [n, v] = checkHeader(p[0], p[1]);
        appendHeader(h, n, v);
      }
      return;
    }
    for (const k of Reflect.ownKeys(init)) {
      const d = Reflect.getOwnPropertyDescriptor(init, k);
      if (!d || !d.enumerable) continue;
      if (typeof k === 'symbol') throw new TypeError('Header names are strings');
      const [n, v] = checkHeader(k, init[k]);
      appendHeader(h, n, v);
    }
  }
  // The list sorted by name, with one entry a name but for each Set-Cookie (Fetch's "sort and
  // combine").
  function sortCombine(h) {
    const list = state(h).list;
    const names = [...new Set(list.map((x) => x[0]))].sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
    const out = [];
    for (const n of names) {
      if (n === 'set-cookie') { for (const x of list) if (x[0] === n) out.push([n, x[1]]); }
      else out.push([n, list.filter((x) => x[0] === n).map((x) => x[1]).join(', ')]);
    }
    return out;
  }
  function headersWith(guard, list) {
    const h = new Headers();
    state(h).list = list.map((x) => [x[0], x[1]]);
    state(h).guard = guard;
    return h;
  }

  // ---- ReadableStream (the default kind, with a default reader) ----
  class ReadableStream {
    constructor(source, strategy) {
      if (source === null) throw new TypeError('The source must be an object');
      source = source === undefined ? {} : source;
      const s = state(this);
      Object.assign(s, { state: 'readable', queue: [], reads: [], reader: null, disturbed: false, source, pulling: false,
        again: false, started: false, hwm: strategy && strategy.highWaterMark !== undefined ? +strategy.highWaterMark : 1 });
      const stream = this;
      const controller = Object.create(ReadableStreamDefaultController.prototype);
      state(controller).stream = stream;
      s.controller = controller;
      let started;
      try { started = typeof source.start === 'function' ? source.start.call(source, controller) : undefined; } catch (e) { streamError(this, e); throw e; }
      Promise.resolve(started).then(() => { s.started = true; pullIfNeeded(stream); }, (e) => streamError(stream, e));
    }
    get locked() { return state(this).reader !== null; }
    getReader(options) {
      if (options && options.mode !== undefined && String(options.mode) !== 'byob') throw new TypeError('Unknown reader mode');
      if (options && options.mode === 'byob') throw new TypeError('BYOB readers are not supported');
      return new ReadableStreamDefaultReader(this);
    }
    cancel(reason) {
      if (this.locked) return Promise.reject(new TypeError('The stream is locked'));
      return streamCancel(this, reason);
    }
    tee() {
      if (this.locked) throw new TypeError('The stream is locked');
      const reader = this.getReader();
      const branches = [];
      let reading = false;
      const pull = () => {
        if (reading) return Promise.resolve();
        reading = true;
        return reader.read().then(({ value, done }) => {
          reading = false;
          for (const b of branches) {
            const c = state(b).controller;
            if (state(b).state !== 'readable') continue;
            if (done) c.close(); else c.enqueue(value);
          }
        }, (e) => { for (const b of branches) streamError(b, e); });
      };
      for (let i = 0; i < 2; i++) branches.push(new ReadableStream({ pull }));
      return branches;
    }
    [Symbol.asyncIterator]() {
      const reader = this.getReader();
      return {
        next: () => reader.read().then((r) => { if (r.done) reader.releaseLock(); return r; }),
        return: (v) => { reader.cancel(v); reader.releaseLock(); return Promise.resolve({ value: v, done: true }); },
        [Symbol.asyncIterator]() { return this; },
      };
    }
    pipeTo(dest) {
      const reader = this.getReader();
      const writer = dest.getWriter ? dest.getWriter() : dest;
      const step = () => reader.read().then(({ value, done }) => (done ? writer.close && writer.close() : Promise.resolve(writer.write(value)).then(step)));
      return step();
    }
    static from(it) {
      const iter = it[Symbol.asyncIterator] ? it[Symbol.asyncIterator]() : it[Symbol.iterator]();
      return new ReadableStream({
        pull(c) { return Promise.resolve(iter.next()).then((r) => (r.done ? c.close() : c.enqueue(r.value))); },
      });
    }
  }
  class ReadableStreamDefaultController {
    constructor() { throw new TypeError('Illegal constructor'); }
    get desiredSize() {
      const s = state(state(this).stream);
      if (s.state === 'errored') return null;
      if (s.state === 'closed' || s.closing) return 0;
      return s.hwm - s.queue.length;
    }
    enqueue(chunk) {
      const st = state(this).stream, s = state(st);
      if (s.state !== 'readable' || s.closing) throw new TypeError('The stream is not readable');
      if (s.reads.length) s.reads.shift().resolve({ value: chunk, done: false });
      else s.queue.push(chunk);
      pullIfNeeded(st);
    }
    close() {
      const st = state(this).stream, s = state(st);
      if (s.state !== 'readable' || s.closing) throw new TypeError('The stream is not readable');
      s.closing = true;
      if (!s.queue.length) streamClose(st);
    }
    error(e) { const st = state(this).stream; if (state(st).state === 'readable') streamError(st, e); }
  }
  function pullIfNeeded(st) {
    const s = state(st);
    if (!s.started || s.state !== 'readable' || s.closing || typeof s.source.pull !== 'function') return;
    if (!(s.reads.length || s.hwm - s.queue.length > 0)) return;
    if (s.pulling) { s.again = true; return; }
    s.pulling = true;
    let r;
    try { r = s.source.pull.call(s.source, s.controller); } catch (e) { streamError(st, e); return; }
    Promise.resolve(r).then(() => {
      s.pulling = false;
      if (s.again) { s.again = false; pullIfNeeded(st); }
    }, (e) => streamError(st, e));
  }
  function streamClose(st) {
    const s = state(st);
    s.state = 'closed';
    for (const r of s.reads) r.resolve({ value: undefined, done: true });
    s.reads = [];
    if (s.reader) state(s.reader).closedResolve();
  }
  function streamError(st, e) {
    const s = state(st);
    if (s.state !== 'readable') return;
    s.state = 'errored'; s.error = e; s.queue = [];
    for (const r of s.reads) r.reject(e);
    s.reads = [];
    if (s.reader) state(s.reader).closedReject(e);
  }
  function streamCancel(st, reason) {
    const s = state(st);
    s.disturbed = true;
    if (s.state === 'closed') return Promise.resolve();
    if (s.state === 'errored') return Promise.reject(s.error);
    s.queue = [];
    streamClose(st);
    let r;
    try { r = typeof s.source.cancel === 'function' ? s.source.cancel.call(s.source, reason) : undefined; } catch (e) { return Promise.reject(e); }
    return Promise.resolve(r).then(() => undefined);
  }
  class ReadableStreamDefaultReader {
    constructor(stream) {
      if (!(stream instanceof ReadableStream)) throw new TypeError('Not a ReadableStream');
      if (stream.locked) throw new TypeError('The stream is locked');
      const s = state(this), ss = state(stream);
      s.stream = stream;
      ss.reader = this;
      s.closed = new Promise((res, rej) => { s.closedResolve = res; s.closedReject = rej; });
      s.closed.catch(() => {});
      if (ss.state === 'closed') s.closedResolve();
      else if (ss.state === 'errored') s.closedReject(ss.error);
    }
    get closed() { return state(this).closed; }
    read() {
      const st = state(this).stream;
      if (!st) return Promise.reject(new TypeError('The reader is released'));
      const s = state(st);
      s.disturbed = true;
      if (s.queue.length) {
        const value = s.queue.shift();
        if (s.closing && !s.queue.length) streamClose(st);
        else pullIfNeeded(st);
        return Promise.resolve({ value, done: false });
      }
      if (s.state === 'closed') return Promise.resolve({ value: undefined, done: true });
      if (s.state === 'errored') return Promise.reject(s.error);
      return new Promise((resolve, reject) => { s.reads.push({ resolve, reject }); pullIfNeeded(st); });
    }
    releaseLock() {
      const s = state(this);
      if (!s.stream) return;
      const ss = state(s.stream);
      const e = new TypeError('The reader was released');
      for (const r of ss.reads) r.reject(e);
      ss.reads = [];
      if (ss.state === 'readable') s.closedReject(e);
      else { s.closed = Promise.reject(e); s.closed.catch(() => {}); }
      ss.reader = null; s.stream = null;
    }
    cancel(reason) {
      const st = state(this).stream;
      if (!st) return Promise.reject(new TypeError('The reader is released'));
      return streamCancel(st, reason);
    }
  }
  const bytesStream = (bytes) => new ReadableStream({ start(c) { if (bytes.length) c.enqueue(bytes); c.close(); } });
  // Every chunk of a stream, as one array of bytes.
  function readAllBytes(stream) {
    const reader = stream.getReader();
    const chunks = [];
    const step = () => reader.read().then(({ value, done }) => {
      if (done) return concatBytes(chunks);
      if (!(value instanceof Uint8Array)) throw new TypeError('A body chunk is not a Uint8Array');
      chunks.push(value);
      return step();
    });
    return step();
  }

  // ---- Blob and File ----
  class Blob {
    constructor(parts, options) {
      const chunks = [];
      if (parts !== undefined) {
        if (parts === null || typeof parts !== 'object' || typeof parts[Symbol.iterator] !== 'function') throw new TypeError('Blob parts must be a sequence');
        for (const p of parts) {
          if (p instanceof Blob) chunks.push(state(p).bytes);
          else if (isBufferSource(p)) chunks.push(bytesOf(p));
          else chunks.push(utf8Encode(p));
        }
      }
      let type = options && options.type !== undefined ? String(options.type) : '';
      if (/[^\x20-\x7e]/.test(type)) type = '';
      state(this).bytes = concatBytes(chunks);
      state(this).type = type.toLowerCase();
    }
    get size() { return state(this).bytes.length; }
    get type() { return state(this).type; }
    slice(start, end, type) {
      const n = this.size;
      const at = (x, d) => { if (x === undefined) return d; x = Math.trunc(+x) || 0; return x < 0 ? Math.max(n + x, 0) : Math.min(x, n); };
      const a = at(start, 0), b = at(end, n);
      const out = new Blob([], { type: type === undefined ? '' : type });
      state(out).bytes = state(this).bytes.slice(a, Math.max(a, b));
      return out;
    }
    text() { return Promise.resolve(utf8Decode(state(this).bytes)); }
    arrayBuffer() { return Promise.resolve(state(this).bytes.slice().buffer); }
    bytes() { return Promise.resolve(state(this).bytes.slice()); }
    stream() { return bytesStream(state(this).bytes.slice()); }
  }
  Object.defineProperty(Blob.prototype, Symbol.toStringTag, { value: 'Blob', configurable: true });
  class File extends Blob {
    constructor(parts, name, options) {
      if (arguments.length < 2) throw new TypeError('File needs parts and a name');
      super(parts, options);
      state(this).name = String(name);
      state(this).modified = options && options.lastModified !== undefined ? +options.lastModified : Date.now();
    }
    get name() { return state(this).name; }
    get lastModified() { return state(this).modified; }
  }
  Object.defineProperty(File.prototype, Symbol.toStringTag, { value: 'File', configurable: true });

  // ---- FormData ----
  class FormData {
    constructor(form) {
      if (form !== undefined && !(form instanceof HTMLFormElement)) throw new TypeError('FormData takes a form');
      state(this).list = form ? formEntries(form, null) : [];
    }
    append(k, v, name) { state(this).list.push(formEntry(k, v, name)); }
    set(k, v, name) {
      const e = formEntry(k, v, name), l = state(this).list;
      const i = l.findIndex((x) => x[0] === e[0]);
      state(this).list = i < 0 ? l.concat([e]) : l.slice(0, i).concat([e], l.slice(i + 1).filter((x) => x[0] !== e[0]));
    }
    get(k) { const e = state(this).list.find((x) => x[0] === String(k)); return e ? e[1] : null; }
    getAll(k) { return state(this).list.filter((x) => x[0] === String(k)).map((x) => x[1]); }
    has(k) { return state(this).list.some((x) => x[0] === String(k)); }
    delete(k) { state(this).list = state(this).list.filter((x) => x[0] !== String(k)); }
    forEach(f, self) { for (const [k, v] of state(this).list.slice()) f.call(self, v, k, this); }
    keys() { return pairIterator('FormData', () => state(this).list, 'key'); }
    values() { return pairIterator('FormData', () => state(this).list, 'value'); }
    entries() { return pairIterator('FormData', () => state(this).list, 'entry'); }
  }
  FormData.prototype[Symbol.iterator] = FormData.prototype.entries;
  function formEntry(k, v, name) {
    k = String(k);
    if (v instanceof Blob) {
      if (!(v instanceof File) || name !== undefined) v = new File([v], name !== undefined ? String(name) : v instanceof File ? v.name : 'blob', { type: v.type });
      return [k, v];
    }
    return [k, String(v)];
  }
  const urlencode = (list) => list.map(([k, v]) => encodeForm(k) + '=' + encodeForm(typeof v === 'string' ? v : v.name)).join('&');
  const encodeForm = (s) => encodeURIComponent(String(s).replace(/\r?\n|\r/g, '\r\n')).replace(/%20/g, '+').replace(/[!'()~]/g, (c) => '%' + c.charCodeAt(0).toString(16).toUpperCase());
  function multipart(list, boundary) {
    const chunks = [];
    const esc = (s) => s.replace(/\r\n|\r|\n/g, '\r\n').replace(/\n/g, '%0A').replace(/\r/g, '%0D').replace(/"/g, '%22');
    for (const [k, v] of list) {
      let head = '--' + boundary + '\r\nContent-Disposition: form-data; name="' + esc(k) + '"';
      if (typeof v === 'string') { chunks.push(utf8Encode(head + '\r\n\r\n' + v.replace(/\r\n|\r|\n/g, '\r\n') + '\r\n')); continue; }
      head += '; filename="' + esc(v.name) + '"\r\nContent-Type: ' + (v.type || 'application/octet-stream') + '\r\n\r\n';
      chunks.push(utf8Encode(head), state(v).bytes, utf8Encode('\r\n'));
    }
    chunks.push(utf8Encode('--' + boundary + '--\r\n'));
    return concatBytes(chunks);
  }
  // A body's FormData, from a multipart or urlencoded body.
  function parseFormData(bytes, type) {
    const fd = new FormData();
    const essence = mimeEssence(type || '');
    if (essence === 'application/x-www-form-urlencoded') {
      for (const [k, v] of new URLSearchParams(utf8Decode(bytes))) fd.append(k, v);
      return fd;
    }
    if (essence !== 'multipart/form-data') throw new TypeError('The body is not form data');
    const m = /;\s*boundary=("?)([^";]+)\1/i.exec(type);
    if (!m) throw new TypeError('A multipart body needs a boundary');
    const text = Array.from(bytes, (b) => String.fromCharCode(b)).join('');
    const parts = text.split('--' + m[2]);
    if (parts.length < 2 || !/^--/.test(parts[parts.length - 1])) throw new TypeError('A multipart body is cut off');
    for (const part of parts.slice(1, -1)) {
      const body = part.replace(/^\r\n/, '');
      const end = body.indexOf('\r\n\r\n');
      if (end < 0) throw new TypeError('A multipart part has no headers');
      const head = body.slice(0, end), value = body.slice(end + 4).replace(/\r\n$/, '');
      const name = /name="([^"]*)"/i.exec(head), file = /filename="([^"]*)"/i.exec(head), ct = /content-type:\s*([^\r\n]*)/i.exec(head);
      if (!name) throw new TypeError('A multipart part has no name');
      const raw = Uint8Array.from(value, (c) => c.charCodeAt(0));
      if (file) fd.append(utf8Decode(Uint8Array.from(name[1], (c) => c.charCodeAt(0))), new File([raw], utf8Decode(Uint8Array.from(file[1], (c) => c.charCodeAt(0))), { type: ct ? ct[1] : '' }));
      else fd.append(utf8Decode(Uint8Array.from(name[1], (c) => c.charCodeAt(0))), utf8Decode(raw));
    }
    return fd;
  }

  // ---- Bodies (the Body mixin, for Request and Response) ----
  // A body to send: its bytes (or a stream) and the Content-Type it brings (Fetch's "extract").
  function extractBody(body) {
    if (body instanceof ReadableStream) {
      if (body.locked || state(body).disturbed) throw new TypeError('The stream is locked or read');
      return { stream: body, bytes: null, type: null };
    }
    if (body instanceof Blob) return { bytes: state(body).bytes.slice(), type: body.type || null };
    if (isBufferSource(body)) return { bytes: bytesOf(body), type: null };
    if (body instanceof URLSearchParams) return { bytes: utf8Encode(body.toString()), type: 'application/x-www-form-urlencoded;charset=UTF-8' };
    if (body instanceof FormData) {
      const boundary = '----hognoseFormBoundary' + Math.random().toString(36).slice(2, 14);
      return { bytes: multipart(state(body).list, boundary), type: 'multipart/form-data; boundary=' + boundary };
    }
    return { bytes: utf8Encode(String(body)), type: 'text/plain;charset=UTF-8' };
  }
  // XMLHttpRequest's: the body as text for the host, and its type.
  function bodyOf(body) {
    if (body === undefined || body === null) return ['', ''];
    const b = extractBody(body);
    return [b.bytes ? utf8Decode(b.bytes, true) : '', b.type || ''];
  }
  const bodyStream = (s) => {
    if (s.body === null) return null;
    if (!s.body.stream) s.body.stream = bytesStream(s.body.bytes);
    return s.body.stream;
  };
  const bodyUsed = (s) => s.body !== null && !!s.body.stream && state(s.body.stream).disturbed;
  function consume(obj) {
    const s = state(obj);
    if (s.body === null) return Promise.resolve(new Uint8Array(0));
    const st = bodyStream(s);
    if (st.locked || state(st).disturbed) return Promise.reject(new TypeError('The body was already read'));
    return readAllBytes(st);
  }
  const contentType = (obj) => state(obj).headers.get('content-type');
  const BodyMixin = {
    get body() { return bodyStream(state(this)); },
    get bodyUsed() { return bodyUsed(state(this)); },
    arrayBuffer() { return consume(this).then((b) => b.buffer); },
    bytes() { return consume(this); },
    blob() { return consume(this).then((b) => { const x = new Blob([]); state(x).bytes = b; state(x).type = mimeLower(contentType(this) || ''); return x; }); },
    text() { return consume(this).then((b) => utf8Decode(b)); },
    json() { return consume(this).then((b) => JSON.parse(utf8Decode(b))); },
    formData() { return consume(this).then((b) => parseFormData(b, contentType(this))); },
  };
  function mixBody(C) {
    for (const k of Object.keys(Object.getOwnPropertyDescriptors(BodyMixin))) {
      const d = Object.getOwnPropertyDescriptor(BodyMixin, k);
      d.enumerable = true; d.configurable = true;
      if ('value' in d) d.writable = true;
      Object.defineProperty(C.prototype, k, d);
    }
  }
  // A copy of a body for clone(): a stream is teed.
  function cloneBody(s) {
    if (s.body === null) return null;
    if (!s.body.stream) return { bytes: s.body.bytes.slice(), stream: null };
    const [a, b] = s.body.stream.tee();
    s.body.stream = a;
    return { bytes: null, stream: b };
  }

  // ---- Request ----
  const oneOf = (v, allowed, what) => {
    v = String(v);
    if (!allowed.includes(v)) throw new TypeError(JSON.stringify(v) + ' is not a valid ' + what);
    return v;
  };
  const NORMAL_METHODS = ['DELETE', 'GET', 'HEAD', 'OPTIONS', 'POST', 'PUT'];
  function normalizeMethod(m) {
    m = byteString(m);
    if (!TOKEN.test(m)) throw new TypeError('Invalid method ' + JSON.stringify(m));
    const u = m.toUpperCase();
    if (FORBIDDEN_METHODS.includes(u)) throw new TypeError('Forbidden method ' + m);
    return NORMAL_METHODS.includes(u) ? u : m;
  }
  const pageOrigin = () => new URL(document.baseURI || pageURL).origin;
  class Request {
    constructor(input, init) {
      if (arguments.length === 0) throw new TypeError('Request needs an input');
      init = init === undefined || init === null ? {} : init;
      if (typeof init !== 'object' && typeof init !== 'function') throw new TypeError('RequestInit must be an object');
      const s = state(this);
      let from = null;
      if (input instanceof Request) from = state(input);
      else {
        const u = resolveURL(String(input), document.baseURI || pageURL);
        if (u === null) throw new TypeError('Invalid URL ' + JSON.stringify(String(input)));
        const parsed = new URL(u);
        if (parsed.username || parsed.password) throw new TypeError('A request URL may not have credentials');
      }
      s.url = from ? from.url : resolveURL(String(input), document.baseURI || pageURL);
      s.method = from ? from.method : 'GET';
      s.mode = from ? from.mode : 'cors';
      s.credentials = from ? from.credentials : 'same-origin';
      s.cache = from ? from.cache : 'default';
      s.redirect = from ? from.redirect : 'follow';
      s.referrer = from ? from.referrer : 'about:client';
      s.referrerPolicy = from ? from.referrerPolicy : '';
      s.integrity = from ? from.integrity : '';
      s.keepalive = from ? from.keepalive : false;
      s.duplex = 'half';
      s.priority = from ? from.priority : 'auto';
      const has = (k) => init[k] !== undefined;
      if (has('window') && init.window !== null) throw new TypeError("RequestInit's window must be null");
      const anyInit = Object.keys(init).length > 0 || ['method', 'headers', 'body', 'mode', 'referrer'].some(has);
      if (from && anyInit) {
        if (s.mode === 'navigate') s.mode = 'same-origin';
        s.referrer = 'about:client'; s.referrerPolicy = '';
      }
      if (has('referrer')) {
        const r = String(init.referrer);
        if (r === '') s.referrer = 'no-referrer';
        else {
          const u = resolveURL(r, document.baseURI || pageURL);
          if (u === null) throw new TypeError('Invalid referrer');
          s.referrer = /^about:client$/i.test(u) || new URL(u).origin !== pageOrigin() ? 'about:client' : u;
        }
      }
      if (has('referrerPolicy')) s.referrerPolicy = oneOf(init.referrerPolicy, ['', 'no-referrer', 'no-referrer-when-downgrade',
        'same-origin', 'origin', 'strict-origin', 'origin-when-cross-origin', 'strict-origin-when-cross-origin', 'unsafe-url'], 'referrer policy');
      if (has('mode')) {
        const m = oneOf(init.mode, ['cors', 'no-cors', 'same-origin', 'navigate'], 'mode');
        if (m === 'navigate') throw new TypeError('A request cannot be made with mode navigate');
        s.mode = m;
      }
      if (has('credentials')) s.credentials = oneOf(init.credentials, ['omit', 'same-origin', 'include'], 'credentials mode');
      if (has('cache')) s.cache = oneOf(init.cache, ['default', 'no-store', 'reload', 'no-cache', 'force-cache', 'only-if-cached'], 'cache mode');
      if (s.cache === 'only-if-cached' && s.mode !== 'same-origin') throw new TypeError('only-if-cached needs mode same-origin');
      if (has('redirect')) s.redirect = oneOf(init.redirect, ['follow', 'error', 'manual'], 'redirect mode');
      if (has('integrity')) s.integrity = String(init.integrity);
      if (has('keepalive')) s.keepalive = !!init.keepalive;
      if (has('priority')) s.priority = oneOf(init.priority, ['high', 'low', 'auto'], 'priority');
      if (has('duplex')) oneOf(init.duplex, ['half'], 'duplex');
      if (has('method')) s.method = normalizeMethod(init.method);
      // The signal follows the input's and the init's.
      const controller = new AbortController();
      s.signal = controller.signal;
      const follow = (sig) => {
        if (sig === undefined || sig === null) return;
        if (!(sig instanceof AbortSignal)) throw new TypeError("RequestInit's signal is not an AbortSignal");
        if (sig.aborted) controller.abort(sig.reason);
        else sig.addEventListener('abort', () => controller.abort(sig.reason));
      };
      if (has('signal')) follow(init.signal);
      else if (from) follow(from.signal);
      // Headers.
      s.headers = headersWith('request', []);
      const fill = has('headers') ? init.headers : from ? from.headers : undefined;
      if (s.mode === 'no-cors') {
        if (!['GET', 'HEAD', 'POST'].includes(s.method)) throw new TypeError('no-cors requests may only GET, HEAD or POST');
        state(s.headers).guard = 'request-no-cors';
      }
      if (fill instanceof Headers) for (const [n, v] of state(fill).list) appendHeader(s.headers, n, v);
      else if (fill !== undefined) fillHeaders(s.headers, fill);
      // The body.
      const inputBody = from ? from.body : null;
      if ((has('body') && init.body !== null || inputBody !== null) && (s.method === 'GET' || s.method === 'HEAD')) {
        throw new TypeError('A ' + s.method + ' request cannot have a body');
      }
      s.body = null;
      if (has('body') && init.body !== null) {
        const b = extractBody(init.body);
        if (b.stream && !has('duplex')) throw new TypeError('A request with a stream body needs duplex: "half"');
        if (b.stream && s.keepalive) throw new TypeError('A keepalive request cannot send a stream');
        s.body = { bytes: b.bytes, stream: b.stream };
        if (b.type !== null && !s.headers.has('content-type')) appendHeader(s.headers, 'content-type', b.type);
      } else if (inputBody !== null && !(has('body') && init.body === null)) {
        if (bodyUsed(from) || (inputBody.stream && inputBody.stream.locked)) throw new TypeError('The input request\'s body was already read');
        if (inputBody.stream) { s.body = { bytes: null, stream: inputBody.stream }; from.body = { bytes: null, stream: lockedDisturbed() }; }
        else { s.body = { bytes: inputBody.bytes, stream: null }; bodyStream(from).getReader(); state(bodyStream(from)).disturbed = true; }
      }
    }
    get method() { return state(this).method; }
    get url() { return state(this).url; }
    get headers() { return state(this).headers; }
    get destination() { return ''; }
    get referrer() { const r = state(this).referrer; return r === 'no-referrer' ? '' : r; }
    get referrerPolicy() { return state(this).referrerPolicy; }
    get mode() { return state(this).mode; }
    get credentials() { return state(this).credentials; }
    get cache() { return state(this).cache; }
    get redirect() { return state(this).redirect; }
    get integrity() { return state(this).integrity; }
    get keepalive() { return state(this).keepalive; }
    get isReloadNavigation() { return false; }
    get isHistoryNavigation() { return false; }
    get signal() { return state(this).signal; }
    get duplex() { return 'half'; }
    clone() {
      const s = state(this);
      if (bodyUsed(s) || (s.body && s.body.stream && s.body.stream.locked)) throw new TypeError('The request body was already read');
      const r = Object.create(Request.prototype);
      const c = state(r);
      Object.assign(c, s);
      c.headers = headersWith(state(s.headers).guard, state(s.headers).list);
      c.body = cloneBody(s);
      const controller = new AbortController();
      c.signal = controller.signal;
      if (s.signal.aborted) controller.abort(s.signal.reason);
      else s.signal.addEventListener('abort', () => controller.abort(s.signal.reason));
      return r;
    }
  }
  const lockedDisturbed = () => { const st = bytesStream(new Uint8Array(0)); st.getReader(); state(st).disturbed = true; return st; };
  mixBody(Request);
  Object.defineProperty(Request.prototype, Symbol.toStringTag, { value: 'Request', configurable: true });

  // ---- Response ----
  const NULL_BODY = [101, 103, 204, 205, 304];
  const REASONS = { 200: 'OK', 201: 'Created', 202: 'Accepted', 204: 'No Content', 206: 'Partial Content',
    301: 'Moved Permanently', 302: 'Found', 303: 'See Other', 304: 'Not Modified', 307: 'Temporary Redirect',
    308: 'Permanent Redirect', 400: 'Bad Request', 401: 'Unauthorized', 403: 'Forbidden', 404: 'Not Found',
    405: 'Method Not Allowed', 409: 'Conflict', 410: 'Gone', 429: 'Too Many Requests', 500: 'Internal Server Error',
    501: 'Not Implemented', 502: 'Bad Gateway', 503: 'Service Unavailable' };
  function initResponse(r, init, body) {
    init = init === undefined || init === null ? {} : init;
    const status = init.status === undefined ? 200 : (init.status >>> 0) & 0xffff;
    if (status < 200 || status > 599) throw new RangeError('A response status must be from 200 to 599');
    const text = init.statusText === undefined ? '' : byteString(init.statusText);
    if (!/^[\t\x20-\x7e\x80-\xff]*$/.test(text)) throw new TypeError('Invalid status text');
    const s = state(r);
    Object.assign(s, { status, statusText: text, type: 'default', urls: [], body: null, headers: headersWith('response', []) });
    if (init.headers !== undefined) fillHeaders(s.headers, init.headers);
    if (body !== null) {
      if (NULL_BODY.includes(status)) throw new TypeError('A ' + status + ' response cannot have a body');
      s.body = { bytes: body.bytes, stream: body.stream };
      if (body.type !== null && !s.headers.has('content-type')) appendHeader(s.headers, 'content-type', body.type);
    }
  }
  class Response {
    constructor(body, init) {
      initResponse(this, init, body === undefined || body === null ? null : extractBody(body));
    }
    get type() { return state(this).type; }
    get url() { const u = state(this).urls; return u.length ? u[u.length - 1].replace(/#.*$/, '') : ''; }
    get redirected() { return state(this).urls.length > 1; }
    get status() { return state(this).status; }
    get ok() { const s = state(this).status; return s >= 200 && s <= 299; }
    get statusText() { return state(this).statusText; }
    get headers() { return state(this).headers; }
    clone() {
      const s = state(this);
      if (bodyUsed(s) || (s.body && s.body.stream && s.body.stream.locked)) throw new TypeError('The response body was already read');
      const r = Object.create(Response.prototype);
      const c = state(r);
      Object.assign(c, s);
      c.urls = s.urls.slice();
      c.headers = headersWith(state(s.headers).guard, state(s.headers).list);
      c.body = cloneBody(s);
      return r;
    }
    static error() {
      const r = Object.create(Response.prototype);
      Object.assign(state(r), { status: 0, statusText: '', type: 'error', urls: [], body: null, headers: headersWith('immutable', []) });
      return r;
    }
    static redirect(url, status) {
      const u = resolveURL(String(url), document.baseURI || pageURL);
      if (u === null) throw new TypeError('Invalid URL ' + JSON.stringify(String(url)));
      status = status === undefined ? 302 : (status >>> 0) & 0xffff;
      if (![301, 302, 303, 307, 308].includes(status)) throw new RangeError('Not a redirect status: ' + status);
      const r = Object.create(Response.prototype);
      Object.assign(state(r), { status, statusText: '', type: 'default', urls: [], body: null, headers: headersWith('immutable', [['location', u]]) });
      return r;
    }
    static json(data, init) {
      const text = JSON.stringify(data);
      if (text === undefined) throw new TypeError('The data cannot be turned into JSON');
      const r = Object.create(Response.prototype);
      initResponse(r, init, { bytes: utf8Encode(text), stream: null, type: 'application/json' });
      return r;
    }
  }
  mixBody(Response);
  Object.defineProperty(Response.prototype, Symbol.toStringTag, { value: 'Response', configurable: true });

  // ---- fetch() ----
  // A data: URL's body and type (Fetch §4.4, the data: URL processor), or null.
  function dataURL(u) {
    const comma = u.indexOf(',');
    if (comma < 0) return null;
    let type = u.slice(5, comma).replace(/^[\t\n\f\r ]+|[\t\n\f\r ]+$/g, '');
    let body = u.slice(comma + 1).replace(/#.*$/, '');
    const pct = (s) => {
      const out = [];
      const b = utf8Encode(s);
      for (let i = 0; i < b.length; i++) {
        if (b[i] === 0x25 && /^[0-9A-Fa-f]{2}$/.test(String.fromCharCode(b[i + 1] || 0, b[i + 2] || 0))) { out.push(parseInt(String.fromCharCode(b[i + 1], b[i + 2]), 16)); i += 2; }
        else out.push(b[i]);
      }
      return new Uint8Array(out);
    };
    let bytes = pct(body);
    const b64 = /;[\x20]*base64$/i.exec(type);
    if (b64) {
      type = type.slice(0, b64.index);
      let s = Array.from(bytes, (c) => String.fromCharCode(c)).join('').replace(/[\t\n\f\r ]/g, '');
      if (s.length % 4 === 0) s = s.replace(/==?$/, '');
      if (s.length % 4 === 1 || /[^A-Za-z0-9+/]/.test(s)) return null;
      try { bytes = Uint8Array.from(atob(s), (c) => c.charCodeAt(0)); } catch (e) { return null; }
    }
    if (type.startsWith(';')) type = 'text/plain' + type;
    if (mimeEssence(type) === null) type = 'text/plain;charset=US-ASCII';
    return { bytes, type };
  }
  function fetch(input, init) {
    return new Promise((resolve, reject) => {
      const req = new Request(input, init);
      const s = state(req);
      if (s.signal.aborted) { reject(s.signal.reason); return; }
      let over = false;
      let response = null;
      // An abort after the response errors its body.
      const fail = (e) => {
        if (!over) { over = true; reject(e); return; }
        const rs = response && state(response);
        if (rs && rs.body) streamError(bodyStream(rs), e);
      };
      s.signal.addEventListener('abort', () => fail(s.signal.reason));
      const make = (status, type, url, bytes, statusText) => {
        const r = Object.create(Response.prototype);
        Object.assign(state(r), { status, statusText, type: 'basic', urls: [url], headers: headersWith('immutable', type ? [['content-type', type]] : []),
          body: NULL_BODY.includes(status) || s.method === 'HEAD' ? null : { bytes, stream: null } });
        return r;
      };
      if (/^data:/i.test(s.url)) {
        const d = dataURL(s.url);
        if (!d) { over = true; reject(new TypeError('Failed to fetch')); return; }
        setTimer(() => { if (over) return; over = true; response = make(200, d.type, s.url, d.bytes, 'OK'); resolve(response); }, 0, [], false);
        return;
      }
      if (/^blob:/i.test(s.url) && s.method === 'GET' && blobOf(s.url)) {
        const b = blobOf(s.url);
        setTimer(() => { if (over) return; over = true; response = make(200, state(b).type, s.url, state(b).bytes.slice(), 'OK'); resolve(response); }, 0, [], false);
        return;
      }
      if (/^(about|blob|javascript):/i.test(s.url)) { over = true; reject(new TypeError('Failed to fetch')); return; }
      const send = (body) => {
        const type = s.headers.get('content-type') || '';
        const how = { 'same-origin': 0, include: 1, omit: 2 }[s.credentials] + (s.mode === 'same-origin' ? 4 : 0);
        const ok = request(s.method, s.url, type, body, (status, ct, u, text) => {
          if (over) return;
          over = true;
          if (!status) { reject(new TypeError('Failed to fetch')); return; }
          if (s.redirect === 'error' && u.replace(/#.*$/, '') !== s.url.replace(/#.*$/, '')) { reject(new TypeError('Failed to fetch: redirected')); return; }
          response = make(status, ct, u, utf8Encode(text), REASONS[status] || '');
          if (u !== s.url) state(response).urls = [s.url, u];
          resolve(response);
        }, how);
        if (!ok) { over = true; reject(new TypeError('Failed to fetch')); }
      };
      if (s.body === null) send('');
      else if (!s.body.stream) send(utf8Decode(s.body.bytes, true));
      else readAllBytes(s.body.stream).then((b) => send(utf8Decode(b, true)), (e) => fail(new TypeError('Failed to fetch: ' + e)));
    });
  }
