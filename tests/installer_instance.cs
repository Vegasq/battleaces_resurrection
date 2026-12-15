using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

class TestInstance {
    static void Duplicate(string copy, string name) {
        var info = new ProcessStartInfo(Assembly.GetExecutingAssembly().Location,
            "\"" + copy + "\" " + name) { UseShellExecute = false, CreateNoWindow = true };
        using (var child = Process.Start(info)) {
            if (!child.WaitForExit(8000) || child.ExitCode != 0)
                throw new Exception("Second process created a window or blocked");
        }
    }

    [STAThread] static int Main(string[] args) {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        string path = Path.GetFullPath(args[0]);
        var type = Assembly.LoadFile(path).GetType("Installer");
        var run = type.GetMethod("RunLauncher", BindingFlags.NonPublic | BindingFlags.Static);
        if (args.Length == 2) {
            Func<Form> reject = () => { throw new Exception("Unexpected second form"); };
            run.Invoke(null, new object[] { args[1], reject });
            return 0;
        }

        // Keep the test independent of any real launcher in the same desktop session.
        string name = @"Local\BattleAces.Tests." + Guid.NewGuid().ToString("N");
        string copy = Path.Combine(Path.GetDirectoryName(path), "Renamed Setup.exe");
        File.Copy(path, copy);
        int restored = 0;
        using (var tick = new Timer { Interval = 50 }) {
            var elapsed = Stopwatch.StartNew();
            Func<Form> create = () => {
                Duplicate(copy, name); // Before an HWND or the application's message loop exists.
                const BindingFlags access = BindingFlags.Instance | BindingFlags.NonPublic;
                var form = (Form)Activator.CreateInstance(type, access, null, new object[]{null,false}, null);
                form.Opacity = 0;
                form.ShowInTaskbar = false;
                form.WindowState = FormWindowState.Minimized;
                var address = (Control)type.GetField("address", access).GetValue(form);
                address.Text = "keep.example.test";
                tick.Tick += delegate {
                    if (elapsed.ElapsedMilliseconds > 16000) { form.Close(); return; }
                    if (form.WindowState != FormWindowState.Normal) return;
                    if (address.Text != "keep.example.test") { form.Close(); return; }
                    if (++restored == 2) { tick.Stop(); form.Close(); return; }
                    form.WindowState = FormWindowState.Minimized;
                    Duplicate(copy, name); // During normal use.
                };
                form.Shown += delegate { tick.Start(); };
                return form;
            };
            run.Invoke(null, new object[]{name, create});
        }
        if (restored != 2) throw new Exception("Did not restore the original window twice");
        bool released;
        using (var test = new System.Threading.EventWaitHandle(false,
                System.Threading.EventResetMode.AutoReset, name, out released)) {
            if (!released) throw new Exception("Launcher slot still held after close");
        }
        Console.WriteLine("PASS single launcher, startup race, minimized restore, preserved input and exit");
        return 0;
    }
}
