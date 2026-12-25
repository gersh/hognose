  // Images for scripts: `new Image()` and `<img>`. An image loads its `src` when a script sets
  // it, or, for one the parser made, when a script first asks about it (its size, `complete`,
  // `decode()`, a `load` listener, `drawImage`). The browser fetches and decodes it, and keeps
  // the picture (jsdom/src/images.rt). The scripts get only its number and size, and a `load`
  // or `error` event. One from another origin, unless CORS allows it (`crossOrigin`), taints
  // any canvas it is drawn on.
  const IMAGE_REQUEST = 8, IMAGE_CORS = 16;
  const pictures = new WeakMap();
  function picture(img) {
    let p = pictures.get(img);
    if (!p) { p = { state: 'none', n: -1, w: 0, h: 0, url: '', current: '', gen: 0, waiting: [] }; pictures.set(img, p); }
    return p;
  }
  function imageSettled(img, p, ok) {
    const waiting = p.waiting; p.waiting = [];
    dispatch(img, new Event(ok ? 'load' : 'error'));
    for (const [resolve, reject] of waiting) {
      if (ok) resolve(); else reject(new DOMException('The image could not be decoded', 'EncodingError'));
    }
  }
  function loadImage(img, again = false) {
    const p = picture(img);
    const src = img.getAttribute('src');
    if (src === null || src === '') {
      p.gen++; p.state = src === null ? 'none' : 'broken'; p.n = -1; p.w = p.h = 0; p.url = p.current = '';
      if (src === '') setTimer(() => imageSettled(img, p, false), 0, [], false);
      return;
    }
    const url = resolveURL(src, document.baseURI || pageURL);
    if (!again && p.state !== 'none' && p.url === url) return;
    const gen = ++p.gen;
    p.url = url; p.state = 'loading';
    const co = img.getAttribute('crossorigin');
    const how = IMAGE_REQUEST + (co === null ? 0 : IMAGE_CORS + (co.toLowerCase() === 'use-credentials' ? 1 : 0));
    const done = (status, type, u, body) => {
      if (p.gen !== gen) return;
      const m = /^(\d+) (\d+) (\d+)$/.exec(body);
      if (m) Object.assign(p, { state: 'ok', n: +m[1], w: +m[2], h: +m[3], current: u || url });
      else Object.assign(p, { state: 'broken', n: -1, w: 0, h: 0, current: url });
      imageSettled(img, p, !!m);
    };
    if (url === null || !request('GET', url, '', '', done, how)) {
      setTimer(() => { if (p.gen === gen) { Object.assign(p, { state: 'broken', n: -1, w: 0, h: 0 }); imageSettled(img, p, false); } }, 0, [], false);
    }
  }
  // An image the parser made, asked about: it starts loading.
  function touchImage(img) { const p = picture(img); if (p.state === 'none' && img.getAttribute('src')) loadImage(img); return p; }
  const imageEventTarget = Object.getOwnPropertyDescriptor(EventTarget.prototype, 'addEventListener').value;
  const imageOnload = Object.getOwnPropertyDescriptor(classes.HTMLElement.prototype, 'onload');
  Object.defineProperties(classes.HTMLImageElement.prototype, {
    complete: { get() { const p = touchImage(this); return p.state !== 'loading'; }, configurable: true },
    naturalWidth: { get() { return touchImage(this).w; }, configurable: true },
    naturalHeight: { get() { return touchImage(this).h; }, configurable: true },
    currentSrc: { get() { return touchImage(this).current; }, configurable: true },
    decode: {
      value() {
        const p = touchImage(this);
        if (p.state === 'ok') return Promise.resolve();
        if (p.state !== 'loading') return Promise.reject(new DOMException('The image could not be decoded', 'EncodingError'));
        return new Promise((resolve, reject) => p.waiting.push([resolve, reject]));
      },
      configurable: true,
    },
    addEventListener: {
      value(type, ...rest) {
        imageEventTarget.call(this, type, ...rest);
        if (type === 'load' || type === 'error') touchImage(this);
      },
      configurable: true, writable: true,
    },
    onload: {
      get() { return imageOnload.get.call(this); },
      set(v) { imageOnload.set.call(this, v); touchImage(this); },
      configurable: true, enumerable: true,
    },
  });
  // A script's change to `src` or `crossOrigin` loads the image again.
  function imageChanged(n, name) {
    const w = wrappers[n];
    if (!w || !(w instanceof classes.HTMLImageElement)) return;
    if (name === 'src' || (name === 'crossorigin' && picture(w).state !== 'none')) loadImage(w, true);
  }
  function Image(width, height) {
    const img = document.createElement('img');
    if (width !== undefined) img.width = width;
    if (height !== undefined) img.height = height;
    return img;
  }
  Image.prototype = classes.HTMLImageElement.prototype;
  Object.defineProperty(global, 'Image', { value: Image, writable: true, configurable: true });
  // The source `drawImage` and `createPattern` take: a canvas's (kind 0, its surface) or a
  // loaded image's (kind 1, its picture), with its size; null for one with nothing to draw yet,
  // and an `InvalidStateError` for a broken image.
  function imageSource(src) {
    if (src instanceof classes.HTMLCanvasElement) return { kind: 0, id: surface(src), w: src.width, h: src.height };
    if (src instanceof classes.HTMLImageElement) {
      const p = touchImage(src);
      if (p.state === 'broken') throw new DOMException('The image is broken', 'InvalidStateError');
      return p.state === 'ok' ? { kind: 1, id: p.n, w: p.w, h: p.h } : null;
    }
    throw new TypeError('Not an image this can draw');
  }
