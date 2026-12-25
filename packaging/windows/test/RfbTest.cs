// Tests the Windows app's RFB client against gui itself:
//     dotnet run --project packaging/windows/test -- GUI_BINARY FONTS_DIR
// It serves pages, starts gui with a password, and checks that the client gets in (and that a
// wrong password does not), sees the page, types an address that loads, scrolls (CopyRect) with
// a frame equal to a fresh one, pastes into the address bar, and resizes the frame
// (ExtendedDesktopSize), with the page laid out across the new width.
using System;
using System.Diagnostics;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using Hognose;

static class RfbTest
{
    const int Bar = 36;

    static int Main(string[] args)
    {
        var http = new HttpListener();
        int httpPort = FreePort();
        http.Prefixes.Add($"http://127.0.0.1:{httpPort}/");
        http.Start();
        string tall = string.Concat(Enumerable.Range(0, 60).Select(i => $"<p>Line {i}</p>"));
        new Thread(() =>
        {
            while (http.IsListening)
            {
                HttpListenerContext ctx;
                try { ctx = http.GetContext(); } catch (Exception) { return; }
                string body = ctx.Request.Url.AbsolutePath switch
                {
                    "/" => "<body style='background:#c00'><h1>red</h1></body>",
                    "/green.html" => "<body style='background:#0c0'><h1>green</h1>" + tall + "</body>",
                    _ => "<body>?</body>",
                };
                var b = Encoding.UTF8.GetBytes(body);
                ctx.Response.ContentType = "text/html";
                ctx.Response.OutputStream.Write(b, 0, b.Length);
                ctx.Response.Close();
            }
        }) { IsBackground = true }.Start();
        string base_ = $"http://127.0.0.1:{httpPort}";

        string password = RfbClient.NewPassword();
        int port = FreePort();
        var info = new ProcessStartInfo(args[0], $"--listen 127.0.0.1:{port} --size 640x480 --fonts {args[1]} --no-js {base_}/")
        { UseShellExecute = false, RedirectStandardError = true };
        info.Environment["HOGNOSE_VNC_PASSWORD"] = password;
        var gui = Process.Start(info);
        var listening = new ManualResetEventSlim();
        gui.ErrorDataReceived += (s, e) => { if (e.Data != null && e.Data.Contains("listening")) listening.Set(); };
        gui.BeginErrorReadLine();
        int failures = 0;
        void Check(bool ok, string what) { Console.WriteLine((ok ? "ok   " : "FAIL ") + what); if (!ok) failures++; }
        try
        {
            Check(listening.Wait(20000), "gui listens");
            try { RfbClient.Connect("127.0.0.1", port, "wrong").Dispose(); Check(false, "a wrong password is refused"); }
            catch (RfbException) { Check(true, "a wrong password is refused"); }

            var c = RfbClient.Connect("127.0.0.1", port, password);
            Check(c.Width == 640 && c.Height == 480, $"the frame is 640x480 ({c.Width}x{c.Height})");
            var updated = new AutoResetEvent(false);
            c.Updated += (x, y, w, h) => updated.Set();
            c.Start();
            int At(int x, int y) { lock (c.FrameLock) return c.Pixels[y * c.Width + x] & 0xffffff; }
            bool WaitFor(int colour, int x, int y)
            {
                var until = DateTime.UtcNow.AddSeconds(15);
                while (DateTime.UtcNow < until) { if (At(x, y) == colour) return true; updated.WaitOne(500); }
                return false;
            }
            Check(WaitFor(0xcc0000, 100, Bar + 100), "the page draws (red)");
            c.Pointer(1, 300, 18); c.Pointer(0, 300, 18);
            foreach (char ch in base_ + "/green.html") { c.Key(ch, true); c.Key(ch, false); }
            c.Key(0xff0d, true); c.Key(0xff0d, false);
            Check(WaitFor(0x00cc00, 100, Bar + 100), "a typed address loads (green)");

            int[] Snapshot() { lock (c.FrameLock) return (int[])c.Pixels.Clone(); }
            Thread.Sleep(500);
            var before = Snapshot();
            c.Key(0xff56, true); c.Key(0xff56, false); // Page Down
            updated.WaitOne(5000); Thread.Sleep(800);
            var scrolled = Snapshot();
            Check(!scrolled.SequenceEqual(before), "Page Down scrolls");
            // gui serves one client at a time: a new one sees the frame from scratch.
            c.Dispose();
            c = RfbClient.Connect("127.0.0.1", port, password);
            c.Updated += (x, y, w, h) => updated.Set();
            c.Start();
            updated.WaitOne(5000); Thread.Sleep(500);
            Check(Snapshot().SequenceEqual(scrolled), "the frame after scrolling (CopyRect) equals a fresh one");

            c.Pointer(1, 300, 18); c.Pointer(0, 300, 18);
            Thread.Sleep(300);
            c.Paste(base_ + "/");
            c.Key(0xff0d, true); c.Key(0xff0d, false);
            Check(WaitFor(0xcc0000, 100, Bar + 100), "a pasted address loads (red)");

            var resized = new ManualResetEventSlim();
            c.Resized += (w, h) => resized.Set();
            Check(c.CanResize, "gui says it takes SetDesktopSize");
            c.Resize(900, 600);
            Check(resized.Wait(10000) && c.Width == 900 && c.Height == 600, $"the frame is resized to 900x600 ({c.Width}x{c.Height})");
            Check(WaitFor(0xcc0000, 880, Bar + 100), "the page fills the wider frame (red at x 880)");
            c.Dispose();
        }
        catch (Exception e) { Check(false, "no exception: " + e); }
        finally { gui.Kill(); http.Stop(); }
        Console.WriteLine(failures == 0 ? "PASS" : $"{failures} failed");
        return failures == 0 ? 0 : 1;
    }

    static int FreePort()
    {
        var l = new TcpListener(IPAddress.Loopback, 0);
        l.Start();
        int p = ((IPEndPoint)l.LocalEndpoint).Port;
        l.Stop();
        return p;
    }
}
