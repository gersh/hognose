// Hognose for macOS: a window onto the browser, which runs in a small Linux VM (see VM.swift).
// `Hognose --check` validates the VM's configuration and exits (for CI, where VMs can't run).
import AppKit
import Virtualization

final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private var window: NSWindow!
    private let view = ViewerView()
    private let status = NSTextField(labelWithString: "Starting Hognose…")
    private let vm = HognoseVM()
    private var client: RFBClient?
    private let password = RFBClient.newPassword()
    private var width = 1280, height = 800
    private var ready = false
    private var lastLines: [String] = []
    var url: String?

    func applicationDidFinishLaunching(_ notification: Notification) {
        buildMenu()
        let area = NSScreen.main?.visibleFrame.size ?? CGSize(width: 1440, height: 900)
        width = max(640, min(1280, Int(area.width) - 80))
        height = max(480, min(860, Int(area.height) - 60))
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: width, height: height),
                          styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
        window.title = "Hognose"
        window.delegate = self
        view.frame = NSRect(x: 0, y: 0, width: width, height: height)
        status.font = NSFont.systemFont(ofSize: 15)
        status.textColor = .secondaryLabelColor
        status.alignment = .center
        status.frame = NSRect(x: 0, y: CGFloat(height) / 2 - 12, width: CGFloat(width), height: 24)
        status.autoresizingMask = [.width, .minYMargin, .maxYMargin]
        view.addSubview(status)
        window.contentView = view
        window.center()
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(view)
        NSApp.activate(ignoringOtherApps: true)

        guard VZVirtualMachine.isSupported else {
            fail("This Mac can't run virtual machines, which Hognose needs.")
            return
        }
        vm.onLine = { [weak self] line in self?.console(line) }
        vm.onStop = { [weak self] error in
            guard let self = self else { return }
            if let error = error { self.fail("The VM stopped: \(error.localizedDescription)") }
            else if !self.ready { self.fail("The VM stopped before the browser started.") }
            else { NSApp.terminate(nil) }
        }
        HognoseVM.prepareRosetta { [weak self] rosetta in
            guard let self = self else { return }
            if !rosetta { self.say("Starting Hognose (without Rosetta, so more slowly)…") }
            do {
                try self.vm.start(password: self.password, width: self.width, height: self.height, url: self.url, rosetta: rosetta)
            } catch {
                self.fail(error.localizedDescription)
            }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 180) { [weak self] in
            if let self = self, !self.ready { self.fail("The browser did not start in time.") }
        }
    }

    private func say(_ text: String) { status.stringValue = text }

    private func console(_ line: String) {
        lastLines.append(line)
        if lastLines.count > 12 { lastLines.removeFirst() }
        if line.hasPrefix("HOGNOSE-READY ") {
            let target = String(line.dropFirst("HOGNOSE-READY ".count))
            let parts = target.split(separator: ":")
            guard parts.count == 2, let port = UInt16(parts[1]) else { return }
            connect(host: String(parts[0]), port: port)
        } else if line.hasPrefix("HOGNOSE-ERROR ") {
            fail(String(line.dropFirst("HOGNOSE-ERROR ".count)))
        } else if line.hasPrefix("HOGNOSE-X86 qemu") {
            say("Starting Hognose (Rosetta can't run it on this macOS, so more slowly)…")
        }
    }

    private func connect(host: String, port: UInt16) {
        say("Connecting…")
        let password = self.password
        DispatchQueue.global().async { [weak self] in
            do {
                let c = try RFBClient(host: host, port: port, password: password)
                DispatchQueue.main.async { self?.show(c) }
            } catch {
                DispatchQueue.main.async { self?.fail("Could not reach the browser: \(error)") }
            }
        }
    }

    private func show(_ c: RFBClient) {
        ready = true
        client = c
        status.removeFromSuperview()
        window.setContentSize(NSSize(width: c.width, height: c.height))
        view.frame = NSRect(x: 0, y: 0, width: c.width, height: c.height)
        view.client = c
        c.onUpdate = { [weak self] box in DispatchQueue.main.async { self?.view.setNeedsDisplay(box) } }
        c.onCutText = { text in
            DispatchQueue.main.async {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(text, forType: .string)
            }
        }
        c.onClose = { _ in DispatchQueue.main.async { NSApp.terminate(nil) } }
        c.start()
        window.makeFirstResponder(view)
    }

    private var failed = false
    private func fail(_ message: String) {
        guard !failed else { return }
        failed = true
        let alert = NSAlert()
        alert.messageText = "Hognose could not start"
        alert.informativeText = message + "\n\nThe VM's console is logged in " + HognoseVM.logURL.path
        alert.alertStyle = .critical
        alert.runModal()
        NSApp.terminate(nil)
    }

    func windowDidResignKey(_ notification: Notification) { view.releaseModifiers() }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) {
        client?.disconnect()
        vm.stop()
    }

    private func buildMenu() {
        let main = NSMenu()
        let appItem = NSMenuItem()
        main.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "About Hognose", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Hide Hognose", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "Quit Hognose", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        let editItem = NSMenuItem()
        main.addItem(editItem)
        let edit = NSMenu(title: "Edit")
        edit.addItem(withTitle: "Paste", action: #selector(ViewerView.paste(_:)), keyEquivalent: "v")
        editItem.submenu = edit
        let windowItem = NSMenuItem()
        main.addItem(windowItem)
        let windowMenu = NSMenu(title: "Window")
        windowMenu.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windowMenu.addItem(withTitle: "Close", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        windowItem.submenu = windowMenu
        NSApp.mainMenu = main
        NSApp.windowsMenu = windowMenu
    }
}

let arguments = CommandLine.arguments.dropFirst()
if arguments.first == "--check" {
    // The build's smoke test: the resources are there and the configuration builds, and is valid
    // where VMs can run (not on CI's Macs, which are VMs themselves).
    do {
        let supported = VZVirtualMachine.isSupported
        _ = try HognoseVM.configuration(password: "check", width: 800, height: 600, url: nil, rosetta: false,
                                        console: VZFileHandleSerialPortAttachment(fileHandleForReading: Pipe().fileHandleForReading,
                                                                                  fileHandleForWriting: Pipe().fileHandleForWriting),
                                        validate: supported)
        print("check: ok (\(HognoseVM.kernelName), \(HognoseVM.initrdName); " +
              (supported ? "the configuration is valid)" : "not validated: this Mac can't run VMs)"))
        exit(0)
    } catch {
        print("check: FAIL, \(error)")
        exit(1)
    }
}
let app = NSApplication.shared
let delegate = AppDelegate()
delegate.url = arguments.first(where: { !$0.hasPrefix("-") })
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
