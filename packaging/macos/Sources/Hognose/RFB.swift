// A small RFB 3.8 (VNC) client, as in the Windows app: 32-bit pixels (0x00RRGGBB, little-endian)
// and the Raw and CopyRect encodings, which gui sends. Outside what is proved, like any viewer.
import CommonCrypto
import Darwin
import AppKit

struct RFBError: Error, CustomStringConvertible {
    let description: String
    init(_ d: String) { description = d }
}

final class RFBClient {
    private let fd: Int32
    private var buffer = [UInt8](repeating: 0, count: 1 << 16)
    private var head = 0, tail = 0  // the unread bytes are buffer[head..<tail]
    private let sendLock = NSLock()
    let frameLock = NSLock()
    private(set) var width = 0
    private(set) var height = 0
    /// The frame, width * height pixels of 0x00RRGGBB. Hold frameLock to read it.
    private(set) var pixels: [UInt32] = []
    var onUpdate: ((CGRect) -> Void)?
    var onCutText: ((String) -> Void)?
    var onClose: ((Error?) -> Void)?

    /// Connects, retrying for a while (the VM's address can take a moment to answer), and does
    /// the handshake.
    init(host: String, port: UInt16, password: String, timeout: TimeInterval = 20) throws {
        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = port.bigEndian
        guard inet_pton(AF_INET, host, &addr.sin_addr) == 1 else { throw RFBError("not an address: \(host)") }
        let deadline = Date().addingTimeInterval(timeout)
        var s: Int32 = -1
        while true {
            s = socket(AF_INET, SOCK_STREAM, 0)
            guard s >= 0 else { throw RFBError("no socket") }
            let r = withUnsafePointer(to: &addr) {
                $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                    Darwin.connect(s, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
                }
            }
            if r == 0 { break }
            close(s)
            if Date() > deadline { throw RFBError("could not connect to \(host):\(port)") }
            Thread.sleep(forTimeInterval: 0.25)
        }
        fd = s
        var one: Int32 = 1
        setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, socklen_t(MemoryLayout<Int32>.size))
        setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, socklen_t(MemoryLayout<Int32>.size))
        do { try handshake(password) } catch { close(fd); throw error }
    }

    deinit { close(fd) }

    func disconnect() { shutdown(fd, SHUT_RDWR) }

    private func handshake(_ password: String) throws {
        let version = try read(12)
        guard version.starts(with: Array("RFB ".utf8)) else { throw RFBError("not a VNC server") }
        write(Array("RFB 003.008\n".utf8))
        let n = Int(try read(1)[0])
        if n == 0 { throw RFBError(try reason()) }
        let types = try read(n)
        let kind: UInt8 = types.contains(2) ? 2 : types.contains(1) ? 1 : 0
        guard kind != 0 else { throw RFBError("no security type this viewer knows") }
        write([kind])
        if kind == 2 { write(try RFBClient.desResponse(password, try read(16))) }
        if try u32() != 0 { throw RFBError(try reason()) }
        write([1]) // shared
        width = Int(try u16())
        height = Int(try u16())
        _ = try read(16)
        _ = try read(Int(try u32()))
        guard width > 0, height > 0, width * height <= 64 << 20 else { throw RFBError("bad frame size") }
        pixels = [UInt32](repeating: 0xffffff, count: width * height)
        // SetPixelFormat: 32 bits, depth 24, little-endian, true colour, red at 16, green 8, blue 0.
        write([0, 0, 0, 0, 32, 24, 0, 1, 0, 255, 0, 255, 0, 255, 16, 8, 0, 0, 0, 0])
        // SetEncodings: CopyRect (1), Raw (0).
        write([2, 0, 0, 2, 0, 0, 0, 1, 0, 0, 0, 0])
    }

    private func reason() throws -> String {
        let n = Int(try u32())
        return n > 0 && n < 4096 ? String(decoding: try read(n), as: UTF8.self) : "refused"
    }

    /// VNC authentication: the challenge under DES, keyed by the password's first eight bytes,
    /// each bit-reversed.
    static func desResponse(_ password: String, _ challenge: [UInt8]) throws -> [UInt8] {
        var key = [UInt8](repeating: 0, count: 8)
        for (i, b) in password.utf8.prefix(8).enumerated() {
            var r: UInt8 = 0
            for j in 0..<8 where b & (1 << j) != 0 { r |= 0x80 >> j }
            key[i] = r
        }
        var out = [UInt8](repeating: 0, count: 16)
        var moved = 0
        let status = CCCrypt(CCOperation(kCCEncrypt), CCAlgorithm(kCCAlgorithmDES), CCOptions(kCCOptionECBMode),
                             key, kCCKeySizeDES, nil, challenge, 16, &out, 16, &moved)
        guard status == kCCSuccess, moved == 16 else { throw RFBError("DES failed") }
        return out
    }

    static func newPassword() -> String {
        let alphabet = Array("abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789")
        return String((0..<8).map { _ in alphabet[Int.random(in: 0..<alphabet.count)] })
    }

    /// Reads messages on a thread of its own until the connection ends.
    func start() {
        let t = Thread { [weak self] in self?.run() }
        t.name = "rfb"
        t.start()
    }

    private func run() {
        var failure: Error?
        do {
            request(incremental: false)
            while true {
                let kind = try read(1)[0]
                switch kind {
                case 0: try update()
                case 1: _ = try read(1); _ = try u16(); _ = try read(6 * Int(try u16()))
                case 2: NSSound.beep()
                case 3:
                    _ = try read(3)
                    let n = Int(try u32())
                    guard n <= 16 << 20 else { throw RFBError("cut text too long") }
                    let text = String(decoding: try read(n).map { UInt16($0) }, as: UTF16.self) // Latin-1
                    onCutText?(text)
                default: throw RFBError("unknown message \(kind)")
                }
            }
        } catch let e as RFBError where e.description == "closed" {
            failure = nil
        } catch {
            failure = error
        }
        onClose?(failure)
    }

    private func update() throws {
        _ = try read(1)
        let n = Int(try u16())
        var box = CGRect.null
        for _ in 0..<n {
            let x = Int(try u16()), y = Int(try u16()), w = Int(try u16()), h = Int(try u16())
            let enc = try u32()
            guard x + w <= width, y + h <= height else { throw RFBError("a rectangle outside the frame") }
            if enc == 0 {
                for j in 0..<h {
                    let row = try read(w * 4)
                    frameLock.lock()
                    pixels.withUnsafeMutableBytes { dst in
                        row.withUnsafeBytes { src in
                            dst.baseAddress!.advanced(by: ((y + j) * width + x) * 4).copyMemory(from: src.baseAddress!, byteCount: w * 4)
                        }
                    }
                    frameLock.unlock()
                }
            } else if enc == 1 {
                let sx = Int(try u16()), sy = Int(try u16())
                guard sx + w <= width, sy + h <= height else { throw RFBError("a copy from outside the frame") }
                frameLock.lock()
                var copy = [UInt32](repeating: 0, count: w * h)
                for j in 0..<h { for i in 0..<w { copy[j * w + i] = pixels[(sy + j) * width + sx + i] } }
                for j in 0..<h { for i in 0..<w { pixels[(y + j) * width + x + i] = copy[j * w + i] } }
                frameLock.unlock()
            } else {
                throw RFBError("an encoding this viewer did not ask for: \(enc)")
            }
            if w > 0 && h > 0 { box = box.union(CGRect(x: x, y: y, width: w, height: h)) }
        }
        if !box.isNull { onUpdate?(box) }
        request(incremental: true)
    }

    /// The frame as an image (a copy).
    func image() -> CGImage? {
        frameLock.lock()
        let data = pixels.withUnsafeBytes { Data($0) }
        frameLock.unlock()
        guard let provider = CGDataProvider(data: data as CFData) else { return nil }
        return CGImage(width: width, height: height, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: width * 4,
                       space: CGColorSpace(name: CGColorSpace.sRGB)!,
                       bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.noneSkipFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue),
                       provider: provider, decode: nil, shouldInterpolate: false, intent: .defaultIntent)
    }

    // Messages to the server.
    func request(incremental: Bool) {
        write([3, incremental ? 1 : 0, 0, 0, 0, 0, UInt8(width >> 8), UInt8(width & 255), UInt8(height >> 8), UInt8(height & 255)])
    }

    func key(_ sym: UInt32, down: Bool) {
        write([4, down ? 1 : 0, 0, 0, UInt8(sym >> 24), UInt8((sym >> 16) & 255), UInt8((sym >> 8) & 255), UInt8(sym & 255)])
    }

    func tap(_ sym: UInt32) {
        key(sym, down: true)
        key(sym, down: false)
    }

    func pointer(buttons: UInt8, x: Int, y: Int) {
        let px = max(0, min(width - 1, x)), py = max(0, min(height - 1, y))
        write([5, buttons, UInt8(px >> 8), UInt8(px & 255), UInt8(py >> 8), UInt8(py & 255)])
    }

    /// Text for the focused field: RFB's cut text is Latin-1, so other characters go as keys.
    func paste(_ text: String) {
        var latin: [UInt8] = []
        func flush() {
            guard !latin.isEmpty else { return }
            let n = UInt32(latin.count)
            write([6, 0, 0, 0, UInt8(n >> 24), UInt8((n >> 16) & 255), UInt8((n >> 8) & 255), UInt8(n & 255)] + latin)
            latin = []
        }
        for u in text.unicodeScalars {
            if u.value < 0x100 { latin.append(UInt8(u.value)); continue }
            flush()
            tap(0x0100_0000 | u.value)
        }
        flush()
    }

    // Reading and writing.
    private func fill() throws {
        if head == tail { head = 0; tail = 0 }
        let k = buffer.withUnsafeMutableBytes { Darwin.read(fd, $0.baseAddress!.advanced(by: tail), $0.count - tail) }
        if k <= 0 { throw RFBError("closed") }
        tail += k
    }

    private func read(_ n: Int) throws -> [UInt8] {
        var out = [UInt8]()
        out.reserveCapacity(n)
        while out.count < n {
            if head == tail { try fill() }
            let k = min(n - out.count, tail - head)
            out.append(contentsOf: buffer[head..<head + k])
            head += k
        }
        return out
    }

    private func u16() throws -> UInt16 { let b = try read(2); return UInt16(b[0]) << 8 | UInt16(b[1]) }
    private func u32() throws -> UInt32 {
        let b = try read(4)
        return UInt32(b[0]) << 24 | UInt32(b[1]) << 16 | UInt32(b[2]) << 8 | UInt32(b[3])
    }

    private func write(_ bytes: [UInt8]) {
        sendLock.lock()
        defer { sendLock.unlock() }
        var sent = 0
        while sent < bytes.count {
            let k = bytes.withUnsafeBytes { Darwin.write(fd, $0.baseAddress!.advanced(by: sent), bytes.count - sent) }
            if k <= 0 { return }
            sent += k
        }
    }
}
