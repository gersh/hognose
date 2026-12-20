// Shows gui's frames and sends it the keyboard, mouse and clipboard. One frame pixel is one
// point. Outside what is proved, like any VNC viewer.
import AppKit
import Carbon.HIToolbox

final class ViewerView: NSView {
    var client: RFBClient? {
        didSet { needsDisplay = true }
    }
    private var buttons: UInt8 = 0
    private var scrolled: CGFloat = 0
    private var modifiers: NSEvent.ModifierFlags = []

    override var isFlipped: Bool { true }
    override var acceptsFirstResponder: Bool { true }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }

    override func draw(_ dirtyRect: NSRect) {
        NSColor.white.setFill()
        dirtyRect.fill()
        guard let c = client, let image = c.image(), let ctx = NSGraphicsContext.current?.cgContext else { return }
        ctx.saveGState()
        ctx.interpolationQuality = .none
        // The view is flipped (y down); an image draws upright only in an unflipped space.
        ctx.translateBy(x: 0, y: CGFloat(c.height))
        ctx.scaleBy(x: 1, y: -1)
        ctx.draw(image, in: CGRect(x: 0, y: 0, width: c.width, height: c.height))
        ctx.restoreGState()
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        for t in trackingAreas { removeTrackingArea(t) }
        addTrackingArea(NSTrackingArea(rect: bounds, options: [.mouseMoved, .activeInKeyWindow, .inVisibleRect], owner: self, userInfo: nil))
    }

    // The mouse.
    private func send(_ e: NSEvent, extra: UInt8 = 0) {
        let p = convert(e.locationInWindow, from: nil)
        client?.pointer(buttons: buttons | extra, x: Int(p.x), y: Int(p.y))
    }
    override func mouseDown(with e: NSEvent) { buttons |= 1; send(e) }
    override func mouseUp(with e: NSEvent) { buttons &= ~1; send(e) }
    override func rightMouseDown(with e: NSEvent) { buttons |= 4; send(e) }
    override func rightMouseUp(with e: NSEvent) { buttons &= ~4; send(e) }
    override func otherMouseDown(with e: NSEvent) { buttons |= 2; send(e) }
    override func otherMouseUp(with e: NSEvent) { buttons &= ~2; send(e) }
    override func mouseMoved(with e: NSEvent) { send(e) }
    override func mouseDragged(with e: NSEvent) { send(e) }
    override func rightMouseDragged(with e: NSEvent) { send(e) }
    override func scrollWheel(with e: NSEvent) {
        // A wheel step is buttons 4 (up) and 5 (down); a trackpad's fine deltas add up to steps.
        scrolled += e.hasPreciseScrollingDeltas ? e.scrollingDeltaY / 12 : e.scrollingDeltaY
        while abs(scrolled) >= 1 {
            let bit: UInt8 = scrolled > 0 ? 8 : 16
            send(e, extra: bit)
            send(e)
            scrolled -= scrolled > 0 ? 1 : -1
        }
    }

    // The keyboard.
    override func flagsChanged(with e: NSEvent) {
        let now = e.modifierFlags.intersection([.shift, .control, .option])
        let table: [(NSEvent.ModifierFlags, UInt32)] = [(.shift, 0xffe1), (.control, 0xffe3), (.option, 0xffe9)]
        for (flag, sym) in table {
            if now.contains(flag) != modifiers.contains(flag) { client?.key(sym, down: now.contains(flag)) }
        }
        modifiers = now
    }

    private static let special: [Int: UInt32] = [
        kVK_Return: 0xff0d, kVK_ANSI_KeypadEnter: 0xff0d, kVK_Tab: 0xff09, kVK_Delete: 0xff08,
        kVK_ForwardDelete: 0xffff, kVK_Escape: 0xff1b, kVK_LeftArrow: 0xff51, kVK_UpArrow: 0xff52,
        kVK_RightArrow: 0xff53, kVK_DownArrow: 0xff54, kVK_Home: 0xff50, kVK_End: 0xff57,
        kVK_PageUp: 0xff55, kVK_PageDown: 0xff56, kVK_F5: 0xffc2,
    ]

    override func keyDown(with e: NSEvent) {
        guard let c = client else { return }
        let plain = e.charactersIgnoringModifiers?.lowercased() ?? ""
        if e.modifierFlags.contains(.command) {
            // Browser habits: Cmd+L for the address bar (gui's Ctrl+L), Cmd+R to reload.
            if plain == "l" { c.key(0xffe3, down: true); c.tap(0x6c); c.key(0xffe3, down: false) }
            else if plain == "r" { c.tap(0xffc2) }
            return
        }
        if let sym = ViewerView.special[Int(e.keyCode)] { c.tap(sym); return }
        if e.modifierFlags.contains(.control) {
            for u in plain.unicodeScalars where u.value < 0x80 { c.tap(u.value) }
            return
        }
        for u in (e.characters ?? "").unicodeScalars where u.value >= 0x20 && u.value != 0x7f && !(0xf700...0xf8ff).contains(u.value) {
            c.tap(u.value < 0x100 ? u.value : 0x0100_0000 | u.value)
        }
    }

    @objc func paste(_ sender: Any?) {
        if let text = NSPasteboard.general.string(forType: .string) { client?.paste(text) }
    }

    /// Releases keys held when the window loses focus, which would stay down in the browser.
    func releaseModifiers() {
        for sym: UInt32 in [0xffe1, 0xffe3, 0xffe9] { client?.key(sym, down: false) }
        modifiers = []
    }
}
