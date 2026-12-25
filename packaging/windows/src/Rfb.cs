// A small RFB 3.8 (VNC) client: what the app needs to show gui's frames and send it input. It
// asks for 32-bit pixels, 0x00RRGGBB little-endian (a Format32bppRgb bitmap's layout), and the
// Raw and CopyRect encodings, which gui sends. It has no WinForms in it, so the test can run it
// on Linux against gui. Like the VNC viewers people use, it is outside what is proved.
using System;
using System.IO;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Threading;

namespace Hognose
{
    public sealed class RfbException : Exception
    {
        public RfbException(string message) : base(message) { }
    }

    public sealed class RfbClient : IDisposable
    {
        readonly TcpClient tcp;
        readonly NetworkStream output; // written whole messages at a time, from any thread
        readonly Stream stream;         // read, buffered, by the reading thread
        readonly object sendLock = new object();
        public int Width { get; private set; }
        public int Height { get; private set; }
        public string Name { get; private set; }
        /// The frame, Width * Height pixels of 0x00RRGGBB. Lock FrameLock to read it.
        public int[] Pixels { get; private set; }
        public readonly object FrameLock = new object();
        /// After each update, with the box it changed (x, y, width, height).
        public event Action<int, int, int, int> Updated;
        public event Action<string> CutText;
        public event Action Bell;
        /// The frame is now Width x Height (a size this viewer asked for, or the server's own).
        public event Action<int, int> Resized;
        /// Whether the server takes SetDesktopSize (it said so with an ExtendedDesktopSize).
        public bool CanResize { get; private set; }
        /// When the connection ends; null if the server closed it cleanly.
        public event Action<Exception> Closed;

        RfbClient(TcpClient tcp)
        {
            this.tcp = tcp;
            tcp.NoDelay = true;
            output = tcp.GetStream();
            stream = new BufferedStream(output, 1 << 16);
        }

        /// Connects and does the handshake; throws RfbException if the server refuses.
        public static RfbClient Connect(string host, int port, string password, int timeoutMs = 10000)
        {
            var tcp = new TcpClient();
            var connecting = tcp.BeginConnect(host, port, null, null);
            if (!connecting.AsyncWaitHandle.WaitOne(timeoutMs)) { tcp.Close(); throw new RfbException("no answer from " + host + ":" + port); }
            tcp.EndConnect(connecting);
            var c = new RfbClient(tcp);
            try
            {
                tcp.ReceiveTimeout = timeoutMs;
                c.Handshake(password);
                tcp.ReceiveTimeout = 0;
            }
            catch
            {
                c.Dispose();
                throw;
            }
            return c;
        }

        void Handshake(string password)
        {
            var version = Encoding.ASCII.GetString(Read(12));
            if (!version.StartsWith("RFB ")) throw new RfbException("not a VNC server");
            Write(Encoding.ASCII.GetBytes("RFB 003.008\n"));
            int n = Read(1)[0];
            if (n == 0) throw new RfbException(Reason());
            var types = Read(n);
            byte kind = Array.IndexOf(types, (byte)2) >= 0 ? (byte)2 : Array.IndexOf(types, (byte)1) >= 0 ? (byte)1 : (byte)0;
            if (kind == 0) throw new RfbException("no security type this viewer knows");
            Write(new[] { kind });
            if (kind == 2) Write(DesResponse(password ?? "", Read(16)));
            if (U32() != 0) throw new RfbException(Reason());
            Write(new byte[] { 1 }); // shared
            Width = U16();
            Height = U16();
            Read(16); // the server's pixel format: we set our own
            Name = Encoding.UTF8.GetString(Read((int)U32()));
            if (Width <= 0 || Height <= 0 || (long)Width * Height > 64L << 20) throw new RfbException("bad frame size");
            Pixels = new int[Width * Height];
            // SetPixelFormat: 32 bits, depth 24, little-endian, true colour, red at 16, green 8, blue 0.
            Write(new byte[] { 0, 0, 0, 0, 32, 24, 0, 1, 0, 255, 0, 255, 0, 255, 16, 8, 0, 0, 0, 0 });
            // SetEncodings: CopyRect (1), Raw (0), DesktopSize (-223), ExtendedDesktopSize (-308).
            Write(new byte[] { 2, 0, 0, 4, 0, 0, 0, 1, 0, 0, 0, 0, 0xff, 0xff, 0xff, 0x21, 0xff, 0xff, 0xfe, 0xcc });
            Flush();
        }

        string Reason()
        {
            uint n = U32();
            return n > 0 && n < 4096 ? Encoding.UTF8.GetString(Read((int)n)) : "refused";
        }

        /// VNC authentication: the challenge, encrypted with DES under the password's first eight
        /// bytes, each bit-reversed.
        public static byte[] DesResponse(string password, byte[] challenge)
        {
            var key = new byte[8];
            var p = Encoding.GetEncoding("ISO-8859-1").GetBytes(password);
            for (int i = 0; i < 8 && i < p.Length; i++)
            {
                byte b = p[i], r = 0;
                for (int j = 0; j < 8; j++) if ((b & (1 << j)) != 0) r |= (byte)(0x80 >> j);
                key[i] = r;
            }
            using (var des = DES.Create())
            {
                des.Mode = CipherMode.ECB;
                des.Padding = PaddingMode.None;
                using (var e = des.CreateEncryptor(key, null))
                    return e.TransformFinalBlock(challenge, 0, 16);
            }
        }

        /// A random password whose DES key is not weak (.NET refuses weak keys).
        public static string NewPassword()
        {
            const string alphabet = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";
            using (var rng = RandomNumberGenerator.Create())
            {
                var b = new byte[8];
                while (true)
                {
                    rng.GetBytes(b);
                    var sb = new StringBuilder();
                    foreach (var x in b) sb.Append(alphabet[x % alphabet.Length]);
                    var s = sb.ToString();
                    try { DesResponse(s, new byte[16]); return s; } catch (CryptographicException) { }
                }
            }
        }

        /// Reads messages until the connection ends, on a thread of its own.
        public void Start()
        {
            var t = new Thread(Run) { IsBackground = true, Name = "rfb" };
            t.Start();
        }

        void Run()
        {
            Exception error = null;
            try
            {
                Request(false);
                while (true)
                {
                    int kind = stream.ReadByte();
                    if (kind < 0) break;
                    switch (kind)
                    {
                        case 0: Update(); break;
                        case 1: Read(1); U16(); Read(6 * U16()); break; // colour map: unused at 32 bits
                        case 2: Bell?.Invoke(); break;
                        case 3:
                            Read(3);
                            uint n = U32();
                            if (n > 16u << 20) throw new RfbException("cut text too long");
                            CutText?.Invoke(Encoding.GetEncoding("ISO-8859-1").GetString(Read((int)n)));
                            break;
                        default: throw new RfbException("unknown message " + kind);
                    }
                }
            }
            catch (Exception e) when (e is IOException || e is RfbException || e is ObjectDisposedException || e is SocketException)
            {
                error = e;
            }
            Closed?.Invoke(error);
        }

        void Update()
        {
            Read(1);
            int n = U16();
            int x0 = Width, y0 = Height, x1 = 0, y1 = 0;
            for (int r = 0; r < n; r++)
            {
                int x = U16(), y = U16(), w = U16(), h = U16();
                int enc = (int)U32();
                if (enc == -223 || enc == -308)
                {
                    // The frame's new size; for ExtendedDesktopSize, x is the reason and y the
                    // status (0: done), then the screens.
                    if (enc == -308)
                    {
                        int screens = Read(4)[0];
                        Read(16 * screens);
                        CanResize = true;
                        if (y != 0) continue;
                    }
                    if (w <= 0 || h <= 0 || (long)w * h > 64L << 20) throw new RfbException("bad frame size");
                    if (w != Width || h != Height)
                    {
                        lock (FrameLock)
                        {
                            Pixels = new int[w * h];
                            Width = w;
                            Height = h;
                        }
                        x0 = Width; y0 = Height; x1 = 0; y1 = 0;
                        Resized?.Invoke(w, h);
                    }
                    continue;
                }
                if (x + w > Width || y + h > Height) throw new RfbException("a rectangle outside the frame");
                if (enc == 0)
                {
                    var row = new byte[w * 4];
                    for (int j = 0; j < h; j++)
                    {
                        ReadInto(row);
                        lock (FrameLock) Buffer.BlockCopy(row, 0, Pixels, ((y + j) * Width + x) * 4, row.Length);
                    }
                }
                else if (enc == 1)
                {
                    int sx = U16(), sy = U16();
                    if (sx + w > Width || sy + h > Height) throw new RfbException("a copy from outside the frame");
                    lock (FrameLock)
                    {
                        var copy = new int[w * h];
                        for (int j = 0; j < h; j++) Array.Copy(Pixels, (sy + j) * Width + sx, copy, j * w, w);
                        for (int j = 0; j < h; j++) Array.Copy(copy, j * w, Pixels, (y + j) * Width + x, w);
                    }
                }
                else throw new RfbException("an encoding this viewer did not ask for: " + enc);
                if (w > 0 && h > 0)
                {
                    x0 = Math.Min(x0, x); y0 = Math.Min(y0, y);
                    x1 = Math.Max(x1, x + w); y1 = Math.Max(y1, y + h);
                }
            }
            if (x1 > x0 && y1 > y0) Updated?.Invoke(x0, y0, x1 - x0, y1 - y0);
            Request(true);
        }

        // Messages to the server.
        public void Request(bool incremental)
        {
            Send(new byte[] { 3, (byte)(incremental ? 1 : 0), 0, 0, 0, 0, (byte)(Width >> 8), (byte)Width, (byte)(Height >> 8), (byte)Height });
        }

        /// SetDesktopSize: asks for a frame w x h, one screen.
        public void Resize(int w, int h)
        {
            w = Math.Max(1, Math.Min(4096, w));
            h = Math.Max(1, Math.Min(4096, h));
            Send(new byte[] { 251, 0, (byte)(w >> 8), (byte)w, (byte)(h >> 8), (byte)h, 1, 0,
                              0, 0, 0, 0, 0, 0, 0, 0, (byte)(w >> 8), (byte)w, (byte)(h >> 8), (byte)h, 0, 0, 0, 0 });
        }

        public void Key(uint sym, bool down)
        {
            Send(new byte[] { 4, (byte)(down ? 1 : 0), 0, 0, (byte)(sym >> 24), (byte)(sym >> 16), (byte)(sym >> 8), (byte)sym });
        }

        public void Pointer(int buttons, int x, int y)
        {
            x = Math.Max(0, Math.Min(Width - 1, x));
            y = Math.Max(0, Math.Min(Height - 1, y));
            Send(new byte[] { 5, (byte)buttons, (byte)(x >> 8), (byte)x, (byte)(y >> 8), (byte)y });
        }

        /// Text for the focused field. RFB's cut text is Latin-1, so other characters go as keys.
        public void Paste(string text)
        {
            var latin = new StringBuilder();
            foreach (char ch in text)
            {
                if (ch < 0x100) { latin.Append(ch); continue; }
                FlushCut(latin);
                if (char.IsSurrogate(ch)) continue;
                uint sym = 0x01000000u | ch;
                Key(sym, true);
                Key(sym, false);
            }
            FlushCut(latin);
        }

        void FlushCut(StringBuilder latin)
        {
            if (latin.Length == 0) return;
            var b = Encoding.GetEncoding("ISO-8859-1").GetBytes(latin.ToString());
            var m = new byte[8 + b.Length];
            m[0] = 6;
            m[4] = (byte)(b.Length >> 24); m[5] = (byte)(b.Length >> 16); m[6] = (byte)(b.Length >> 8); m[7] = (byte)b.Length;
            Array.Copy(b, 0, m, 8, b.Length);
            Send(m);
            latin.Clear();
        }

        void Send(byte[] m)
        {
            lock (sendLock)
            {
                try { output.Write(m, 0, m.Length); }
                catch (Exception e) when (e is IOException || e is ObjectDisposedException) { }
            }
        }

        // Reading and writing.
        byte[] Read(int n)
        {
            var b = new byte[n];
            ReadInto(b);
            return b;
        }

        void ReadInto(byte[] b)
        {
            int got = 0;
            while (got < b.Length)
            {
                int k = stream.Read(b, got, b.Length - got);
                if (k <= 0) throw new IOException("the connection closed");
                got += k;
            }
        }

        int U16() { var b = Read(2); return (b[0] << 8) | b[1]; }
        uint U32() { var b = Read(4); return ((uint)b[0] << 24) | ((uint)b[1] << 16) | ((uint)b[2] << 8) | b[3]; }
        void Write(byte[] b) { output.Write(b, 0, b.Length); }
        void Flush() { }

        public void Dispose()
        {
            try { stream.Dispose(); } catch (IOException) { }
            tcp.Close();
        }
    }
}
