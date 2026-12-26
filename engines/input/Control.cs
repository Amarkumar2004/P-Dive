using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows;
using System.Windows.Automation;
using System.Web.Script.Serialization;
using Draw = System.Drawing;

// JSON on stdin, JSON lines on stdout. One request per process, or one per line after "serve".
// "windows" and "snapshot" only read. "act" re-checks everything itself, right before input.
// It prints {"acting":true} just before the first input, so a crash after that is never
// mistaken for "nothing happened".
static class Control {
    public class Refused : Exception { public Refused(string code) : base(code) {} }

    delegate bool EnumProc(IntPtr hwnd, IntPtr data);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc fn, IntPtr data);
    [DllImport("user32.dll")] static extern bool IsWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int index);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h, int flag);
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(long point);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] static extern bool GetCursorPos(out POINT p);
    [DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll")] static extern bool GetLastInputInfo(ref LASTINPUT info);
    [DllImport("user32.dll", SetLastError=true)] static extern uint SendInput(uint n, INPUT[] inputs, int size);
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr ctx);
    [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr h, EnumProc fn, IntPtr data);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool BringWindowToTop(IntPtr h);
    [DllImport("user32.dll")] static extern bool AttachThreadInput(uint from, uint to, bool attach);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(IntPtr h, int attr, out int value, int size);

    [StructLayout(LayoutKind.Sequential)] struct RECT { public int l, t, r, b; }
    [StructLayout(LayoutKind.Sequential)] struct POINT { public int x, y; }
    [StructLayout(LayoutKind.Sequential)] struct LASTINPUT { public uint size, time; }
    [StructLayout(LayoutKind.Sequential)] struct MOUSE { public int x, y; public uint data, flags, time; public IntPtr extra; }
    [StructLayout(LayoutKind.Sequential)] struct KEY { public ushort vk, scan; public uint flags, time; public IntPtr extra; }
    [StructLayout(LayoutKind.Explicit)] struct UNION { [FieldOffset(0)] public MOUSE mouse; [FieldOffset(0)] public KEY key; }
    [StructLayout(LayoutKind.Sequential)] struct INPUT { public uint type; public UNION u; }

    static readonly Dictionary<ControlType, string> Types = new Dictionary<ControlType, string> {
        {ControlType.Button,"Button"}, {ControlType.SplitButton,"Button"}, {ControlType.CheckBox,"Checkbox"},
        {ControlType.RadioButton,"Radio button"}, {ControlType.ComboBox,"Dropdown"}, {ControlType.Edit,"Text field"},
        {ControlType.Document,"Text field"}, {ControlType.Hyperlink,"Link"}, {ControlType.ListItem,"List item"},
        {ControlType.MenuItem,"Menu item"}, {ControlType.TabItem,"Tab"}, {ControlType.TreeItem,"Tree item"},
        {ControlType.Text,"Text"}, {ControlType.Slider,"Slider"}};

    static readonly JavaScriptSerializer Json = new JavaScriptSerializer { MaxJsonLength = 8000000 };
    static EventWaitHandle stop;

    public static void Emit(object value) {
        Console.WriteLine(Json.Serialize(value));
        Console.Out.Flush();
    }

    static bool Down(int key) { return (GetAsyncKeyState(key) & 0x8000) != 0; }

    // Works even if the Python side hangs: the Ctrl+Alt+X hotkey is read here too.
    public static bool Stopped() {
        return stop == null || stop.WaitOne(0) || (Down(0x11) && Down(0x12) && Down(0x58));
    }

    public static void RequireStop(IDictionary<string, object> q) {
        try { stop = EventWaitHandle.OpenExisting((string)q["stop"]); }
        catch { throw new Refused("no_stop"); }
        if (Stopped()) throw new Refused("stopped");
    }

    static long Started(uint pid) {
        try { using (var p = Process.GetProcessById((int)pid)) return p.StartTime.ToFileTimeUtc(); }
        catch { return 0; }     // elevated or already closed
    }

    static object Identity(IntPtr h) {
        uint pid;
        GetWindowThreadProcessId(h, out pid);
        return new { hwnd = h.ToInt64(), pid = pid, start = Started(pid).ToString() };
    }

    static int[] Box(IntPtr h) {
        RECT r;
        if (!GetWindowRect(h, out r)) throw new Refused("gone");
        return new[] { r.l, r.t, r.r - r.l, r.b - r.t };
    }

    static readonly Dictionary<string, object[]> known = new Dictionary<string, object[]>();

    // Asking Windows about every process each time is slow. Before anything is done to a window, CheckWindow asks afresh.
    static object Known(IntPtr h, string title) {
        var key = h + " " + Pid(h);
        object[] facts;
        if (!known.TryGetValue(key, out facts)) {
            if (known.Count > 500) known.Clear();
            known[key] = facts = new object[] { Identity(h), IsBlocked(h) };
        }
        return new { window = facts[0], title = title, box = Box(h), blocked = facts[1] };
    }

    // Everything that can be seen, from top to bottom, also windows without a title. Only for masking the screen video.
    // solid: nothing behind it shines through.
    static void ListScreen() {
        var list = new List<object>();
        EnumWindows(delegate(IntPtr h, IntPtr unused) {
            int cloaked = 0;
            RECT r, inner;
            if (!IsWindowVisible(h) || IsIconic(h) || !GetWindowRect(h, out r) || r.r <= r.l || r.b <= r.t) return true;
            if (DwmGetWindowAttribute(h, 14, out cloaked, 4) == 0 && cloaked != 0) return true;
            var title = new StringBuilder(256);
            GetWindowText(h, title, title.Capacity);
            var region = CreateRectRgn(0, 0, 0, 0);
            bool solid = (GetWindowLong(h, -20) & 0x80020) == 0 && GetWindowRgn(h, region) == 0
                && DwmGetWindowRect(h, 9, out inner, 16) == 0;
            DeleteObject(region);
            DwmGetWindowRect(h, 9, out inner, 16);
            var key = h + " " + Pid(h);
            bool blocked;
            if (!off.TryGetValue(key, out blocked)) { if (off.Count > 900) off.Clear(); off[key] = blocked = IsBlocked(h); }
            list.Add(new { title = title.ToString(), box = Box(h), blocked = blocked, solid = solid ?
                new[] { inner.l, inner.t, inner.r - inner.l, inner.b - inner.t } : null });
            return true;
        }, IntPtr.Zero);
        Emit(new { code = "ok", windows = list });
    }

    static readonly Dictionary<string, bool> off = new Dictionary<string, bool>();
    [DllImport("dwmapi.dll", EntryPoint="DwmGetWindowAttribute")] static extern int DwmGetWindowRect(IntPtr h, int attr, out RECT value, int size);
    [DllImport("user32.dll")] static extern int GetWindowRgn(IntPtr h, IntPtr region);
    [DllImport("gdi32.dll")] static extern IntPtr CreateRectRgn(int l, int t, int r, int b);
    [DllImport("gdi32.dll")] static extern bool DeleteObject(IntPtr o);

    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int how);

    static void ListWindows(bool minimized) {
        var list = new List<object>();
        EnumWindows(delegate(IntPtr h, IntPtr unused) {
            int cloaked = 0;
            if (!IsWindowVisible(h) || IsIconic(h) != minimized || (GetWindowLong(h, -20) & 0x80) != 0) return true;
            if (DwmGetWindowAttribute(h, 14, out cloaked, 4) == 0 && cloaked != 0) return true;
            var title = new StringBuilder(256);
            if (GetWindowText(h, title, title.Capacity) == 0 || title.ToString() == "Program Manager") return true;
            list.Add(Known(h, title.ToString()));
            return list.Count < 60;
        }, IntPtr.Zero);
        Emit(new { code = "ok", windows = list });
    }

    static int[] Pixels(Rect b) {
        return new[] { (int)Math.Round(b.X), (int)Math.Round(b.Y), (int)Math.Round(b.Width), (int)Math.Round(b.Height) };
    }

    static bool Editable(AutomationElement el, ControlType type) {
        object p;
        // A search field with suggestions, such as YouTube's, is a dropdown one can write in.
        if (type == ControlType.ComboBox) return el.TryGetCurrentPattern(TextPattern.Pattern, out p)
            && el.TryGetCurrentPattern(ValuePattern.Pattern, out p) && !((ValuePattern)p).Current.IsReadOnly;
        if (type != ControlType.Edit && type != ControlType.Document) return false;
        if (el.TryGetCurrentPattern(ValuePattern.Pattern, out p)) return !((ValuePattern)p).Current.IsReadOnly;
        // Web pages are read-only documents. Editors such as Notepad are not.
        return el.TryGetCurrentPattern(TextPattern.Pattern, out p)
            && false.Equals(((TextPattern)p).DocumentRange.GetAttributeValue(TextPattern.IsReadOnlyAttribute));
    }

    static IntPtr CheckWindow(IDictionary<string, object> q, bool minimized = false) {
        var w = (IDictionary<string, object>)q["window"];
        var h = new IntPtr(Convert.ToInt64(w["hwnd"]));
        uint pid;
        if (!IsWindow(h) || !IsWindowVisible(h) || (IsIconic(h) && !minimized)) throw new Refused("gone");
        GetWindowThreadProcessId(h, out pid);
        if (pid != Convert.ToUInt32(w["pid"]) || Started(pid).ToString() != (string)w["start"]) throw new Refused("gone");
        return h;
    }

    static IntPtr Owner(int x, int y) { return GetAncestor(WindowFromPoint(((long)y << 32) | (uint)x), 2); }

    static string Title(IntPtr h) { var s = new StringBuilder(8); GetWindowText(h, s, 8); return s.ToString(); }

    static uint Pid(IntPtr h) { uint pid; GetWindowThreadProcessId(h, out pid); return pid; }

    // Menus and dropdowns are untitled popup windows of the same app. A titled dialog is a window of its own.
    static bool Same(IntPtr other, IntPtr h) {
        if (other == h) return true;
        if (other == IntPtr.Zero || (GetWindowLong(other, -16) & unchecked((int)0x80000000)) == 0 || Title(other) != "") return false;
        uint pid = Pid(other);
        bool ours = pid == Pid(h);
        if (!ours) EnumChildWindows(h, delegate(IntPtr c, IntPtr unused) { ours = Pid(c) == pid; return !ours; }, IntPtr.Zero);
        return ours;
    }

    static List<IntPtr> Popups(IntPtr h) {
        var list = new List<IntPtr>();
        EnumWindows(delegate(IntPtr p, IntPtr unused) {
            int cloaked = 0;
            RECT r;
            if (p != h && IsWindowVisible(p) && Same(p, h) && !(DwmGetWindowAttribute(p, 14, out cloaked, 4) == 0 && cloaked != 0)
                && GetWindowRect(p, out r) && r.r - r.l > 8 && r.b - r.t > 8) list.Add(p);
            return list.Count < 6;
        }, IntPtr.Zero);
        return list;
    }

    static readonly ControlType[] Holders = { ControlType.List, ControlType.Tree, ControlType.DataGrid };

    // Typing here could run commands or reach saved passwords, so a model never gets to.
    static readonly string[] Blocked = { "cmd", "powershell", "powershell_ise", "pwsh", "windowsterminal", "openconsole", "conhost",
        "wsl", "bash", "mintty", "regedit", "mmc", "credentialuibroker", "consent", "1password", "bitwarden", "keepass", "keepassxc" };

    static bool IsBlocked(IntPtr h) {
        try { using (var p = Process.GetProcessById((int)Pid(h))) return Blocked.Contains(p.ProcessName.ToLowerInvariant()); }
        catch (ArgumentException) { return true; }
    }

    static void CheckAllowed(IntPtr h, IDictionary<string, object> q) {
        if (q.ContainsKey("guard") && IsBlocked(h)) throw new Refused("blocked");
    }

    static bool Uncovered(IntPtr h, int[] b) {
        for (int i = 1; i <= 5; i++) for (int j = 1; j <= 5; j++)
            if (!Same(Owner(b[0] + b[2]*i/6, b[1] + b[3]*j/6), h)) return false;
        return true;
    }

    // A web player shows its volume slider only under the mouse. Until then it counts as being where its parent is.
    static Rect Where(AutomationElement el, ControlType type, Rect b) {
        for (int i = 0; type == ControlType.Slider && i < 4 && (b.IsEmpty || b.Width < 2 || b.Height < 2); i++) {
            el = TreeWalker.RawViewWalker.GetParent(el);
            if (el == null) break;
            b = el.Current.BoundingRectangle;
        }
        return b;
    }

    static RangeValuePattern Range(AutomationElement el) {
        object p;
        return el.TryGetCurrentPattern(RangeValuePattern.Pattern, out p) ? (RangeValuePattern)p : null;
    }

    static object Level(AutomationElement el) {
        var r = Range(el);
        if (r == null || r.Current.Maximum <= r.Current.Minimum) return null;
        return (int)Math.Round((r.Current.Value - r.Current.Minimum) * 100 / (r.Current.Maximum - r.Current.Minimum));
    }

    static bool Near(AutomationElement el, int percent, int slack) {
        var now = Level(el);
        return now != null && Math.Abs((int)now - percent) <= slack;
    }

    // With the arrow keys, looking after each one. Web players ignore a value that is set directly.
    static void Slide(IntPtr h, AutomationElement el, int percent) {
        if (Range(el) == null || Range(el).Current.IsReadOnly || Level(el) == null) throw new Refused("stuck");
        POINT start, now;
        GetCursorPos(out start);
        el.SetFocus();
        Thread.Sleep(60);
        var id = el.GetRuntimeId();
        int still = 0;
        for (int i = 0; i < 150 && !Near(el, percent, 0); i++) {
            int was = (int)Level(el);
            bool up = was < percent;
            Guard(h);
            GetCursorPos(out now);
            if (now.x != start.x || now.y != start.y) throw new Refused("takeover");
            if (!AutomationElement.FocusedElement.GetRuntimeId().SequenceEqual(id)) throw new Refused("not_foreground");
            Press(h, up ? "right" : "left");
            for (int k = 0; k < 8 && (int)Level(el) == was; k++) Thread.Sleep(20);
            int at = (int)Level(el);
            if (at == was) { if (++still == 3) break; continue; }
            still = 0;
            if (at < percent != up) break;      // it moves in bigger steps and has just passed the place
        }
        if (still == 3 && !Near(el, percent, 5)) throw new Refused("stuck");
        Emit(new { code = "done", value = Level(el) });
    }

    static void Snapshot(IDictionary<string, object> q) {
        var h = CheckWindow(q);
        CheckAllowed(h, q);
        var box = Box(h);
        var roots = new List<IntPtr> { h };
        roots.InsertRange(0, Popups(h));        // a menu lies on top, so its items come first
        var cache = new CacheRequest();
        foreach (var p in new[] { AutomationElement.NameProperty, AutomationElement.ControlTypeProperty,
            AutomationElement.IsEnabledProperty, AutomationElement.IsOffscreenProperty, AutomationElement.IsPasswordProperty,
            AutomationElement.BoundingRectangleProperty }) cache.Add(p);
        bool model = q.ContainsKey("guard");
        // Asking only for what is on the screen: a long web page has thousands of controls elsewhere. Password fields always count.
        var wanted = new OrCondition(Types.Keys.Where(t => model || t != ControlType.Slider).Concat(model ? Holders : new ControlType[0]).Select(t =>
            (Condition)new PropertyCondition(AutomationElement.ControlTypeProperty, t)).ToArray());
        var filter = new OrCondition(new AndCondition(new PropertyCondition(AutomationElement.IsOffscreenProperty, false), wanted),
            new PropertyCondition(AutomationElement.IsPasswordProperty, true));
        var secret = new List<Rect>();
        var rows = new List<object>();
        int skipped = 0;
        foreach (var root in roots) {
          AutomationElementCollection found;
          int[] area;
          try {
              area = Box(root);
              using (cache.Activate()) found = AutomationElement.FromHandle(root).FindAll(TreeScope.Descendants, filter);
          } catch { if (root == h) throw; continue; }
          var bounds = new Rect(area[0], area[1], area[2], area[3]);
          var lists = new List<Rect>();
          foreach (AutomationElement el in found) {
            try {
                var c = el.Cached;
                var b = Where(el, c.ControlType, c.BoundingRectangle);
                if (c.IsPassword) { skipped++; if (!b.IsEmpty) secret.Add(b); continue; }
                if (c.IsOffscreen || b.IsEmpty || b.Width < 2 || b.Height < 2 || !bounds.Contains(b)) continue;
                bool holder = Holders.Contains(c.ControlType);
                if (holder) lists.Add(b);
                else if (c.ControlType == ControlType.ListItem || c.ControlType == ControlType.TreeItem) {
                    // Windows also reports the row just outside the visible part of a list.
                    var middle = new Point(b.X + b.Width/2, b.Y + b.Height/2);
                    if (lists.Any(l => !l.Contains(middle) && l.Left <= b.Left + 2 && l.Right >= b.Right - 2
                        && b.Bottom > l.Top - b.Height && b.Top < l.Bottom + b.Height)) continue;
                }
                rows.Add(new { id = el.GetRuntimeId(), type = holder ? "List" : Types[c.ControlType], name = c.Name ?? "",
                    enabled = c.IsEnabled, box = Pixels(b), editable = Editable(el, c.ControlType),
                    level = c.ControlType == ControlType.Slider ? Level(el) : null });
                if (rows.Count >= 600) { skipped++; break; }
            } catch { skipped++; }
          }
        }
        object size;
        Emit(new { code = "ok", box = box, uncovered = Uncovered(h, box), rows = rows, skipped = skipped,
            picture = q.TryGetValue("picture", out size) ? Picture(h, box, Convert.ToInt32(size), secret) : null });
    }

    static void Paint(Draw.Graphics g, IntPtr h, int[] at, int[] box) {
        using (var part = new Draw.Bitmap(at[2], at[3])) {
            using (var pg = Draw.Graphics.FromImage(part)) {
                var dc = pg.GetHdc();
                try { PrintWindow(h, dc, 2); } finally { pg.ReleaseHdc(dc); }
            }
            g.DrawImageUnscaled(part, at[0] - box[0], at[1] - box[1]);
        }
    }

    // Only this window's own pixels, even if another window covers it. Password fields are painted over.
    static string Picture(IntPtr h, int[] box, int longest, List<Rect> hide) {
        if (box[2] < 1 || box[3] < 1 || (long)box[2] * box[3] > 40000000) return null;
        using (var full = new Draw.Bitmap(box[2], box[3], Draw.Imaging.PixelFormat.Format24bppRgb)) {
            using (var g = Draw.Graphics.FromImage(full)) {
                Paint(g, h, box, box);
                foreach (var p in Popups(h).AsEnumerable().Reverse()) try { Paint(g, p, Box(p), box); } catch (Refused) {}
                foreach (var b in hide)
                    g.FillRectangle(Draw.Brushes.Black, (float)b.X - box[0], (float)b.Y - box[1], (float)b.Width, (float)b.Height);
            }
            double scale = Math.Min(1.0, longest / (double)Math.Max(box[2], box[3]));
            using (var small = new Draw.Bitmap(Math.Max(1, (int)(box[2]*scale)), Math.Max(1, (int)(box[3]*scale)), Draw.Imaging.PixelFormat.Format24bppRgb))
            using (var stream = new MemoryStream()) {
                using (var g = Draw.Graphics.FromImage(small)) {
                    g.InterpolationMode = Draw.Drawing2D.InterpolationMode.HighQualityBilinear;
                    g.DrawImage(full, 0, 0, small.Width, small.Height);
                }
                var jpeg = Draw.Imaging.ImageCodecInfo.GetImageEncoders().First(c => c.MimeType == "image/jpeg");
                var options = new Draw.Imaging.EncoderParameters(1);
                options.Param[0] = new Draw.Imaging.EncoderParameter(Draw.Imaging.Encoder.Quality, 80L);
                small.Save(stream, jpeg, options);
                return Convert.ToBase64String(stream.ToArray());
            }
        }
    }

    // What a click at this point, or a key press now, would reach.
    static object Describe(AutomationElement el) {
        var c = el.Current;
        string type;
        return new { code = "ok", name = c.Name ?? "", password = c.IsPassword,
            type = Types.TryGetValue(c.ControlType, out type) ? type : "Other" };
    }

    static void Under(IDictionary<string, object> q) {
        var h = CheckWindow(q);
        CheckAllowed(h, q);
        if (!q.ContainsKey("point")) {      // another program's field must not be described
            if (!Same(GetAncestor(GetForegroundWindow(), 2), h)) throw new Refused("not_foreground");
            Emit(Describe(AutomationElement.FocusedElement)); return;
        }
        var p = Ints(q["point"]);
        if (!Same(Owner(p[0], p[1]), h)) throw new Refused("covered");
        Emit(Describe(AutomationElement.FromPoint(new Point(p[0], p[1]))));
    }

    // ---- input ----

    static uint own;        // when this process last sent input, 0 if it has not

    static void ToFront(IntPtr h) {
        // Windows lets only the program with the newest input change the front window. A mouse move by nothing counts as that.
        Send(Mouse(1));
        SetForegroundWindow(h);
        if (Same(GetAncestor(GetForegroundWindow(), 2), h)) return;
        uint unused, mine = GetCurrentThreadId(), front = GetWindowThreadProcessId(GetForegroundWindow(), out unused);
        AttachThreadInput(mine, front, true);
        try { BringWindowToTop(h); SetForegroundWindow(h); } finally { AttachThreadInput(mine, front, false); }
    }

    static void Focus(IDictionary<string, object> q) {
        RequireStop(q);
        var h = CheckWindow(q, true);
        CheckAllowed(h, q);
        if (IsIconic(h)) {
            WaitForQuietHands();
            ShowWindow(h, 9);
            Thread.Sleep(350);      // let it unfold and draw
        }
        if (Same(GetAncestor(GetForegroundWindow(), 2), h)) { Emit(new { code = "done" }); return; }
        WaitForQuietHands();
        ToFront(h);
        for (int i = 0; i < 20 && !Same(GetAncestor(GetForegroundWindow(), 2), h); i++) Thread.Sleep(25);
        if (!Same(GetAncestor(GetForegroundWindow(), 2), h)) throw new Refused("not_foreground");
        Emit(new { code = "done" });
    }

    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, uint message, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int w, int d, uint flags);
    [DllImport("user32.dll")] static extern bool GetMonitorInfo(IntPtr m, ref MONITOR info);
    [DllImport("user32.dll")] static extern IntPtr MonitorFromWindow(IntPtr h, uint flags);
    [StructLayout(LayoutKind.Sequential)] struct MONITOR { public int size; public RECT all, work; public uint flags; }

    // Minimize, fill the screen, half the screen, close. Closing only asks the program, which may ask about unsaved work.
    static void Arrange(IDictionary<string, object> q) {
        RequireStop(q);
        var h = CheckWindow(q, true);
        CheckAllowed(h, q);
        var how = (string)q["how"];
        if (!new[] { "minimize", "maximize", "restore", "left", "right", "close" }.Contains(how)) throw new Refused("unsupported");
        if (how != "minimize" && how != "close") WaitForQuietHands();
        Emit(new { acting = true });
        if (how == "minimize") ShowWindow(h, 6);
        else if (how == "maximize") ShowWindow(h, 3);
        else if (how == "restore") ShowWindow(h, 9);
        else if (how == "close") PostMessage(h, 0x10, IntPtr.Zero, IntPtr.Zero);
        else {
            ShowWindow(h, 9);
            var m = new MONITOR { size = Marshal.SizeOf(typeof(MONITOR)) };
            if (!GetMonitorInfo(MonitorFromWindow(h, 2), ref m)) throw new Refused("error");
            // Windows draws an invisible edge around a window, which would leave gaps.
            RECT outer, inner;
            int edge = GetWindowRect(h, out outer) && DwmGetWindowRect(h, 9, out inner, 16) == 0 ? Math.Max(0, inner.l - outer.l) : 0;
            int half = (m.work.r - m.work.l) / 2, x = how == "left" ? m.work.l : m.work.l + half;
            SetWindowPos(h, IntPtr.Zero, x - edge, m.work.t, half + 2*edge, m.work.b - m.work.t + edge, 0x14);
        }
        bool ok = false;
        for (int i = 0; i < 25 && !ok; i++) {
            Thread.Sleep(40);
            ok = how == "minimize" ? IsIconic(h) : how == "maximize" ? IsZoomed(h) : how == "close" ? !IsWindow(h) || !IsWindowVisible(h) : !IsIconic(h);
        }
        Emit(new { code = ok ? "done" : how == "close" ? "still_open" : "error" });
    }
    [DllImport("user32.dll")] static extern bool IsZoomed(IntPtr h);

    // The play, next and mute keys of a keyboard. They go to whatever plays, so no window is needed.
    static void Media(IDictionary<string, object> q) {
        RequireStop(q);
        var keys = new Dictionary<string, ushort> { {"play_pause", 0xB3}, {"next_track", 0xB0}, {"previous_track", 0xB1} };
        ushort code;
        if (!keys.TryGetValue((string)q["key"], out code)) throw new Refused("unsupported");
        WaitForQuietHands();
        Emit(new { acting = true });
        var down = Key(code, 0); var up = Key(code, 2);
        down.u.key.flags |= 1; up.u.key.flags |= 1;
        Send(down, up);
        Emit(new { code = "done" });
    }

    static void WaitForQuietHands() {
        var limit = DateTime.UtcNow.AddSeconds(5);
        while (true) {
            if (Stopped()) throw new Refused("stopped");
            var info = new LASTINPUT { size = 8 };
            GetLastInputInfo(ref info);
            bool held = new[] { 1, 2, 4, 0x10, 0x11, 0x12, 0x1B, 0x5B, 0x5C }.Any(Down);
            // Our own last input does not count as the user's hands.
            if (!held && (unchecked((uint)Environment.TickCount - info.time) >= 600 || own != 0 && unchecked((int)(info.time - own)) <= 0)) return;
            if (DateTime.UtcNow > limit) throw new Refused("busy");
            Thread.Sleep(40);
        }
    }

    static void Guard(IntPtr h) {
        if (Stopped()) throw new Refused("stopped");
        if (!Same(GetAncestor(GetForegroundWindow(), 2), h)) throw new Refused("not_foreground");
    }

    static int[] Ints(object value) {
        return ((System.Collections.IEnumerable)value).Cast<object>().Select(Convert.ToInt32).ToArray();
    }

    // Looking at the place it had is much faster than searching a long page. Any other control there does not count.
    static AutomationElement AtPlace(IntPtr h, int[] id, int[] b) {
        try {
            int x = b[0] + b[2]/2, y = b[1] + b[3]/2;
            if (!Same(Owner(x, y), h)) return null;
            var el = AutomationElement.FromPoint(new Point(x, y));
            for (int i = 0; i < 6 && el != null; i++) {
                if (el.GetRuntimeId().SequenceEqual(id)) return el;
                el = TreeWalker.RawViewWalker.GetParent(el);
            }
        } catch { }
        return null;
    }

    static AutomationElement Find(IntPtr h, IDictionary<string, object> q) {
        AutomationElement el = AtPlace(h, Ints(q["id"]), Ints(q["box"]));
        if (el == null) foreach (var root in new[] { h }.Concat(Popups(h))) {
            el = AutomationElement.FromHandle(root).FindFirst(TreeScope.Descendants,
                new PropertyCondition(AutomationElement.RuntimeIdProperty, Ints(q["id"])));
            if (el != null) break;
        }
        if (el == null) throw new Refused("changed");
        var c = el.Current;
        string type;
        if (c.IsPassword) throw new Refused("password");
        if (!Types.TryGetValue(c.ControlType, out type) || type != (string)q["type"] || (c.Name ?? "") != (string)q["name"]
            || c.IsOffscreen || (c.ControlType != ControlType.Slider && !Pixels(c.BoundingRectangle).SequenceEqual(Ints(q["box"])))) throw new Refused("changed");
        if (!c.IsEnabled) throw new Refused("disabled");
        return el;
    }

    static void Send(params INPUT[] inputs) {
        if (SendInput((uint)inputs.Length, inputs, Marshal.SizeOf(typeof(INPUT))) != inputs.Length)
            throw new InvalidOperationException("input blocked");
        Thread.Sleep(1);
        own = (uint)Environment.TickCount;
        if (own == 0) own = 1;
    }

    static INPUT Mouse(uint flags) { var i = new INPUT { type = 0 }; i.u.mouse.flags = flags; return i; }

    static readonly int[] Hands = { 1, 2, 4, 0x11, 0x12, 0x1B, 0x5B, 0x5C };

    static void MoveTo(IntPtr h, int x, int y) {
        Guard(h);
        if (!Same(Owner(x, y), h)) throw new Refused("covered");
        POINT at;
        SetCursorPos(x, y);
        Thread.Sleep(40);
        GetCursorPos(out at);
        if (at.x != x || at.y != y) throw new Refused("takeover");
        Guard(h);
        if (!Same(Owner(x, y), h)) throw new Refused("covered");
    }

    static void Buttons(IntPtr h, int x, int y, uint down, int times) {
        MoveTo(h, x, y);
        Emit(new { acting = true });
        for (int i = 0; i < times; i++) { Send(Mouse(down), Mouse(down * 2)); Thread.Sleep(30); }
    }

    static void Scroll(IntPtr h, int x, int y, string direction, int notches) {
        MoveTo(h, x, y);
        bool wide = direction == "left" || direction == "right";
        for (int i = 0; i < Math.Min(notches, 30); i++) {
            POINT at;
            GetCursorPos(out at);
            if (at.x != x || at.y != y || Hands.Any(Down)) throw new Refused("takeover");
            Guard(h);
            var wheel = Mouse(wide ? 0x1000u : 0x800u);
            wheel.u.mouse.data = unchecked((uint)(direction == "down" || direction == "left" ? -120 : 120));
            if (i == 0) Emit(new { acting = true });
            Send(wheel);
            Thread.Sleep(12);
        }
    }

    static void Drag(IntPtr h, int[] a, int[] b) {
        MoveTo(h, a[0], a[1]);
        if (!Same(Owner(b[0], b[1]), h)) throw new Refused("covered");
        Emit(new { acting = true });
        Send(Mouse(2));
        try {
            for (int i = 1; i <= 25; i++) {
                if (Stopped()) throw new Refused("stopped");
                int x = a[0] + (b[0] - a[0])*i/25, y = a[1] + (b[1] - a[1])*i/25;
                SetCursorPos(x, y);
                Send(Mouse(1));     // a move event at the new place, which some apps need
                Thread.Sleep(12);
                POINT at;
                GetCursorPos(out at);
                if (Math.Abs(at.x - x) > 2 || Math.Abs(at.y - y) > 2) throw new Refused("takeover");
            }
        } finally { Send(Mouse(4)); }
    }

    static readonly Dictionary<string, ushort> Names = new Dictionary<string, ushort> {
        {"ctrl",0x11}, {"shift",0x10}, {"alt",0x12}, {"enter",0x0D}, {"tab",9}, {"esc",0x1B}, {"space",0x20}, {"backspace",8}, {"delete",0x2E},
        {"up",0x26}, {"down",0x28}, {"left",0x25}, {"right",0x27}, {"home",0x24}, {"end",0x23}, {"pageup",0x21}, {"pagedown",0x22},
        {"plus",0xBB}, {"minus",0xBD} };

    static ushort Code(string name) {
        ushort code;
        int n;
        if (Names.TryGetValue(name, out code)) return code;
        if (name.Length == 1 && (name[0] >= 'a' && name[0] <= 'z' || name[0] >= '0' && name[0] <= '9')) return char.ToUpperInvariant(name[0]);
        if (name.Length > 1 && name[0] == 'f' && int.TryParse(name.Substring(1), out n) && n >= 1 && n <= 12) return (ushort)(0x6F + n);
        throw new Refused("unsupported");       // the Windows key is left out on purpose
    }

    static void Press(IntPtr h, string chord) {
        var codes = chord.Split('+').Select(Code).ToArray();
        Guard(h);
        if (Hands.Any(Down)) throw new Refused("takeover");
        if (AutomationElement.FocusedElement.Current.IsPassword) throw new Refused("password");
        var inputs = codes.Select(c => Key(c, 0)).Concat(codes.Reverse().Select(c => Key(c, 2))).ToArray();
        Emit(new { acting = true });
        Send(inputs);
    }

    static INPUT Key(ushort vk, uint up) {
        var i = new INPUT { type = 1 };
        i.u.key.vk = vk;
        i.u.key.flags = up | (vk >= 0x21 && vk <= 0x2E ? 1u : 0u);
        return i;
    }

    // Typing where the focus already is, for apps that draw their own text areas.
    static void TypeHere(IntPtr h, string text) {
        Guard(h);
        var el = AutomationElement.FocusedElement;
        if (el.Current.IsPassword) throw new Refused("password");
        TypeInto(h, el, text);
    }

    static void Click(IntPtr h, int x, int y) {
        Guard(h);
        if (!Same(Owner(x, y), h)) throw new Refused("covered");
        POINT at;
        SetCursorPos(x, y);
        Thread.Sleep(60);
        GetCursorPos(out at);
        if (at.x != x || at.y != y) throw new Refused("takeover");
        Guard(h);
        if (!Same(Owner(x, y), h)) throw new Refused("covered");
        Emit(new { acting = true });
        Send(Mouse(2), Mouse(4));
    }

    // Some apps answer only after the dialog their button opened is closed, so do not wait for that.
    static void Press(InvokePattern pattern) {
        Exception failed = null;
        var call = new Thread(() => { try { pattern.Invoke(); } catch (Exception e) { failed = e; } }) { IsBackground = true };
        call.SetApartmentState(ApartmentState.MTA);
        call.Start();
        if (call.Join(1500) && failed != null) throw failed;
    }

    // In File Explorer and its dialogs one click only chooses a file. Its Invoke would open it.
    static bool Files(IntPtr h, AutomationElement el) {
        if (el.Current.ControlType != ControlType.ListItem) return false;
        var name = new StringBuilder(64);
        GetClassName(h, name, name.Capacity);
        return name.ToString() == "CabinetWClass" || name.ToString() == "#32770";
    }
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);

    static bool TryPattern(AutomationElement el, bool choose = false) {
        object p;
        if (choose && el.TryGetCurrentPattern(SelectionItemPattern.Pattern, out p)) {
            Emit(new { acting = true });
            ((SelectionItemPattern)p).Select();
            return true;
        }
        if (el.TryGetCurrentPattern(InvokePattern.Pattern, out p)) {
            Emit(new { acting = true });
            Press((InvokePattern)p);
        } else if (el.TryGetCurrentPattern(TogglePattern.Pattern, out p)) {
            Emit(new { acting = true });
            ((TogglePattern)p).Toggle();
        } else if (el.TryGetCurrentPattern(SelectionItemPattern.Pattern, out p)) {
            Emit(new { acting = true });
            ((SelectionItemPattern)p).Select();
        } else if (el.TryGetCurrentPattern(ExpandCollapsePattern.Pattern, out p)) {
            var e = (ExpandCollapsePattern)p;
            Emit(new { acting = true });
            if (e.Current.ExpandCollapseState == ExpandCollapseState.Expanded) e.Collapse(); else e.Expand();
        } else return false;
        return true;
    }

    static string Value(AutomationElement el) {
        object p;
        if (el.TryGetCurrentPattern(ValuePattern.Pattern, out p)) return ((ValuePattern)p).Current.Value ?? "";
        if (el.TryGetCurrentPattern(TextPattern.Pattern, out p))
            return ((TextPattern)p).DocumentRange.GetText(200000).TrimEnd('\r', '\n');
        return null;
    }

    // A document is never replaced as a whole.
    static void Short(string held) {
        if (held != null && (held.Length > 300 || held.TrimEnd().Contains("\n"))) throw new Refused("long_field");
    }

    static void TypeText(IntPtr h, AutomationElement el, string text, bool clear) {
        if (!Editable(el, el.Current.ControlType)) throw new Refused("not_editable");
        Guard(h);
        if (clear) Short(Value(el));
        el.SetFocus();
        Thread.Sleep(80);
        if (clear) {
            Press(h, "ctrl+a");
            Thread.Sleep(40);
        }
        TypeInto(h, el, text, clear);
    }

    static void TypeInto(IntPtr h, AutomationElement el, string text, bool instead = false) {
        var id = el.GetRuntimeId();
        var before = Value(el);
        POINT start, now;
        GetCursorPos(out start);
        bool acting = false;
        for (int i = 0; i < text.Length; i++) {
            Guard(h);
            GetCursorPos(out now);
            // Hand control back as soon as the user moves the mouse or holds a key.
            if (now.x != start.x || now.y != start.y || Hands.Any(Down))
                throw new Refused("takeover");
            if (!AutomationElement.FocusedElement.GetRuntimeId().SequenceEqual(id)) throw new Refused("not_foreground");
            if (!acting) { Emit(new { acting = true }); acting = true; }
            int units = char.IsHighSurrogate(text[i]) && i + 1 < text.Length ? 2 : 1;
            var keys = new List<INPUT>();
            for (int k = 0; k < units; k++) foreach (uint up in new uint[] { 0, 2 }) {
                var key = new INPUT { type = 1 };
                key.u.key.scan = text[i + k];
                key.u.key.flags = 4 | up;
                keys.Add(key);
            }
            Send(keys.ToArray());
            i += units - 1;
            Thread.Sleep(6);
        }
        Thread.Sleep(200);
        var after = Value(el);
        bool exact = instead ? after == text : before != null && after != null && after.Length == before.Length + text.Length && after.Contains(text);
        Emit(new { code = "done", verified = exact });
    }

    // Works through the control itself: no mouse, no keyboard, and the window may stay in the background,
    // so the user can go on using the PC. "needs_hand" means nothing was done and real input is required.
    static void Quietly(IntPtr h, IDictionary<string, object> q, string kind) {
        // In the same window the user's hands still come first.
        if (Same(GetAncestor(GetForegroundWindow(), 2), h)) WaitForQuietHands();
        var el = Find(h, q);
        if (Stopped()) throw new Refused("stopped");
        if (kind == "invoke") {
            if (!TryPattern(el, Files(h, el))) throw new Refused("needs_hand");
            Emit(new { code = "done" });
            return;
        }
        if (kind == "set") {
            var r = Range(el);
            int percent = Convert.ToInt32(q["percent"]);
            if (r == null || r.Current.IsReadOnly || Level(el) == null) throw new Refused("stuck");
            if (!Near(el, percent, 0)) {
                Emit(new { acting = true });
                try { r.SetValue(r.Current.Minimum + (r.Current.Maximum - r.Current.Minimum) * percent / 100); } catch { }
                for (int k = 0; k < 8 && !Near(el, percent, 2); k++) Thread.Sleep(25);
                if (!Near(el, percent, 2)) throw new Refused("needs_hand");
            }
            Emit(new { code = "done", value = Level(el) });
            return;
        }
        object p;
        var text = (string)q["text"];
        // Setting a value replaces what is there, so the field is empty or a short line that should go.
        if (kind != "type" || !el.TryGetCurrentPattern(ValuePattern.Pattern, out p) || ((ValuePattern)p).Current.IsReadOnly
            || !string.IsNullOrEmpty(((ValuePattern)p).Current.Value) && !q.ContainsKey("clear")) throw new Refused("needs_hand");
        Short(((ValuePattern)p).Current.Value);
        Emit(new { acting = true });
        ((ValuePattern)p).SetValue(text);
        Thread.Sleep(60);
        Emit(new { code = "done", verified = Value(el) == text });
    }

    // Brings something with this name into view, without the wheel. "nowhere" if the program does not tell about hidden rows.
    static void Reveal(IntPtr h, string text) {
        var cache = new CacheRequest();
        cache.Add(AutomationElement.NameProperty);
        var filter = new AndCondition(new PropertyCondition(AutomationElement.IsOffscreenProperty, true),
            new PropertyCondition(AutomationElement.IsPasswordProperty, false),
            new OrCondition(Types.Keys.Select(t => (Condition)new PropertyCondition(AutomationElement.ControlTypeProperty, t)).ToArray()));
        AutomationElementCollection found;
        using (cache.Activate()) found = AutomationElement.FromHandle(h).FindAll(TreeScope.Descendants, filter);
        var word = new System.Text.RegularExpressions.Regex(@"(?<!\w)" + System.Text.RegularExpressions.Regex.Escape(text) + @"(?!\w)",
            System.Text.RegularExpressions.RegexOptions.IgnoreCase);
        var fits = found.Cast<AutomationElement>().Where(e => word.IsMatch(e.Cached.Name ?? "")).OrderBy(e => e.Cached.Name.Length).Take(5).ToList();
        foreach (var fit in fits) {
            var el = fit;
            for (int i = 0; i < 4 && el != null; i++) {
                object p;
                if (Stopped()) throw new Refused("stopped");
                try {
                    if (el.TryGetCurrentPattern(ScrollItemPattern.Pattern, out p)) {
                        Emit(new { acting = true });
                        ((ScrollItemPattern)p).ScrollIntoView();
                        Thread.Sleep(80);
                        if (!fit.Current.IsOffscreen) { Emit(new { code = "done" }); return; }
                    }
                    el = TreeWalker.ControlViewWalker.GetParent(el);
                } catch (ElementNotAvailableException) { break; } catch (InvalidOperationException) { break; }
            }
        }
        throw new Refused("nowhere");
    }

    // Older controls pull their window to the front when they are used. The user keeps the window they were in.
    static void GiveBack(IntPtr before, IntPtr h) {
        if (before == IntPtr.Zero || Same(before, h)) return;
        for (int i = 0; i < 6; i++) {
            if (Same(GetAncestor(GetForegroundWindow(), 2), h)) { ToFront(before); return; }
            Thread.Sleep(15);
        }
    }

    static void Act(IDictionary<string, object> q) {
        RequireStop(q);
        var h = CheckWindow(q);
        CheckAllowed(h, q);
        var kind = (string)q["action"];
        if (q.ContainsKey("quiet")) {
            var before = GetAncestor(GetForegroundWindow(), 2);
            try { if (kind == "reveal") { Guard(h); Reveal(h, (string)q["text"]); } else Quietly(h, q, kind); }
            finally { GiveBack(before, h); }
            return;
        }
        WaitForQuietHands();
        Guard(h);
        if (kind == "key") { Press(h, (string)q["key"]); Emit(new { code = "done" }); return; }
        if (kind == "type" && !q.ContainsKey("id")) { TypeHere(h, (string)q["text"]); return; }
        var box = Ints(q["box"]);
        int x = box[0] + box[2]/2, y = box[1] + box[3]/2;
        if (q.ContainsKey("under")) {       // the label the user or the risk check saw at this point
            var c = AutomationElement.FromPoint(new Point(x, y)).Current;
            if (c.IsPassword) throw new Refused("password");
            if ((c.Name ?? "") != (string)q["under"]) throw new Refused("changed");
        }
        if (q.ContainsKey("hold")) {        // ctrl adds one more to the choice, shift everything up to here
            if (q.ContainsKey("id")) Find(h, q);
            MoveTo(h, x, y);
            var held = Code((string)q["hold"]);
            if (held != 0x11 && held != 0x10) throw new Refused("unsupported");
            Emit(new { acting = true });
            try { Send(Key(held, 0)); Send(Mouse(2), Mouse(4)); Thread.Sleep(30); } finally { Send(Key(held, 2)); }
            Emit(new { code = "done" });
            return;
        }
        if (kind == "point") {      // read by OCR or from a picture, so there is no element to compare
            Click(h, x, y);
        } else if (kind == "scroll") {
            Scroll(h, x, y, (string)q["direction"], Convert.ToInt32(q["amount"]));
        } else if (kind == "drag") {
            Drag(h, new[] { x, y }, Ints(q["to"]));
        } else if (kind == "double" || kind == "right") {
            if (q.ContainsKey("id")) Find(h, q);
            Buttons(h, x, y, kind == "right" ? 8u : 2u, kind == "right" ? 1 : 2);
        } else {
            var el = Find(h, q);
            if (!Same(Owner(x, y), h)) throw new Refused("covered");
            if (kind == "caret") { el.SetFocus(); Thread.Sleep(40); Emit(new { code = "done" }); return; }
            if (kind == "type") { TypeText(h, el, (string)q["text"], q.ContainsKey("clear")); return; }
            if (kind == "set") { Slide(h, el, Convert.ToInt32(q["percent"])); return; }
            if (kind != "invoke") throw new Refused("unsupported");
            Guard(h);
            if (!TryPattern(el, Files(h, el))) Click(h, x, y);
        }
        Emit(new { code = "done" });
    }

    [MTAThread]
    static int Main(string[] args) {
        SetProcessDpiAwarenessContext(new IntPtr(-4));
        Console.OutputEncoding = new UTF8Encoding(false);
        Console.InputEncoding = new UTF8Encoding(false);
        // "talk" keeps reading sound from stdin, so its request is only the first line.
        if (args[0] != "serve") { Answer(args[0], args[0] == "talk" ? Console.In.ReadLine() : Console.In.ReadToEnd()); return 0; }
        for (string line; (line = Console.In.ReadLine()) != null; ) {
            int space = line.IndexOf(' ');
            Answer(line.Substring(0, space), line.Substring(space + 1));
            Emit(new { end = true });
        }
        return 0;
    }

    static void Answer(string command, string request) {
        try {
            var q = Json.Deserialize<Dictionary<string, object>>(request);
            switch (command) {
                case "windows": ListWindows(false); break;
                case "minimized": ListWindows(true); break;
                case "screen": ListScreen(); break;
                case "snapshot": Snapshot(q); break;
                case "act": Act(q); break;
                case "focus": Focus(q); break;
                case "arrange": Arrange(q); break;
                case "media": Media(q); break;
                case "loudness": RequireStop(q); Audio.Loudness(q); break;
                case "under": Under(q); break;
                case "picture": {       // stays on this PC: it is compared with the earlier picture before a click
                    var h = CheckWindow(q);
                    CheckAllowed(h, q);
                    var box = Box(h);
                    Emit(new { code = "ok", box = box, picture = Picture(h, box, Convert.ToInt32(q["picture"]), new List<Rect>()) });
                    break;
                }
                case "mics": Emit(new { code = "ok", names = Microphone.Names() }); break;
                case "levels": RequireStop(q); Voice.Levels(q); break;
                case "record": RequireStop(q); Voice.Record(q); break;
                case "talk": RequireStop(q); Voice.Talk(q); break;
                case "audio": Audio.Read(); break;
                case "unmute": RequireStop(q); Audio.Unmute(); break;
                case "voices": Voice.List(); break;
                case "listen": RequireStop(q); Voice.Listen(q); break;
                case "speak": RequireStop(q); Voice.Speak(q); break;
                default: throw new Refused("unsupported");
            }
        } catch (Refused r) { Emit(new { code = r.Message }); }
        catch (Exception) { Emit(new { code = "error" }); }     // no exception text: it can quote the screen
    }
}
