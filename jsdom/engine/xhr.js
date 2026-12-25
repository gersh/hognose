  // ---- XMLHttpRequest (XMLHttpRequest Standard) ------------------------------------------------
  // The states and the send flag, open()'s and setRequestHeader()'s checks, the response types
  // (text, JSON, ArrayBuffer, Blob, document), overrideMimeType(), progress events on the request
  // and on `upload`, timeouts and abort(). The browser sends the request when the scripts wait
  // (`request`), and the body comes byte for byte (`RAW`), decoded here by the charset of the
  // overriding or the response's MIME type (UTF-8 if none), a byte order mark first. Not done:
  // synchronous requests, which run as asynchronous ones (the engine can't wait for the network
  // inside a script), and response headers other than Content-Type.

  const UNSENT = 0, OPENED = 1, HEADERS_RECEIVED = 2, LOADING = 3, DONE = 4;
  const RESPONSE_TYPES = ['', 'arraybuffer', 'blob', 'document', 'json', 'text'];
  const XHR_METHODS = ['DELETE', 'GET', 'HEAD', 'OPTIONS', 'POST', 'PUT'];
  const xhrState = (x) => state(x);
  const xhrProgress = (type, loaded, total) => {
    const e = new ProgressEvent(type, { lengthComputable: total > 0, loaded, total });
    state(e).isTrusted = true;
    return e;
  };
  class XMLHttpRequestEventTarget extends EventTarget {
    constructor(key) {
      if (key !== XHR_KEY) throw new TypeError('Illegal constructor');
      super();
    }
  }
  defineHandlers(XMLHttpRequestEventTarget.prototype, ['loadstart', 'progress', 'abort', 'error', 'load', 'timeout', 'loadend']);
  const XHR_KEY = {};
  class XMLHttpRequestUpload extends XMLHttpRequestEventTarget {}
  // The charset parameter of MIME type `t`, lowercased, or ''.
  const charsetOf = (t) => { const m = /;\s*charset\s*=\s*("?)([^";]*)\1/i.exec(t || ''); return m ? m[2].trim().toLowerCase() : ''; };
  const isXML = (essence) => essence === 'text/xml' || essence === 'application/xml' || /\+xml$/.test(essence);

  class XMLHttpRequest extends XMLHttpRequestEventTarget {
    constructor() {
      super(XHR_KEY);
      Object.assign(xhrState(this), {
        readyState: UNSENT, send: false, method: 'GET', url: '', headers: [], status: 0, statusText: '',
        responseURL: '', ct: null, bytes: null, responseType: '', override: null, timeout: 0, credentials: false,
        error: false, sent: 0, uploadDone: true, cached: undefined, upload: new XMLHttpRequestUpload(XHR_KEY),
      });
    }
    get readyState() { return xhrState(this).readyState; }
    get status() { return xhrState(this).status; }
    get statusText() { return xhrState(this).statusText; }
    get responseURL() { return xhrState(this).responseURL.replace(/#.*$/, ''); }
    get upload() { return xhrState(this).upload; }
    get timeout() { return xhrState(this).timeout; }
    set timeout(v) { xhrState(this).timeout = Math.max(0, Math.min(4294967295, Math.floor(Number(v)) || 0)); }
    get withCredentials() { return xhrState(this).credentials; }
    set withCredentials(v) {
      const s = xhrState(this);
      if ((s.readyState !== UNSENT && s.readyState !== OPENED) || s.send) throw new DOMException('withCredentials can only be set before send()', 'InvalidStateError');
      s.credentials = !!v;
    }
    get responseType() { return xhrState(this).responseType; }
    set responseType(v) {
      const s = xhrState(this);
      v = String(v);
      if (!RESPONSE_TYPES.includes(v)) return;
      if (s.readyState === LOADING || s.readyState === DONE) throw new DOMException('The response type cannot be changed now', 'InvalidStateError');
      s.responseType = v;
    }

    open(method, url) {
      if (arguments.length < 2) throw new TypeError("Failed to execute 'open' on 'XMLHttpRequest': 2 arguments required");
      const s = xhrState(this);
      method = String(method);
      if (!TOKEN.test(method)) throw new DOMException("'" + method + "' is not a valid HTTP method", 'SyntaxError');
      const upper = method.toUpperCase();
      if (FORBIDDEN_METHODS.includes(upper)) throw new DOMException("'" + method + "' HTTP method is unsupported", 'SecurityError');
      if (XHR_METHODS.includes(upper)) method = upper;
      const u = resolveURL(String(url), document.baseURI || pageURL);
      if (u === null) throw new DOMException("Invalid URL '" + url + "'", 'SyntaxError');
      // Terminate a request in flight; its events don't fire.
      s.sent++;
      Object.assign(s, { send: false, method, url: u, headers: [], status: 0, statusText: '', responseURL: '', ct: null, bytes: null, error: false, cached: undefined });
      if (s.readyState !== OPENED) { s.readyState = OPENED; this.fireState(); }
    }
    setRequestHeader(name, value) {
      if (arguments.length < 2) throw new TypeError("Failed to execute 'setRequestHeader' on 'XMLHttpRequest': 2 arguments required");
      const s = xhrState(this);
      if (s.readyState !== OPENED || s.send) throw new DOMException('The object\'s state must be OPENED', 'InvalidStateError');
      [name, value] = checkHeader(name, value);
      if (forbiddenRequestHeader(name, value)) return;
      const n = name.toLowerCase();
      const h = s.headers.find((x) => x[0].toLowerCase() === n);
      if (h) h[1] += ', ' + value; else s.headers.push([name, value]);
    }
    overrideMimeType(mime) {
      const s = xhrState(this);
      if (s.readyState === LOADING || s.readyState === DONE) throw new DOMException('The MIME type cannot be overridden now', 'InvalidStateError');
      mime = String(mime);
      s.override = mimeEssence(mime) === null ? 'application/octet-stream' : mimeLower(mime);
    }
    fireState() {
      const e = new Event('readystatechange'); state(e).isTrusted = true;
      dispatch(this, e);
    }
    send(b) {
      const s = xhrState(this);
      if (s.readyState !== OPENED) throw new DOMException('The object\'s state must be OPENED', 'InvalidStateError');
      if (s.send) throw new DOMException('send() was already called', 'InvalidStateError');
      const bodyless = s.method === 'GET' || s.method === 'HEAD';
      const [body, type] = bodyless ? ['', ''] : bodyOf(b);
      const header = s.headers.find((x) => x[0].toLowerCase() === 'content-type');
      let ct = header ? header[1] : type;
      // A string body is sent in UTF-8, whatever charset the page named.
      if (header && typeof b === 'string' && /;\s*charset=/i.test(ct)) ct = ct.replace(/(;\s*charset=)[^;]*/i, (m, p) => p + 'UTF-8');
      s.send = true; s.error = false;
      const sent = ++s.sent;
      const size = body.length;
      s.uploadDone = bodyless || b === null || b === undefined;
      dispatch(this, xhrProgress('loadstart', 0, 0));
      const up = s.upload;
      if (!s.uploadDone) dispatch(up, xhrProgress('loadstart', 0, size));
      if (s.sent !== sent || !s.send) return;
      if (s.timeout > 0) setTimer(() => { if (s.sent === sent && s.send) { s.sent++; this.fail('timeout'); } }, s.timeout, [], false);
      const ok = request(s.method, s.url, ct, body, (status, rct, u) => {
        if (s.sent !== sent) return;
        if (!status) { this.fail('error'); return; }
        const raw = doms(RAW, 0, 0, 0, '');
        const text = raw === null || raw === undefined ? '' : String(raw);
        s.bytes = Uint8Array.from(text, (c) => c.charCodeAt(0));
        if (!s.uploadDone) {
          s.uploadDone = true;
          for (const t of ['progress', 'load', 'loadend']) dispatch(up, xhrProgress(t, size, size));
          if (s.sent !== sent) return;
        }
        Object.assign(s, { status, statusText: REASONS[status] || '', responseURL: u, ct: rct || null });
        s.readyState = HEADERS_RECEIVED; this.fireState();
        if (s.sent !== sent) return;
        const n = s.bytes.length;
        if (n > 0) {
          s.readyState = LOADING; this.fireState();
          if (s.sent !== sent) return;
          dispatch(this, xhrProgress('progress', n, n));
          if (s.sent !== sent) return;
        }
        s.send = false;
        s.readyState = DONE; this.fireState();
        if (s.sent !== sent) return;
        dispatch(this, xhrProgress('load', n, n));
        dispatch(this, xhrProgress('loadend', n, n));
      }, s.credentials ? 1 : 0);
      if (!ok) setTimer(() => { if (s.sent === sent) this.fail('error'); }, 0, [], false);
    }
    // The request error steps (a network error, a timeout or an abort).
    fail(type) {
      const s = xhrState(this);
      Object.assign(s, { readyState: DONE, send: false, error: true, bytes: null, status: 0, statusText: '', ct: null, cached: undefined });
      this.fireState();
      if (!s.uploadDone) {
        s.uploadDone = true;
        dispatch(s.upload, xhrProgress(type, 0, 0));
        dispatch(s.upload, xhrProgress('loadend', 0, 0));
      }
      dispatch(this, xhrProgress(type, 0, 0));
      dispatch(this, xhrProgress('loadend', 0, 0));
    }
    abort() {
      const s = xhrState(this);
      if ((s.readyState === OPENED && s.send) || s.readyState === HEADERS_RECEIVED || s.readyState === LOADING) { s.sent++; this.fail('abort'); }
      if (s.readyState === DONE) { s.readyState = UNSENT; s.bytes = null; }
    }
    getResponseHeader(name) {
      const s = xhrState(this);
      if (s.readyState < HEADERS_RECEIVED || s.error) return null;
      return String(name).toLowerCase() === 'content-type' ? s.ct : null;
    }
    getAllResponseHeaders() {
      const s = xhrState(this);
      if (s.readyState < HEADERS_RECEIVED || s.error || !s.ct) return '';
      return 'content-type: ' + s.ct + '\r\n';
    }
    // The final MIME type: the override, else the response's, else text/xml.
    mime() {
      const s = xhrState(this);
      return s.override || (s.ct && mimeEssence(s.ct) !== null ? mimeLower(s.ct) : 'text/xml');
    }
    // The body as text: a byte order mark, else the final MIME type's charset, else `fallback`.
    text(fallback = 'utf-8') {
      const s = xhrState(this);
      const a = s.bytes || new Uint8Array(0);
      let label = charsetOf(this.mime()) || fallback;
      if (startsWith(a, BOMS['utf-8'])) label = 'utf-8';
      else if (startsWith(a, BOMS['utf-16be'])) label = 'utf-16be';
      else if (startsWith(a, BOMS['utf-16le'])) label = 'utf-16le';
      const d = decodeBytes(label, a) || decodeBytes('utf-8', a);
      return d ? d[1] : '';
    }
    get responseText() {
      const s = xhrState(this);
      if (s.responseType !== '' && s.responseType !== 'text') throw new DOMException('responseText is only there for the "" and "text" response types', 'InvalidStateError');
      if (s.readyState !== LOADING && s.readyState !== DONE) return '';
      return this.text();
    }
    get responseXML() {
      const s = xhrState(this);
      if (s.responseType !== '' && s.responseType !== 'document') throw new DOMException('responseXML is only there for the "" and "document" response types', 'InvalidStateError');
      if (s.readyState !== DONE) return null;
      return this.document();
    }
    document() {
      const s = xhrState(this);
      if (s.cached !== undefined) return s.cached;
      const essence = mimeEssence(this.mime());
      let d = null;
      if (s.bytes && !s.error) {
        if (essence === 'text/html' && s.responseType === 'document') d = new DOMParser().parseFromString(this.text(), 'text/html');
        else if (isXML(essence)) d = xmlDocument(this.text(), 'application/xml');
      }
      return (s.cached = d);
    }
    get response() {
      const s = xhrState(this);
      const type = s.responseType;
      if (type === '' || type === 'text') return this.responseText;
      if (s.readyState !== DONE || s.error) return null;
      if (s.cached !== undefined) return s.cached;
      const a = s.bytes || new Uint8Array(0);
      if (type === 'arraybuffer') return (s.cached = a.slice().buffer);
      if (type === 'blob') { const x = new Blob([]); state(x).bytes = a.slice(); state(x).type = this.mime(); return (s.cached = x); }
      if (type === 'document') return this.document();
      // JSON: UTF-8, whatever the charset.
      const d = decodeBytes('utf-8', a);
      try { return (s.cached = JSON.parse(d ? d[1] : '')); } catch (e) { return (s.cached = null); }
    }
  }
  for (const [k, v] of Object.entries({ UNSENT, OPENED, HEADERS_RECEIVED, LOADING, DONE })) {
    Object.defineProperty(XMLHttpRequest, k, { value: v, enumerable: true });
    Object.defineProperty(XMLHttpRequest.prototype, k, { value: v, enumerable: true });
  }
  defineHandlers(XMLHttpRequest.prototype, ['readystatechange']);
