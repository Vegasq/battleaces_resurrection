using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

class PlayChecks {
    static void Wait(Func<bool> ready) {
        var timer = Stopwatch.StartNew();
        while (!ready()) {
            if (timer.ElapsedMilliseconds > 8000) throw new Exception("Timed out waiting for setup");
            Application.DoEvents();
            Thread.Sleep(10);
        }
    }
    [STAThread] static int Main(string[] args) {
        // The fixture also stands in for the installed client. Never run a game.
        if (args.Length > 0 && args[0] == "-I") {
            File.AppendAllLines("started.txt", args);
            for(int i=0;i<300 && !File.Exists("end.txt");i++) Thread.Sleep(20);
            return 0;
        }
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        // This harness pumps DoEvents instead of running Application.Run.
        SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
        Control.CheckForIllegalCrossThreadCalls = true;
        var type = Assembly.LoadFile(Path.GetFullPath(args[0])).GetType("Installer");
        const BindingFlags flags = BindingFlags.Instance | BindingFlags.NonPublic;
        string game = Path.GetFullPath(args[1]);
        using (var form = (Form)Activator.CreateInstance(type,flags,null,new object[]{null,false},null)) {
            Func<string,Control> field = key => (Control)type.GetField(key,flags).GetValue(form);
            Action<string> click = key => ((Button)field(key)).PerformClick();
            form.Opacity = 0; form.ShowInTaskbar = false; form.Show(); Application.DoEvents();
            var primary = field("install");
            int step = 0;
            Action<string> expect = text => {
                ++step;
                Wait(() => primary.Enabled);
                if (primary.Text != text || field("reinstall").Visible != (text == "PLAY"))
                    throw new Exception("Step "+step+" expected "+text+", got "+primary.Text+" and "+field("status").Text);
            };
            expect("INSTALL / UPDATE");
            field("game").Text = game;
            expect("PLAY");
            string host = field("address").Text, name = field("playerName").Text;
            field("address").Text = "edited.invalid"; expect("INSTALL / UPDATE");
            field("address").Text = host; expect("PLAY");
            field("playerName").Text = name+"a"; expect("INSTALL / UPDATE");
            field("playerName").Text = name; expect("PLAY");
            click("serverTab"); expect("INSTALL SERVER");
            click("clientTab"); expect("PLAY");
            if (args.Length == 3 && args[2] == "check-only") {
                form.Close();
                Console.WriteLine("Verified Play on installed client without launching");
                return 0;
            }
            // Only the private fixture can exercise mutation and the launch path.
            if (args.Length != 2 || !File.Exists(Path.Combine(game,"play-test.fixture"))) return 2;
            foreach (string file in new [] {"BattleAcesOffline.dll","GameAssembly.dll","Start Battle Aces.cmd"}) {
                string path = Path.Combine(game,file);
                var bytes = File.ReadAllBytes(path);
                field("game").Text = "";
                File.WriteAllText(path,"different");
                field("game").Text = game; expect("INSTALL / UPDATE");
                File.WriteAllBytes(path,bytes);
                field("game").Text = ""; field("game").Text = game; expect("PLAY");
            }
            field("game").Text = ""; field("game").Text = game;
            field("game").Text = game+"-missing"; expect("INSTALL / UPDATE");
            field("game").Text = game; expect("PLAY");
            File.Delete(Path.Combine(game,"BattleAcesOffline.dll"));
            click("install"); expect("INSTALL / UPDATE");
            if (File.Exists(Path.Combine(game,"started.txt"))) return 3;
            File.WriteAllText(Path.Combine(game,"BattleAcesOffline.dll"),"fixture");
            field("game").Text = ""; field("game").Text = game; expect("PLAY");
            click("install");
            Wait(() => primary.Text=="IN GAME" && File.Exists(Path.Combine(game,"started.txt")));
            if (primary.Enabled || !form.Visible || field("uninstall").Enabled) return 4;
            File.WriteAllText(Path.Combine(game,"end.txt"),"quit");
            expect("PLAY");
            if (!form.Visible || !field("uninstall").Enabled) return 5;
            form.Close();
        }
        return 0;
    }
}
