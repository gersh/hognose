  // ---- Ranges (DOM Standard §5) ----------------------------------------------------------------
  // A range's boundary points are node ids and offsets. The live ranges are kept as weak
  // references, and every change to the tree or to a node's data moves their boundary points as
  // the standard's mutation steps say (the hooks below, called from dom.js).

  // A range's container can be an Attr, which is a script object here rather than a node of the
  // tree: it has no parent and no children, and its length is 0 (DOM §4.2 "length").
  const isAttr = (n) => typeof n === 'object';
  const rNode = (o, what) => (o instanceof Attr ? o : nodeId(o, what));
  const rType = (n) => (isAttr(n) ? 2 : typeOf(n));
  const rParent = (n) => (isAttr(n) ? -1 : parentOf(n));
  const rRoot = (n) => (isAttr(n) ? n : rootOf(n));
  const rKids = (n) => (isAttr(n) ? [] : kids(n));
  const rAnc = (a, n) => (isAttr(a) || isAttr(n) ? a === n : inclusiveAncestor(a, n));
  const rWrap = (n) => (isAttr(n) ? n : wrap(n));
  const rDesc = (n) => (isAttr(n) ? [] : descendantsAll(n));

  const liveRanges = new Set();
  function eachLive(f) {
    for (const ref of liveRanges) {
      const r = ref.deref();
      if (!r) { liveRanges.delete(ref); continue; }
      f(state(r));
    }
  }
  // The boundary points of every live range, to put back if a change is refused.
  function saveRanges() {
    const saved = [];
    eachLive((s) => saved.push([s, s.sc, s.so, s.ec, s.eo]));
    return saved;
  }
  function restoreRanges(saved) {
    for (const [s, sc, so, ec, eo] of saved) Object.assign(s, { sc, so, ec, eo });
  }
  const nodeLength = (n) => {
    const t = rType(n);
    if (t === 10) return 0;
    if (isCharData(t)) return dataOf(n).length;
    return rKids(n).length;
  };
  const indexOf = (n) => { const p = rParent(n); return p < 0 ? 0 : rKids(p).indexOf(n); };

  // "Replace data" (§4.10): offsets inside the replaced part go to its start, those after it move.
  function rangesReplaceData(n, offset, count, added) {
    if (!liveRanges.size) return;
    eachLive((s) => {
      if (s.sc === n && s.so > offset && s.so <= offset + count) s.so = offset;
      if (s.ec === n && s.eo > offset && s.eo <= offset + count) s.eo = offset;
      if (s.sc === n && s.so > offset + count) s.so += added - count;
      if (s.ec === n && s.eo > offset + count) s.eo += added - count;
    });
  }
  // "Insert" (§4.2.3): `count` nodes go into `parent` at index `at`.
  function rangesInsert(parent, at, count) {
    if (!liveRanges.size) return;
    eachLive((s) => {
      if (s.sc === parent && s.so > at) s.so += count;
      if (s.ec === parent && s.eo > at) s.eo += count;
    });
  }
  // "Remove" (§4.2.3): `node` leaves `parent`.
  function rangesRemove(node, parent) {
    if (!liveRanges.size) return;
    const at = rKids(parent).indexOf(node);
    eachLive((s) => {
      if (rAnc(node, s.sc)) { s.sc = parent; s.so = at; }
      if (rAnc(node, s.ec)) { s.ec = parent; s.eo = at; }
      if (s.sc === parent && s.so > at) s.so--;
      if (s.ec === parent && s.eo > at) s.eo--;
    });
  }
  // "Split a Text node" (§4.11), once the new node `t` is in place after `n`.
  function rangesSplit(n, t, offset, parent) {
    if (!liveRanges.size) return;
    const at = rKids(parent).indexOf(n);
    eachLive((s) => {
      if (s.sc === n && s.so > offset) { s.sc = t; s.so -= offset; }
      if (s.ec === n && s.eo > offset) { s.ec = t; s.eo -= offset; }
      if (s.sc === parent && s.so === at + 1) s.so++;
      if (s.ec === parent && s.eo === at + 1) s.eo++;
    });
  }
  // normalize() (§4.4): the boundary points in `next` (at `length` in the merged data) or just
  // before it go to `node`.
  function rangesMerge(node, next, length) {
    if (!liveRanges.size) return;
    const parent = rParent(next), at = rKids(parent).indexOf(next);
    eachLive((s) => {
      if (s.sc === next) { s.sc = node; s.so += length; }
      if (s.ec === next) { s.ec = node; s.eo += length; }
      if (s.sc === parent && s.so === at) { s.sc = node; s.so = length; }
      if (s.ec === parent && s.eo === at) { s.ec = node; s.eo = length; }
    });
  }

  // Whether node a comes before node b in tree order (both in one tree).
  function precedes(a, b) {
    if (a === b) return false;
    const pa = [], pb = [];
    for (let x = a; x >= 0; x = rParent(x)) pa.unshift(x);
    for (let x = b; x >= 0; x = rParent(x)) pb.unshift(x);
    let i = 0;
    while (i < pa.length && i < pb.length && pa[i] === pb[i]) i++;
    if (i === pa.length) return true; // a is an ancestor of b
    if (i === pb.length) return false;
    const k = rKids(pa[i - 1]);
    return k.indexOf(pa[i]) < k.indexOf(pb[i]);
  }
  // The position of boundary point (a, oa) relative to (b, ob): -1 before, 0 equal, 1 after.
  function position(a, oa, b, ob) {
    if (a === b) return oa === ob ? 0 : oa < ob ? -1 : 1;
    if (precedes(b, a)) return -position(b, ob, a, oa);
    if (rAnc(a, b)) {
      let child = b;
      while (rParent(child) !== a) child = rParent(child);
      if (rKids(a).indexOf(child) < oa) return 1;
    }
    return -1;
  }
  const isText = (n) => { const t = rType(n); return t === 3 || t === 4; };

  class AbstractRange {
    constructor() { throw new TypeError('Illegal constructor'); }
    get startContainer() { return rWrap(state(this).sc); }
    get startOffset() { return state(this).so; }
    get endContainer() { return rWrap(state(this).ec); }
    get endOffset() { return state(this).eo; }
    get collapsed() { const s = state(this); return s.sc === s.ec && s.so === s.eo; }
  }
  class StaticRange extends AbstractRange {
    constructor(init) {
      if (!init || typeof init !== 'object') throw new TypeError('StaticRange needs a StaticRangeInit');
      for (const k of ['startContainer', 'startOffset', 'endContainer', 'endOffset']) {
        if (!(k in init)) throw new TypeError(k + ' is required');
      }
      const sc = rNode(init.startContainer, 'startContainer'), ec = rNode(init.endContainer, 'endContainer');
      if (rType(sc) === 10 || rType(sc) === 2 || rType(ec) === 10 || rType(ec) === 2) fail('InvalidNodeTypeError');
      const o = Object.create(new.target.prototype);
      priv.set(o, { sc, so: init.startOffset >>> 0, ec, eo: init.endOffset >>> 0 });
      return o;
    }
  }
  function newRange(doc) {
    const r = Object.create(Range.prototype);
    priv.set(r, { sc: doc, so: 0, ec: doc, eo: 0 });
    liveRanges.add(new WeakRef(r));
    return r;
  }
  class Range extends AbstractRange {
    constructor() { return newRange(id(document)); }
    get commonAncestorContainer() {
      const s = state(this);
      let c = s.sc;
      while (!rAnc(c, s.ec)) c = rParent(c);
      return rWrap(c);
    }
    _check(node, offset) {
      const n = rNode(node, 'node');
      if (rType(n) === 10) fail('InvalidNodeTypeError', "A range can't be in a doctype");
      offset >>>= 0;
      if (offset > nodeLength(n)) fail('IndexSizeError', 'The offset is past the end of the node');
      return [n, offset];
    }
    setStart(node, offset) {
      needArgs(arguments, 2);
      const [n, o] = this._check(node, offset), s = state(this);
      if (rRoot(n) !== rRoot(s.sc) || position(n, o, s.ec, s.eo) > 0) { s.ec = n; s.eo = o; }
      s.sc = n; s.so = o;
    }
    setEnd(node, offset) {
      needArgs(arguments, 2);
      const [n, o] = this._check(node, offset), s = state(this);
      if (rRoot(n) !== rRoot(s.sc) || position(n, o, s.sc, s.so) < 0) { s.sc = n; s.so = o; }
      s.ec = n; s.eo = o;
    }
    _parentOf(node) {
      const n = rNode(node, 'node'), p = rParent(n);
      if (p < 0) fail('InvalidNodeTypeError', 'The node has no parent');
      return [p, rKids(p).indexOf(n)];
    }
    setStartBefore(node) { const [p, i] = this._parentOf(node); this.setStart(rWrap(p), i); }
    setStartAfter(node) { const [p, i] = this._parentOf(node); this.setStart(rWrap(p), i + 1); }
    setEndBefore(node) { const [p, i] = this._parentOf(node); this.setEnd(rWrap(p), i); }
    setEndAfter(node) { const [p, i] = this._parentOf(node); this.setEnd(rWrap(p), i + 1); }
    collapse(toStart = false) {
      const s = state(this);
      if (toStart) { s.ec = s.sc; s.eo = s.so; } else { s.sc = s.ec; s.so = s.eo; }
    }
    selectNode(node) {
      needArgs(arguments, 1);
      const [p, i] = this._parentOf(node), s = state(this);
      Object.assign(s, { sc: p, so: i, ec: p, eo: i + 1 });
    }
    selectNodeContents(node) {
      needArgs(arguments, 1);
      const n = rNode(node, 'node');
      if (rType(n) === 10) fail('InvalidNodeTypeError');
      Object.assign(state(this), { sc: n, so: 0, ec: n, eo: nodeLength(n) });
    }
    compareBoundaryPoints(how, other) {
      needArgs(arguments, 2);
      how = Number(how) & 0xffff;
      if (how > 3) fail('NotSupportedError', 'Not a way to compare boundary points');
      if (!(other instanceof Range)) throw new TypeError('parameter 2 is not a Range');
      const s = state(this), o = state(other);
      if (rRoot(s.sc) !== rRoot(o.sc)) fail('WrongDocumentError', 'The ranges are in different trees');
      const [a, oa] = how === 0 || how === 3 ? [s.sc, s.so] : [s.ec, s.eo];
      const [b, ob] = how === 0 || how === 1 ? [o.sc, o.so] : [o.ec, o.eo];
      return position(a, oa, b, ob);
    }
    isPointInRange(node, offset) {
      needArgs(arguments, 2);
      const n = rNode(node, 'node'), s = state(this);
      if (rRoot(n) !== rRoot(s.sc)) return false;
      const [, o] = this._check(node, offset);
      return position(n, o, s.sc, s.so) >= 0 && position(n, o, s.ec, s.eo) <= 0;
    }
    comparePoint(node, offset) {
      needArgs(arguments, 2);
      const n = rNode(node, 'node'), s = state(this);
      if (rRoot(n) !== rRoot(s.sc)) fail('WrongDocumentError');
      const [, o] = this._check(node, offset);
      if (position(n, o, s.sc, s.so) < 0) return -1;
      if (position(n, o, s.ec, s.eo) > 0) return 1;
      return 0;
    }
    intersectsNode(node) {
      needArgs(arguments, 1);
      const n = rNode(node, 'node'), s = state(this);
      if (rRoot(n) !== rRoot(s.sc)) return false;
      const p = rParent(n);
      if (p < 0) return true;
      const i = rKids(p).indexOf(n);
      return position(p, i, s.ec, s.eo) < 0 && position(p, i + 1, s.sc, s.so) > 0;
    }
    cloneRange() {
      const s = state(this), r = newRange(s.sc);
      Object.assign(state(r), { sc: s.sc, so: s.so, ec: s.ec, eo: s.eo });
      return r;
    }
    detach() {}
    toString() {
      const s = state(this);
      if (s.sc === s.ec && isText(s.sc)) return dataOf(s.sc).slice(s.so, s.eo);
      let out = '';
      if (isText(s.sc)) out += dataOf(s.sc).slice(s.so);
      for (const n of rDesc(rRoot(s.sc))) if (isText(n) && contained(s, n)) out += dataOf(n);
      if (isText(s.ec)) out += dataOf(s.ec).slice(0, s.eo);
      return out;
    }
    deleteContents() {
      const s = state(this);
      if (s.sc === s.ec && s.so === s.eo) return;
      const { sc, so, ec, eo } = s;
      if (sc === ec && isCharData(rType(sc))) { replaceDataSteps(sc, so, eo - so, ''); return; }
      const remove_ = [];
      for (const n of rDesc(commonOf(sc, ec))) {
        if (contained(s, n) && !(remove_.length && rAnc(remove_[remove_.length - 1], n))) remove_.push(n);
      }
      const [nn, no] = newPoint(sc, so, ec);
      if (isCharData(rType(sc))) replaceDataSteps(sc, so, nodeLength(sc) - so, '');
      for (const n of remove_) remove(n);
      if (isCharData(rType(ec))) replaceDataSteps(ec, 0, eo, '');
      Object.assign(s, { sc: nn, so: no, ec: nn, eo: no });
    }
    extractContents() { return rWrap(extractRange(state(this), true)); }
    cloneContents() { return rWrap(extractRange(state(this), false)); }
    insertNode(node) {
      needArgs(arguments, 1);
      const n = rNode(node, 'node'), s = state(this);
      const st = rType(s.sc);
      if (st === 7 || st === 8 || (isText(s.sc) && rParent(s.sc) < 0) || s.sc === n) fail('HierarchyRequestError');
      let ref = isText(s.sc) ? s.sc : (rKids(s.sc)[s.so] === undefined ? -1 : rKids(s.sc)[s.so]);
      const parent = ref < 0 ? s.sc : rParent(ref);
      preInsertCheck(parent, n, ref);
      if (isText(s.sc)) ref = id(rWrap(s.sc).splitText(s.so));
      if (n === ref) { const k = rKids(parent), i = k.indexOf(n); ref = i + 1 < k.length ? k[i + 1] : -1; }
      if (rParent(n) >= 0) remove(n);
      let offset = ref < 0 ? nodeLength(parent) : rKids(parent).indexOf(ref);
      offset += rType(n) === 11 ? rKids(n).length : 1;
      insert(parent, n, ref);
      if (s.sc === s.ec && s.so === s.eo) { s.ec = parent; s.eo = offset; }
    }
    surroundContents(newParent) {
      needArgs(arguments, 1);
      const n = rNode(newParent, 'newParent'), s = state(this);
      for (const x of [s.sc, s.ec]) {
        for (let a = x; a >= 0; a = rParent(a)) {
          if (!isText(a) && partial(s, a)) fail('InvalidStateError', 'The range partially contains a node that is not text');
        }
      }
      const t = rType(n);
      if (t === 9 || t === 10 || t === 11) fail('InvalidNodeTypeError');
      const f = extractRange(s, true);
      if (rKids(n).length) replaceAll(n, -1);
      this.insertNode(newParent);
      insert(n, f, -1);
      this.selectNode(newParent);
    }
    createContextualFragment(html) {
      let ctx = this.startContainer;
      if (ctx.nodeType !== 1) ctx = ctx.parentElement || document.body;
      const f = dom(PARSE_FRAGMENT, id(ctx), 0, 0, String(html));
      owners[f] = 0;
      return rWrap(f);
    }
    getBoundingClientRect() { return new DOMRect(); }
    getClientRects() { return []; }
  }
  Object.assign(Range, { START_TO_START: 0, START_TO_END: 1, END_TO_END: 2, END_TO_START: 3 });
  Object.assign(Range.prototype, { START_TO_START: 0, START_TO_END: 1, END_TO_END: 2, END_TO_START: 3 });

  const commonOf = (a, b) => { let c = a; while (!rAnc(c, b)) c = rParent(c); return c; };
  // Whether n is contained in the range with state s, or partially contained.
  const contained = (s, n) => rRoot(n) === rRoot(s.sc)
    && position(n, 0, s.sc, s.so) > 0 && position(n, nodeLength(n), s.ec, s.eo) < 0;
  const partial = (s, n) => rAnc(n, s.sc) !== rAnc(n, s.ec);
  // Where the range collapses to after its contents go (extract's and delete's new node and
  // offset).
  function newPoint(sc, so, ec) {
    if (rAnc(sc, ec)) return [sc, so];
    let ref = sc;
    while (!rAnc(rParent(ref), ec)) ref = rParent(ref);
    return [rParent(ref), rKids(rParent(ref)).indexOf(ref) + 1];
  }
  const cloneOf = (n, deep) => id(rWrap(n).cloneNode(deep));
  // "Extract" (move = true) and "clone the contents" (move = false), §5.5.
  function extractRange(s, move) {
    const doc = isAttr(s.sc) ? id(s.sc.ownerDocument) : rType(s.sc) === 9 ? s.sc : ownerOf(s.sc);
    const f = id(rWrap(doc).createDocumentFragment());
    if (s.sc === s.ec && s.so === s.eo) return f;
    const { sc, so, ec, eo } = s;
    if (sc === ec && isCharData(rType(sc))) {
      const c = cloneOf(sc, false);
      dom(SET_DATA, c, 0, 0, rawData(c, dataOf(sc).slice(so, eo)));
      insert(f, c, -1);
      if (move) replaceDataSteps(sc, so, eo - so, '');
      return f;
    }
    const ca = commonOf(sc, ec);
    const children = rKids(ca);
    const first = rAnc(sc, ec) ? -1 : children.find((c) => partial(s, c));
    const last = rAnc(ec, sc) ? -1 : [...children].reverse().find((c) => partial(s, c));
    const inside = children.filter((c) => contained(s, c));
    if (inside.some((c) => rType(c) === 10)) fail('HierarchyRequestError', "A range can't take a doctype");
    const [nn, no] = move ? newPoint(sc, so, ec) : [0, 0];
    if (first !== undefined && first >= 0) {
      if (isCharData(rType(first))) {
        const c = cloneOf(sc, false);
        dom(SET_DATA, c, 0, 0, rawData(c, dataOf(sc).slice(so)));
        insert(f, c, -1);
        if (move) replaceDataSteps(sc, so, nodeLength(sc) - so, '');
      } else {
        const c = cloneOf(first, false);
        insert(f, c, -1);
        const sub = extractRange({ sc, so, ec: first, eo: nodeLength(first) }, move);
        insert(c, sub, -1);
      }
    }
    for (const c of inside) insert(f, move ? c : cloneOf(c, true), -1);
    if (last !== undefined && last >= 0) {
      if (isCharData(rType(last))) {
        const c = cloneOf(ec, false);
        dom(SET_DATA, c, 0, 0, rawData(c, dataOf(ec).slice(0, eo)));
        insert(f, c, -1);
        if (move) replaceDataSteps(ec, 0, eo, '');
      } else {
        const c = cloneOf(last, false);
        insert(f, c, -1);
        const sub = extractRange({ sc: last, so: 0, ec, eo }, move);
        insert(c, sub, -1);
      }
    }
    if (move) Object.assign(s, { sc: nn, so: no, ec: nn, eo: no });
    return f;
  }
  // The host data of character data node n holding `d` (a processing instruction keeps its mark).
  const rawData = (n, d) => (piTargets.has(n) ? '\0' + piTargets.get(n) + '\0' + d : d);

  // "Ensure pre-insertion validity" (§4.2.3), before insertNode splits a Text node.
  function preInsertCheck(parent, node, child) {
    const pt = rType(parent), nt = rType(node);
    if (pt !== 1 && pt !== 9 && pt !== 11) fail('HierarchyRequestError');
    if (rAnc(node, parent)) fail('HierarchyRequestError');
    if (child >= 0 && rParent(child) !== parent) fail('NotFoundError');
    if (nt === 9 || nt === 2 || (nt === 10 && pt !== 9) || (isText(node) && pt === 9)) fail('HierarchyRequestError');
    if (pt !== 9) return;
    const k = rKids(parent);
    const elements = (l) => l.filter(isElement).length;
    const after = child < 0 ? [] : k.slice(k.indexOf(child));
    if (nt === 11) {
      const fk = rKids(node);
      if (elements(fk) > 1 || fk.some(isText)) fail('HierarchyRequestError');
      if (elements(fk) === 1 && (elements(k) > 0 || after.some((x) => rType(x) === 10))) fail('HierarchyRequestError');
    } else if (nt === 1) {
      if (elements(k) > 0 || after.some((x) => rType(x) === 10)) fail('HierarchyRequestError');
    } else if (nt === 10) {
      const before = child < 0 ? k : k.slice(0, k.indexOf(child));
      if (k.some((x) => rType(x) === 10) || elements(before) > 0 || (child < 0 && elements(k) > 0)) fail('HierarchyRequestError');
    }
  }

  // ---- Selection (Selection API) ------------------------------------------------------------
  // Each document has one selection: at most one live range, and a direction (forwards when the
  // focus is the range's end).
  const selections = new Map();
  class Selection {
    constructor() { throw new TypeError('Illegal constructor'); }
    get _s() { return state(this); }
    get rangeCount() { return this._s.range ? 1 : 0; }
    get anchorNode() { const r = this._s.range; return r ? (this._s.back ? r.endContainer : r.startContainer) : null; }
    get anchorOffset() { const r = this._s.range; return r ? (this._s.back ? r.endOffset : r.startOffset) : 0; }
    get focusNode() { const r = this._s.range; return r ? (this._s.back ? r.startContainer : r.endContainer) : null; }
    get focusOffset() { const r = this._s.range; return r ? (this._s.back ? r.startOffset : r.endOffset) : 0; }
    get isCollapsed() { const r = this._s.range; return !r || r.collapsed; }
    get type() { const r = this._s.range; return !r ? 'None' : r.collapsed ? 'Caret' : 'Range'; }
    get direction() { const r = this._s.range; return !r || r.collapsed ? 'none' : this._s.back ? 'backward' : 'forward'; }
    getRangeAt(i) {
      needArgs(arguments, 1);
      if ((i >>> 0) !== 0 || !this._s.range || Number(i) !== 0) fail('IndexSizeError', 'There is no range at that index');
      return this._s.range;
    }
    addRange(range) {
      needArgs(arguments, 1);
      if (!(range instanceof Range)) throw new TypeError('parameter 1 is not a Range');
      if (rRoot(state(range).sc) !== this._s.doc || this._s.range) return;
      this._s.range = range; this._s.back = false;
    }
    removeRange(range) {
      needArgs(arguments, 1);
      if (!(range instanceof Range)) throw new TypeError('parameter 1 is not a Range');
      if (range !== this._s.range) fail('NotFoundError', 'The range is not in the selection');
      this._s.range = null;
    }
    removeAllRanges() { this._s.range = null; }
    empty() { this._s.range = null; }
    _inDoc(n) { return rRoot(n) === this._s.doc; }
    collapse(node, offset = 0) {
      needArgs(arguments, 1);
      if (node === null || node === undefined) { this._s.range = null; return; }
      const n = rNode(node, 'node');
      if (rType(n) === 10) fail('InvalidNodeTypeError');
      if ((offset >>> 0) > nodeLength(n)) fail('IndexSizeError');
      if (!this._inDoc(n)) return;
      const r = newRange(this._s.doc);
      r.setStart(node, offset);
      this._s.range = r; this._s.back = false;
    }
    setPosition(node, offset = 0) { this.collapse(node, offset); }
    collapseToStart() {
      const r = this._s.range;
      if (!r) fail('InvalidStateError', 'The selection is empty');
      this.collapse(r.startContainer, r.startOffset);
    }
    collapseToEnd() {
      const r = this._s.range;
      if (!r) fail('InvalidStateError', 'The selection is empty');
      this.collapse(r.endContainer, r.endOffset);
    }
    extend(node, offset = 0) {
      needArgs(arguments, 1);
      const n = rNode(node, 'node'), r = this._s.range;
      if (!r) fail('InvalidStateError', 'The selection is empty');
      if (!this._inDoc(n)) return;
      if (rType(n) === 10) fail('InvalidNodeTypeError');
      offset >>>= 0;
      if (offset > nodeLength(n)) fail('IndexSizeError');
      const an = rNode(this.anchorNode), ao = this.anchorOffset;
      const nr = newRange(this._s.doc), s = state(nr);
      if (rRoot(an) !== rRoot(n)) { Object.assign(s, { sc: n, so: offset, ec: n, eo: offset }); this._s.back = false; }
      else if (position(an, ao, n, offset) <= 0) { Object.assign(s, { sc: an, so: ao, ec: n, eo: offset }); this._s.back = false; }
      else { Object.assign(s, { sc: n, so: offset, ec: an, eo: ao }); this._s.back = true; }
      this._s.range = nr;
    }
    setBaseAndExtent(anchorNode, anchorOffset, focusNode, focusOffset) {
      needArgs(arguments, 4);
      const a = rNode(anchorNode, 'anchorNode'), f = rNode(focusNode, 'focusNode');
      anchorOffset >>>= 0; focusOffset >>>= 0;
      if (rType(a) === 10 || rType(f) === 10) fail('InvalidNodeTypeError');
      if (anchorOffset > nodeLength(a) || focusOffset > nodeLength(f)) fail('IndexSizeError');
      if (!this._inDoc(a) || !this._inDoc(f)) return;
      const nr = newRange(this._s.doc), s = state(nr);
      if (position(a, anchorOffset, f, focusOffset) <= 0) { Object.assign(s, { sc: a, so: anchorOffset, ec: f, eo: focusOffset }); this._s.back = false; }
      else { Object.assign(s, { sc: f, so: focusOffset, ec: a, eo: anchorOffset }); this._s.back = true; }
      this._s.range = nr;
    }
    selectAllChildren(node) {
      needArgs(arguments, 1);
      const n = rNode(node, 'node');
      if (rType(n) === 10) fail('InvalidNodeTypeError');
      if (!this._inDoc(n)) return;
      const r = newRange(this._s.doc);
      r.selectNodeContents(node);
      this._s.range = r; this._s.back = false;
    }
    deleteFromDocument() { if (this._s.range) this._s.range.deleteContents(); }
    containsNode(node, allowPartial = false) {
      needArgs(arguments, 1);
      const n = rNode(node, 'node'), r = this._s.range;
      if (!r || rRoot(n) !== this._s.doc) return false;
      const s = state(r);
      const startOk = position(s.sc, s.so, n, 0) <= 0, endOk = position(s.ec, s.eo, n, nodeLength(n)) >= 0;
      if (!allowPartial) return startOk && endOk;
      return position(s.sc, s.so, n, nodeLength(n)) <= 0 && position(s.ec, s.eo, n, 0) >= 0;
    }
    toString() { return this._s.range ? this._s.range.toString() : ''; }
    modify() {}
  }
  function selectionOf(doc) {
    if (!selections.has(doc)) {
      const sel = Object.create(Selection.prototype);
      priv.set(sel, { doc, range: null, back: false });
      selections.set(doc, sel);
    }
    return selections.get(doc);
  }
