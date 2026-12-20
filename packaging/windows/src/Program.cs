// Hognose for Windows: a window onto the browser, which runs in WSL. `Hognose.exe [URL]` opens
// it; `Hognose.exe --selftest [URL]` sets up WSL, starts the browser, checks that a page draws,
// and prints what it found (for CI), exiting 0 if it did.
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

        static int SelfTest(string[] args)
        {
            Log.ToConsole = true;
            int version = args.Contains("--wsl1") ? 1 : 2;
            string url = args.FirstOrDefault(a => !a.StartsWith("-"));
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
                            if (c.Pixels.Skip(c.Width * 40).Distinct().Take(3).Count() >= 3) drawn.Set();
                    };
                    c.Start();
                    if (!drawn.Wait(TimeSpan.FromSeconds(120)))
                    {
                        Log.Write($"selftest: FAIL, no page drew ({updates} updates)");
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
