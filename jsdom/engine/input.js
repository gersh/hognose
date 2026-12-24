  // ---- Focus and the browser's input: what a user's click, key or Enter does to the page.
  // build.sh puts this file into dom.js where `@include input.js` is.

  // An element that can take the focus (HTML §6.6.3, the focusable areas this engine knows):
  // a link, an enabled control, a frame, a details' summary, a `tabindex`, or editable content.
  function focusable(el) {
    if (!(el instanceof Element) || !el.isConnected) return false;
    if (el.hasAttribute('tabindex') && Number.isInteger(parseInt(el.getAttribute('tabindex'), 10))) return !el.disabled;
    if (dom(NS, id(el)) !== 0) return false;
    switch (el.localName) {
      case 'a': case 'area': return el.hasAttribute('href');
      case 'input': return !el.disabled && el.type !== 'hidden';
      case 'button': case 'select': case 'textarea': return !el.disabled;
      case 'iframe': return true;
      case 'summary': return summaryOf(el) !== null;
      default: return el.isContentEditable === true || el.getAttribute('contenteditable') === '' || el.getAttribute('contenteditable') === 'true';
    }
  }
  const trusted = (e) => { state(e).isTrusted = true; return e; };
  // The focus moves (HTML's focus update steps): blur and focusout at the old element, then
  // focus and focusin at the new one, each naming the other.
  function focusTo(el) {
    const old = activeElement && activeElement.isConnected ? activeElement : null;
    if (old === el) return;
    if (old) {
      activeElement = null;
      dispatch(old, trusted(new FocusEvent('blur', { relatedTarget: el, composed: true })));
      dispatch(old, trusted(new FocusEvent('focusout', { bubbles: true, relatedTarget: el, composed: true })));
    }
    activeElement = el;
    if (el) {
      dispatch(el, trusted(new FocusEvent('focus', { relatedTarget: old, composed: true })));
      dispatch(el, trusted(new FocusEvent('focusin', { bubbles: true, relatedTarget: old, composed: true })));
    }
  }
  const focusedElement = () => (activeElement && activeElement.isConnected ? activeElement : null);
  const TABBABLE = ['a', 'area', 'button', 'input', 'select', 'textarea', 'iframe', 'summary'];
  Object.defineProperty(HTMLElement.prototype, 'tabIndex', {
    get() {
      const v = parseInt(this.getAttribute('tabindex'), 10);
      if (Number.isInteger(v)) return v;
      return TABBABLE.includes(this.localName) || this.isContentEditable === true ? 0 : -1;
    },
    set(v) { this.setAttribute('tabindex', String(v | 0)); },
    configurable: true, enumerable: true,
  });
  Object.assign(HTMLElement.prototype, {
    focus() { if (focusable(this)) focusTo(this); },
    blur() { if (focusedElement() === this) focusTo(null); },
  });

  // Keys: the KeyboardEvent fields for a character the user typed, or a named key.
  function keyFields(key) {
    if (key.length > 2 || key === 'F1') {
      const codes = { Enter: 13, Backspace: 8, Tab: 9, Escape: 27, Delete: 46 };
      return { key, code: key, keyCode: codes[key] || 0, charCode: key === 'Enter' ? 13 : 0 };
    }
    const c = key.toUpperCase().charCodeAt(0);
    let code = '';
    if (/[a-z]/i.test(key)) code = 'Key' + key.toUpperCase();
    else if (/[0-9]/.test(key)) code = 'Digit' + key;
    else if (key === ' ') code = 'Space';
    return { key, code, keyCode: /[a-z0-9 ]/i.test(key) ? c : 0, charCode: key.codePointAt(0), shiftKey: key !== key.toLowerCase() };
  }
  // A key pressed at `el`: keydown, keypress for one that types, then `act` unless a listener
  // cancelled them, then keyup. Returns whether `act` ran.
  function press(el, key, act) {
    const f = keyFields(key);
    const init = (type) => ({ bubbles: true, cancelable: type !== 'keyup', composed: true, key: f.key, code: f.code,
      keyCode: type === 'keypress' ? f.charCode : f.keyCode, charCode: type === 'keypress' ? f.charCode : 0, shiftKey: !!f.shiftKey, view: global });
    let go = dispatch(el, trusted(new KeyboardEvent('keydown', init('keydown'))));
    if (go && f.charCode) go = dispatch(el, trusted(new KeyboardEvent('keypress', init('keypress'))));
    if (go) act();
    dispatch(el, trusted(new KeyboardEvent('keyup', init('keyup'))));
    return go;
  }
  // The change a value went through, as the key that made it: one character added at the end,
  // or the last one taken away (Backspace). Anything else has no key.
  function keyOf(old, now) {
    if (now.length > old.length && now.startsWith(old)) {
      const added = now.slice(old.length);
      if ([...added].length === 1) return added;
    }
    if (old.length > now.length && old.startsWith(now) && [...old.slice(now.length)].length === 1) return 'Backspace';
    return null;
  }
  // The new value typed into a text control: through its key, if there is one, with beforeinput
  // (which can cancel it) and input.
  function typeValue(el, text) {
    const old = el.value;
    const key = keyOf(old, text);
    const inputType = key === 'Backspace' ? 'deleteContentBackward' : 'insertText';
    const data = key === 'Backspace' ? null : key !== null ? key : text;
    const apply = () => {
      if (!dispatch(el, trusted(new InputEvent('beforeinput', { bubbles: true, cancelable: true, composed: true, data, inputType })))) return;
      el.value = text;
      dispatch(el, trusted(new InputEvent('input', { bubbles: true, composed: true, data, inputType })));
    };
    if (key === null) apply();
    else press(el, key, apply);
  }
  // A user's click: pointerdown and mousedown, which move the focus unless cancelled, then
  // pointerup, mouseup and click.
  function userClick(el) {
    const mouse = (type, more) => trusted(new MouseEvent(type, Object.assign({ bubbles: true, cancelable: true, composed: true, detail: 1, view: global }, more)));
    const down = dispatch(el, trusted(new PointerEvent('pointerdown', { bubbles: true, cancelable: true, composed: true, pointerType: 'mouse', isPrimary: true })))
      & dispatch(el, mouse('mousedown', { buttons: 1 }));
    if (down) {
      let t = el;
      while (t && !(t instanceof Element && focusable(t))) t = t.parentElement;
      focusTo(t || null);
    }
    dispatch(el, trusted(new PointerEvent('pointerup', { bubbles: true, cancelable: true, composed: true, pointerType: 'mouse', isPrimary: true })));
    dispatch(el, mouse('mouseup'));
    dispatch(el, mouse('click'));
  }
  class PointerEvent extends MouseEvent {
    constructor(type, init) {
      init = init == null ? {} : init;
      super(type, init);
      const s = state(this);
      s.pointerId = init.pointerId | 0;
      s.pointerType = init.pointerType === undefined ? '' : String(init.pointerType);
      s.isPrimary = !!init.isPrimary;
      for (const k of ['width', 'height']) s[k] = init[k] === undefined ? 1 : +init[k];
      for (const k of ['pressure', 'tangentialPressure', 'tiltX', 'tiltY', 'twist']) s[k] = +init[k] || 0;
    }
    get pointerId() { return state(this).pointerId; }
    get pointerType() { return state(this).pointerType; }
    get isPrimary() { return state(this).isPrimary; }
    get width() { return state(this).width; }
    get height() { return state(this).height; }
    get pressure() { return state(this).pressure; }
    get tiltX() { return state(this).tiltX; }
    get tiltY() { return state(this).tiltY; }
    get twist() { return state(this).twist; }
    getCoalescedEvents() { return []; }
    getPredictedEvents() { return []; }
  }
  // contenteditable, inherited: the nearest element that says true (or plaintext-only) or false.
  Object.defineProperties(HTMLElement.prototype, {
    contentEditable: {
      get() {
        const v = this.getAttribute('contenteditable');
        if (v === null) return 'inherit';
        const l = v.toLowerCase();
        return l === '' || l === 'true' ? 'true' : l === 'false' ? 'false' : l === 'plaintext-only' ? 'plaintext-only' : 'inherit';
      },
      set(v) {
        const l = String(v).toLowerCase();
        if (l === 'inherit') this.removeAttribute('contenteditable');
        else if (['true', 'false', 'plaintext-only'].includes(l)) this.setAttribute('contenteditable', l);
        else throw new DOMException('Not a contenteditable value', 'SyntaxError');
      },
      configurable: true, enumerable: true,
    },
    isContentEditable: {
      get() {
        for (let t = this; t instanceof HTMLElement; t = t.parentElement) {
          const c = t.contentEditable;
          if (c === 'true' || c === 'plaintext-only') return true;
          if (c === 'false') return false;
        }
        return false;
      },
      configurable: true, enumerable: true,
    },
  });
