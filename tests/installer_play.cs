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
            File.WriteAllLines("launching.tmp", args);
            File.Move("launching.tmp", "started.txt");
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
                if (field("practiceChevron").Visible != (text == "PLAY"))
                    throw new Exception("Practice chevron visibility mismatch at step " + step);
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
            const BindingFlags staticFlags = BindingFlags.Static | BindingFlags.NonPublic;
            var inspect = type.GetMethod("InspectClient", staticFlags);
            var initialClient = inspect.Invoke(null, new object[]{game});
            Func<string,object[],object> invokeProfile = (methodName, values) => type.GetMethod(methodName, staticFlags).Invoke(null, values);
            if ((int)invokeProfile("ReadAiRating", new object[]{initialClient}) != 1000 ||
                (int)invokeProfile("ReadAiTarget", new object[]{initialClient}) != -1)
                throw new Exception("Synthetic AI profile did not use its documented defaults");
            click("practiceChevron");
            if (!field("practiceMenu").Visible || field("changes").Visible ||
                field("panelTitle").Text!="PLAY OPTIONS" || !field("practiceRating").Text.Contains("1000"))
                throw new Exception("AI rating was not shown in the practice options");
            string passFolder=(string)invokeProfile("AiDirectory",new object[]{initialClient,true});
            string passFile=Path.Combine(passFolder,"battle-pass-1.txt");
            if(field("seasonUnlock").Text!="UNLOCK ALL" || !field("seasonLevel").Text.Contains("0/20"))
                throw new Exception("Fresh Battle Pass should start in earned mode");
            // Another game may have exited since the panel was opened.
            string match=new string('a',32);
            File.WriteAllText(passFile,"5520 0 "+match+"\n");
            click("seasonUnlock");
            if(File.ReadAllText(passFile)!="5520 1 "+match+"\n" || field("seasonUnlock").Text!="USE EARNED" ||
               !field("seasonLevel").Text.Contains("1/20") || !field("seasonLevel").Text.Contains("20 / 5500 XP"))
                throw new Exception("Unlock All lost the latest progress or match ID");
            using(var lease=new FileStream(Path.Combine(passFolder,"native-settings.lock"),FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.Read)) {
                click("seasonUnlock");
                if(File.ReadAllText(passFile)!="5520 1 "+match+"\n")
                    throw new Exception("Live game profile lock ignored");
            }
            click("seasonUnlock");
            if(File.ReadAllText(passFile)!="5520 0 "+match+"\n" || field("seasonUnlock").Text!="UNLOCK ALL")
                throw new Exception("Earned-only selection changed the XP");
            File.WriteAllText(passFile,"110001 1 -\n");
            click("seasonUnlock");
            if(File.ReadAllText(passFile)!="110001 1 -\n")throw new Exception("Damaged season overwritten");
            File.WriteAllText(passFile,"5520 0 "+match+"\n");
            click("practiceChevron");
            if (field("practiceMenu").Visible || !field("changes").Visible || field("panelTitle").Text!="CHANGELOG")
                throw new Exception("Closing Play options did not restore the changelog");
            click("practiceChevron");
            ((CheckBox)field("practiceAuto")).Checked=false;
            var grounds=(CheckBox)field("practiceGrounds");
            if (!grounds.Checked || grounds.Enabled || !grounds.Text.Contains("0 / 5") ||
                !field("practiceRating").Text.Contains("Platinum"))
                throw new Exception("New player placement options or starting league are incorrect");
            ((NumericUpDown)field("practiceFixed")).Value=1375;
            click("practiceSave");
            var reloadedClient = inspect.Invoke(null, new object[]{game});
            if ((int)invokeProfile("ReadAiTarget", new object[]{reloadedClient}) != 1375)
                throw new Exception("Fixed AI target did not persist across client inspection");
            if (((int[])invokeProfile("ReadAiProfile",new object[]{reloadedClient}))[2]!=0)
                throw new Exception("Fixed practice discarded placement progress");
            ((CheckBox)field("practiceAuto")).Checked=true;
            grounds.Checked=false;
            click("practiceSave");
            if (((int[])invokeProfile("ReadAiProfile",new object[]{reloadedClient}))[2]!=5)
                throw new Exception("Placement opt-out did not persist");
            grounds.Checked=true;
            click("practiceSave");
            int[] replay=(int[])invokeProfile("ReadAiProfile",new object[]{reloadedClient});
            if (replay[0]!=1000 || replay[1]!=-1 || replay[2]!=0)
                throw new Exception("Replaying Proving Grounds must retain the rating");
            string ladderFile=Path.Combine(passFolder,"ai-ladder.txt");
            string ladderBefore=File.ReadAllText(ladderFile);
            click("seasonUnlock");
            if (field("seasonReset").Text!="RESET PASS" || !field("seasonReset").Visible ||
                field("seasonReset").Bounds.IntersectsWith(field("seasonUnlock").Bounds) ||
                !field("practiceMenu").ClientRectangle.Contains(field("seasonReset").Bounds))
                throw new Exception("Reset Pass must fit beside Unlock All");
            click("seasonReset");
            if (field("seasonUnlock").Text!="CONFIRM RESET" || field("seasonReset").Text!="CANCEL" ||
                File.ReadAllText(passFile)!="5520 1 "+match+"\n")
                throw new Exception("Reset Pass must ask for confirmation before writing");
            click("seasonReset");
            if (field("seasonUnlock").Text!="USE EARNED" || File.ReadAllText(passFile)!="5520 1 "+match+"\n")
                throw new Exception("Cancel changed season progress");
            click("seasonReset");
            click("practiceChevron");
            click("practiceChevron");
            if (field("seasonUnlock").Text!="USE EARNED")throw new Exception("Hidden panel retained confirmation");
            using(var lease=new FileStream(Path.Combine(passFolder,"native-settings.lock"),FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.Read)) {
                click("seasonReset");
                click("seasonUnlock");
                if(File.ReadAllText(passFile)!="5520 1 "+match+"\n")
                    throw new Exception("Reset ignored active game lock");
            }
            click("practiceChevron");
            click("practiceChevron");
            click("seasonReset");
            click("seasonUnlock");
            if(File.ReadAllText(passFile)!="0 0 -\n" || field("seasonUnlock").Text!="UNLOCK ALL" ||
                !field("seasonLevel").Text.Contains("0/20") || !field("seasonLevel").Text.Contains("0 / 5500 XP") ||
                field("seasonReset").Text!="RESET PASS" || File.ReadAllText(ladderFile)!=ladderBefore)
                throw new Exception("Pass reset must relock rewards and preserve MMR and Proving Grounds");
            File.WriteAllText(passFile,"5520 0 "+match+"\n");
            click("seasonReset");
            click("seasonUnlock");
            if(File.ReadAllText(passFile)!="0 0 -\n")throw new Exception("Earned-only pass reset failed");
            File.WriteAllText(passFile,"5520 0 "+match+"\n");
            invokeProfile("ResetAiRating", new object[]{reloadedClient});
            if(File.ReadAllText(passFile)!="5520 0 "+match+"\n")throw new Exception("MMR reset changed Battle Pass");
            var resetClient = inspect.Invoke(null, new object[]{game});
            if ((int)invokeProfile("ReadAiRating", new object[]{resetClient}) != 0 ||
                (int)invokeProfile("ReadAiTarget", new object[]{resetClient}) != -1 ||
                ((int[])invokeProfile("ReadAiProfile",new object[]{resetClient}))[2]!=0 ||
                File.ReadAllText(ladderFile)!="0 -1 0\n")
                throw new Exception("Rating reset must restart Proving Grounds with zero wins and Auto");

            Action<string,bool> launchPractice = (key,offline) => {
                string started = Path.Combine(game,"started.txt"), ended = Path.Combine(game,"end.txt");
                string settings = Path.Combine(game,".battleaces-resurrection","client-config.json");
                byte[] savedSettings = File.ReadAllBytes(settings);
                if (File.Exists(started)) File.Delete(started);
                if (File.Exists(ended)) File.Delete(ended);
                if (!field("practiceMenu").Visible) click("practiceChevron");
                if (!field("practiceMenu").Visible || !field("offlinePlay").Visible || !field("onlinePlay").Visible)
                    throw new Exception("Practice options menu did not expose both launch actions");
                click(key);
                Wait(() => primary.Text=="IN GAME" && File.Exists(started));
                var launched = File.ReadAllLines(started);
                bool hasOffline = Array.IndexOf(launched,"--offline") >= 0;
                if (hasOffline != offline || Array.IndexOf(launched,"--config") < 0)
                    throw new Exception("Wrong package client arguments for "+key+": "+String.Join(" ",launched));
                if (Convert.ToBase64String(savedSettings)!=Convert.ToBase64String(File.ReadAllBytes(settings)))
                    throw new Exception("Play action changed saved client settings");
                File.WriteAllText(ended,"quit");
                expect("PLAY");
            };
            launchPractice("offlinePlay",true);
            launchPractice("onlinePlay",false);
            File.Delete(Path.Combine(game,"end.txt"));
            if (File.Exists(Path.Combine(game,"started.txt"))) File.Delete(Path.Combine(game,"started.txt"));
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
