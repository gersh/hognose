  // ---- Frames' own scripts --------------------------------------------------------------------
  // A frame's scripts run in the page's engine, with the frame's window as their global scope:
  // their free names look in that window first (its `document`, `window`, `parent`...), then in
  // the page's global. What a script declares at its top level (`var`, `let`, `const`, `function`,
  // `class`) is a live property of the frame's window, as a script's globals are, so the parent
  // reads and sets them through `contentWindow`. It is not a realm of its own: the frame shares
  // the page's built-ins (`Array`, `Node`, ...).

  const RESERVED = new Set(('break case catch class const continue debugger default delete do else export extends '
    + 'finally for function if import in instanceof new return super switch this throw try typeof var void while with '
    + 'yield let static await async of get set null true false undefined').split(' '));
  // The names a script declares at its top level. It is a scanner, not a parser: it skips
  // strings, templates, comments and regular expressions, and keeps a stack of brackets, so it
  // sees only what is outside every block.
  function topLevelNames(src) {
    const names = new Set(), stack = [];
    let i = 0, prev = '', inDecl = false, expectName = false;
    const n = src.length;
    const isIdStart = (c) => /[A-Za-z_$\u0080-\uffff]/.test(c);
    const isId = (c) => /[\w$\u0080-\uffff]/.test(c);
    const skipString = (q) => { i++; while (i < n && src[i] !== q) { if (src[i] === '\\') i++; i++; } i++; };
    // Skips template text up to its end or to a `${`, which opens code.
    const skipTemplate = () => {
      while (i < n) {
        const c = src[i];
        if (c === '\\') { i += 2; continue; }
        if (c === '`') { i++; return; }
        if (c === '$' && src[i + 1] === '{') { i += 2; stack.push('`'); return; }
        i++;
      }
    };
    const regexCanStart = () => prev === '' || /[(,=:[!&|?{};+\-*%<>~^]/.test(prev)
      || ['return', 'typeof', 'case', 'do', 'else', 'in', 'of', 'new', 'delete', 'void', 'throw', 'yield', 'await'].includes(prev);
    while (i < n) {
      const c = src[i];
      if (c === '\n') { if (!stack.length && inDecl && prev !== ',' && prev !== '=') inDecl = false; i++; continue; }
      if (c === ' ' || c === '\t' || c === '\r') { i++; continue; }
      if (c === '/' && src[i + 1] === '/') { while (i < n && src[i] !== '\n') i++; continue; }
      if (c === '/' && src[i + 1] === '*') { const e = src.indexOf('*/', i + 2); i = e < 0 ? n : e + 2; continue; }
      if (c === '"' || c === "'") { skipString(c); prev = 'str'; continue; }
      if (c === '`') { i++; skipTemplate(); prev = 'str'; continue; }
      if (c === '/' && regexCanStart()) {
        i++;
        let cls = false;
        while (i < n && (cls || src[i] !== '/') && src[i] !== '\n') {
          if (src[i] === '\\') i++;
          else if (src[i] === '[') cls = true;
          else if (src[i] === ']') cls = false;
          i++;
        }
        i++;
        while (i < n && isId(src[i])) i++;
        prev = 'str';
        continue;
      }
      if (isIdStart(c)) {
        let j = i + 1;
        while (j < n && isId(src[j])) j++;
        const word = src.slice(i, j);
        if (!stack.length) {
          if (expectName && !RESERVED.has(word)) { names.add(word); expectName = false; }
          else if (word === 'var' || word === 'let' || word === 'const') {
            // `let` as a name, as in `let = 1`, is not a declaration.
            if (word !== 'let' || /^\s*[\w$[{]/.test(src.slice(j))) { inDecl = true; expectName = true; }
          } else if ((word === 'function' || word === 'class') && ['', ';', '}', 'async', 'str-end'].includes(prev)) {
            let k = j;
            while (k < n && /[\s*]/.test(src[k])) k++;
            let e = k;
            while (e < n && isId(src[e])) e++;
            const name = src.slice(k, e);
            if (name && !RESERVED.has(name)) names.add(name);
          }
        }
        prev = word;
        i = j;
        continue;
      }
      if (c === '{' || c === '(' || c === '[') {
        if (!stack.length && expectName) expectName = false; // a destructuring pattern
        stack.push(c);
      } else if (c === '}' || c === ')' || c === ']') {
        const top = stack.pop();
        if (top === '`') { prev = 'str'; i++; skipTemplate(); continue; }
      } else if (!stack.length && inDecl) {
        if (c === ',') expectName = true;
        else if (c === ';') { inDecl = false; expectName = false; }
      }
      prev = c;
      i++;
    }
    return [...names];
  }
  // Runs `code` with window `win` as its global scope.
  function frameEval(win, code) {
    const m = /^(?:\s|\/\/[^\n]*\n|\/\*[\s\S]*?\*\/)*(?:(['"])use strict\1\s*;?)?/.exec(code);
    const prefix = m[1] ? m[0] : '';
    const names = topLevelNames(code).filter((x) => x !== '__w' && x !== '__def');
    const defs = names.map((x) => `__def(${JSON.stringify(x)},function(){return ${x}},function(v){${x}=v});`).join('');
    const def = (x, get, set) => Object.defineProperty(win, x, { get, set, configurable: true, enumerable: true });
    const src = `(function(__w,__def){with(__w){(function(){${prefix}${defs}${code.slice(prefix.length)}\n}).call(__w)}})`;
    let f;
    try { f = (0, realEval)(src); } catch (e) { reportError(e, win); return; }
    // A script is page code: while it runs the browser isn't, and after it come the microtasks.
    const top = browserTask;
    browserTask = false;
    try { f(win, def); } catch (e) { reportError(e, win); }
    if (top) drainJobs();
    browserTask = top;
  }
  // Runs the scripts of frame window `win`'s document in order, fetching those with a `src`,
  // then calls `done`.
  function runFrameScripts(win, base, done) {
    const doc = id(win.document);
    const scripts = (doml(QUERY, doc, 1, 0, 'script') || []).filter((s) => dom(NS, s) === 0);
    let k = 0;
    const next = () => {
      while (k < scripts.length) {
        const s = scripts[k++];
        const type = (doms(GET_ATTR, s, 0, 0, 'type') || '').trim().toLowerCase();
        if (type && !JS_TYPES.includes(type) || type === 'module') continue;
        const src = doms(GET_ATTR, s, 0, 0, 'src');
        if (src === null) { frameEval(win, doms(TEXT_CONTENT, s) || ''); continue; }
        const u = resolveURL(src, base);
        if (u === null || !sameOrigin(u, pageURL)) continue;
        const ask = () => {
          if (!request('GET', u, '', '', (status, t, url, body) => {
            if (status >= 200 && status < 300) frameEval(win, body);
            next();
          })) setTimer(ask, 1, [], false);
        };
        ask();
        return;
      }
      const body = doml(QUERY, doc, 1, 0, 'body') || [];
      const onload = body.length ? doms(GET_ATTR, body[0], 0, 0, 'onload') : null;
      done(onload === null ? null : () => frameEval(win, onload));
    };
    next();
  }
