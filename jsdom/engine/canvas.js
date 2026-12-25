  // `<canvas>` 2D drawing. The host keeps each canvas's pixels (jsdom/src/canvas.rt): this side
  // keeps the context's state, turns paths into polygons in device pixels (the transform applied,
  // curves made lines), and sends them as numbers, 1/64 pixels, for the host to fill.
  const CANVAS = 47;
  const NAMED_COLORS = {
    black: [0, 0, 0], white: [255, 255, 255], red: [255, 0, 0], lime: [0, 255, 0], green: [0, 128, 0],
    blue: [0, 0, 255], yellow: [255, 255, 0], cyan: [0, 255, 255], aqua: [0, 255, 255],
    magenta: [255, 0, 255], fuchsia: [255, 0, 255], gray: [128, 128, 128], grey: [128, 128, 128],
    silver: [192, 192, 192], maroon: [128, 0, 0], olive: [128, 128, 0], navy: [0, 0, 128],
    purple: [128, 0, 128], teal: [0, 128, 128], orange: [255, 165, 0], pink: [255, 192, 203],
    brown: [165, 42, 42], gold: [255, 215, 0], indigo: [75, 0, 130], violet: [238, 130, 238],
    darkgray: [169, 169, 169], darkgrey: [169, 169, 169], lightgray: [211, 211, 211],
    lightgrey: [211, 211, 211], darkred: [139, 0, 0], darkgreen: [0, 100, 0], darkblue: [0, 0, 139],
    lightblue: [173, 216, 230], steelblue: [70, 130, 180], tomato: [255, 99, 71],
    coral: [255, 127, 80], salmon: [250, 128, 114], crimson: [220, 20, 60], skyblue: [135, 206, 235],
    royalblue: [65, 105, 225], forestgreen: [34, 139, 34], seagreen: [46, 139, 87],
    slategray: [112, 128, 144], whitesmoke: [245, 245, 245], beige: [245, 245, 220],
  };
  // A CSS colour as [r, g, b, a] (a from 0 to 1), or null if it isn't one this knows.
  const parseColor = (text) => {
    const s = String(text).trim().toLowerCase();
    if (s === 'transparent') return [0, 0, 0, 0];
    if (NAMED_COLORS[s]) return [...NAMED_COLORS[s], 1];
    let m = /^#([0-9a-f]+)$/.exec(s);
    if (m) {
      const h = m[1];
      const d = (i, n) => parseInt(h.substr(i * n, n).repeat(3 - n), 16);
      if (h.length === 3 || h.length === 4) return [d(0, 1), d(1, 1), d(2, 1), h.length === 4 ? d(3, 1) / 255 : 1];
      if (h.length === 6 || h.length === 8) return [d(0, 2), d(1, 2), d(2, 2), h.length === 8 ? d(3, 2) / 255 : 1];
      return null;
    }
    m = /^(rgba?|hsla?)\(([^)]*)\)$/.exec(s);
    if (!m) return null;
    const parts = m[2].split(/[\s,/]+/).filter((p) => p !== '');
    if (parts.length < 3) return null;
    const num = (p, scale) => (p.endsWith('%') ? parseFloat(p) * scale / 100 : parseFloat(p));
    const alpha = parts.length > 3 ? Math.max(0, Math.min(1, num(parts[3], 1))) : 1;
    let rgb;
    if (m[1].startsWith('rgb')) rgb = parts.slice(0, 3).map((p) => num(p, 255));
    else {
      const h = ((parseFloat(parts[0]) % 360) + 360) % 360 / 360;
      const sat = num(parts[1], 1), l = num(parts[2], 1);
      const q = l < 0.5 ? l * (1 + sat) : l + sat - l * sat, p = 2 * l - q;
      const hue = (t) => {
        t = (t + 1) % 1;
        return t < 1 / 6 ? p + (q - p) * 6 * t : t < 1 / 2 ? q : t < 2 / 3 ? p + (q - p) * (2 / 3 - t) * 6 : p;
      };
      rgb = [hue(h + 1 / 3), hue(h), hue(h - 1 / 3)].map((v) => v * 255);
    }
    if (rgb.some((v) => Number.isNaN(v)) || Number.isNaN(alpha)) return null;
    return [...rgb.map((v) => Math.round(Math.max(0, Math.min(255, v)))), alpha];
  };
  const serializeColor = ([r, g, b, a]) => (a === 1
    ? '#' + [r, g, b].map((v) => v.toString(16).padStart(2, '0')).join('')
    : `rgba(${r}, ${g}, ${b}, ${String(Math.round(a * 1000) / 1000).replace(/^0\./, '0.')})`);

  // A gradient: its kind (0 linear, 1 radial, 2 conic), its geometry, and its stops. The host
  // paints it (jsdom/src/gradient.rt) from a ramp of 256 colours. A pattern paints nothing.
  class CanvasGradient {
    constructor(kind, g) { this._kind = kind; this._g = g; this._stops = []; }
    // The colours at 256 even positions, not premultiplied, times the global alpha.
    _ramp(alpha) {
      const out = [], st = this._stops;
      for (let i = 0; i < 256; i++) {
        const t = i / 255;
        let k = 0;
        while (k < st.length && st[k][0] <= t) k++;
        let c;
        if (k === 0) c = st[0][1];
        else if (k === st.length) c = st[k - 1][1];
        else {
          const [o0, c0] = st[k - 1], [o1, c1] = st[k];
          const f = o1 > o0 ? (t - o0) / (o1 - o0) : 1;
          c = c0.map((v, j) => v + (c1[j] - v) * f);
        }
        out.push(Math.round(c[0]), Math.round(c[1]), Math.round(c[2]), Math.round(c[3] * alpha * 255));
      }
      return out;
    }
    addColorStop(offset, color) {
      offset = Number(offset);
      if (!(offset >= 0 && offset <= 1)) throw new DOMException('The offset is outside 0 to 1', 'IndexSizeError');
      const c = parseColor(color);
      if (!c) throw new DOMException('Not a colour', 'SyntaxError');
      this._stops.push([offset, c]);
      // Stable: stops at one offset keep their order.
      this._stops.sort((a, b) => a[0] - b[0]);
    }
  }
  Object.defineProperty(CanvasGradient.prototype, Symbol.toStringTag, { value: 'CanvasGradient' });
  // A pattern: its source (a canvas, read when it is drawn with, or an image), how it repeats,
  // and its own transform.
  class CanvasPattern {
    constructor(source, repeat) { this._source = source; this._repeat = repeat; this._m = [1, 0, 0, 1, 0, 0]; }
    setTransform(m = {}) {
      const v = [m.a ?? m.m11 ?? 1, m.b ?? m.m12 ?? 0, m.c ?? m.m21 ?? 0, m.d ?? m.m22 ?? 1, m.e ?? m.m41 ?? 0, m.f ?? m.m42 ?? 0].map(Number);
      if (v.every(Number.isFinite)) this._m = v;
    }
  }
  Object.defineProperty(CanvasPattern.prototype, Symbol.toStringTag, { value: 'CanvasPattern' });
  class ImageData {
    constructor(a, b, c) {
      let data, w, h;
      if (a instanceof Uint8ClampedArray) {
        data = a; w = b >>> 0;
        if (w === 0 || data.length % 4 || (data.length / 4) % w) throw new DOMException('The data does not fit', 'IndexSizeError');
        h = c === undefined ? data.length / 4 / w : c >>> 0;
        if (h * w * 4 !== data.length) throw new DOMException('The data does not fit', 'IndexSizeError');
      } else {
        w = a >>> 0; h = b >>> 0;
        if (w === 0 || h === 0) throw new DOMException('The size is zero', 'IndexSizeError');
        data = new Uint8ClampedArray(w * h * 4);
      }
      Object.defineProperties(this, {
        width: { value: w, enumerable: true }, height: { value: h, enumerable: true },
        data: { value: data, enumerable: true }, colorSpace: { value: 'srgb', enumerable: true },
      });
    }
  }
  class TextMetrics {}

  // The CSS `font` shorthand: [style] [variant] [weight] SIZE[/LINE-HEIGHT] FAMILY, as a face
  // in the browser's order (sans, serif, mono; each regular then bold) and a size in pixels.
  const SERIF = /^(serif|times|times new roman|georgia|garamond|cambria|palatino|book antiqua|dejavu serif|freeserif)$/;
  const MONO = /^(monospace|courier|courier new|menlo|monaco|consolas|dejavu sans mono|lucida console|ui-monospace)$/;
  function parseFont(v) {
    const m = /^\s*((?:(?:italic|oblique|normal|small-caps|bold|bolder|lighter|[1-9]00|ultra-condensed|condensed|semi-condensed|semi-expanded|expanded)\s+)*)(\d*\.?\d+)(px|pt|pc|in|cm|mm|em|rem|%)(?:\s*\/\s*\S+)?\s+(\S.*?)\s*$/i.exec(v);
    if (!m) return null;
    const unit = m[3].toLowerCase();
    const n = Number(m[2]);
    const size = unit === 'px' ? n : unit === 'pt' ? n * 4 / 3 : unit === 'pc' ? n * 16 : unit === 'in' ? n * 96
      : unit === 'cm' ? n * 96 / 2.54 : unit === 'mm' ? n * 96 / 25.4 : n / (unit === '%' ? 100 : 1) * 10;
    if (!Number.isFinite(size) || size > 10000) return null;
    const bold = /\b(bold|bolder|[6-9]00)\b/i.test(m[1]);
    const first = m[4].split(',')[0].trim().replace(/^["']|["']$/g, '').toLowerCase();
    const family = SERIF.test(first) ? 2 : MONO.test(first) ? 4 : 0;
    const prefix = m[1].trim().replace(/\s+/g, ' ');
    return { text: `${prefix ? prefix + ' ' : ''}${+n.toFixed(4)}${unit} ${m[4]}`, face: family + (bold ? 1 : 0), size };
  }
  const textCache = new Map();
  // A glyph contour's points [x, y, on] as a polygon: quadratic (TrueType, with a point implied
  // between two off the curve) or cubic (CFF, controls in pairs).
  function flatten(pts, cubic) {
    const n = pts.length;
    if (!n) return [];
    const out = [];
    const steps = 6;
    if (cubic) {
      let k = pts.findIndex((p) => p[2]);
      if (k < 0) return pts.map(([x, y]) => [x, y]);
      let cur = pts[k];
      out.push([cur[0], cur[1]]);
      for (let i = 1; i <= n;) {
        const a = pts[(k + i) % n];
        if (a[2]) { out.push([a[0], a[1]]); cur = a; i += 1; continue; }
        const b = pts[(k + i + 1) % n], c = pts[(k + i + 2) % n];
        for (let s = 1; s <= steps; s++) {
          const t = s / steps, u = 1 - t;
          out.push([u * u * u * cur[0] + 3 * u * u * t * a[0] + 3 * u * t * t * b[0] + t * t * t * c[0],
            u * u * u * cur[1] + 3 * u * u * t * a[1] + 3 * u * t * t * b[1] + t * t * t * c[1]]);
        }
        cur = c; i += 3;
      }
      return out;
    }
    // Start on a point on the curve, or between the first two off it.
    let start = pts.findIndex((p) => p[2]);
    let p0;
    if (start < 0) { p0 = [(pts[0][0] + pts[1 % n][0]) / 2, (pts[0][1] + pts[1 % n][1]) / 2]; start = 0; }
    else p0 = [pts[start][0], pts[start][1]];
    out.push(p0);
    let cur = p0, ctrl = null;
    for (let i = 1; i <= n; i++) {
      const p = pts[(start + i) % n];
      if (p[2]) {
        if (ctrl) { quad(out, cur, ctrl, p, steps); ctrl = null; } else out.push([p[0], p[1]]);
        cur = [p[0], p[1]];
      } else if (ctrl) {
        const mid = [(ctrl[0] + p[0]) / 2, (ctrl[1] + p[1]) / 2];
        quad(out, cur, ctrl, mid, steps);
        cur = mid; ctrl = p;
      } else ctrl = p;
    }
    if (ctrl) quad(out, cur, ctrl, p0, steps);
    return out;
  }
  function quad(out, a, c, b, steps) {
    for (let s = 1; s <= steps; s++) {
      const t = s / steps, u = 1 - t;
      out.push([u * u * a[0] + 2 * u * t * c[0] + t * t * b[0], u * u * a[1] + 2 * u * t * c[1] + t * t * b[1]]);
    }
  }

  const MAX_POINTS = 100000;
  // Whether something from another origin was drawn on the canvas.
  const tainted = (c) => dom(CANVAS, surface(c), 8, 0, '') === 1;
  const finite = (...v) => v.every((x) => Number.isFinite(x));
  const STATE = ['fillStyle', 'strokeStyle', 'globalAlpha', 'lineWidth', 'lineCap', 'lineJoin', 'miterLimit',
    'font', 'textAlign', 'textBaseline', 'globalCompositeOperation', 'shadowBlur', 'shadowColor',
    'shadowOffsetX', 'shadowOffsetY', 'imageSmoothingEnabled', 'direction', 'lineDashOffset'];
  const contexts = new WeakMap();
  // globalCompositeOperation's values, as the host numbers them (jsdom/src/composite.rt), and
  // the one each canvas's surface has.
  const OPERATORS = { 'source-over': 0, 'source-in': 1, 'source-out': 2, 'source-atop': 3, 'destination-over': 4,
    'destination-in': 5, 'destination-out': 6, 'destination-atop': 7, lighter: 8, copy: 9, xor: 10, multiply: 11,
    screen: 12, overlay: 13, darken: 14, lighten: 15, 'color-dodge': 16, 'color-burn': 17, 'hard-light': 18,
    difference: 19, exclusion: 20,
    hue: 21, saturation: 22, color: 23, luminosity: 24 };
  // The canvas's pixels as a PNG file (jsdom/src/encode.rt), or null if it has none.
  const pngOf = (c) => {
    if (!c.width || !c.height) return null;
    const words = doml(CANVAS, surface(c), 13, 0, '');
    if (!words || !words.length) return null;
    const n = words[0] >>> 0;
    const bytes = new Uint8Array(n);
    for (let i = 0; i < n; i++) bytes[i] = (words[1 + (i >> 2)] >>> ((i & 3) * 8)) & 255;
    return n ? bytes : null;
  };
  const sentOps = new WeakMap(), sentShadows = new WeakMap(), sentRules = new WeakMap();
  // A CanvasFillRule argument: 'nonzero' when left out, and a TypeError for any other string.
  const fillRule = (v) => {
    if (v === undefined) return 'nonzero';
    v = String(v);
    if (v !== 'nonzero' && v !== 'evenodd') throw new TypeError(`'${v}' is not a valid CanvasFillRule`);
    return v;
  };
  // The radii of three box blurs that together come near a Gaussian of deviation `sigma`.
  const boxes = (sigma) => {
    if (sigma < 0.5) return [0, 0, 0];
    const ideal = Math.sqrt(12 * sigma * sigma / 3 + 1);
    let lo = Math.floor(ideal);
    if (lo % 2 === 0) lo--;
    const m = Math.round((12 * sigma * sigma - 3 * lo * lo - 12 * lo - 9) / (-4 * lo - 4));
    return [0, 1, 2].map((i) => Math.min(512, ((i < m ? lo : lo + 2) - 1) / 2));
  };

  class CanvasRenderingContext2D {
    constructor(canvas) {
      this._canvas = canvas;
      this._defaults();
    }
    // The state a context starts with, and goes back to when its canvas is resized or reset.
    _defaults() {
      this._m = [1, 0, 0, 1, 0, 0];
      this._clips = [];
      this._paths = [];
      this._stack = [];
      this._dash = [];
      Object.assign(this, {
        _fill: '#000000', _stroke: '#000000', _alpha: 1, _width: 1, lineCap: 'butt', lineJoin: 'miter',
        miterLimit: 10, _font: '10px sans-serif', _face: null, textAlign: 'start', textBaseline: 'alphabetic',
        _op: 'source-over', _sblur: 0, _scolor: 'rgba(0, 0, 0, 0)', _sx: 0, _sy: 0, imageSmoothingEnabled: true, direction: 'inherit', lineDashOffset: 0,
      });
    }
    get canvas() { return this._canvas; }
    get shadowColor() { return this._scolor; }
    set shadowColor(v) { const c = parseColor(v); if (c) this._scolor = serializeColor(c); }
    get shadowBlur() { return this._sblur; }
    set shadowBlur(v) { v = Number(v); if (Number.isFinite(v) && v >= 0) this._sblur = v; }
    get shadowOffsetX() { return this._sx; }
    set shadowOffsetX(v) { v = Number(v); if (Number.isFinite(v)) this._sx = v; }
    get shadowOffsetY() { return this._sy; }
    set shadowOffsetY(v) { v = Number(v); if (Number.isFinite(v)) this._sy = v; }
    // The shadow as the host takes it: none, or its colour, offset and three box radii.
    _shadow() {
      const c = parseColor(this._scolor);
      if (!c || !c[3] || (!this._sblur && !this._sx && !this._sy)) return '0';
      return [1, c[0], c[1], c[2], Math.round(c[3] * 255), Math.round(this._sx), Math.round(this._sy), ...boxes(this._sblur / 2)].join(' ');
    }
    get globalCompositeOperation() { return this._op; }
    set globalCompositeOperation(v) { if (Object.hasOwn(OPERATORS, String(v))) this._op = String(v); }
    get fillStyle() { return this._fill; }
    set fillStyle(v) { const s = this._style(v); if (s !== null) this._fill = s; }
    get strokeStyle() { return this._stroke; }
    set strokeStyle(v) { const s = this._style(v); if (s !== null) this._stroke = s; }
    _style(v) {
      if (v instanceof CanvasGradient || v instanceof CanvasPattern) return v;
      const c = parseColor(v);
      return c ? serializeColor(c) : null;
    }
    get globalAlpha() { return this._alpha; }
    set globalAlpha(v) { v = Number(v); if (v >= 0 && v <= 1) this._alpha = v; }
    get lineWidth() { return this._width; }
    set lineWidth(v) { v = Number(v); if (Number.isFinite(v) && v > 0) this._width = v; }
    getContextAttributes() { return { alpha: true, colorSpace: 'srgb', desynchronized: false, willReadFrequently: false }; }

    save() {
      const s = { m: this._m.slice(), dash: this._dash.slice(), clips: this._clips, _fill: this._fill, _stroke: this._stroke, _alpha: this._alpha, _width: this._width };
      for (const k of STATE) if (!(('_' + k) in s) && k !== 'fillStyle' && k !== 'strokeStyle' && k !== 'globalAlpha' && k !== 'lineWidth') s[k] = this[k];
      this._stack.push(s);
    }
    restore() {
      const s = this._stack.pop();
      if (!s) return;
      this._m = s.m; this._dash = s.dash;
      for (const k of Object.keys(s)) if (k !== 'm' && k !== 'dash' && k !== 'clips') this[k] = s[k];
      if (s.clips !== this._clips) {
        // The host keeps one clip: made again from the paths that make the restored one.
        this._clips = s.clips;
        dom(CANVAS, surface(this._canvas), 9, 0, '0');
        for (const [polys, rule] of this._clips) this._sendClip(polys, rule);
      }
    }
    _sendClip(polys, rule) {
      const out = [];
      let count = 0;
      for (const poly of polys) {
        if (poly.length < 3) continue;
        for (let i = 0; i < poly.length && count < MAX_POINTS; i++, count++) {
          out.push(Math.round(poly[i][0] * 64), Math.round(poly[i][1] * 64), i === poly.length - 1 ? 1 : 0);
        }
      }
      dom(CANVAS, surface(this._canvas), 9, 0, out.length ? (rule === 'evenodd' ? '3 ' : '1 ') + out.join(' ') : '2');
    }
    reset() {
      Object.assign(this, new CanvasRenderingContext2D(this._canvas));
      surface(this._canvas, true);
    }
    isContextLost() { return false; }

    // The transform.
    _apply(a, b, c, d, e, f) {
      const [m0, m1, m2, m3, m4, m5] = this._m;
      this._m = [m0 * a + m2 * b, m1 * a + m3 * b, m0 * c + m2 * d, m1 * c + m3 * d, m0 * e + m2 * f + m4, m1 * e + m3 * f + m5];
    }
    transform(a, b, c, d, e, f) { if (finite(a, b, c, d, e, f)) this._apply(a, b, c, d, e, f); }
    setTransform(a = 1, b = 0, c = 0, d = 1, e = 0, f = 0) {
      if (typeof a === 'object' && a !== null) ({ a = 1, b = 0, c = 0, d = 1, e = 0, f = 0 } = a);
      if (finite(a, b, c, d, e, f)) this._m = [a, b, c, d, e, f].map(Number);
    }
    resetTransform() { this._m = [1, 0, 0, 1, 0, 0]; }
    getTransform() { const [a, b, c, d, e, f] = this._m; return typeof DOMMatrix === 'function' ? new DOMMatrix([a, b, c, d, e, f]) : { a, b, c, d, e, f }; }
    translate(x, y) { if (finite(x, y)) this._apply(1, 0, 0, 1, x, y); }
    scale(x, y) { if (finite(x, y)) this._apply(x, 0, 0, y, 0, 0); }
    rotate(t) { if (finite(t)) this._apply(Math.cos(t), Math.sin(t), -Math.sin(t), Math.cos(t), 0, 0); }
    _point(x, y) { const m = this._m; return [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]]; }

    // Paths: subpaths of points in device pixels, each with whether it is closed.
    beginPath() { this._paths = []; }
    _last() { return this._paths[this._paths.length - 1]; }
    _add(p) {
      let sub = this._last();
      if (!sub || sub.closed) { sub = { points: [], closed: false }; this._paths.push(sub); }
      if (sub.points.length < MAX_POINTS) sub.points.push(p);
    }
    moveTo(x, y) { if (finite(x, y)) this._paths.push({ points: [this._point(x, y)], closed: false }); }
    lineTo(x, y) { if (finite(x, y)) this._add(this._point(x, y)); }
    closePath() {
      const sub = this._last();
      if (sub && sub.points.length) { sub.closed = true; this._paths.push({ points: [sub.points[0]], closed: false }); }
    }
    rect(x, y, w, h) {
      if (!finite(x, y, w, h)) return;
      this.moveTo(x, y); this.lineTo(x + w, y); this.lineTo(x + w, y + h); this.lineTo(x, y + h); this.closePath();
    }
    roundRect(x, y, w, h, r = 0) {
      const rad = Math.max(0, Math.min(Number(Array.isArray(r) ? r[0] ?? 0 : (typeof r === 'object' ? r.x ?? 0 : r)), Math.abs(w) / 2, Math.abs(h) / 2));
      if (!finite(x, y, w, h, rad)) return;
      if (rad === 0) return this.rect(x, y, w, h);
      this.moveTo(x + rad, y);
      this.arcTo(x + w, y, x + w, y + h, rad); this.arcTo(x + w, y + h, x, y + h, rad);
      this.arcTo(x, y + h, x, y, rad); this.arcTo(x, y, x + w, y, rad);
      this.closePath();
    }
    _cursor() {
      // The last point in user space, for curves (the inverse of the transform).
      const sub = this._last();
      if (!sub || !sub.points.length) return null;
      const [px, py] = sub.points[sub.points.length - 1];
      const [a, b, c, d, e, f] = this._m;
      const det = a * d - b * c;
      if (!det) return null;
      return [(d * (px - e) - c * (py - f)) / det, (a * (py - f) - b * (px - e)) / det];
    }
    _steps(len) { return Math.max(4, Math.min(512, Math.ceil(len * Math.sqrt(Math.abs(this._m[0] * this._m[3] - this._m[1] * this._m[2]))))); }
    quadraticCurveTo(cx, cy, x, y) {
      if (!finite(cx, cy, x, y)) return;
      const p0 = this._cursor();
      if (!p0) { this.moveTo(cx, cy); return this.lineTo(x, y); }
      const n = this._steps(Math.hypot(cx - p0[0], cy - p0[1]) + Math.hypot(x - cx, y - cy));
      for (let i = 1; i <= n; i++) {
        const t = i / n, u = 1 - t;
        this._add(this._point(u * u * p0[0] + 2 * u * t * cx + t * t * x, u * u * p0[1] + 2 * u * t * cy + t * t * y));
      }
    }
    bezierCurveTo(c1x, c1y, c2x, c2y, x, y) {
      if (!finite(c1x, c1y, c2x, c2y, x, y)) return;
      const p0 = this._cursor();
      if (!p0) { this.moveTo(c1x, c1y); return this.lineTo(x, y); }
      const n = this._steps(Math.hypot(c1x - p0[0], c1y - p0[1]) + Math.hypot(c2x - c1x, c2y - c1y) + Math.hypot(x - c2x, y - c2y));
      for (let i = 1; i <= n; i++) {
        const t = i / n, u = 1 - t;
        const k0 = u * u * u, k1 = 3 * u * u * t, k2 = 3 * u * t * t, k3 = t * t * t;
        this._add(this._point(k0 * p0[0] + k1 * c1x + k2 * c2x + k3 * x, k0 * p0[1] + k1 * c1y + k2 * c2y + k3 * y));
      }
    }
    ellipse(x, y, rx, ry, rot, a0, a1, ccw = false) {
      if (!finite(x, y, rx, ry, rot, a0, a1)) return;
      if (rx < 0 || ry < 0) throw new DOMException('The radius is negative', 'IndexSizeError');
      let sweep = a1 - a0;
      const full = 2 * Math.PI;
      if (!ccw && sweep >= full) sweep = full;
      else if (ccw && -sweep >= full) sweep = -full;
      else if (!ccw) sweep = ((sweep % full) + full) % full;
      else sweep = -((((-sweep) % full) + full) % full);
      const n = Math.max(2, Math.ceil(this._steps(Math.max(rx, ry) * Math.abs(sweep)) ));
      const cr = Math.cos(rot), sr = Math.sin(rot);
      for (let i = 0; i <= n; i++) {
        const t = a0 + sweep * i / n;
        const ex = rx * Math.cos(t), ey = ry * Math.sin(t);
        const p = this._point(x + ex * cr - ey * sr, y + ex * sr + ey * cr);
        if (i === 0 && (!this._last() || this._last().closed)) this._paths.push({ points: [p], closed: false });
        else this._add(p);
      }
    }
    arc(x, y, r, a0, a1, ccw = false) { this.ellipse(x, y, r, r, 0, a0, a1, ccw); }
    arcTo(x1, y1, x2, y2, r) {
      if (!finite(x1, y1, x2, y2, r)) return;
      if (r < 0) throw new DOMException('The radius is negative', 'IndexSizeError');
      const p0 = this._cursor();
      if (!p0) return this.moveTo(x1, y1);
      const [x0, y0] = p0;
      const v1 = [x0 - x1, y0 - y1], v2 = [x2 - x1, y2 - y1];
      const l1 = Math.hypot(...v1), l2 = Math.hypot(...v2);
      const cross = v1[0] * v2[1] - v1[1] * v2[0];
      if (r === 0 || l1 === 0 || l2 === 0 || Math.abs(cross) < 1e-9) return this.lineTo(x1, y1);
      const angle = Math.acos(Math.max(-1, Math.min(1, (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2))));
      const dist = r / Math.tan(angle / 2);
      const t1 = [x1 + v1[0] / l1 * dist, y1 + v1[1] / l1 * dist], t2 = [x1 + v2[0] / l2 * dist, y1 + v2[1] / l2 * dist];
      const bis = [v1[0] / l1 + v2[0] / l2, v1[1] / l1 + v2[1] / l2], bl = Math.hypot(...bis);
      const cd = r / Math.sin(angle / 2);
      const c = [x1 + bis[0] / bl * cd, y1 + bis[1] / bl * cd];
      this.lineTo(t1[0], t1[1]);
      const s = Math.atan2(t1[1] - c[1], t1[0] - c[0]), e = Math.atan2(t2[1] - c[1], t2[0] - c[0]);
      this.arc(c[0], c[1], r, s, e, cross > 0);
    }

    // Drawing.
    _color(style) {
      if (style instanceof CanvasGradient) {
        if (!style._stops.length) return [0, 0, 0, 0];
        // The inverse of the transform: device pixels to the gradient's space.
        const inv = this._inverse();
        if (!inv) return [0, 0, 0, 0];
        const head = [style._kind, ...inv.map((v) => fix(v, 1048576)), ...style._g.map((v) => fix(v, 65536)),
          ...style._ramp(this._alpha)];
        head.paint = 7;
        return head;
      }
      if (style instanceof CanvasPattern) {
        // Device pixels to the pattern's own: through the transform, then the pattern's.
        const inv = this._inverse(), pm = style._m, det = pm[0] * pm[3] - pm[1] * pm[2];
        if (!inv || !det) return [0, 0, 0, 0];
        const pinv = [pm[3] / det, -pm[1] / det, -pm[2] / det, pm[0] / det, (pm[2] * pm[5] - pm[3] * pm[4]) / det, (pm[1] * pm[4] - pm[0] * pm[5]) / det];
        const im = style._source;
        const head = [im.kind, im.id, 0, 0, im.w, im.h, ...compose(pinv, inv).map((v) => fix(v, 1048576)),
          Math.round(this._alpha * 255), style._repeat, this.imageSmoothingEnabled ? 1 : 0];
        head.paint = 5;
        return head;
      }
      let c = parseColor(style);
      c = c || [0, 0, 0, 1];
      return [c[0], c[1], c[2], Math.round(c[3] * this._alpha * 255)];
    }
    _send(b, head, polygons, rule = 'nonzero') {
      if (head.paint) b = head.paint;
      const odd = rule === 'evenodd' ? '1' : '0';
      if (sentRules.get(this._canvas) !== odd) { dom(CANVAS, surface(this._canvas), 12, 0, odd); sentRules.set(this._canvas, odd); }
      // The host keeps the operator its surface draws with.
      const op = OPERATORS[this._op];
      if (sentOps.get(this._canvas) !== op) { dom(CANVAS, surface(this._canvas), 10, 0, String(op)); sentOps.set(this._canvas, op); }
      const shadow = this._shadow();
      if (sentShadows.get(this._canvas) !== shadow) { dom(CANVAS, surface(this._canvas), 11, 0, shadow); sentShadows.set(this._canvas, shadow); }
      const out = [...head];
      let count = 0;
      for (const poly of polygons) {
        if (poly.length < 3) continue;
        for (let i = 0; i < poly.length && count < MAX_POINTS; i++, count++) {
          out.push(Math.round(poly[i][0] * 64), Math.round(poly[i][1] * 64), i === poly.length - 1 ? 1 : 0);
        }
      }
      if (out.length > head.length) dom(CANVAS, surface(this._canvas), b, 0, out.join(' '));
    }
    // The stroke of subpaths (in device pixels) as polygons, in the line's width, caps, joins
    // and dashes, all scaled by the transform.
    _strokeOf(subs) {
      const k = Math.sqrt(Math.abs(this._m[0] * this._m[3] - this._m[1] * this._m[2]));
      const dash = this._dash.reduce((a, b) => a + b, 0) > 0 ? this._dash.map((v) => v * k) : [];
      return strokePolygons(dash.length ? dashed(subs, dash, this.lineDashOffset * k) : subs, this._width * k,
        this.lineCap, this.lineJoin, this.miterLimit);
    }
    _fillPolygons() { return this._paths.filter((s) => s.points.length >= 3).map((s) => s.points); }
    fill(a, b) {
      const path = a instanceof Path2D ? a : null;
      const rule = fillRule(path ? b : a);
      const polys = path ? path._polygons(this) : this._fillPolygons();
      this._send(1, this._color(this._fill), polys, rule);
    }
    stroke(a) {
      const subs = a instanceof Path2D ? a._subpaths(this) : this._paths;
      this._send(1, this._color(this._stroke), this._strokeOf(subs));
    }
    // The clip is where it was and where the path (or Path2D) covers, until `restore`.
    clip(a, b) {
      const path = a instanceof Path2D ? a : null;
      const rule = fillRule(path ? b : a);
      const polys = path ? path._polygons(this) : this._fillPolygons();
      this._clips = [...this._clips, [polys, rule]];
      this._sendClip(polys, rule);
    }
    isPointInPath(a, b, c, d) {
      const path = a instanceof Path2D ? a : null;
      const [x, y, rule] = path ? [b, c, fillRule(d)] : [a, b, fillRule(c)];
      const polys = path ? path._polygons(this) : this._fillPolygons();
      let wind = 0;
      for (const p of polys) wind += rule === 'evenodd' ? Math.abs(winding(p, x, y)) : winding(p, x, y);
      return rule === 'evenodd' ? wind % 2 === 1 : wind !== 0;
    }
    isPointInStroke() { return false; }
    _box(x, y, w, h) { return [this._point(x, y), this._point(x + w, y), this._point(x + w, y + h), this._point(x, y + h)]; }
    fillRect(x, y, w, h) { if (finite(x, y, w, h) && w && h) this._send(1, this._color(this._fill), [this._box(x, y, w, h)]); }
    clearRect(x, y, w, h) { if (finite(x, y, w, h) && w && h) this._send(2, [0, 0, 0, 0], [this._box(x, y, w, h)]); }
    strokeRect(x, y, w, h) {
      if (!finite(x, y, w, h)) return;
      const p = this._box(x, y, w, h);
      this._send(1, this._color(this._stroke), this._strokeOf([{ points: p, closed: true }]));
    }
    setLineDash(v) { if (Array.isArray(v) && v.every((x) => Number.isFinite(x) && x >= 0)) this._dash = v.length % 2 ? [...v, ...v] : [...v]; }
    getLineDash() { return this._dash.slice(); }
    // Text: the host lays it out in the browser's fonts (glyph outlines, CANVAS 6), and this
    // side places the outlines (alignment, baseline, maxWidth, the transform) and fills them as
    // paths. Without fonts nothing is drawn, and the width is a guess from the size.
    get font() { return this._font; }
    set font(v) { const f = parseFont(String(v)); if (f) { this._font = f.text; this._face = f; } }
    _layout(text) {
      const f = this._face || parseFont('10px sans-serif');
      const key = f.face + ' ' + f.size + ' ' + text;
      const hit = textCache.get(key);
      if (hit) return hit;
      const cps = [];
      for (const ch of text) { if (cps.length < 4096) cps.push(ch.codePointAt(0)); }
      const raw = doml(CANVAS, 0, 6, 0, `${f.face} ${Math.round(f.size * 64)} ${cps.join(' ')}`) || [];
      const v = raw.map((x) => x | 0);
      let out;
      if (v.length < 4) {
        out = { width: cps.length * f.size * 0.5, ascent: f.size * 0.8, descent: f.size * 0.2, glyphs: [], guessed: true,
          emTop: f.size * 0.8, emBottom: f.size * 0.2 };
      } else {
        // The ascent and descent in whole pixels, as Chromium keeps a font's.
        // The em box's top and bottom: the em split as the ascent and descent are (for the
        // `top` and `middle` baselines).
        const sum = v[1] + v[2];
        out = { width: v[0] / 64, ascent: Math.round(v[1] / 64), descent: Math.round(v[2] / 64), glyphs: [],
          emTop: sum > 0 ? f.size * v[1] / sum : f.size * 0.8, emBottom: sum > 0 ? f.size * v[2] / sum : f.size * 0.2 };
        let k = 4;
        for (let g = 0; g < v[3] && k < v.length; g++) {
          const pen = v[k++] / 64, cubic = v[k++] === 1, nc = v[k++];
          const ends = v.slice(k, k + nc); k += nc;
          const np = v[k++];
          const pts = [];
          for (let i = 0; i < np; i++, k += 3) pts.push([v[k] / 64, v[k + 1] / 64, v[k + 2] === 1]);
          out.glyphs.push({ pen, cubic, ends, pts });
        }
      }
      if (textCache.size > 256) textCache.clear();
      textCache.set(key, out);
      return out;
    }
    // The contours of `text` at (x, y), as subpaths in device pixels.
    _textPaths(text, x, y, maxWidth) {
      const l = this._layout(String(text).replace(/[\t\n\f\r]/g, ' '));
      let sx = 1;
      if (maxWidth !== undefined && Number.isFinite(maxWidth) && maxWidth >= 0 && l.width > maxWidth) sx = l.width ? maxWidth / l.width : 0;
      const w = l.width * sx;
      const rtl = this.direction === 'rtl';
      const a = this.textAlign;
      const dx = a === 'center' ? -w / 2 : (a === 'right' || (a === 'end' && !rtl) || (a === 'start' && rtl)) ? -w : 0;
      const b = this.textBaseline;
      const dy = b === 'top' ? l.emTop : b === 'hanging' ? l.ascent * 0.8 : b === 'middle' ? (l.emTop - l.emBottom) / 2
        : (b === 'bottom' || b === 'ideographic') ? -l.descent : 0;
      const subs = [];
      for (const g of l.glyphs) {
        let first = 0;
        for (const end of g.ends) {
          const c = g.pts.slice(first, end);
          first = end;
          const flat = flatten(c, g.cubic);
          if (flat.length < 2) continue;
          subs.push({ points: flat.map(([px, py]) => this._point(x + dx + (g.pen + px) * sx, y + dy - py)), closed: true });
        }
      }
      return { subs, layout: l };
    }
    fillText(text, x, y, maxWidth) {
      if (!finite(x, y)) return;
      const { subs } = this._textPaths(text, x, y, maxWidth);
      this._send(1, this._color(this._fill), subs.map((s) => s.points));
    }
    strokeText(text, x, y, maxWidth) {
      if (!finite(x, y)) return;
      const { subs } = this._textPaths(text, x, y, maxWidth);
      this._send(1, this._color(this._stroke), this._strokeOf(subs));
    }
    measureText(text) {
      const l = this._layout(String(text).replace(/[\t\n\f\r]/g, ' '));
      // Each glyph's bounds in whole pixels (its curves', not its control points'), at its pen.
      let left = Infinity, right = -Infinity, top = -Infinity, bottom = Infinity;
      for (const g of l.glyphs) {
        let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity, first = 0;
        for (const end of g.ends) {
          for (const [px, py] of flatten(g.pts.slice(first, end), g.cubic)) {
            x0 = Math.min(x0, px); x1 = Math.max(x1, px); y0 = Math.min(y0, py); y1 = Math.max(y1, py);
          }
          first = end;
        }
        if (x0 === Infinity) continue;
        left = Math.min(left, g.pen + Math.floor(x0)); right = Math.max(right, g.pen + Math.ceil(x1));
        top = Math.max(top, Math.ceil(y1)); bottom = Math.min(bottom, Math.floor(y0));
      }
      if (left === Infinity) { left = 0; right = l.guessed ? l.width : 0; top = l.guessed ? l.ascent : 0; bottom = l.guessed ? -l.descent : 0; }
      const t = new TextMetrics();
      Object.assign(t, { width: l.width, actualBoundingBoxLeft: -left, actualBoundingBoxRight: right,
        actualBoundingBoxAscent: top, actualBoundingBoxDescent: -bottom,
        fontBoundingBoxAscent: l.ascent, fontBoundingBoxDescent: l.descent });
      return t;
    }
    createLinearGradient(x0, y0, x1, y1) {
      [x0, y0, x1, y1] = [x0, y0, x1, y1].map(Number);
      if (!finite(x0, y0, x1, y1)) throw new TypeError('A gradient needs finite numbers');
      return new CanvasGradient(0, [x0, y0, x1, y1, 0, 0]);
    }
    createRadialGradient(x0, y0, r0, x1, y1, r1) {
      [x0, y0, r0, x1, y1, r1] = [x0, y0, r0, x1, y1, r1].map(Number);
      if (!finite(x0, y0, r0, x1, y1, r1)) throw new TypeError('A gradient needs finite numbers');
      if (r0 < 0 || r1 < 0) throw new DOMException('A radius is negative', 'IndexSizeError');
      return new CanvasGradient(1, [x0, y0, r0, x1, y1, r1]);
    }
    createConicGradient(angle, x, y) {
      [angle, x, y] = [angle, x, y].map(Number);
      if (!finite(angle, x, y)) throw new TypeError('A gradient needs finite numbers');
      return new CanvasGradient(2, [angle, x, y, 0, 0, 0]);
    }
    createPattern(image, repetition) {
      const im = imageSource(image);
      const r = repetition === null || repetition === undefined ? 'repeat' : String(repetition);
      const mode = { '': 1, repeat: 1, 'repeat-x': 2, 'repeat-y': 3, 'no-repeat': 4 }[r];
      if (mode === undefined) throw new DOMException('Not a repetition', 'SyntaxError');
      if (!im || !im.w || !im.h) return null;
      return new CanvasPattern(im, mode);
    }
    createImageData(a, b) {
      if (a instanceof ImageData) return new ImageData(a.width, a.height);
      return new ImageData(Math.abs(Math.trunc(a)), Math.abs(Math.trunc(b)));
    }
    getImageData(x, y, w, h) {
      [x, y, w, h] = [x, y, w, h].map((v) => Math.trunc(Number(v)));
      if (!w || !h) throw new DOMException('The size is zero', 'IndexSizeError');
      if (w < 0) { x += w; w = -w; }
      if (h < 0) { y += h; h = -h; }
      const img = new ImageData(w, h);
      const px = doml(CANVAS, surface(this._canvas), 3, 0, `${x} ${y} ${w} ${h}`);
      if (px === null && tainted(this._canvas)) throw new DOMException('The canvas has pixels from another origin', 'SecurityError');
      for (let i = 0; px && i < px.length && i * 4 < img.data.length; i++) {
        const v = px[i];
        img.data[i * 4] = v & 255; img.data[i * 4 + 1] = (v >>> 8) & 255;
        img.data[i * 4 + 2] = (v >>> 16) & 255; img.data[i * 4 + 3] = (v >>> 24) & 255;
      }
      return img;
    }
    putImageData(img, dx, dy, sx = 0, sy = 0, sw = img.width, sh = img.height) {
      if (!(img instanceof ImageData)) throw new TypeError('Not an ImageData');
      [dx, dy, sx, sy, sw, sh] = [dx, dy, sx, sy, sw, sh].map((v) => Math.trunc(Number(v)));
      if (sw < 0) { sx += sw; sw = -sw; }
      if (sh < 0) { sy += sh; sh = -sh; }
      const x0 = Math.max(0, sx), y0 = Math.max(0, sy);
      const x1 = Math.min(img.width, sx + sw), y1 = Math.min(img.height, sy + sh);
      if (x1 <= x0 || y1 <= y0) return;
      const out = [dx + x0, dy + y0, x1 - x0, y1 - y0];
      for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) {
        const i = (y * img.width + x) * 4;
        out.push(img.data[i], img.data[i + 1], img.data[i + 2], img.data[i + 3]);
      }
      dom(CANVAS, surface(this._canvas), 4, 0, out.join(' '));
    }
    drawImage(src, ...a) {
      const im = imageSource(src);
      if (!im || !im.w || !im.h) return;
      let [sx, sy, sw, sh, dx, dy, dw, dh] = a.length >= 8 ? a : a.length >= 4 ? [0, 0, im.w, im.h, ...a.slice(0, 4)] : [0, 0, im.w, im.h, a[0], a[1], im.w, im.h];
      [sx, sy, sw, sh, dx, dy, dw, dh] = [sx, sy, sw, sh, dx, dy, dw, dh].map(Number);
      if (!finite(sx, sy, sw, sh, dx, dy, dw, dh) || !sw || !sh || !dw || !dh) return;
      if (sw < 0) { sx += sw; sw = -sw; }
      if (sh < 0) { sy += sh; sh = -sh; }
      if (dw < 0) { dx += dw; dw = -dw; }
      if (dh < 0) { dy += dh; dh = -dh; }
      // The source rectangle clipped to the picture, and the destination with it.
      const kx = dw / sw, ky = dh / sh;
      const x0 = Math.max(sx, 0), y0 = Math.max(sy, 0), x1 = Math.min(sx + sw, im.w), y1 = Math.min(sy + sh, im.h);
      if (x1 <= x0 || y1 <= y0) return;
      dx += (x0 - sx) * kx; dy += (y0 - sy) * ky; dw = (x1 - x0) * kx; dh = (y1 - y0) * ky;
      [sx, sy, sw, sh] = [x0, y0, x1 - x0, y1 - y0];
      // The whole pixels around it go to the host, and the transform from device pixels to them.
      const rx = Math.floor(sx), ry = Math.floor(sy), rw = Math.ceil(sx + sw) - rx, rh = Math.ceil(sy + sh) - ry;
      const inv = this._inverse();
      if (!inv) return;
      const to = [sw / dw, 0, 0, sh / dh, sx - rx - dx * sw / dw, sy - ry - dy * sh / dh];
      const head = [im.kind, im.id, rx, ry, rw, rh, ...compose(to, inv).map((v) => fix(v, 1048576)),
        Math.round(this._alpha * 255), 0, this.imageSmoothingEnabled ? 1 : 0];
      this._send(5, head, [this._box(dx, dy, dw, dh)]);
    }
    _inverse() {
      const [a, b, c, d, e, f] = this._m, det = a * d - b * c;
      if (!det) return null;
      return [d / det, -b / det, -c / det, a / det, (c * f - d * e) / det, (b * e - a * f) / det];
    }
  }

  // `m` after `n`, as transforms [a, b, c, d, e, f].
  const compose = (m, n) => [m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3],
    m[1] * n[2] + m[3] * n[3], m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5]];
  const fix = (v, s) => Math.max(-4e18, Math.min(4e18, Math.round(v * s)));

  // The winding number of polygon `p` around the point.
  const winding = (p, x, y) => {
    let w = 0;
    for (let i = 0; i < p.length; i++) {
      const [ax, ay] = p[i], [bx, by] = p[(i + 1) % p.length];
      if (ay <= y) { if (by > y && (bx - ax) * (y - ay) - (x - ax) * (by - ay) > 0) w++; }
      else if (by <= y && (bx - ax) * (y - ay) - (x - ax) * (by - ay) < 0) w--;
    }
    return w;
  };
  const area = (p) => { let s = 0; for (let i = 0; i < p.length; i++) { const [ax, ay] = p[i], [bx, by] = p[(i + 1) % p.length]; s += ax * by - bx * ay; } return s; };
  // Wound one way, so that the nonzero rule makes their union.
  const wound = (p) => (area(p) < 0 ? p.reverse() : p);
  const disc = (c, r) => {
    const n = Math.max(8, Math.min(64, Math.ceil(r * 2)));
    const out = [];
    for (let i = 0; i < n; i++) out.push([c[0] + r * Math.cos(2 * Math.PI * i / n), c[1] + r * Math.sin(2 * Math.PI * i / n)]);
    return out;
  };
  // A stroke as polygons: a rectangle along each segment, and the joins and caps. A round join
  // or cap is a disc. A miter join is the corner past the outer edges, if it is no longer than
  // `miterLimit` half-widths, and else a bevel: the triangle between them. All are wound one way,
  // so that the nonzero rule fills their union.
  const strokePolygons = (subs, width, cap, join, miterLimit = 10) => {
    const h = width / 2;
    const out = [];
    for (const sub of subs) {
      // Without repeated points, which have no direction.
      const pts = sub.points.filter((p, i, a) => i === 0 || p[0] !== a[i - 1][0] || p[1] !== a[i - 1][1]);
      if (sub.closed && pts.length > 1 && pts[0][0] === pts[pts.length - 1][0] && pts[0][1] === pts[pts.length - 1][1]) pts.pop();
      if (pts.length < 2) {
        // A zero-length subpath: a dot for round or square caps.
        if (pts.length === 1 && !sub.closed && cap === 'round') out.push(wound(disc(pts[0], h)));
        else if (pts.length === 1 && !sub.closed && cap === 'square') { const [x, y] = pts[0]; out.push(wound([[x - h, y - h], [x + h, y - h], [x + h, y + h], [x - h, y + h]])); }
        continue;
      }
      const n = sub.closed ? pts.length : pts.length - 1;
      const normal = (i) => {
        const a = pts[i], b = pts[(i + 1) % pts.length];
        const dx = b[0] - a[0], dy = b[1] - a[1], len = Math.hypot(dx, dy);
        return [-dy / len * h, dx / len * h, dx / len, dy / len];
      };
      for (let i = 0; i < n; i++) {
        let a = pts[i], b = pts[(i + 1) % pts.length];
        const [nx, ny, ux, uy] = normal(i);
        if (!sub.closed && cap === 'square') {
          if (i === 0) a = [a[0] - ux * h, a[1] - uy * h];
          if (i === n - 1) b = [b[0] + ux * h, b[1] + uy * h];
        }
        out.push(wound([[a[0] + nx, a[1] + ny], [b[0] + nx, b[1] + ny], [b[0] - nx, b[1] - ny], [a[0] - nx, a[1] - ny]]));
      }
      // The joins: at every point of a closed subpath, else between its segments.
      for (let j = sub.closed ? 0 : 1; j < (sub.closed ? pts.length : pts.length - 1); j++) {
        const p = pts[j];
        const [ax, ay, aux, auy] = normal((j - 1 + pts.length) % pts.length), [bx, by, bux, buy] = normal(j);
        const cross = aux * buy - auy * bux;
        if (join === 'round') { if (h > 0.25) out.push(wound(disc(p, h))); continue; }
        if (Math.abs(cross) < 1e-9 && aux * bux + auy * buy > 0) continue;
        // The outer side is away from the turn.
        const s = cross > 0 ? -1 : 1;
        const p1 = [p[0] + s * ax, p[1] + s * ay], p2 = [p[0] + s * bx, p[1] + s * by];
        const cos = aux * bux + auy * buy;
        const miter = 1 / Math.sqrt(Math.max(1e-12, (1 + cos) / 2));
        if (join === 'miter' && miter <= miterLimit) {
          // The corner: along the bisector of the two normals, `miter` half-widths out.
          const mx = (s * ax + s * bx), my = (s * ay + s * by), ml = Math.hypot(mx, my);
          const tip = ml > 0 ? [p[0] + mx / ml * h * miter, p[1] + my / ml * h * miter] : p1;
          out.push(wound([p, p1, tip, p2]));
        } else {
          out.push(wound([p, p1, p2]));
        }
      }
      if (!sub.closed && cap === 'round') { out.push(wound(disc(pts[0], h))); out.push(wound(disc(pts[pts.length - 1], h))); }
    }
    return out;
  };
  // Subpaths cut into dashes: `dash` the lengths on and off (an even count), from `offset`.
  const dashed = (subs, dash, offset) => {
    const total = dash.reduce((a, b) => a + b, 0);
    const out = [];
    for (const sub of subs) {
      const pts = sub.closed && sub.points.length > 1 ? [...sub.points, sub.points[0]] : sub.points;
      // Where in the pattern the subpath starts.
      let at = ((offset % total) + total) % total, k = 0;
      while (at >= dash[k]) { at -= dash[k]; k = (k + 1) % dash.length; }
      let left = dash[k] - at, on = k % 2 === 0, cur = on ? [pts[0]] : null;
      for (let i = 0; i + 1 < pts.length; i++) {
        let a = pts[i];
        const b = pts[i + 1];
        let len = Math.hypot(b[0] - a[0], b[1] - a[1]);
        while (len > left) {
          const t = left / len;
          const m = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
          if (on) { cur.push(m); out.push({ points: cur, closed: false }); cur = null; } else cur = [m];
          on = !on;
          len -= left; a = m;
          k = (k + 1) % dash.length; left = dash[k];
          if (out.length > 100000) return out;
        }
        left -= len;
        if (on) cur.push(b);
      }
      if (on && cur && cur.length > 1) out.push({ points: cur, closed: false });
    }
    return out;
  };

  // A path kept to be drawn later: its calls, replayed on the context that draws it.
  class Path2D {
    constructor(p) { this._ops = p instanceof Path2D ? p._ops.slice() : []; }
    addPath(p) { if (p instanceof Path2D) this._ops.push(...p._ops); }
    _replay(ctx) {
      const keep = ctx._paths;
      ctx._paths = [];
      for (const [name, args] of this._ops) ctx[name](...args);
      const subs = ctx._paths;
      ctx._paths = keep;
      return subs;
    }
    _subpaths(ctx) { return this._replay(ctx); }
    _polygons(ctx) { return this._replay(ctx).filter((s) => s.points.length >= 3).map((s) => s.points); }
  }
  for (const name of ['moveTo', 'lineTo', 'closePath', 'rect', 'roundRect', 'arc', 'arcTo', 'ellipse', 'quadraticCurveTo', 'bezierCurveTo']) {
    Path2D.prototype[name] = function (...args) { this._ops.push([name, args]); };
  }

  // The host's surface for canvas `c`, made at its size the first time (or `fresh`, again).
  const surfaces = new WeakSet();
  const surface = (c, fresh = false) => {
    const n = id(c);
    if (fresh || !surfaces.has(c)) {
      dom(CANVAS, n, 0, 0, `${c.width} ${c.height}`);
      sentOps.delete(c); sentShadows.delete(c); sentRules.delete(c);
      surfaces.add(c);
    }
    return n;
  };
  const canvasSize = (name, fallback) => ({
    get() {
      const v = this.getAttribute(name);
      const n = v === null ? NaN : parseInt(v, 10);
      return Number.isInteger(n) && n >= 0 && n <= 0x7fffffff ? n : fallback;
    },
    set(v) {
      this.setAttribute(name, String(v >>> 0));
      const ctx = contexts.get(this);
      if (ctx) ctx.reset();
    },
    configurable: true,
  });
  Object.defineProperties(classes.HTMLCanvasElement.prototype, {
    width: canvasSize('width', 300),
    height: canvasSize('height', 150),
    getContext: {
      value(kind) {
        if (String(kind) !== '2d') return null;
        let ctx = contexts.get(this);
        if (!ctx) { ctx = new CanvasRenderingContext2D(this); contexts.set(this, ctx); surface(this); }
        return ctx;
      },
      configurable: true,
    },
    // As a PNG, whatever type is asked for (a browser falls back to PNG for types it doesn't
    // write); `data:,` for a canvas with no pixels.
    toDataURL: { value() {
      if (tainted(this)) throw new DOMException('The canvas has pixels from another origin', 'SecurityError');
      const bytes = pngOf(this);
      if (!bytes) return 'data:,';
      let s = '';
      for (let i = 0; i < bytes.length; i += 8192) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 8192));
      return 'data:image/png;base64,' + btoa(s);
    }, configurable: true },
    toBlob: { value(f) {
      if (typeof f !== 'function') throw new TypeError('toBlob takes a callback');
      if (tainted(this)) throw new DOMException('The canvas has pixels from another origin', 'SecurityError');
      const bytes = pngOf(this);
      globalThis.setTimeout(() => f(bytes ? new globalThis.Blob([bytes], { type: 'image/png' }) : null), 0);
    }, configurable: true },
  });
