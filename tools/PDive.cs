using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

// P-Dive.exe: starts the assistant from this folder without a console. It needs the project
// folder beside it, and it never passes API keys on.
static class Launcher {
    [STAThread]
    static int Main(string[] args) {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string own = Path.Combine(root, @"python\pythonw.exe");         // put there by the setup
        string python = File.Exists(own) ? own : Path.Combine(root, @".venv\Scripts\pythonw.exe");
        bool check = args.Length == 1 && args[0] == "--check";
        if (!File.Exists(python) || !File.Exists(Path.Combine(root, @"desktop\app.py")))
            return Fail(check, "P-Dive.exe must stay in its own folder. Run the setup again, or see README.md.");
        var start = new ProcessStartInfo(python, "-X utf8 -m core " + (check ? "app-check" : "app")) {
            WorkingDirectory = root, UseShellExecute = false };
        foreach (string name in new[] { "GEMINI", "GOOGLE", "OPENAI", "ANTHROPIC", "OPENROUTER", "GROQ", "XAI", "DEEPSEEK", "MISTRAL" })
            start.EnvironmentVariables.Remove(name + "_API_KEY");
        start.EnvironmentVariables["PYTHONUTF8"] = "1";
        using (var process = Process.Start(start)) {
            process.WaitForExit();
            return process.ExitCode == 0 ? 0 : Fail(check, "P-Dive stopped unexpectedly. Please start it again.");
        }
    }

    static int Fail(bool quiet, string message) {
        if (!quiet) MessageBox.Show(message, "P-Dive", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        return 1;
    }
}
