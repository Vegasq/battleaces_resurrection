using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

class PlayChecks {
    [DllImport("user32.dll")]
    static extern IntPtr SendMessage(IntPtr window,int message,IntPtr wParam,IntPtr lParam);
    [DllImport("user32.dll")]
    static extern int GetWindowLong(IntPtr window,int index);
    [DllImport("user32.dll")]
    static extern IntPtr GetWindowDC(IntPtr window);
    [DllImport("user32.dll")]
    static extern int ReleaseDC(IntPtr window,IntPtr dc);
    [DllImport("gdi32.dll")]
    static extern int GetPixel(IntPtr dc,int x,int y);

    static void CheckEdge(Form form) {
        // The stock frame can cover the artwork without changing ClientRectangle.
        // Sample the actual window surface, including non-client painting.
        var dc=GetWindowDC(form.Handle);
        try {
            int color=GetPixel(dc,3,form.Height-30);
            if((color&0xff)>100)throw new Exception("Native frame over launcher footer: "+color.ToString("X"));
        } finally { ReleaseDC(form.Handle,dc); }
    }
    static void WheelDown(Control control) {
        SendMessage(control.Handle,0x020A,(IntPtr)(-120 << 16),IntPtr.Zero);
        Application.DoEvents();
    }

    static void CheckOptionBackground(Control box) {
        // Windows can reuse a buffer containing a different control's last
        // frame. Start with visible ink across the entire checkbox row.
        using(var bitmap=new System.Drawing.Bitmap(box.Width,box.Height)) {
            using(var g=System.Drawing.Graphics.FromImage(bitmap)) {
                g.Clear(System.Drawing.Color.Magenta);
                var dc=g.GetHdc();
                try { SendMessage(box.Handle,0x0318,dc,(IntPtr)0x0c); } // WM_PRINTCLIENT, client + erase
                finally { g.ReleaseHdc(dc); }
            }
            for(int y=0;y<bitmap.Height;y++)
                for(int x=0;x<bitmap.Width;x++)
                    if(bitmap.GetPixel(x,y).ToArgb()==System.Drawing.Color.Magenta.ToArgb())
                        throw new Exception("Stale pixels behind "+box.Text);
        }
    }
    static void CheckPlaying(Form form, Func<string,Control> field, bool progression) {
        var bounds=form.Bounds;
        // The game takes focus while the custom frame is still visible.
        if(SendMessage(form.Handle,0x86,IntPtr.Zero,IntPtr.Zero)==IntPtr.Zero)
            throw new Exception("Launcher prevented deactivation");
        SendMessage(form.Handle,0x85,(IntPtr)1,IntPtr.Zero);
        CheckEdge(form);
        if(form.RectangleToScreen(form.ClientRectangle)!=bounds || form.Bounds!=bounds)
            throw new Exception("Losing focus added a native frame");
        SendMessage(form.Handle,0x86,(IntPtr)1,IntPtr.Zero);
        CheckEdge(form);
        foreach(string name in new[]{"profileView","practiceAuto","practiceFixed","practiceGrounds","aiPresets","beginnerAi",
                                     "developerMenu","fundUnits","seasonUnlock","seasonReset","practiceReset","browse"})
            if(field(name).Enabled)throw new Exception(name+" still editable while playing");
        if(!progression)foreach(string key in new[]{"profileView","practiceAuto","practiceGrounds","developerMenu"})
            CheckOptionBackground(field(key));
        var names=progression?new[]{"seasonLevel"}:new[]{"profileView","practiceAuto","practiceRating","practiceHelp"};
        foreach(string name in names) {
            var control=field(name);
            if(!control.Visible)throw new Exception("Hidden setting: "+name);
            using(var pixels=new System.Drawing.Bitmap(control.Width,control.Height)) {
                control.DrawToBitmap(pixels,control.ClientRectangle);
                int light=0;
                // Skip the checkbox glyph. ForeColor alone misses disabled Windows text.
                for(int y=0;y<pixels.Height;y++)
                    for(int x=control is CheckBox?32:0;x<pixels.Width;x++)
                        if(pixels.GetPixel(x,y).G>120)light++;
                if(light<20)throw new Exception("Unreadable text while playing: "+name);
            }
        }
        foreach(string name in new[]{"playerName","address","game"})
            if(!field(name).Enabled || !((TextBox)field(name)).ReadOnly)
                throw new Exception(name+" must stay readable and read-only during play");
    }

    static void CheckFrame(Form form, Func<string,Control> field, Action<string> click) {
        const int WS_CAPTION=0xc00000, WS_THICKFRAME=0x40000;
        int style=GetWindowLong(form.Handle,-16);
        if((style&(WS_CAPTION|WS_THICKFRAME))!=WS_THICKFRAME)
            throw new Exception("Expected a resizable launcher without a title bar, style "+style.ToString("X"));
        if (form.FormBorderStyle!=FormBorderStyle.None || !form.Text.Contains("Launcher") ||
            form.RectangleToScreen(form.ClientRectangle)!=form.Bounds)
            throw new Exception("The launcher must fill the whole window without system chrome");
        var original=form.Bounds;
        Action<int,int,int> hit=(x,y,expected)=>{
            var p=form.PointToScreen(new System.Drawing.Point(x,y));
            var result=SendMessage(form.Handle,0x84,IntPtr.Zero,(IntPtr)((p.X&0xffff)|(p.Y<<16)));
            if(result!=(IntPtr)expected)throw new Exception("Hit test at "+x+","+y+" expected "+expected+", got "+result);
        };
        int w=form.Width, h=form.Height;
        hit(1,h/2,10); hit(w-1,h/2,11); hit(w/2,1,12); hit(1,1,13); hit(w-1,1,14);
        hit(w/2,h-1,15); hit(1,h-1,16); hit(w-1,h-1,17);
        hit(w/2,48,2); hit(w/2,h/2,1);
        int right=w;
        foreach(string name in new[]{"Close","Maximize","Minimize"}) {
            var button=field(name.ToLowerInvariant()+"Window");
            if(!button.Visible || !button.Enabled || button.AccessibleName!=name ||
               !form.ClientRectangle.Contains(button.Bounds) || button.Right>=right)
                throw new Exception("Invalid window button "+name);
            right=button.Left;
            hit(button.Left+button.Width/2,button.Top+button.Height/2,1);
        }
        var work=Screen.FromControl(form).WorkingArea;
        click("maximizeWindow"); Application.DoEvents();
        if(form.WindowState!=FormWindowState.Maximized || form.Bounds!=work ||
           field("maximizeWindow").AccessibleName!="Restore")
            throw new Exception("Maximize failed "+form.Bounds+" vs "+work+" "+field("maximizeWindow").AccessibleName);
        hit(1,1,2);
        SendMessage(form.Handle,0xA3,(IntPtr)2,IntPtr.Zero);
        Application.DoEvents();
        if(form.WindowState!=FormWindowState.Normal || form.Bounds!=original ||
           field("maximizeWindow").AccessibleName!="Maximize")
            throw new Exception("Banner double-click did not restore "+original+" vs "+form.Bounds);
        SendMessage(form.Handle,0xA3,(IntPtr)2,IntPtr.Zero);
        Application.DoEvents();
        if(form.WindowState!=FormWindowState.Maximized)throw new Exception("Banner double-click did not maximize");
        click("maximizeWindow"); Application.DoEvents();
        if(form.WindowState!=FormWindowState.Normal || form.Bounds!=original)
            throw new Exception("Restore button failed to recover the original bounds");
        click("minimizeWindow"); Application.DoEvents();
        if(form.WindowState!=FormWindowState.Minimized) throw new Exception("Minimize failed");
        form.WindowState=FormWindowState.Normal; Application.DoEvents();
        if(form.Bounds!=original)throw new Exception("Minimize and restore changed the window bounds to "+form.Bounds);
        if((GetWindowLong(form.Handle,-16)&WS_THICKFRAME)==0)throw new Exception("Restore lost window resizing");
    }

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
                if (primary.Text != text)
                    throw new Exception("Step "+step+" expected "+text+", got "+primary.Text+" and "+field("status").Text);
                if (field("offlinePlay").Visible != (text == "PLAY" || text == "SAVE CHANGES"))
                    throw new Exception("Offline launch visibility mismatch at step " + step);
            };
            expect("INSTALL");
            if(field("settingsTab").Visible || !field("game").Visible || !field("changes").Visible)
                throw new Exception("First run must show setup and release notes");
            field("game").Text = game;
            expect("PLAY");
            if (field("practiceMenu").Visible || !field("playTab").Visible || field("game").Visible ||
                !field("serverList").Visible || !field("leagueName").Visible || !field("passTier").Visible ||
                field("uninstall").Visible || field("reinstall").Visible || field("reset").Visible ||
                field("changes").Visible || !field("address").Visible || !field("connection").Visible)
                throw new Exception("Installed clients must open Play with the connection controls");
            click("installationTab");
            if (!field("game").Visible || !field("uninstall").Visible || !field("reinstall").Visible ||
                !field("reset").Visible || field("practiceMenu").Visible || field("address").Visible)
                throw new Exception("Installation and recovery controls not reachable");
            click("changelogTab");
            if(!field("changes").Visible || field("address").Visible || field("playerName").Visible)
                throw new Exception("Changelog overlaps connection settings");
            click("settingsTab");
            CheckFrame(form,field,click);
            var originalSize=form.ClientSize;
            var originalBounds=field("practiceMenu").Bounds;
            var originalPlay=primary.Bounds;
            form.ClientSize=new System.Drawing.Size(1440,940);
            Application.DoEvents();
            if(field("practiceMenu").Width<=originalBounds.Width || field("practiceMenu").Height<=originalBounds.Height ||
               primary.Top<=originalPlay.Top || field("offlinePlay").Right>=primary.Left ||
               !form.ClientRectangle.Contains(primary.Bounds))throw new Exception("Play area did not expand");
            click("progressionTab");click("installationTab");click("settingsTab");
            form.ClientSize=new System.Drawing.Size(850,562);
            Application.DoEvents();
            CheckFrame(form,field,click);
            if(!form.ClientRectangle.Contains(field("check").Bounds) ||
               field("address").Right>=field("check").Left || primary.Top<=field("practiceMenu").Bottom)
                throw new Exception("Compact controls overlap");
            form.ClientSize=originalSize;
            Application.DoEvents();
            if(field("practiceMenu").Bounds!=originalBounds || primary.Bounds!=originalPlay)
                throw new Exception("Bounds drifted after resize and tab switching");
            click("playTab");
            string host = field("address").Text, name = field("playerName").Text;
            field("address").Text = "edited.invalid"; expect("SAVE CHANGES");
            field("address").Text = host; expect("PLAY");
            field("playerName").Text = name+"a"; expect("SAVE CHANGES");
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
            if (field("leagueName").Text!="PLATINUM" || field("leagueRating").Text!="1000 MMR" ||
                field("passTier").Text!="Tier 0 / 20")
                throw new Exception("Missing default league, MMR or earned Warpath tier");
            var menu=(ContextMenuStrip)field("serverMenu");
            click("serverList");
            if(!menu.Visible || !menu.Items[0].Text.Contains("be.sendsignal.cc") || menu.Items[1].Text!=host)
                throw new Exception("Community and last server missing");
            menu.Items[0].PerformClick();menu.Close();
            expect("SAVE CHANGES");
            var config=Path.Combine(game,".battleaces-resurrection","client-config.json");
            string prior=File.ReadAllText(config);
            field("playerName").Text="Second Player";
            using(var lease=new FileStream(Path.Combine(game,".battleaces-resurrection","profiles","offline_test","native-settings.lock"),
                                          FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.Read)) {
                click("install");expect("SAVE CHANGES");
                if(File.ReadAllText(config)!=prior)throw new Exception("Save Changes ignored the profile lock");
            }
            click("install");expect("PLAY");
            if(!File.ReadAllText(config).Contains("community") || !File.ReadAllText(config).Contains("Second Player") || !File.ReadAllText(config).Contains("be.sendsignal.cc"))
                throw new Exception("Save Changes did not update the installed config");
            click("serverList");
            if(menu.Items.Count!=3 || menu.Items[1].Text!=host)throw new Exception("Lost previous address");
            menu.Items[1].PerformClick();menu.Close();
            field("playerName").Text=name;
            click("install");expect("PLAY");
            if(field("address").Text!=host)throw new Exception("Did not restore the saved port");
            // Supply probe results directly. The fixture never contacts a server.
            var probeType=type.Assembly.GetType("ServerCheck");
            Action<string> report=state=>{
                var result=Activator.CreateInstance(probeType,flags,null,new object[]{state,"",-1},null);
                type.GetMethod("ShowResult",flags).Invoke(form,new[]{result});
            };
            var different=Activator.CreateInstance(probeType,flags,null,new object[]{"Online","0.5.0",83},null);
            Action<int,int,string> counts=(players,matches,expected)=>{
                var result=Activator.CreateInstance(probeType,flags,null,new object[]{"Online","0.5.0",83,players,matches},null);
                type.GetMethod("ShowResult",flags).Invoke(form,new[]{result});
                if (!field("activity").Visible || field("activity").Text!=expected ||
                    !field("remoteVersion").Text.Contains("Client 1.2-test") || !field("latency").Text.Contains("83 ms"))
                    throw new Exception("Activity row: "+field("activity").Text+" expected "+expected);
            };
            counts(1,0,"1 player");
            counts(12,3,"12 players   \u00b7   3 active matches");
            counts(0,1,"1 active match");
            counts(0,0,"");
            counts(2,0,"2 players");
            type.GetMethod("ShowResult",flags).Invoke(form,new[]{different});
            if(field("activity").Text!="")throw new Exception("Stale counts after a legacy response");
            if(!field("remoteVersion").Text.Contains("Client 1.2-test") || !field("remoteVersion").Text.Contains("Server 0.5.0") ||
               primary.Enabled || !field("offlinePlay").Visible || !field("offlinePlay").Enabled ||
               field("connection").Text!="Mismatch" || !field("status").Text.Contains("same version"))
                throw new Exception("Version mismatch must block online Play and keep Play Offline available");
            report("Checking...");
            if(primary.Enabled)throw new Exception("Pending probe cleared a version mismatch");
            var same=Activator.CreateInstance(probeType,flags,null,new object[]{"Online","1.2-test",83},null);
            type.GetMethod("ShowResult",flags).Invoke(form,new[]{same});
            if(!primary.Enabled || field("connection").Text!="Online" || field("status").Text.Contains("same version"))
                throw new Exception("Matching version did not restore online Play");
            report("Unreachable");
            if(primary.Enabled || primary.Text!="PLAY" || !field("offlinePlay").Enabled ||
               !field("settingsTab").Enabled || !field("profileView").Enabled ||
               !field("status").Text.Contains("Play Offline"))
                throw new Exception("A failed check should block only online Play");
            click("install");
            if(primary.Text!="PLAY" || File.Exists(Path.Combine(game,"started.txt")))
                throw new Exception("An unreachable server started a client");
            click("installationTab");
            if(!field("reinstall").Visible || !field("reset").Enabled || !field("uninstall").Enabled)
                throw new Exception("An offline server blocked installation controls");
            click("playTab");
            field("address").Text="play.invalid:47626";expect("SAVE CHANGES");
            field("address").Text=host;
            report("Checking...");
            if(primary.Enabled)throw new Exception("Retrying a failed endpoint enabled Play too early");
            report("Reachable");expect("PLAY");
            report("Unavailable");
            if(primary.Enabled)throw new Exception("Missing server response did not disable Play");
            report("Online");expect("PLAY");
            // Model a failure between the click and completion of client verification.
            var probes=type.GetField("probesEnabled",flags);
            var retry=(System.Windows.Forms.Timer)type.GetField("probeDelay",flags).GetValue(form);
            probes.SetValue(form,true);
            click("install");
            report("Unreachable");
            Wait(()=>primary.Text=="PLAY");
            if(primary.Enabled || !field("offlinePlay").Enabled || File.Exists(Path.Combine(game,"started.txt")))
                throw new Exception("A failed check during verification launched the game");
            if(!retry.Enabled || retry.Interval!=15000)throw new Exception("No automatic retry after a failed check");
            click("check");
            if(primary.Enabled || !retry.Enabled || retry.Interval!=1 || field("connection").Text!="Checking...")
                throw new Exception("Check must retry immediately without enabling Play");
            retry.Stop();
            probes.SetValue(form,false);
            report("Online");expect("PLAY");
            click("settingsTab");
            const BindingFlags staticFlags = BindingFlags.Static | BindingFlags.NonPublic;
            var inspect = type.GetMethod("InspectClient", staticFlags);
            var initialClient = inspect.Invoke(null, new object[]{game});
            Func<string,object[],object> invokeProfile = (methodName, values) => type.GetMethod(methodName, staticFlags).Invoke(null, values);
            if ((int)invokeProfile("ReadAiRating", new object[]{initialClient}) != 1000 ||
                (int)invokeProfile("ReadAiTarget", new object[]{initialClient}) != -1)
                throw new Exception("Synthetic AI profile did not use its documented defaults");
            if (!field("practiceMenu").Visible || field("changes").Visible ||
                !field("practiceRating").Text.Contains("1000"))
                throw new Exception("AI rating was not shown in the practice options");
            string passFolder=(string)invokeProfile("AiDirectory",new object[]{initialClient,true});
            string passFile=Path.Combine(passFolder,"battle-pass-1.txt");
            string preference=Path.Combine(passFolder,"profile-view.txt");
            var profile=(CheckBox)field("profileView");
            var developer=(CheckBox)field("developerMenu");
            string developerFile=Path.Combine(passFolder,"developer-menu.txt");
            if(developer.Checked || !developer.Enabled || File.Exists(developerFile) ||
                !developer.AccessibleDescription.Contains("FPS"))
                throw new Exception("Developer menu must require opt-in and explain its controls");
            developer.Checked=true;
            if(File.ReadAllText(developerFile)!="1\n" || File.Exists(preference))
                throw new Exception("Developer tools must save independently of profile access");
            if(profile.Checked || !profile.Enabled || File.Exists(preference) ||
                !profile.AccessibleDescription.Contains("Match History"))
                throw new Exception("Profile must require explicit opt-in and explain history access");
            profile.Checked=true;
            if(File.ReadAllText(preference)!="1\n" || File.Exists(passFile) ||
                File.Exists(Path.Combine(passFolder,"ai-ladder.txt")))
                throw new Exception("Enabling the profile must save only the preference");
            click("editorTab");click("clientTab");expect("PLAY");
            if(!profile.Checked)throw new Exception("Profile setting lost on reload");
            if(!developer.Checked)throw new Exception("Developer menu setting lost on reload");
            using(var lease=new FileStream(Path.Combine(passFolder,"native-settings.lock"),FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.Read)) {
                profile.Checked=false;
                if(!profile.Checked || File.ReadAllText(preference)!="1\n")
                    throw new Exception("Profile change ignored the game lock");
                developer.Checked=false;
                if(!developer.Checked || File.ReadAllText(developerFile)!="1\n")
                    throw new Exception("Developer menu change ignored the game lock");
            }
            developer.Checked=false;
            if(File.ReadAllText(developerFile)!="0\n")throw new Exception("Developer menu did not turn off");
            profile.Checked=false;
            if(File.ReadAllText(preference)!="0\n")throw new Exception("Profile did not turn back off");
            File.WriteAllText(preference,"broken");
            click("serverTab");click("clientTab");expect("PLAY");
            if(profile.Checked || profile.Enabled || File.ReadAllText(preference)!="broken")
                throw new Exception("Malformed preference must stay disabled and untouched");
            File.Delete(preference);
            click("serverTab");click("clientTab");expect("PLAY");
            if(!profile.Enabled || profile.Checked)throw new Exception("Missing profile preference");
            Action<string,string> scroll=(key,last)=>{
                var panel=(Panel)field(key);
                Application.DoEvents();
                if(!panel.Visible || !panel.AutoScroll || !panel.VerticalScroll.Visible || panel.HorizontalScroll.Visible)
                    throw new Exception("Missing vertical scrolling on "+key);
                var tab=field(key=="practiceMenu"?"settingsTab":"progressionTab");
                tab.Focus();
                panel.AutoScrollPosition=System.Drawing.Point.Empty;
                WheelDown(panel);
                if(panel.AutoScrollPosition.Y>=0)throw new Exception("Wheel did not scroll "+key);
                panel.AutoScrollPosition=System.Drawing.Point.Empty;
                var page=Message.Create(tab.Handle,0x0100,(IntPtr)Keys.PageDown,IntPtr.Zero);
                if(!tab.PreProcessMessage(ref page))throw new Exception("Page Down not handled on "+key);
                Application.DoEvents();
                if(!panel.ClientRectangle.Contains(field(last).Bounds) || panel.AutoScrollPosition.Y>=0)
                    throw new Exception("Cannot reach "+last);
                page=Message.Create(tab.Handle,0x0100,(IntPtr)Keys.PageUp,IntPtr.Zero);
                if(!tab.PreProcessMessage(ref page) || panel.AutoScrollPosition.Y!=0)
                    throw new Exception("Page Up did not return to the top on "+key);
            };
            click("settingsTab");scroll("practiceMenu","practiceSave");
            click("progressionTab");scroll("progressMenu","practiceReset");
            string wallet=Path.Combine(passFolder,"contracts-1.txt");
            if(!field("progressMenu").ClientRectangle.Contains(field("fundUnits").Bounds))
                throw new Exception("War Credits button must be visible without scrolling");
            click("fundUnits");
            if(!File.ReadAllText(wallet).StartsWith("WC1 22900 0 "))throw new Exception("Fresh wallet not funded");
            string tail=" 1 20807 1000 0 0 0 544 3 0 0 "+new string('b',32)+"\n";
            File.WriteAllText(wallet,"WC1 300"+tail);
            using(var lease=new FileStream(Path.Combine(passFolder,"native-settings.lock"),FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.Read)) {
                click("fundUnits");
                if(File.ReadAllText(wallet)!="WC1 300"+tail)throw new Exception("Funded a locked profile");
            }
            click("fundUnits");click("fundUnits");
            if(File.ReadAllText(wallet)!="WC1 22500"+tail)throw new Exception("Top-up changed progress or double paid");
            foreach(string original in new[]{"WC1 30000"+tail,"bad record","WC1 50 1099511627775 20807 0 0 0 0 0 0 0 0 -\n"}) {
                File.WriteAllText(wallet,original);click("fundUnits");
                if(File.ReadAllText(wallet)!=original)throw new Exception("Replaced an ineligible wallet");
            }
            File.Delete(wallet);
            if(field("seasonUnlock").Text!="UNLOCK ALL" || !field("seasonLevel").Text.Contains("0/20"))
                throw new Exception("Fresh Battle Pass should start in earned mode");
            // Another game may have exited since the panel was opened.
            string match=new string('a',32);
            File.WriteAllText(passFile,"5520 0 "+match+"\n");
            click("seasonUnlock");
            if(File.ReadAllText(passFile)!="5520 1 "+match+"\n" || field("seasonUnlock").Text!="USE EARNED" ||
               field("passTier").Text!="Tier 1 / 20" || field("passProgress").Text!="20 / 5,500 XP" ||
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
            File.WriteAllText(passFile,"110000 1 -\n");
            click("playTab");click("progressionTab");
            if(field("passProgress").Text!="Complete" || field("xpFill").Width!=field("xpTrack").Width)
                throw new Exception("Final Warpath tier does not show a full bar");
            File.WriteAllText(passFile,"110001 1 -\n");
            click("playTab");click("progressionTab");
            if(field("passTier").Text!="Unavailable" || field("xpFill").Width!=0)
                throw new Exception("Invalid Warpath must clear the previous progress display");
            click("seasonUnlock");
            if(File.ReadAllText(passFile)!="110001 1 -\n")throw new Exception("Damaged season overwritten");
            File.WriteAllText(passFile,"5520 0 "+match+"\n");
            click("settingsTab");
            ((CheckBox)field("practiceAuto")).Checked=false;
            click("install");
            if(!field("practiceSave").Enabled || !field("install").Enabled ||
               File.Exists(Path.Combine(game,"started.txt")))throw new Exception("Unsaved AI settings dropped");
            click("discardAi");
            if (!((CheckBox)field("practiceAuto")).Checked)throw new Exception("Discard did not restore automatic AI");
            ((CheckBox)field("practiceAuto")).Checked=false;
            var grounds=(CheckBox)field("practiceGrounds");
            if (!grounds.Checked || grounds.Enabled || !grounds.Text.Contains("0 / 5") ||
                !field("practiceRating").Text.Contains("Platinum"))
                throw new Exception("New player placement options or starting league are incorrect");
            CheckOptionBackground(grounds);
            var number=(NumericUpDown)field("practiceFixed");
            var presets=(ComboBox)field("aiPresets");
            var commitPreset=typeof(ComboBox).GetMethod("OnSelectionChangeCommitted",BindingFlags.NonPublic|BindingFlags.Instance);
            int[] targets={5,100,200,300,400,500,600,700,800,900,1000,2000};
            if(presets.Items.Count!=targets.Length)throw new Exception("Missing bot strength preset");
            for(int preset=0;preset<targets.Length;++preset){
                presets.SelectedIndex=preset;
                commitPreset.Invoke(presets,new object[]{EventArgs.Empty});
                if(number.Value!=targets[preset])throw new Exception("Incorrect AI preset target");
            }
            click("beginnerAi");
            if(number.Value!=5 || presets.SelectedIndex!=0)throw new Exception("Beginner did not select 5");
            number.Value=1375;
            if(presets.SelectedIndex!=-1)throw new Exception("Custom AI target mislabeled as a preset");
            ((Panel)field("practiceMenu")).AutoScrollPosition=System.Drawing.Point.Empty;
            WheelDown(number);
            if(number.Value!=1375 || ((Panel)field("practiceMenu")).AutoScrollPosition.Y>=0)
                throw new Exception("Scrolling over a number must scroll the options and leave it unchanged");
            click("practiceSave");
            var reloadedClient = inspect.Invoke(null, new object[]{game});
            if ((int)invokeProfile("ReadAiTarget", new object[]{reloadedClient}) != 1375)
                throw new Exception("Fixed AI target did not persist across client inspection");
            if (((int[])invokeProfile("ReadAiProfile",new object[]{reloadedClient}))[2]!=0)
                throw new Exception("Fixed practice discarded placement progress");
            string mmrFile=Path.Combine(passFolder,"ai-ladder.txt");
            string originalMmr=File.ReadAllText(mmrFile);
            var mmrBox=field("playerMmr");
            if(mmrBox.Text!="1000" || !field("mmrProfile").Text.EndsWith(Path.GetFileName(passFolder)))
                throw new Exception("Missing active profile or rating");
            foreach(string invalid in new[]{"","-1","2001","5.5","abc","1,000","999999999999"}) {
                mmrBox.Text=invalid;
                if(field("saveMmr").Enabled || !field("mmrHint").Text.Contains("whole number"))
                    throw new Exception("Invalid player MMR allowed: "+invalid);
                click("discardMmr");
                if(mmrBox.Text!="1000" || File.ReadAllText(mmrFile)!=originalMmr)
                    throw new Exception("Discard changed the rating");
            }
            mmrBox.Text="5";
            if(field("practiceAuto").Enabled)throw new Exception("Pending rating needs an explicit decision");
            using(var lease=File.Open(Path.Combine(passFolder,"native-settings.lock"),FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.None))
                click("saveMmr");
            if(File.ReadAllText(mmrFile)!=originalMmr || mmrBox.Text!="5")
                throw new Exception("Locked rating save must preserve the edit and the disk record");
            File.WriteAllText(mmrFile,"1000 135 3\n");
            foreach(int requested in new[]{5,0,137,2000,1000}) {
                mmrBox.Text=requested.ToString();
                click("saveMmr");
                if(File.ReadAllText(mmrFile)!=requested+" 135 3\n" ||
                   field("leagueRating").Text!=requested+" MMR" || number.Value!=135 ||
                   (requested==0 && field("leagueName").Text=="PLATINUM"))
                    throw new Exception("Player MMR did not preserve current settings or update league");
            }
            File.WriteAllText(mmrFile,originalMmr);
            mmrBox.Text="101";
            click("discardMmr");
            ((CheckBox)field("practiceAuto")).Checked=true;
            grounds.Checked=false;
            click("practiceSave");
            if (((int[])invokeProfile("ReadAiProfile",new object[]{reloadedClient}))[2]!=5)
                throw new Exception("Placement opt-out did not persist");
            var teammate=inspect.Invoke(null,new object[]{game});
            teammate.GetType().GetField("Profile",flags).SetValue(teammate,"second_player");
            invokeProfile("SetPlayerRating",new object[]{teammate,1000});
            string walletBeforeMmr="WC1 300"+tail;
            File.WriteAllText(wallet,walletBeforeMmr);
            string passBeforeMmr=File.ReadAllText(passFile);
            foreach(int requested in new[]{100,1000}) {
                mmrBox.Text=requested.ToString();
                click("saveMmr");
                if(File.ReadAllText(mmrFile)!=requested+" -1\n" || number.Value!=requested)
                    throw new Exception("Rating edit changed Auto or restarted Proving Grounds");
                var fresh=inspect.Invoke(null,new object[]{game});
                if((int)invokeProfile("ReadAiRating",new object[]{fresh})!=requested ||
                   (int)invokeProfile("ReadAiRating",new object[]{teammate})!=1000 ||
                   File.ReadAllText(wallet)!=walletBeforeMmr || File.ReadAllText(passFile)!=passBeforeMmr)
                    throw new Exception("Rating edit crossed profiles or changed progression");
            }
            grounds.Checked=true;
            click("practiceSave");
            int[] replay=(int[])invokeProfile("ReadAiProfile",new object[]{reloadedClient});
            if (replay[0]!=1000 || replay[1]!=-1 || replay[2]!=0)
                throw new Exception("Replaying Proving Grounds must retain the rating");
            string ladderFile=Path.Combine(passFolder,"ai-ladder.txt");
            string ladderBefore=File.ReadAllText(ladderFile);
            click("progressionTab");
            click("seasonUnlock");
            if (field("seasonReset").Text!="RESET PASS" || !field("seasonReset").Visible ||
                field("seasonReset").Bounds.IntersectsWith(field("seasonUnlock").Bounds) ||
                !field("progressMenu").ClientRectangle.Contains(field("seasonReset").Bounds))
                throw new Exception("Reset Pass must fit beside Unlock All");
            click("seasonReset");
            if (field("seasonUnlock").Text!="CONFIRM RESET" || field("seasonReset").Text!="CANCEL" ||
                File.ReadAllText(passFile)!="5520 1 "+match+"\n")
                throw new Exception("Reset Pass must ask for confirmation before writing");
            click("seasonReset");
            if (field("seasonUnlock").Text!="USE EARNED" || File.ReadAllText(passFile)!="5520 1 "+match+"\n")
                throw new Exception("Cancel changed season progress");
            click("seasonReset");
            click("settingsTab");
            click("progressionTab");
            if (field("seasonUnlock").Text!="USE EARNED")throw new Exception("Hidden panel retained confirmation");
            using(var lease=new FileStream(Path.Combine(passFolder,"native-settings.lock"),FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.Read)) {
                click("seasonReset");
                click("seasonUnlock");
                if(File.ReadAllText(passFile)!="5520 1 "+match+"\n")
                    throw new Exception("Reset ignored active game lock");
            }
            click("settingsTab");
            click("progressionTab");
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

            Action<string,bool,bool> launchPractice = (key,offline,progression) => {
                string started = Path.Combine(game,"started.txt"), ended = Path.Combine(game,"end.txt");
                string settings = Path.Combine(game,".battleaces-resurrection","client-config.json");
                bool pending=primary.Text=="SAVE CHANGES";
                byte[] savedSettings = File.ReadAllBytes(settings);
                if (File.Exists(started)) File.Delete(started);
                if (File.Exists(ended)) File.Delete(ended);
                if (!field("offlinePlay").Visible || !field("install").Visible ||
                    field("install").Bounds.IntersectsWith(field("offlinePlay").Bounds))
                    throw new Exception("Both launch actions should be accessible without a menu");
                click(progression?"progressionTab":"settingsTab");
                click(key);
                Wait(() => primary.Text=="IN GAME" && File.Exists(started));
                try {
                    CheckPlaying(form,field,progression);
                    if(offline && !progression) {
                        report("Online");
                        if(primary.Enabled || primary.Text!="IN GAME" || field("offlinePlay").Enabled)
                            throw new Exception("A probe unlocked the launcher during offline play");
                    }
                    var launched = File.ReadAllLines(started);
                    bool hasOffline = Array.IndexOf(launched,"--offline") >= 0;
                    if (hasOffline != offline || Array.IndexOf(launched,"--config") < 0)
                        throw new Exception("Wrong package client arguments for "+key+": "+String.Join(" ",launched));
                    if (Convert.ToBase64String(savedSettings)!=Convert.ToBase64String(File.ReadAllBytes(settings)))
                        throw new Exception("Play action changed saved client settings");
                } finally {
                    File.WriteAllText(ended,"quit");
                    expect(pending?"SAVE CHANGES":"PLAY");
                }
                if(!field("practiceAuto").Enabled || !field("profileView").Enabled || !field("browse").Enabled ||
                    ((TextBox)field("playerName")).ReadOnly || ((TextBox)field("address")).ReadOnly ||
                    ((TextBox)field("game")).ReadOnly)throw new Exception("Settings stayed locked after exit");
            };
            click("replayTab");
            Wait(()=>field("refreshReplay").Enabled);
            var list=(ListBox)field("replayList");
            if(!list.Visible || list.Items.Count!=3 || !field("watchReplay").Enabled ||
                field("playerName").Visible || field("install").Visible || field("practiceMenu").Visible ||
                field("firstTeam").Text!="A & C" || field("secondTeam").Text!="B & D" ||
                !field("replayMode").Text.Contains("2 v AI") || !field("replayMode").Text.Contains("1:05"))
                throw new Exception("Wrong replay library or decoded details. "+field("replayStatus").Text);
            int selection=list.SelectedIndex;
            for(int i=0;i<list.Items.Count;i++){
                list.SelectedIndex=i;
                if(field("watchReplay").Enabled!=(i==selection))throw new Exception("Invalid recording enabled");
            }
            list.SelectedIndex=selection;
            string replayPath=Path.Combine(passFolder,"AutoSaveReplays","A & C vs B and D.rep");
            string startedReplay=Path.Combine(game,"started.txt");
            click("watchReplay");
            Wait(()=>File.Exists(startedReplay) && field("watchReplay").Text=="IN GAME");
            var argsReplay=File.ReadAllLines(startedReplay);
            if(argsReplay.Length!=10 || argsReplay[7]!="--offline" || argsReplay[8]!="--replay" ||
               argsReplay[9]!=replayPath || field("clientTab").Enabled || field("watchReplay").Enabled)
                throw new Exception("Watch must start the exact file offline and prevent duplicate launches");
            File.WriteAllText(Path.Combine(game,"end.txt"),"quit");
            Wait(()=>field("watchReplay").Enabled);
            if(list.SelectedIndex!=selection)throw new Exception("Lost replay selection after return");
            File.Delete(startedReplay);
            File.Move(replayPath,replayPath+".moved");
            click("watchReplay"); Wait(()=>field("refreshReplay").Enabled);
            if(list.Items.Count!=2 || field("watchReplay").Enabled || File.Exists(startedReplay))
                throw new Exception("Removed recording launched");
            File.Move(replayPath+".moved",replayPath);
            click("refreshReplay");Wait(()=>field("watchReplay").Enabled || list.Items.Count==3);
            click("clientTab");expect("PLAY");
            field("address").Text="pending.invalid";field("playerName").Text="Keep this";
            launchPractice("offlinePlay",true,true);
            if(field("address").Text!="pending.invalid" || field("playerName").Text!="Keep this")
                throw new Exception("Offline session discarded edits");
            click("playTab");field("address").Text=host;field("playerName").Text=name;expect("PLAY");
            report("Unreachable");
            launchPractice("offlinePlay",true,false);
            launchPractice("install",false,false);
            File.Delete(Path.Combine(game,"end.txt"));
            if (File.Exists(Path.Combine(game,"started.txt"))) File.Delete(Path.Combine(game,"started.txt"));
            foreach (string file in new [] {"BattleAcesOffline.dll","GameAssembly.dll","Start Battle Aces.cmd"}) {
                string path = Path.Combine(game,file);
                var bytes = File.ReadAllBytes(path);
                field("game").Text = "";
                File.WriteAllText(path,"different");
                field("game").Text = game; expect("UPDATE");
                File.WriteAllBytes(path,bytes);
                field("game").Text = ""; field("game").Text = game; expect("PLAY");
            }
            field("game").Text = ""; field("game").Text = game;
            field("game").Text = game+"-missing"; expect("INSTALL");
            field("game").Text = game; expect("PLAY");
            File.Delete(Path.Combine(game,"BattleAcesOffline.dll"));
            click("install"); expect("UPDATE");
            if (File.Exists(Path.Combine(game,"started.txt"))) return 3;
            File.WriteAllText(Path.Combine(game,"BattleAcesOffline.dll"),"fixture");
            field("game").Text = ""; field("game").Text = game; expect("PLAY");
            click("install");
            Wait(() => primary.Text=="IN GAME" && File.Exists(Path.Combine(game,"started.txt")));
            if (primary.Enabled || !form.Visible || field("uninstall").Enabled) return 4;
            File.WriteAllText(Path.Combine(game,"end.txt"),"quit");
            expect("PLAY");
            if (!form.Visible || !field("uninstall").Enabled) return 5;
            field("game").Text="";
            File.WriteAllText(Path.Combine(game,".battleaces-resurrection","patch-manifest.json"),"{\"state\":\"restored\"}");
            File.Delete(Path.Combine(game,"Start Battle Aces.cmd"));
            field("game").Text=game;expect("INSTALL");
            form.Close();
        }
        return 0;
    }
}
