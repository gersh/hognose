  // Timers, on the browser's clock: `clock` is the time since the page started, in milliseconds,
  // as the browser last said. Each step of the engine's loop runs the timer due first, if it is
  // due; when none is, the engine tells the browser when the next one is and waits.
  //
  // The timers are a binary heap, the one due first on top (of two due together, the one set
  // first), so setting and running one takes the logarithm of how many there are. A cleared one
  // stays in the heap, marked, until it comes to the top or half of the heap is such.
  const timers = new Map();   // the timers set, by handle
  let heap = [], cleared = 0;
  let timerSeq = 0, clock = 0;
  // Whether the browser itself is running (a task of its own, no page script on the stack).
  let browserTask = false;
  // The nesting level (HTML §8.7) of the timer whose task is running, 0 if none's is.
  let nesting = 0;
  // Only the timers set before this round run in it: then the engine waits, so that a page that
  // keeps setting timers due at once (or posting itself messages) still hears the browser.
  let roundEnd = Infinity;
  const sooner = (a, b) => a.at < b.at || (a.at === b.at && a.seq < b.seq);
  function heapPush(t) {
    let i = heap.length;
    while (i > 0) {
      const up = (i - 1) >> 1;
      if (!sooner(t, heap[up])) break;
      heap[i] = heap[up]; i = up;
    }
    heap[i] = t;
  }
  function heapPop() {
    const top = heap[0], last = heap.pop(), n = heap.length;
    if (n === 0) return top;
    let i = 0;
    for (;;) {
      let c = 2 * i + 1;
      if (c >= n) break;
      if (c + 1 < n && sooner(heap[c + 1], heap[c])) c++;
      if (!sooner(heap[c], last)) break;
      heap[i] = heap[c]; i = c;
    }
    heap[i] = last;
    return top;
  }
  // `page`: the timer runs the page's own code (setTimeout and the rest), not the browser's.
  function setTimer(f, ms, args, repeat, page = false, level = 0) {
    const i = ++timerSeq;
    ms = Math.max(0, +ms || 0);
    const t = { f, at: clock + ms, ms, args, repeat, seq: i, page, level, gone: false, id: i };
    timers.set(i, t);
    heapPush(t);
    return i;
  }
  // A timer of setTimeout or setInterval: one set by a timer's task more than five deep waits at
  // least 4 ms (the timer initialization steps, 3 to 11).
  const throttled = (ms) => (nesting > 5 && !(+ms >= 4) ? 4 : ms);
  const pageTimer = (f, ms, args, repeat) => setTimer(f, throttled(ms), args, repeat, true, nesting + 1);
  function clearTimer(i) {
    const t = timers.get(+i);
    if (!t) return;
    timers.delete(+i);
    t.gone = true;
    if (++cleared > 32 && cleared * 2 > heap.length) {
      const live = heap.filter((x) => !x.gone);
      heap = []; cleared = 0;
      for (const x of live) heapPush(x);
    }
  }
  function nextTimer() {
    while (heap.length && heap[0].gone) { heapPop(); cleared--; }
    return heap.length ? heap[0] : null;
  }
  function runTimer() {
    const next = nextTimer();
    if (!next || next.at > clock || next.seq > roundEnd) return false;
    if (roundEnd === Infinity) roundEnd = timerSeq;
    heapPop();
    nesting = next.level;
    if (next.repeat) {
      next.at = clock + Math.max(throttled(next.ms), 1);
      next.seq = ++timerSeq;
      next.level++;
      heapPush(next);
    } else timers.delete(next.id);
    browserTask = !next.page;
    try {
      if (typeof next.f === 'function') next.f(...next.args); else if (evalAllowed) (0, realEval)(String(next.f));
    } catch (e) { reportError(e); }
    browserTask = false;
    return true;
  }
  // When the next timer is due (-1 if there is none). It ends the round.
  function dueTime() {
    roundEnd = Infinity;
    const next = nextTimer();
    return next ? Math.min(Math.ceil(next.at), 0x7fffffff) : -1;
  }
