using System;
using System.Drawing;
using System.Windows.Forms;

// Disposable window for trying P-Dive. Its buttons only change the counter line at the bottom.
class Fixture : Form {
    readonly Label status = new Label { Text = "Status: ready", AutoSize = true };
    int clicks;

    Fixture(bool quiet) {
        this.quiet = quiet;
        Text = "P-Dive test window";
        Font = new Font("Segoe UI", 12);
        ClientSize = new Size(620, 330);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        Add("TEST", 20, 20, true);
        Add("RESET", 220, 20, true);
        Add("LOCKED", 420, 20, false);
        Add("Save", 20, 90, true);
        Add("Save", 220, 90, true);
        Add("Delete", 420, 90, true);
        Controls.Add(new Label { Text = "Name", Location = new Point(20, 172), AutoSize = true });
        Controls.Add(new TextBox { AccessibleName = "Name", Location = new Point(120, 168), Width = 470 });
        Controls.Add(new Label { Text = "Password", Location = new Point(20, 222), AutoSize = true });
        Controls.Add(new TextBox { AccessibleName = "Password", Location = new Point(120, 218), Width = 470, UseSystemPasswordChar = true });
        status.Location = new Point(20, 280);
        Controls.Add(status);
    }

    readonly bool quiet;
    protected override bool ShowWithoutActivation { get { return quiet; } }

    void Add(string name, int x, int y, bool enabled) {
        var button = new Button { Text = name, Location = new Point(x, y), Size = new Size(170, 50), Enabled = enabled };
        button.Click += delegate { status.Text = "Status: " + name + " pressed, total " + (++clicks); };
        Controls.Add(button);
    }

    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool SetProcessDPIAware();

    [STAThread]
    static void Main(string[] args) {
        SetProcessDPIAware();
        Application.EnableVisualStyles();
        Application.Run(new Fixture(args.Length > 0 && args[0] == "--quiet"));
    }
}
