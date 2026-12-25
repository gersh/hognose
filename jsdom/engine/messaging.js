  // ---- Cross-document messaging and channels (HTML §9.3, §9.4) ---------------------------------
  // window.postMessage queues a task that fires `message` at the window it was called on.
  // MessageChannel gives two entangled ports: what one posts, the other receives once started
  // (by start() or by setting onmessage), each message a task of its own. Messages are copied by
  // the structured clone (`cloneValue`); ports listed to transfer move with the message.

  const pageOriginOf = () => { try { return new URL(document.baseURI || pageURL).origin; } catch (e) { return 'null'; } };

  // The ports in a transfer list, checked (HTML "StructuredSerializeWithTransfer").
  function transferList(list, self) {
    if (list === undefined) return [];
    if (list === null || typeof list !== 'object' || typeof list[Symbol.iterator] !== 'function') throw new TypeError('The transfer list is not a sequence');
    const ports = [];
    for (const p of list) {
      if (!(p instanceof MessagePort)) throw new DOMException('Only message ports can be transferred', 'DataCloneError');
      if (p === self || ports.includes(p) || portState(p).detached) throw new DOMException('A port cannot be transferred here', 'DataCloneError');
      ports.push(p);
    }
    return ports;
  }
  // A copy of `value` by the structured clone, with the ports in `transfer` moved: each gets a
  // new port on the receiving side that takes over its entanglement and the messages waiting in
  // it, and the old one is left detached. Nothing moves if the copy fails.
  function cloneWithTransfer(value, transfer, self, R = global) {
    const ports = transferList(transfer, self);
    const fresh = ports.map(() => new MessagePort(PORT_KEY));
    const data = cloneValue(value, new Map(ports.map((p, i) => [p, fresh[i]])), R);
    ports.forEach((p, i) => {
      const o = portState(p), n = portState(fresh[i]);
      n.queue = o.queue; o.queue = [];
      n.other = o.other;
      if (o.other) portState(o.other).other = fresh[i];
      o.other = null; o.detached = true;
    });
    return { data, ports: fresh };
  }
  const trustedMessage = (init) => { const e = new MessageEvent('message', init); state(e).isTrusted = true; return e; };

  // window.postMessage(message, targetOrigin, transfer), or (message, options).
  function windowPostMessage(win, args) {
    needArgs(args, 1);
    let target, transfer;
    if (typeof args[1] === 'object' && args[1] !== null) {
      target = args[1].targetOrigin === undefined ? '/' : String(args[1].targetOrigin);
      transfer = args[1].transfer;
    } else {
      if (args.length < 2) throw new TypeError('2 arguments required, but only 1 present.');
      target = String(args[1]);
      transfer = args[2];
    }
    const from = pageOriginOf();
    if (target === '/') target = from;
    else if (target !== '*') {
      let u;
      try { u = new URL(target); } catch (e) { throw new DOMException("'" + target + "' is not a valid origin", 'SyntaxError'); }
      target = u.origin;
    }
    const { data, ports } = cloneWithTransfer(args[0], transfer, null);
    setTimer(() => {
      if (target !== '*' && target !== pageOriginOf()) return;
      dispatch(win, trustedMessage({ data, origin: from, source: global, ports }));
    }, 0, [], false);
  }

  const PORT_KEY = {};
  const portStates = new WeakMap();
  const portState = (p) => portStates.get(p);
  class MessagePort extends EventTarget {
    constructor(key) {
      if (key !== PORT_KEY) throw new TypeError('Illegal constructor');
      super();
      portStates.set(this, { other: null, queue: [], started: false, closed: false, detached: false, pumping: false });
    }
    // postMessage(message, transfer), or (message, options).
    postMessage(message) {
      needArgs(arguments, 1);
      const s = portState(this), o = arguments[1];
      const transfer = o === undefined || o === null ? undefined
        : typeof o === 'object' && typeof o[Symbol.iterator] !== 'function' ? o.transfer : o;
      // Sending the port's own partner along loses the message ("doomed").
      const doomed = s.other !== null && transfer != null && typeof transfer[Symbol.iterator] === 'function' && Array.from(transfer).includes(s.other);
      const { data, ports } = cloneWithTransfer(message, transfer, this);
      if (doomed || s.closed || !s.other) return;
      const to = s.other;
      portState(to).queue.push({ data, ports });
      pumpPort(to);
    }
    start() {
      const s = portState(this);
      if (s.started) return;
      s.started = true;
      pumpPort(this);
    }
    close() {
      const s = portState(this);
      s.closed = true;
      if (s.other) { portState(s.other).other = null; s.other = null; }
    }
    get onmessage() { return handlerValue(this, 'message'); }
    set onmessage(v) {
      handlerFor(this, 'message').value = typeof v === 'function' || (v && typeof v === 'object') ? v : null;
      // Setting onmessage starts the port (HTML §9.4.4).
      this.start();
    }
  }
  defineHandlers(MessagePort.prototype, ['messageerror', 'close']);
  // Once a port is started, each waiting message is a task of its own.
  function pumpPort(p) {
    const s = portState(p);
    if (!s.started || s.pumping || !s.queue.length) return;
    s.pumping = true;
    setTimer(() => {
      s.pumping = false;
      if (s.detached || !s.queue.length) return;
      const m = s.queue.shift();
      dispatch(p, trustedMessage({ data: m.data, origin: '', ports: m.ports }));
      pumpPort(p);
    }, 0, [], false);
  }
  class MessageChannel {
    constructor() {
      const a = new MessagePort(PORT_KEY), b = new MessagePort(PORT_KEY);
      portState(a).other = b; portState(b).other = a;
      Object.defineProperties(this, { port1: { value: a, enumerable: true }, port2: { value: b, enumerable: true } });
    }
  }

  // BroadcastChannel (HTML §9.6): every other open channel of the same name in this page (the
  // only same-origin context there is) gets a copy of each message, a task each, in the order
  // the channels were made; a channel closed before its task runs gets nothing.
  const channels = [];
  const channelStates = new WeakMap();
  class BroadcastChannel extends EventTarget {
    constructor(name) {
      needArgs(arguments, 1);
      super();
      channelStates.set(this, { name: String(name), closed: false });
      channels.push(this);
    }
    get name() { return channelStates.get(this).name; }
    postMessage(message) {
      needArgs(arguments, 1);
      const s = channelStates.get(this);
      if (s.closed) throw new DOMException('The channel is closed', 'InvalidStateError');
      const data = cloneValue(message, new Map());
      const origin = pageOriginOf();
      for (const c of channels) {
        const t = channelStates.get(c);
        if (c === this || t.closed || t.name !== s.name) continue;
        setTimer(() => {
          if (t.closed) return;
          let copy;
          try { copy = cloneValue(data, new Map()); } catch (e) {
            const err = new MessageEvent('messageerror', { origin }); state(err).isTrusted = true;
            dispatch(c, err); return;
          }
          dispatch(c, trustedMessage({ data: copy, origin, source: null }));
        }, 0, [], false);
      }
    }
    close() {
      const s = channelStates.get(this);
      s.closed = true;
      const i = channels.indexOf(this);
      if (i >= 0) channels.splice(i, 1);
    }
  }
  defineHandlers(BroadcastChannel.prototype, ['message', 'messageerror']);
