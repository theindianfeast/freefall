using System;
using System.IO;
using System.Diagnostics;
using System.Windows.Forms;
internal static class Launcher
{
    [STAThread]
    public static int Main(string[] args)
    {
        try {
            string home = AppDomain.CurrentDomain.BaseDirectory;
            string py = Path.Combine(home, "runtime", "pythonw.exe");
            string script = Path.Combine(home, "app", "launch_gui.py");
            if (!File.Exists(py) || !File.Exists(script))
                throw new FileNotFoundException("The packaged runtime is missing. Reinstall Wallpaper Scout.");
            bool smoke = Array.IndexOf(args, "--smoke-test") >= 0;
            var start = new ProcessStartInfo(py, "-E -s \"" + script + "\"" + (smoke ? " --smoke-test" : ""));
            start.WorkingDirectory = Path.Combine(home, "app");
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            start.EnvironmentVariables["HF_HUB_DISABLE_TELEMETRY"] = "1";
            using (Process child = Process.Start(start)) {
                if (smoke) { child.WaitForExit(); return child.ExitCode; }
            }
            return 0;
        } catch (Exception ex) {
            MessageBox.Show(ex.Message, "Wallpaper Scout", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
