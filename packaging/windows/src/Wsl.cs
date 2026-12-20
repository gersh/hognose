// The app's WSL distribution, "Hognose": imported on first run from the Linux image beside the
// app (hognose-rootfs.tar.gz), imported again when the installer brings a new one (cookies kept),
// and the browser started in it with hognose-run. Outside what is proved.
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;

namespace Hognose
{
    public static class Wsl
    {
        public const string Distro = "Hognose";
        const string CookieFile = "/root/hognose-cookies.txt";

        public static string AppDir => AppDomain.CurrentDomain.BaseDirectory;
        public static string DataDir => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Hognose");
        static string Image => Path.Combine(AppDir, "hognose-rootfs.tar.gz");
        static string ImageVersion => File.Exists(Path.Combine(AppDir, "hognose-rootfs.version"))
            ? File.ReadAllText(Path.Combine(AppDir, "hognose-rootfs.version")).Trim() : "";

        /// wsl.exe, also from a 32-bit process, which sees System32 as SysWOW64.
        static string Exe
        {
            get
            {
                var windows = Environment.GetFolderPath(Environment.SpecialFolder.Windows);
                var native = Path.Combine(windows, "Sysnative", "wsl.exe");
                return File.Exists(native) ? native : Path.Combine(windows, "System32", "wsl.exe");
            }
        }

        static ProcessStartInfo Info(string args)
        {
            var i = new ProcessStartInfo(Exe, args)
            {
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                RedirectStandardInput = true,
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8,
            };
            i.EnvironmentVariables["WSL_UTF8"] = "1"; // wsl.exe's own messages, in UTF-8 rather than UTF-16
            return i;
        }

        /// Runs wsl.exe ARGS and returns its exit code and output.
        public static int Run(string args, out string output, string input = null, int timeoutMs = 600000)
        {
            Log.Write("wsl " + args);
            using (var p = Process.Start(Info(args)))
            {
                var err = p.StandardError.ReadToEndAsync();
                if (input != null) p.StandardInput.Write(input);
                p.StandardInput.Close();
                var outp = p.StandardOutput.ReadToEndAsync();
                if (!p.WaitForExit(timeoutMs)) { try { p.Kill(); } catch (InvalidOperationException) { } output = "timed out"; return -1; }
                output = (outp.Result + err.Result).Replace("\0", "").Trim();
                if (output.Length > 0) Log.Write("  " + output.Replace("\n", "\n  "));
                return p.ExitCode;
            }
        }

        public static bool Present => File.Exists(Exe);

        /// Whether WSL is installed and can run distributions (it is part of Windows, but off at first).
        public static bool Ready(out string why)
        {
            if (!Present) { why = "Windows Subsystem for Linux is not on this computer."; return false; }
            int code = Run("--status", out var output, timeoutMs: 60000);
            why = output;
            return code == 0;
        }

        static bool Installed()
        {
            Run("--list --quiet", out var output, timeoutMs: 60000);
            return output.Split('\n').Any(l => l.Trim() == Distro);
        }

        /// Imports the distribution, or imports it again if the app's image is newer; says what it
        /// is doing through `status`.
        public static void Prepare(Action<string> status, int version = 2)
        {
            if (!File.Exists(Image)) throw new Exception("The Linux image is missing: " + Image);
            string cookies = null;
            if (Installed())
            {
                Run($"--distribution {Distro} --user root --exec cat /usr/local/share/hognose/commit", out var have, timeoutMs: 120000);
                if (have.Trim() == ImageVersion && ImageVersion != "") return;
                status("Updating Hognose's Linux…");
                if (Run($"--distribution {Distro} --user root --exec cat {CookieFile}", out var c, timeoutMs: 60000) == 0) cookies = c;
                Run($"--terminate {Distro}", out _);
                Run($"--unregister {Distro}", out _);
            }
            else status("Setting up Hognose's Linux (the first time only)…");
            var dir = Path.Combine(DataDir, "wsl");
            Directory.CreateDirectory(dir);
            int code = Run($"--import {Distro} \"{dir}\" \"{Image}\" --version {version}", out var output);
            if (code != 0 && version == 2)
            {
                // No WSL 2 (no virtualization, as in some VMs): WSL 1 may still run it.
                Log.Write("WSL 2 import failed; trying WSL 1");
                code = Run($"--import {Distro} \"{dir}\" \"{Image}\" --version 1", out output);
            }
            if (code != 0) throw new Exception("WSL could not import Hognose's Linux:\n" + output);
            if (cookies != null && cookies.Length > 0)
                Run($"--distribution {Distro} --user root --exec sh -c \"cat > {CookieFile}\"", out _, cookies + "\n", 60000);
        }

        /// Starts the browser listening on 127.0.0.1:PORT, which WSL forwards to Windows, and waits
        /// until it listens. The caller ends it with Stop.
        public static Process Start(int port, int width, int height, string url, string password)
        {
            var args = $"--distribution {Distro} --user root --exec /usr/local/bin/hognose-run 127.0.0.1:{port} {width}x{height}";
            if (!string.IsNullOrEmpty(url)) args += " \"" + url.Replace("\"", "%22") + "\"";
            var info = Info(args);
            info.EnvironmentVariables["HOGNOSE_VNC_PASSWORD"] = password;
            info.EnvironmentVariables["WSLENV"] = "HOGNOSE_VNC_PASSWORD";
            Log.Write("wsl " + args);
            var p = Process.Start(info);
            p.StandardInput.Close();
            var listening = new ManualResetEventSlim();
            var said = new StringBuilder();
            p.ErrorDataReceived += (s, e) =>
            {
                if (e.Data == null) return;
                Log.Write("gui: " + e.Data);
                lock (said) said.AppendLine(e.Data);
                if (e.Data.Contains("listening on")) listening.Set();
            };
            p.OutputDataReceived += (s, e) => { if (e.Data != null) Log.Write("out: " + e.Data); };
            p.BeginErrorReadLine();
            p.BeginOutputReadLine();
            var deadline = DateTime.UtcNow.AddSeconds(90);
            while (!listening.Wait(200))
            {
                if (p.HasExited || DateTime.UtcNow > deadline)
                {
                    Stop(p);
                    lock (said) throw new Exception("The browser did not start in WSL:\n" + said);
                }
            }
            return p;
        }

        public static void Stop(Process p)
        {
            try { if (p != null && !p.HasExited) p.Kill(); } catch (InvalidOperationException) { }
            Run($"--terminate {Distro}", out _, timeoutMs: 30000);
        }
    }

    public static class Log
    {
        static readonly object gate = new object();
        public static bool ToConsole;
        public static void Write(string line)
        {
            line = DateTime.Now.ToString("HH:mm:ss ") + line;
            lock (gate)
            {
                if (ToConsole) Console.WriteLine(line);
                try
                {
                    Directory.CreateDirectory(Wsl.DataDir);
                    File.AppendAllText(Path.Combine(Wsl.DataDir, "hognose.log"), line + Environment.NewLine);
                }
                catch (IOException) { }
            }
        }
    }
}
