using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

// P-Dive-Setup.exe with the packed program inside, or Uninstall.exe without it. For this Windows user only, no administrator.
// The folder "storage" (key, wishes, saved work) is never packed and never replaced by an update.
// Without a window: P-Dive-Setup.exe /quiet FOLDER only unpacks there. No shortcuts, no registry.
class Setup : Form {
    const string Key = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\P-Dive";
    static readonly string Home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\P-Dive");
    static readonly string[] Parts = { "python", "core", "desktop", "engines", "providers", "config", ".runtime" };
    static readonly Color Snow = Color.FromArgb(250, 250, 250), Ink = Color.FromArgb(24, 24, 24), Grey = Color.FromArgb(110, 110, 110);
    readonly Label text = new Label { AutoSize = false, Location = new Point(28, 74), Size = new Size(424, 66), ForeColor = Grey };
    readonly Button go = new Button { Location = new Point(28, 176), Size = new Size(424, 44), FlatStyle = FlatStyle.Flat, BackColor = Ink, ForeColor = Color.White };
    readonly CheckBox extra = new CheckBox { Location = new Point(28, 144), Size = new Size(424, 24), ForeColor = Ink, FlatStyle = FlatStyle.Flat, Checked = true };
    readonly bool remove;
    bool finished;

    static Stream Payload() { return Assembly.GetExecutingAssembly().GetManifestResourceStream("payload"); }

    Setup(bool remove) {
        this.remove = remove;
        Text = remove ? "Remove P-Dive" : "P-Dive Setup";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        Font = new Font("Segoe UI", 10);
        BackColor = Snow;
        ClientSize = new Size(480, 244);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        Controls.Add(new Label { Text = "P-Dive", Font = new Font("Segoe UI Semibold", 22), ForeColor = Ink, AutoSize = true, Location = new Point(22, 20) });
        text.Text = remove ? "P-Dive will be removed from this PC. Your own files are not touched."
            : "Installs for your Windows account only and needs 300 MB. If P-Dive is already installed, your key and saved tasks are kept.";
        extra.Text = remove ? "Also delete the saved API key, instructions and tasks" : "Put a shortcut on the desktop";
        extra.Checked = !remove;
        extra.FlatAppearance.CheckedBackColor = extra.FlatAppearance.MouseOverBackColor = Snow;
        go.Text = remove ? "Remove" : "Install";
        go.FlatAppearance.BorderSize = 0;
        go.Click += delegate { if (finished) Close(); else Begin(); };
        Controls.AddRange(new Control[] { text, extra, go });
        AcceptButton = go;
    }

    void Begin() {
        if (Running(Home)) { text.Text = "P-Dive is running. Close it first, then press the button again."; return; }
        go.Enabled = extra.Enabled = false;
        bool chosen = extra.Checked;
        var work = new Thread(() => {
            string said, next = "Close";
            try {
                if (remove) { Remove(chosen); said = "P-Dive is removed."; }
                else { Unpack(Home, Show); Register(chosen); said = "P-Dive is installed. It asks for your API key the first time."; next = "Open P-Dive"; }
            } catch (Exception e) { said = "Not finished: " + e.Message; }
            BeginInvoke((Action)delegate {
                text.Text = said;
                go.Text = next;
                go.Enabled = finished = true;
                extra.Visible = false;
                if (next == "Open P-Dive") go.Click += delegate { Process.Start(new ProcessStartInfo(Path.Combine(Home, "P-Dive.exe")) { UseShellExecute = true }); };
            });
        }) { IsBackground = false };
        work.SetApartmentState(ApartmentState.STA);
        work.Start();
    }

    void Show(int percent) { BeginInvoke((Action)delegate { go.Text = percent + "%"; }); }

    static bool Running(string home) {
        foreach (var name in new[] { "P-Dive", "pythonw", "PDiveControl" })
            foreach (var p in Process.GetProcessesByName(name))
                try { if (p.MainModule.FileName.StartsWith(home + "\\", StringComparison.OrdinalIgnoreCase)) return true; } catch { }
        return false;
    }

    // The new version is unpacked beside the old one first, so a failure leaves the old one as it was.
    static void Unpack(string home, Action<int> show) {
        Directory.CreateDirectory(home);
        string fresh = Path.Combine(home, "new"), root = Path.GetFullPath(fresh) + "\\";
        if (Directory.Exists(fresh)) Directory.Delete(fresh, true);
        using (var stream = Payload())
        using (var zip = new ZipArchive(stream, ZipArchiveMode.Read)) {
            int done = 0, before = -1;
            foreach (var entry in zip.Entries) {
                string path = Path.GetFullPath(Path.Combine(fresh, entry.FullName));
                if (!path.StartsWith(root, StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException(entry.FullName);
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                using (var from = entry.Open()) using (var to = File.Create(path)) from.CopyTo(to);
                File.SetLastWriteTime(path, entry.LastWriteTime.DateTime);
                int percent = ++done * 100 / zip.Entries.Count;
                if (show != null && percent != before) show(before = percent);
            }
        }
        foreach (var part in Parts) {
            string old = Path.Combine(home, part);
            if (Directory.Exists(old)) Directory.Delete(old, true);
            if (Directory.Exists(Path.Combine(fresh, part))) Directory.Move(Path.Combine(fresh, part), old);
        }
        foreach (var file in Directory.GetFiles(fresh)) File.Copy(file, Path.Combine(home, Path.GetFileName(file)), true);
        Directory.Delete(fresh, true);
        Directory.CreateDirectory(Path.Combine(home, "storage"));
    }

    static string Link(Environment.SpecialFolder where) { return Path.Combine(Environment.GetFolderPath(where), "P-Dive.lnk"); }

    static void Register(bool desktop) {
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        var links = new List<string> { Link(Environment.SpecialFolder.Programs) };
        if (desktop) links.Add(Link(Environment.SpecialFolder.DesktopDirectory));
        foreach (var path in links) {
            var link = shell.CreateShortcut(path);
            link.TargetPath = Path.Combine(Home, "P-Dive.exe");
            link.WorkingDirectory = Home;
            link.Save();
        }
        using (var key = Registry.CurrentUser.CreateSubKey(Key)) {
            key.SetValue("DisplayName", "P-Dive");
            key.SetValue("Publisher", "P-Dive");
            key.SetValue("DisplayIcon", Path.Combine(Home, "P-Dive.exe"));
            key.SetValue("InstallLocation", Home);
            key.SetValue("UninstallString", "\"" + Path.Combine(Home, "Uninstall.exe") + "\"");
            key.SetValue("NoModify", 1);
            key.SetValue("NoRepair", 1);
        }
    }

    static void Remove(bool all) {
        foreach (var path in new[] { Link(Environment.SpecialFolder.Programs), Link(Environment.SpecialFolder.DesktopDirectory) }) if (File.Exists(path)) File.Delete(path);
        using (var run = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run", true)) {
            var starts = run == null ? null : run.GetValue("P-Dive") as string;
            if (starts != null && starts.Trim('"').StartsWith(Home + "\\", StringComparison.OrdinalIgnoreCase)) run.DeleteValue("P-Dive");
        }
        Clear(Home, all);
        Registry.CurrentUser.DeleteSubKeyTree(Key, false);
    }

    // Only what the setup put there. Anything else in the folder stays.
    static void Clear(string home, bool all) {
        foreach (var part in Parts.Concat(all ? new[] { "new", "storage" } : new[] { "new" })) {
            string path = Path.Combine(home, part);
            if (Directory.Exists(path)) Directory.Delete(path, true);
        }
        string launcher = Path.Combine(home, "P-Dive.exe"), self = Path.Combine(home, "Uninstall.exe");
        if (File.Exists(launcher)) File.Delete(launcher);
        // A running program can not delete itself, so this waits a moment. rmdir takes the folder only if it is empty.
        if (File.Exists(self)) Process.Start(new ProcessStartInfo("cmd.exe", "/c ping -n 4 127.0.0.1 >nul & del \"" + self + "\" & rmdir \"" + home + "\"") {
            CreateNoWindow = true, UseShellExecute = false, WorkingDirectory = Path.GetTempPath() });
    }

    [STAThread]
    static int Main(string[] args) {
        bool packed = Payload() != null;
        if (args.Length == 2 && args[0] == "/quiet") {
            try {
                string home = Path.GetFullPath(args[1]).TrimEnd('\\');
                if (Running(home)) return 2;
                if (packed) Unpack(home, null); else Clear(home, false);
                return 0;
            } catch { return 1; }
        }
        SetProcessDPIAware();
        Application.EnableVisualStyles();
        Application.Run(new Setup(!packed));
        return 0;
    }
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool SetProcessDPIAware();
}
