  // ---- Dedicated workers (HTML §10) and blob URLs (File API §8) --------------------------------
  // A worker runs in a realm of its own (`__realm`, engine.c): its own built-ins and global
  // object, the worker's global scope, which gets the APIs a worker has (no document). Its code
  // runs on the page's event loop, between the page's tasks; that loop is a single thread, so a
  // worker never runs alongside the page. Messages each way are copied into the receiving realm
  // by the structured clone (`cloneValue`), ports in the transfer list moved, and each is a task.
  // A worker's script comes from a blob: or data: URL or from the page's origin; `importScripts`
  // takes blob: and data: URLs only (it would have to wait for the network inside a script).

  const blobURLs = new Map();
  let blobSeq = 0;
  function createObjectURL(obj) {
    needArgs(arguments, 1);
    if (!(obj instanceof Blob)) throw new TypeError("Failed to execute 'createObjectURL': parameter 1 is not a Blob");
    const o = pageOriginOf();
    const hex = (n) => n.toString(16).padStart(12, '0');
    const u = 'blob:' + o + '/' + '00000000-0000-4000-8000-' + hex(++blobSeq);
    blobURLs.set(u, obj);
    return u;
  }
  const revokeObjectURL = (u) => { blobURLs.delete(String(u)); };
  // The blob a blob: URL names (without its fragment), or null.
  const blobOf = (u) => blobURLs.get(String(u).replace(/#.*$/, '')) || null;
  URL.createObjectURL = createObjectURL;
  URL.revokeObjectURL = revokeObjectURL;

  // The worker whose code is running, if a worker's is: its uncaught errors go to it.
  const runIn = (w, f) => {
    const before = activeWorker;
    activeWorker = w;
    try { return f(); } catch (e) { workerFault(w, e); } finally { activeWorker = before; }
  };
  // Where in its script an error happened: [file, line, column].
  function errorPlace(e) {
    const m = e && typeof e.stack === 'string' ? /\(?([^\s()]+):(\d+):(\d+)\)?/.exec(e.stack) : null;
    return m ? [m[1], +m[2], +m[3]] : [e && e.fileName ? String(e.fileName) : '', e && e.lineNumber | 0, 0];
  }
  // An uncaught error in a worker (HTML "report an exception"): an ErrorEvent at its global
  // scope, then, unless that is cancelled, one at the Worker object as a task, and, unless that
  // is cancelled too, the console.
  function workerFault(w, e) {
    const s = state(w);
    if (s.terminated) return;
    const message = 'Uncaught ' + (e && e.name ? e.name + ': ' + e.message : String(e));
    const [filename, lineno, colno] = errorPlace(e);
    const inside = new ErrorEvent('error', { message, filename, lineno, colno, error: e, cancelable: true });
    state(inside).isTrusted = true;
    // An error in the worker's own error handler goes to the Worker object only.
    let shown = true;
    if (!s.inError) {
      const before = activeWorker;
      activeWorker = w; s.inError = true;
      try { shown = dispatch(s.scope, inside); } catch (x) {}
      activeWorker = before; s.inError = false;
    }
    if (!shown) return;
    setTimer(() => {
      if (s.terminated) return;
      const out = new ErrorEvent('error', { message, filename, lineno, colno, error: null, cancelable: true });
      state(out).isTrusted = true;
      if (dispatch(w, out)) print(2, message.replace(/^Uncaught /, 'Uncaught (in worker) '));
    }, 0, [], false);
  }

  const WORKER_API = ['console', 'fetch', 'XMLHttpRequest', 'XMLHttpRequestEventTarget', 'XMLHttpRequestUpload',
    'TextEncoder', 'TextDecoder', 'URL', 'URLSearchParams', 'atob', 'btoa', 'Blob', 'File', 'FileReader',
    'MessageChannel', 'MessagePort', 'BroadcastChannel', 'Event', 'EventTarget', 'MessageEvent', 'ErrorEvent',
    'CustomEvent', 'ProgressEvent', 'DOMException', 'Headers', 'Request', 'Response', 'AbortController',
    'AbortSignal', 'ReadableStream', 'WritableStream', 'TransformStream', 'FormData', 'performance', 'crypto',
    'Worker'];
  function WorkerGlobalScope() { throw new TypeError('Illegal constructor'); }
  function DedicatedWorkerGlobalScope() { throw new TypeError('Illegal constructor'); }
  for (const C of [WorkerGlobalScope, DedicatedWorkerGlobalScope]) {
    Object.defineProperty(C, Symbol.hasInstance, { value: (v) => workerGlobals.has(v) });
  }

  // Makes realm R's global the global scope of worker `w`, whose script is at `url`.
  function makeScope(w, R, url, name) {
    const s = state(w);
    workerGlobals.add(R);
    const def = (k, v) => Object.defineProperty(R, k, { value: v, writable: true, configurable: true, enumerable: false });
    for (const k of WORKER_API) if (global[k] !== undefined) def(k, global[k]);
    def('self', R);
    def('name', name);
    def('WorkerGlobalScope', WorkerGlobalScope);
    def('DedicatedWorkerGlobalScope', DedicatedWorkerGlobalScope);
    const u = new URL(url);
    const loc = {};
    for (const k of ['href', 'origin', 'protocol', 'host', 'hostname', 'port', 'pathname', 'search', 'hash']) {
      const v = u[k];
      Object.defineProperty(loc, k, { get: () => v, enumerable: true });
    }
    loc.toString = () => u.href;
    def('location', loc);
    const nav = global.navigator;
    def('navigator', { userAgent: nav.userAgent, language: nav.language, languages: nav.languages, platform: nav.platform,
      onLine: true, hardwareConcurrency: nav.hardwareConcurrency });
    def('origin', u.protocol === 'blob:' || u.protocol === 'data:' ? pageOriginOf() : u.origin);
    def('isSecureContext', global.isSecureContext);
    state(R).listeners = [];
    for (const k of ['addEventListener', 'removeEventListener', 'dispatchEvent']) {
      const f = EventTarget.prototype[k];
      def(k, { [k](...a) { return f.apply(this === undefined || this === null ? R : this, a); } }[k]);
    }
    defineHandlers(R, ['message', 'messageerror', 'error']);
    def('postMessage', function postMessage(message) {
      needArgs(arguments, 1);
      const o = arguments[1];
      const transfer = o === undefined || o === null ? undefined
        : typeof o === 'object' && typeof o[Symbol.iterator] !== 'function' ? o.transfer : o;
      const { data, ports } = cloneWithTransfer(message, transfer, null, global);
      if (s.terminated) return;
      setTimer(() => { if (!s.terminated) dispatch(w, trustedMessage({ data, ports })); }, 0, [], false);
    });
    def('reportError', function reportError(e) { needArgs(arguments, 1); workerFault(w, e); });
    def('close', function close() { s.closing = true; clearTimers(s); });
    def('structuredClone', function structuredClone(v, o) {
      needArgs(arguments, 1);
      return cloneWithTransfer(v, o && o.transfer, null, R).data;
    });
    def('queueMicrotask', function queueMicrotask(f) {
      if (typeof f !== 'function') throw new TypeError("Failed to execute 'queueMicrotask': parameter 1 is not a function");
      R.Promise.resolve().then(() => runIn(w, f));
    });
    const timer = (repeat) => function (f, ms, ...args) {
      if (s.closing || s.terminated) return 0;
      const i = setTimer(() => {
        if (!repeat) s.timers.delete(i);
        if (s.closing || s.terminated) return;
        if (typeof f === 'function') runIn(w, () => f.apply(R, args));
        else runIn(w, () => { const r = __evalIn(R, String(f), url); if (r !== undefined) throw r; });
      }, ms, [], repeat, true);
      s.timers.add(i);
      return i;
    };
    const clear = (i) => { if (s.timers.delete(i)) timers.delete(i); };
    def('setTimeout', timer(false));
    def('setInterval', timer(true));
    def('clearTimeout', clear);
    def('clearInterval', clear);
    def('importScripts', function importScripts(...urls) {
      for (const x of urls) {
        const v = resolveURL(String(x), url);
        if (v === null) throw new DOMException("'" + x + "' is not a valid URL", 'SyntaxError');
        const src = scriptNow(v);
        if (src === null) throw new DOMException("importScripts can't load '" + v + "' (only blob: and data: URLs)", 'NetworkError');
        const r = __evalIn(R, src, v);
        if (r !== undefined) throw r;
      }
    });
  }
  const workerGlobals = new WeakSet();
  isGlobalScope = (v) => v === global || workerGlobals.has(v);
  function clearTimers(s) { for (const i of s.timers) timers.delete(i); s.timers.clear(); }
  // A script's text from a blob: or data: URL, or null.
  function scriptNow(u) {
    if (/^blob:/i.test(u)) { const b = blobOf(u); return b ? utf8Decode(state(b).bytes) : null; }
    if (/^data:/i.test(u)) { const d = dataURL(u); return d ? utf8Decode(d.bytes) : null; }
    return null;
  }

  function deliverTo(w, m) {
    const s = state(w);
    setTimer(() => {
      if (s.terminated || s.closing) return;
      runIn(w, () => dispatch(s.scope, trustedMessage({ data: m.data, ports: m.ports })));
    }, 0, [], false);
  }
  class Worker extends EventTarget {
    constructor(url, options) {
      needArgs(arguments, 1);
      super();
      options = options == null ? {} : options;
      if (options.type === 'module') throw new TypeError('Module workers are not supported');
      const u = resolveURL(String(url), document.baseURI || pageURL);
      if (u === null) throw new DOMException("'" + url + "' is not a valid URL", 'SyntaxError');
      const R = __realm();
      if (R === null) throw new DOMException('Too many workers', 'NotSupportedError');
      const s = state(this);
      Object.assign(s, { scope: R, inError: false, terminated: false, closing: false, running: false, inbox: [], timers: new Set() });
      makeScope(this, R, u, options.name === undefined ? '' : String(options.name));
      const failed = () => {
        if (s.terminated) return;
        const e = new Event('error', { cancelable: true }); state(e).isTrusted = true;
        dispatch(this, e);
      };
      const run = (src) => {
        if (s.terminated) return;
        // A script that doesn't parse is an error event at the Worker, and nothing runs.
        const parse = runIn(this, () => __evalIn(R, src, u));
        if (parse !== undefined) { failed(); return; }
        s.running = true;
        for (const m of s.inbox.splice(0)) deliverTo(this, m);
      };
      const now = scriptNow(u);
      if (now !== null) setTimer(() => run(now), 0, [], false);
      // Another origin's script, or one of another scheme, fails to fetch (HTML: a worker's
      // script is fetched in same-origin mode).
      else if (/^(blob|data):/i.test(u) || !sameOrigin(u, pageURL)) setTimer(failed, 0, [], false);
      else if (!request('GET', u, '', '', (status, ct, final, text) => {
        if (status >= 200 && status < 300 && sameOrigin(final, pageURL)) run(text); else failed();
      })) setTimer(failed, 0, [], false);
    }
    postMessage(message) {
      needArgs(arguments, 1);
      const s = state(this), o = arguments[1];
      const transfer = o === undefined || o === null ? undefined
        : typeof o === 'object' && typeof o[Symbol.iterator] !== 'function' ? o.transfer : o;
      const m = cloneWithTransfer(message, transfer, null, s.scope);
      if (s.terminated) return;
      if (s.running) deliverTo(this, m); else s.inbox.push(m);
    }
    terminate() {
      const s = state(this);
      s.terminated = true; s.inbox = [];
      clearTimers(s);
    }
  }
  defineHandlers(Worker.prototype, ['message', 'messageerror', 'error']);
