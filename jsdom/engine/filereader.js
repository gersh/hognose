  // ---- FileReader (File API §6) ----------------------------------------------------------------
  // A read is asynchronous: loadstart is fired in one task, then the result is set and progress,
  // load and loadend are fired in the next. abort() cancels a read in progress.

  class FileReader extends EventTarget {
    constructor() {
      super();
      Object.assign(state(this), { rs: 0, result: null, error: null, read: 0 });
    }
    get readyState() { return state(this).rs; }
    get result() { return state(this).result; }
    get error() { return state(this).error; }
    readAsArrayBuffer(blob) { needArgs(arguments, 1); readBlob(this, blob, (b) => b.slice().buffer); }
    readAsBinaryString(blob) { needArgs(arguments, 1); readBlob(this, blob, binaryString); }
    readAsText(blob, encoding) {
      needArgs(arguments, 1);
      // The encoding (File API §6.5 "package data"): a byte order mark's, else the argument's,
      // else the charset of the blob's type, else UTF-8.
      readBlob(this, blob, (b, type) => {
        const charset = /;\s*charset=("?)([^";\s]+)\1/i.exec(type);
        let label = 'utf-8';
        for (const l of [encoding, charset && charset[2]]) {
          if (l !== undefined && l !== null) { const d = decodeBytes(String(l).trim(), new Uint8Array(0)); if (d && d[0] !== 'replacement') { label = d[0]; break; } }
        }
        for (const e in BOMS) if (startsWith(b, BOMS[e])) { label = e; break; }
        return decodeBytes(label, b)[1];
      });
    }
    readAsDataURL(blob) {
      needArgs(arguments, 1);
      readBlob(this, blob, (b, t) => 'data:' + (t || 'application/octet-stream') + ';base64,' + btoa(binaryString(b)));
    }
    abort() {
      const s = state(this);
      if (s.rs !== 1) { s.result = null; return; }
      s.rs = 2; s.result = null; s.read++;
      fireReader(this, 'abort');
      if (s.rs !== 1) fireReader(this, 'loadend');
    }
  }
  for (const [k, v] of Object.entries({ EMPTY: 0, LOADING: 1, DONE: 2 })) {
    Object.defineProperty(FileReader, k, { value: v, enumerable: true });
    Object.defineProperty(FileReader.prototype, k, { value: v, enumerable: true });
  }
  defineHandlers(FileReader.prototype, ['loadstart', 'progress', 'load', 'abort', 'error', 'loadend']);

  function binaryString(b) {
    let s = '';
    for (let i = 0; i < b.length; i += 8192) s += String.fromCharCode.apply(null, b.subarray(i, i + 8192));
    return s;
  }
  function fireReader(r, type, loaded, total) {
    dispatch(r, new ProgressEvent(type, { lengthComputable: total !== undefined, loaded: loaded || 0, total: total || 0 }));
  }
  function readBlob(r, blob, convert) {
    if (!(blob instanceof Blob)) throw new TypeError('parameter 1 is not of type Blob');
    const s = state(r);
    if (s.rs === 1) fail('InvalidStateError', 'The reader is already reading');
    s.rs = 1; s.result = null; s.error = null;
    const read = ++s.read, bytes = state(blob).bytes, type = state(blob).type, n = bytes.length;
    setTimer(() => {
      if (s.read !== read) return;
      fireReader(r, 'loadstart', 0, n);
      setTimer(() => {
        if (s.read !== read) return;
        if (n) {
          fireReader(r, 'progress', n, n);
          if (s.read !== read) return;
        }
        s.result = convert(bytes, type);
        s.rs = 2;
        fireReader(r, 'load', n, n);
        if (s.rs !== 1) fireReader(r, 'loadend', n, n);
      }, 0, [], false);
    }, 0, [], false);
  }
