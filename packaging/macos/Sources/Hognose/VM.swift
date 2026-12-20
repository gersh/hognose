// The Linux VM the browser runs in, with Apple's Virtualization framework: the kernel and
// initramfs from the app's Resources, 1 GiB of memory, the Mac's NAT network, a virtio console
// whose lines tell the app when the browser is listening, a shared folder for cookies, and, on
// Apple silicon, Rosetta for the x86_64 code. Outside what is proved, like the kernel itself.
import AppKit
import Virtualization

final class HognoseVM: NSObject, VZVirtualMachineDelegate {
    private var vm: VZVirtualMachine?
    private let consoleOut = Pipe()
    private let consoleIn = Pipe()
    private var partial = Data()
    private let log: FileHandle?
    /// Each console line, on the main queue.
    var onLine: ((String) -> Void)?
    var onStop: ((Error?) -> Void)?

    static var resources: URL { Bundle.main.resourceURL! }
    #if arch(arm64)
    static let kernelName = "Image-arm64", initrdName = "initramfs-arm64.cpio.gz"
    #else
    static let kernelName = "bzImage-x86_64", initrdName = "initramfs-x86_64.cpio.gz"
    #endif

    static var dataDir: URL {
        let d = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("Hognose")
        try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true)
        return d
    }

    static var logURL: URL {
        let d = FileManager.default.urls(for: .libraryDirectory, in: .userDomainMask)[0].appendingPathComponent("Logs/Hognose")
        try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true)
        return d.appendingPathComponent("console.log")
    }

    override init() {
        FileManager.default.createFile(atPath: HognoseVM.logURL.path, contents: nil)
        log = try? FileHandle(forWritingTo: HognoseVM.logURL)
        super.init()
    }

    /// The VM's settings. `rosetta` shares Rosetta with the VM (Apple silicon only).
    static func configuration(password: String, width: Int, height: Int, url: String?, rosetta: Bool,
                              console: VZSerialPortAttachment, validate: Bool = true) throws -> VZVirtualMachineConfiguration {
        let kernel = resources.appendingPathComponent(kernelName)
        let initrd = resources.appendingPathComponent(initrdName)
        guard FileManager.default.fileExists(atPath: kernel.path), FileManager.default.fileExists(atPath: initrd.path) else {
            throw RFBError("The app is missing its Linux (\(kernelName), \(initrdName)).")
        }
        let boot = VZLinuxBootLoader(kernelURL: kernel)
        boot.initialRamdiskURL = initrd
        var line = "console=hvc0 quiet hognose.password=\(password) hognose.size=\(width)x\(height) hognose.time=\(Int(Date().timeIntervalSince1970))"
        if let url = url, !url.isEmpty, url.count < 1500, !url.contains(" ") { line += " hognose.url=\(url)" }
        boot.commandLine = line

        let c = VZVirtualMachineConfiguration()
        c.bootLoader = boot
        c.cpuCount = max(VZVirtualMachineConfiguration.minimumAllowedCPUCount,
                         min(VZVirtualMachineConfiguration.maximumAllowedCPUCount, min(4, ProcessInfo.processInfo.processorCount)))
        c.memorySize = max(VZVirtualMachineConfiguration.minimumAllowedMemorySize,
                           min(VZVirtualMachineConfiguration.maximumAllowedMemorySize, 1 << 30))
        let net = VZVirtioNetworkDeviceConfiguration()
        net.attachment = VZNATNetworkDeviceAttachment()
        c.networkDevices = [net]
        let serial = VZVirtioConsoleDeviceSerialPortConfiguration()
        serial.attachment = console
        c.serialPorts = [serial]
        c.entropyDevices = [VZVirtioEntropyDeviceConfiguration()]
        c.memoryBalloonDevices = [VZVirtioTraditionalMemoryBalloonDeviceConfiguration()]

        var shares: [VZDirectorySharingDeviceConfiguration] = []
        let data = VZVirtioFileSystemDeviceConfiguration(tag: "hognose-data")
        data.share = VZSingleDirectoryShare(directory: VZSharedDirectory(url: dataDir, readOnly: false))
        shares.append(data)
        #if arch(arm64)
        if rosetta {
            let fs = VZVirtioFileSystemDeviceConfiguration(tag: "rosetta")
            fs.share = try VZLinuxRosettaDirectoryShare()
            shares.append(fs)
        }
        #endif
        c.directorySharingDevices = shares
        if validate { try c.validate() }
        return c
    }

    /// Whether Rosetta can be shared, installing it first if the user agrees (Apple asks).
    static func prepareRosetta(_ done: @escaping (Bool) -> Void) {
        #if arch(arm64)
        switch VZLinuxRosettaDirectoryShare.availability {
        case .installed: done(true)
        case .notInstalled:
            VZLinuxRosettaDirectoryShare.installRosetta { error in
                DispatchQueue.main.async { done(error == nil) }
            }
        default: done(false)
        }
        #else
        done(false)
        #endif
    }

    func start(password: String, width: Int, height: Int, url: String?, rosetta: Bool) throws {
        let attachment = VZFileHandleSerialPortAttachment(fileHandleForReading: consoleIn.fileHandleForReading,
                                                         fileHandleForWriting: consoleOut.fileHandleForWriting)
        let c = try HognoseVM.configuration(password: password, width: width, height: height, url: url,
                                            rosetta: rosetta, console: attachment)
        consoleOut.fileHandleForReading.readabilityHandler = { [weak self] h in
            let d = h.availableData
            DispatchQueue.main.async { self?.consume(d) }
        }
        let vm = VZVirtualMachine(configuration: c)
        vm.delegate = self
        self.vm = vm
        vm.start { [weak self] result in
            if case .failure(let error) = result { self?.onStop?(error) }
        }
    }

    private func consume(_ d: Data) {
        log?.write(d)
        partial.append(d)
        while let i = partial.firstIndex(of: 10) {
            let line = String(decoding: partial[partial.startIndex..<i], as: UTF8.self)
                .trimmingCharacters(in: .whitespacesAndNewlines)
            partial.removeSubrange(partial.startIndex...i)
            onLine?(line)
        }
    }

    func stop() {
        guard let vm = vm else { return }
        if vm.canStop { vm.stop { _ in } }
        self.vm = nil
    }

    func guestDidStop(_ virtualMachine: VZVirtualMachine) { onStop?(nil) }
    func virtualMachine(_ virtualMachine: VZVirtualMachine, didStopWithError error: Error) { onStop?(error) }
}
