// The app's window: it starts the browser in WSL, then shows its frames and sends it the
// keyboard, mouse and clipboard, as a VNC viewer does. Outside what is proved.
using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

namespace Hognose
{
    sealed class ViewerForm : Form
    {
        readonly string url;
        readonly int frameWidth, frameHeight;
        readonly Label status = new Label { Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleCenter, Font = new Font("Segoe UI", 11f) };
        readonly object bitmapLock = new object();
        Bitmap bitmap;
        RfbClient rfb;
        // A resize asks the browser for the window's size once the dragging pauses.
        readonly System.Windows.Forms.Timer resizeTimer = new System.Windows.Forms.Timer { Interval = 250 };
        Process browser;
        int buttons;
        volatile bool closing;

        public ViewerForm(string url)
        {
            this.url = url;
            Text = "Hognose";
            var area = Screen.PrimaryScreen.WorkingArea;
            frameWidth = Math.Max(640, Math.Min(1280, area.Width - 60));
            frameHeight = Math.Max(480, Math.Min(860, area.Height - 100));
            ClientSize = new Size(frameWidth, frameHeight);
            FormBorderStyle = FormBorderStyle.Sizable;
            MinimumSize = SizeFromClientSize(new Size(200, 100));
            resizeTimer.Tick += (s, e) => { resizeTimer.Stop(); AskForSize(); };
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Color.White;
            DoubleBuffered = true;
            KeyPreview = true;
            status.Text = "Starting Hognose…";
            Controls.Add(status);
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch (ArgumentException) { }
        }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            new Thread(StartBrowser) { IsBackground = true }.Start();
        }

        void Say(string text)
        {
            if (!closing) BeginInvoke((Action)(() => status.Text = text));
        }

        void StartBrowser()
        {
            try
            {
                if (!Wsl.Ready(out var why))
                {
                    Fail("Hognose runs in the Windows Subsystem for Linux, which is not set up on this computer.\n\n" +
                         "Run Hognose's installer again and let it turn WSL on, or open PowerShell as administrator, run\n\n" +
                         "    wsl --install --no-distribution\n\nand restart Windows.\n\n" + why);
                    return;
                }
                Wsl.Prepare(Say);
                Say("Starting the browser…");
                var password = RfbClient.NewPassword();
                int port = FreePort();
                browser = Wsl.Start(port, frameWidth, frameHeight, url, password);
                var c = RfbClient.Connect("127.0.0.1", port, password, 30000);
                lock (bitmapLock) bitmap = new Bitmap(c.Width, c.Height, PixelFormat.Format32bppRgb);
                c.Updated += Copy;
                c.Resized += (w, h) =>
                {
                    lock (bitmapLock) { bitmap?.Dispose(); bitmap = new Bitmap(w, h, PixelFormat.Format32bppRgb); }
                    if (!closing) BeginInvoke((Action)(() => Invalidate()));
                };
                c.CutText += text => BeginInvoke((Action)(() => { try { if (text.Length > 0) Clipboard.SetText(text); } catch (ExternalException) { } }));
                c.Closed += error =>
                {
                    if (closing) return;
                    Log.Write("the connection ended: " + (error?.Message ?? "closed"));
                    BeginInvoke((Action)Close);
                };
                rfb = c;
                BeginInvoke((Action)(() =>
                {
                    Controls.Remove(status);
                    ClientSize = new Size(c.Width, c.Height);
                    Focus();
                    // The window may have been resized while the browser started.
                    resizeTimer.Start();
                }));
                c.Start();
            }
            catch (Exception ex)
            {
                Log.Write("failed: " + ex);
                Fail(ex.Message);
            }
        }

        void Fail(string message)
        {
            if (closing) return;
            BeginInvoke((Action)(() =>
            {
                MessageBox.Show(this, message + "\n\nThe log is " + System.IO.Path.Combine(Wsl.DataDir, "hognose.log"), "Hognose", MessageBoxButtons.OK, MessageBoxIcon.Error);
                Close();
            }));
        }

        public static int FreePort()
        {
            var l = new TcpListener(IPAddress.Loopback, 0);
            l.Start();
            int port = ((IPEndPoint)l.LocalEndpoint).Port;
            l.Stop();
            return port;
        }

        protected override void OnResize(EventArgs e)
        {
            base.OnResize(e);
            if (rfb != null && WindowState != FormWindowState.Minimized) { resizeTimer.Stop(); resizeTimer.Start(); Invalidate(); }
        }

        // Asks the browser for a frame the size of the window, if it takes requests.
        void AskForSize()
        {
            var c = rfb;
            if (c == null || !c.CanResize || WindowState == FormWindowState.Minimized) return;
            var s = ClientSize;
            if (s.Width != c.Width || s.Height != c.Height) c.Resize(s.Width, s.Height);
        }

        // Frames: the reading thread copies each changed box into the bitmap.
        void Copy(int x, int y, int w, int h)
        {
            lock (bitmapLock)
            {
                if (bitmap == null || x + w > bitmap.Width || y + h > bitmap.Height) return;
                var data = bitmap.LockBits(new Rectangle(x, y, w, h), ImageLockMode.WriteOnly, PixelFormat.Format32bppRgb);
                lock (rfb.FrameLock)
                    for (int j = 0; j < h; j++)
                        Marshal.Copy(rfb.Pixels, (y + j) * rfb.Width + x, data.Scan0 + j * data.Stride, w);
                bitmap.UnlockBits(data);
            }
            if (!closing) BeginInvoke((Action)(() => Invalidate(new Rectangle(x, y, w, h))));
        }

        protected override void OnPaintBackground(PaintEventArgs e)
        {
            if (rfb == null) base.OnPaintBackground(e);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            lock (bitmapLock)
                if (bitmap != null && rfb != null)
                {
                    e.Graphics.CompositingMode = System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                    e.Graphics.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.NearestNeighbor;
                    var r = Rectangle.Intersect(e.ClipRectangle, new Rectangle(0, 0, bitmap.Width, bitmap.Height));
                    if (r.Width > 0 && r.Height > 0) e.Graphics.DrawImage(bitmap, r, r, GraphicsUnit.Pixel);
                    // Outside the frame (while a resize is under way): white.
                    using (var region = new Region(e.ClipRectangle))
                    {
                        region.Exclude(new Rectangle(0, 0, bitmap.Width, bitmap.Height));
                        e.Graphics.FillRegion(Brushes.White, region);
                    }
                }
        }

        // The mouse.
        static int Bit(MouseButtons b) => b == MouseButtons.Left ? 1 : b == MouseButtons.Middle ? 2 : b == MouseButtons.Right ? 4 : 0;
        protected override void OnMouseDown(MouseEventArgs e) { buttons |= Bit(e.Button); rfb?.Pointer(buttons, e.X, e.Y); }
        protected override void OnMouseUp(MouseEventArgs e) { buttons &= ~Bit(e.Button); rfb?.Pointer(buttons, e.X, e.Y); }
        protected override void OnMouseMove(MouseEventArgs e) { rfb?.Pointer(buttons, e.X, e.Y); }
        protected override void OnMouseWheel(MouseEventArgs e)
        {
            if (rfb == null) return;
            int wheel = e.Delta > 0 ? 8 : 16; // buttons 4 and 5
            for (int i = 0; i < Math.Max(1, Math.Abs(e.Delta) / 120); i++)
            {
                rfb.Pointer(buttons | wheel, e.X, e.Y);
                rfb.Pointer(buttons, e.X, e.Y);
            }
        }

        // The keyboard: keys that are not characters by KeyDown and KeyUp, characters (after the
        // keyboard layout) by KeyPress, and Ctrl with a letter as that letter.
        protected override bool ProcessDialogKey(Keys keyData) => rfb != null ? false : base.ProcessDialogKey(keyData);
        protected override bool IsInputKey(Keys keyData) => true;

        protected override void OnKeyDown(KeyEventArgs e)
        {
            if (rfb == null) return;
            if (e.Control && e.KeyCode == Keys.V && !e.Alt)
            {
                try { if (Clipboard.ContainsText()) rfb.Paste(Clipboard.GetText()); } catch (ExternalException) { }
                e.SuppressKeyPress = true;
                return;
            }
            uint sym = KeySyms.Special(e.KeyCode);
            if (sym == 0 && e.Control && !e.Alt) sym = KeySyms.Plain(e.KeyCode);
            if (sym != 0)
            {
                rfb.Key(sym, true);
                if (!KeySyms.IsModifier(e.KeyCode)) rfb.Key(sym, false);
                e.SuppressKeyPress = !KeySyms.IsModifier(e.KeyCode);
                e.Handled = true;
            }
        }

        protected override void OnKeyUp(KeyEventArgs e)
        {
            if (rfb == null) return;
            if (KeySyms.IsModifier(e.KeyCode)) rfb.Key(KeySyms.Special(e.KeyCode), false);
        }

        protected override void OnKeyPress(KeyPressEventArgs e)
        {
            if (rfb == null || e.KeyChar < 0x20 || e.KeyChar == 0x7f) return;
            uint sym = e.KeyChar < 0x100 ? e.KeyChar : 0x01000000u | e.KeyChar;
            rfb.Key(sym, true);
            rfb.Key(sym, false);
            e.Handled = true;
        }

        protected override void OnDeactivate(EventArgs e)
        {
            base.OnDeactivate(e);
            // Keys held when the window loses focus would stay down in the browser.
            if (rfb != null) foreach (var k in new[] { Keys.ShiftKey, Keys.ControlKey, Keys.Menu }) rfb.Key(KeySyms.Special(k), false);
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            closing = true;
            base.OnFormClosing(e);
            rfb?.Dispose();
            var b = browser;
            new Thread(() => Wsl.Stop(b)).Start(); // terminates the distribution, so its memory goes
        }
    }

    static class KeySyms
    {
        public static bool IsModifier(Keys k) => k == Keys.ShiftKey || k == Keys.ControlKey || k == Keys.Menu;

        /// The keysym of a key that is not a character, or 0.
        public static uint Special(Keys k)
        {
            switch (k)
            {
                case Keys.Back: return 0xff08;
                case Keys.Tab: return 0xff09;
                case Keys.Enter: return 0xff0d;
                case Keys.Escape: return 0xff1b;
                case Keys.Delete: return 0xffff;
                case Keys.Insert: return 0xff63;
                case Keys.Home: return 0xff50;
                case Keys.Left: return 0xff51;
                case Keys.Up: return 0xff52;
                case Keys.Right: return 0xff53;
                case Keys.Down: return 0xff54;
                case Keys.PageUp: return 0xff55;
                case Keys.PageDown: return 0xff56;
                case Keys.End: return 0xff57;
                case Keys.ShiftKey: return 0xffe1;
                case Keys.ControlKey: return 0xffe3;
                case Keys.Menu: return 0xffe9;
                case Keys.F5: return 0xffc2;
                case Keys.BrowserBack: return 0x1008ff26;
                case Keys.BrowserForward: return 0x1008ff27;
                default:
                    if (k >= Keys.F1 && k <= Keys.F12) return 0xffbe + (uint)(k - Keys.F1);
                    return 0;
            }
        }

        /// With Ctrl held, a letter or digit key as its plain character.
        public static uint Plain(Keys k)
        {
            if (k >= Keys.A && k <= Keys.Z) return 'a' + (uint)(k - Keys.A);
            if (k >= Keys.D0 && k <= Keys.D9) return '0' + (uint)(k - Keys.D0);
            return 0;
        }
    }
}
