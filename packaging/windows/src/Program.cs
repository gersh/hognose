// Hognose for Windows: a window onto the browser, which runs in WSL. `Hognose.exe [URL]` opens
// it; `Hognose.exe --selftest [URL [RRGGBB]]` sets up WSL, starts the browser, checks that a page
// draws (and that its background is that colour, which the browser's white error page isn't), and
// prints what it found (for CI), exiting 0 if it did.
using System;
using System.Linq;
using System.Threading;
using System.Windows.Forms;

namespace Hognose
{
    static class Program
    {
        [STAThread]
        static int Main(string[] args)
        {
            if (args.Length > 0 && args[0] == "--selftest") return SelfTest(args.Skip(1).ToArray());
            using (var once = new Mutex(true, "Local\\Hognose-browser", out bool first))
            {
                if (!first)
                {
                    MessageBox.Show("Hognose is already open.", "Hognose");
                    return 0;
                }
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                Log.Write("Hognose starting");
                Application.Run(new ViewerForm(args.FirstOrDefault(a => !a.StartsWith("-"))));
                return 0;
            }
        }

        // The commonest colour: an error page's is white, whatever its text says.
        static int Background(System.Collections.Generic.IEnumerable<int> pixels) =>
            pixels.GroupBy(p => p).OrderByDescending(g => g.Count()).First().Key;

        static bool Near(int a, int b) =>
            new[] { 0, 8, 16 }.All(s => Math.Abs(((a >> s) & 255) - ((b >> s) & 255)) <= 2);

        static int SelfTest(string[] args)
        {
            Log.ToConsole = true;
            int version = args.Contains("--wsl1") ? 1 : 2;
            var words = args.Where(a => !a.StartsWith("-")).ToArray();
            string url = words.FirstOrDefault();
            int want = words.Length > 1 ? Convert.ToInt32(words[1], 16) : -1;
            System.Diagnostics.Process browser = null;
            try
            {
                // Windows Server's own WSL (as on CI) may not know --status, so only note it.
                if (!Wsl.Ready(out var why)) Log.Write("selftest: wsl --status says: " + why);
                Wsl.Prepare(s => Log.Write(s), version);
                var password = RfbClient.NewPassword();
                int port = ViewerForm.FreePort();
                browser = Wsl.Start(port, 800, 600, url, password);
                using (var c = RfbClient.Connect("127.0.0.1", port, password, 30000))
                {
                    int updates = 0;
                    var drawn = new ManualResetEventSlim();
                    c.Updated += (x, y, w, h) =>
                    {
                        updates++;
                        lock (c.FrameLock)
                        {
                            var page = c.Pixels.Skip(c.Width * 40);
                            if (page.Distinct().Take(3).Count() >= 3 && (want < 0 || Near(Background(page), want)))
                                drawn.Set();
                        }
                    };
                    c.Start();
                    if (!drawn.Wait(TimeSpan.FromSeconds(120)))
                    {
                        int got;
                        lock (c.FrameLock) got = Background(c.Pixels.Skip(c.Width * 40)) & 0xffffff;
                        Log.Write($"selftest: FAIL, the page did not draw ({updates} updates, background #{got:x6})");
                        return 1;
                    }
                    int colours;
                    lock (c.FrameLock) colours = c.Pixels.Distinct().Count();
                    Log.Write($"selftest: ok, a {c.Width}x{c.Height} frame with {colours} colours, from '{c.Name}'");
                    return 0;
                }
            }
            catch (Exception e)
            {
                Log.Write("selftest: FAIL, " + e);
                return 1;
            }
            finally
            {
                Wsl.Stop(browser);
            }
        }
    }
}
