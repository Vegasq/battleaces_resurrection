using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

internal sealed partial class Installer {
    // game_installer.install keys each cached runtime by its raw manifest digest.
    // A cached package alone says nothing about which patch is active.
    sealed class InstalledClient {
        internal string Host, Name;
        internal string StateDirectory, Profile;
        internal int Port;
        internal ProcessStartInfo Start;
    }

    InstalledClient installed;
    int inspection;
    bool launching;
    readonly ActionButton reinstall = new ActionButton();
    readonly ActionButton practiceChevron = new ActionButton(), offlinePlay = new ActionButton(), onlinePlay = new ActionButton(), practiceSave = new ActionButton(), practiceReset = new ActionButton();
    readonly Panel practiceMenu = new Panel();
    readonly ActionButton seasonUnlock = new ActionButton(), seasonReset = new ActionButton();
    readonly Label seasonLevel = new Label();
    bool seasonAll, confirmingSeasonReset;
    readonly Label practiceRating = new Label(), practiceTargetLabel = new Label(), practiceHelp = new Label();
    readonly CheckBox practiceAuto = new CheckBox(), practiceGrounds = new CheckBox();
    int provingWins;
    readonly NumericUpDown practiceFixed = new NumericUpDown();
    bool practiceMenuOpen;

    static string Digest(Stream input) {
        using (var sha = new SHA256CryptoServiceProvider())
            return BitConverter.ToString(sha.ComputeHash(input)).Replace("-", "").ToLowerInvariant();
    }

    static bool MatchesFile(string file, string digest) {
        if (digest == null || (File.GetAttributes(file) & FileAttributes.ReparsePoint) != 0) return false;
        using (var stream = File.OpenRead(file)) return Digest(stream) == digest;
    }

    static Dictionary<string, object> ReadState(string file, int maximum) {
        var info = new FileInfo(file);
        if (info.Length > maximum || (info.Attributes & FileAttributes.ReparsePoint) != 0)
            throw new InvalidDataException();
        return new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(File.ReadAllText(file));
    }

    static string PackageDigest(bool server) {
        using (var package = OpenPackage(server)) {
            if (package == null) {
                using (var file = File.OpenRead(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, PackageManifest)))
                    return Digest(file);
            }
            using (var zip = new ZipArchive(package, ZipArchiveMode.Read)) {
                var entry = zip.GetEntry(PackageFolder(server) + "/" + PackageManifest);
                if (entry == null || entry.Length > 1024*1024) throw new InvalidDataException();
                using (var file = entry.Open()) return Digest(file);
            }
        }
    }

    static InstalledClient InspectClient(string folder) {
        try {
            if (String.IsNullOrWhiteSpace(folder) || !Path.IsPathRooted(folder) || folder.StartsWith(@"\\"))
                return null;
            string root = Path.GetFullPath(folder).TrimEnd(Path.DirectorySeparatorChar);
            string launcher = Path.Combine(root, "Start Battle Aces.cmd");
            if (!File.Exists(Path.Combine(root,"Battle Aces.exe")) || !File.Exists(launcher) ||
                new FileInfo(launcher).Length > 4096) return null;
            string digest = PackageDigest(false);
            string relative = @".battleaces-resurrection\client-runtime\" + digest.Substring(0,20);
            string command = File.ReadAllText(launcher);
            if (!command.Contains("rem BA_RESURRECTION_GAME_LAUNCHER_V1") ||
                !command.Contains("\"%~dp0" + relative + "\\program\\runtime\\python.exe\" -I -B -m tools.package_client start ")) return null;
            string runtime = Path.Combine(root, relative);
            string manifest = Path.Combine(runtime, PackageManifest);
            if (!MatchesFile(manifest,digest)) return null;
            var metadata = ReadState(manifest, 1024*1024);
            var files = Field(metadata,"files") as Dictionary<string, object>;
            if (Field(metadata,"product") as string != "client" || files == null ||
                !files.ContainsKey("program/runtime/python.exe") || !files.ContainsKey("program/app/tools/package_client.py")) return null;

            string state = Path.Combine(root, ".battleaces-resurrection");
            string config = Path.Combine(state, "client-config.json");
            var settings = ReadState(config,32768);
            string saved = Field(settings,"game_directory") as string;
            if (saved == null || !String.Equals(Path.GetFullPath(saved).TrimEnd(Path.DirectorySeparatorChar),
                root,StringComparison.OrdinalIgnoreCase)) return null;
            var patch = ReadState(Path.Combine(state,"patch-manifest.json"),131072);
            string helper = Field(Field(files, "program/client-helper/BattleAcesOffline.dll") as Dictionary<string,object>, "sha256") as string;
            if (helper == null || helper != Field(patch,"helper_sha256") as string ||
                !MatchesFile(Path.Combine(root,"BattleAcesOffline.dll"),helper)) return null;
            var components = Field(patch,"components") as Dictionary<string,object>;
            foreach (string name in new [] { "GameAssembly.dll", "UnityPlayer.dll" }) {
                var component = Field(components,name) as Dictionary<string,object>;
                if (!MatchesFile(Path.Combine(root,name),Field(component,"installed_sha256") as string)) return null;
            }
            foreach (var pair in files) {
                if (!pair.Key.StartsWith("program/",StringComparison.Ordinal)) continue;
                string file = Path.Combine(runtime, pair.Key.Replace('/',Path.DirectorySeparatorChar));
                if (!MatchesFile(file, Field(pair.Value as Dictionary<string,object>,"sha256") as string)) return null;
            }
            // Use the verified runtime and fixed arguments, never execute a script from a chosen folder.
            return new InstalledClient {
                Host = Field(settings,"server_host") as string, Name = Field(settings,"display_name") as string,
                StateDirectory = state, Profile = Field(settings,"local_profile") as string ?? "default",
                Port = (int)(Field(settings,"server_port") ?? 47623),
                Start = new ProcessStartInfo(Path.Combine(runtime,@"program\runtime\python.exe")) {
                    WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
                    Arguments = "-I -B -m tools.package_client start --config " + Quote(config)
                }
            };
        } catch (Exception) { return null; } // Missing, partial and older installs can still use setup.
    }

    bool ReadyToPlay() {
        return !Server && installed != null && address.Text.Trim() == Endpoint(installed.Host,installed.Port)
            && playerName.Text == installed.Name;
    }

    void UpdateAction() {
        if (Editor || Server || changingTab || launching || worker.IsBusy || !install.Enabled) { HidePracticeOptions(); return; }
        bool ready = ReadyToPlay();
        install.Text = ready ? "PLAY" : "INSTALL / UPDATE";
        install.SetBounds(695,565,ready?218:267,60);
        practiceChevron.Visible=ready;
        practiceChevron.Enabled=ready;
        if (!ready) HidePracticeMenu();
        else if (practiceMenuOpen) ShowPracticeMenu();
        reinstall.Visible = ready;
        if (installed != null) status.Text = ready ? "Your patch is up to date. Ready to play." :
            "Install / Update will save your changes before you play.";
    }

    void OnForm(Action action) {
        try { BeginInvoke(action); }
        catch (InvalidOperationException) { /* Setup closed during the background check. */ }
    }

    void RefreshClient(bool play = false, bool deckReset = false, bool offline = false) {
        int current = ++inspection;
        installed = null;
        reinstall.Visible = false;
        HidePracticeOptions();
        if (Editor || Server) return;
        string folder = game.Text;
        if (!HasGame() || !File.Exists(Path.Combine(folder, "Start Battle Aces.cmd"))) {
            install.Enabled = true;
            UpdateAction();
            if (play) status.Text = "The installation changed. Install the patch again to play.";
            return;
        }
        install.Enabled = false;
        install.Text = play ? "STARTING..." : "CHECKING...";
        status.Text = play ? "Checking the client before launch..." : "Checking the installed patch...";
        Task.Run(() => {
            var match = InspectClient(folder);
            OnForm(() => FinishInspection(current, match, play, deckReset, offline));
        });
    }

    void FinishInspection(int current, InstalledClient match, bool play, bool deckReset, bool offline) {
        if (IsDisposed || Disposing || current != inspection || Editor || Server || worker.IsBusy) return;
        installed = match;
        install.Enabled = true;
        UpdateAction();
        if (!play) {
            if (deckReset) status.Text = "Starter deck restored with Crab and King Crab.";
            else if (match == null) status.Text = "Install / Update to use this version of the patch.";
            return;
        }
        if (!ReadyToPlay()) {
            status.Text = "The installation or settings changed. Check them before you play.";
            return;
        }
        launching = true;
        HidePracticeOptions();
        install.Enabled = reset.Enabled = uninstall.Enabled = reinstall.Enabled = false;
        install.Text = "STARTING...";
        game.Enabled = address.Enabled = playerName.Enabled = browse.Enabled = false;
        editorTab.Enabled = clientTab.Enabled = serverTab.Enabled = false;
        var start = new ProcessStartInfo(match.Start.FileName) {
            WorkingDirectory=match.Start.WorkingDirectory, UseShellExecute=match.Start.UseShellExecute,
            CreateNoWindow=match.Start.CreateNoWindow,
            Arguments=match.Start.Arguments+(offline?" --offline":"")
        };
        Task.Run(() => {
            bool success = false;
            try {
                using (var process = Process.Start(start)) {
                    OnForm(() => {
                        if (IsDisposed || Disposing) return;
                        install.Text = "IN GAME";
                        status.Text = "Game running. You can close this launcher without ending the game.";
                    });
                    // The existing client process follows the game through normal exit.
                    process.WaitForExit();
                    success = process.ExitCode == 0;
                }
            } catch (Exception) { /* Leave the launcher usable for retry. */ }
            OnForm(() => {
                if (IsDisposed || Disposing) return;
                launching = false;
                game.Enabled = address.Enabled = playerName.Enabled = browse.Enabled = true;
                editorTab.Enabled = clientTab.Enabled = serverTab.Enabled = true;
                install.Enabled = reset.Enabled = uninstall.Enabled = reinstall.Enabled = true;
                if (success) {
                    playerNameEdited = serverAddressEdited = false;
                    RefreshPlayerName(); RefreshServerAddress();
                    RefreshClient();
                    ScheduleProbe(300);
                } else {
                    UpdateAction();
                    status.Text = "The game exited with an error. Close any running copy or use Reinstall.";
                }
            });
        });
    }

    void SetupPracticeMenu() {
        practiceChevron.Text=""; practiceChevron.AccessibleName="Practice options";
        practiceChevron.TabIndex=19; practiceChevron.Primary=true; practiceChevron.SmallChevron=true;
        practiceChevron.SetBounds(920,565,42,60); practiceChevron.Visible=false; Controls.Add(practiceChevron);
        practiceChevron.Click += delegate { if (!practiceChevron.Enabled) return; practiceMenuOpen=!practiceMenuOpen; if(practiceMenuOpen)ShowPracticeMenu();else HidePracticeMenu(); };
        practiceMenu.SetBounds(614,239,354,289); practiceMenu.BackColor=Side; practiceMenu.Visible=false;
        Controls.Add(practiceMenu);
        MouseDown += delegate { HidePracticeMenu(); };
        foreach (Control control in Controls) {
            if (control != practiceChevron && control != practiceMenu)
                control.MouseDown += delegate { HidePracticeMenu(); };
        }
        practiceRating.SetBounds(0,52,349,27); practiceRating.ForeColor=Cyan; practiceRating.Font=Face(17,true);
        practiceRating.TextAlign=ContentAlignment.MiddleLeft; practiceMenu.Controls.Add(practiceRating);
        onlinePlay.Text="PLAY ONLINE"; offlinePlay.Text="PLAY OFFLINE";
        onlinePlay.SetBounds(0,6,167,44); offlinePlay.SetBounds(181,6,167,44);
        foreach(var button in new[]{onlinePlay,offlinePlay}) { button.Font=Face(15,true); practiceMenu.Controls.Add(button); }
        onlinePlay.Click += delegate { HidePracticeMenu(); if(ReadyToPlay())RefreshClient(true); };
        offlinePlay.Click += delegate { HidePracticeMenu(); if(ReadyToPlay())RefreshClient(true,false,true); };
        practiceTargetLabel.SetBounds(0,80,94,30); practiceTargetLabel.Text="AI TARGET";
        practiceTargetLabel.ForeColor=Muted; practiceTargetLabel.Font=Face(13,true); practiceTargetLabel.TextAlign=ContentAlignment.MiddleLeft;
        practiceMenu.Controls.Add(practiceTargetLabel);
        practiceAuto.Text="Auto"; practiceAuto.AccessibleName="Auto AI rating"; practiceAuto.SetBounds(102,80,101,30);
        practiceAuto.ForeColor=White; practiceAuto.BackColor=Side; practiceAuto.Checked=true; practiceMenu.Controls.Add(practiceAuto);
        practiceFixed.Minimum=0; practiceFixed.Maximum=2000; practiceFixed.SetBounds(211,82,137,26);
        practiceFixed.BackColor=Input; practiceFixed.ForeColor=White; practiceFixed.Font=Face(14,true);
        practiceFixed.BorderStyle=BorderStyle.FixedSingle; practiceFixed.TextAlign=HorizontalAlignment.Center;
        practiceFixed.AccessibleName="Fixed AI rating"; practiceMenu.Controls.Add(practiceFixed);
        practiceAuto.CheckedChanged += delegate { UpdatePracticeTarget(); };
        practiceGrounds.SetBounds(0,110,349,25); practiceGrounds.ForeColor=White;
        practiceGrounds.BackColor=Side; practiceGrounds.Font=Face(14,true);
        practiceGrounds.CheckedChanged += delegate { UpdatePracticeTarget(); };
        practiceMenu.Controls.Add(practiceGrounds);
        practiceHelp.SetBounds(0,135,349,40);
        practiceHelp.ForeColor=Muted; practiceHelp.Font=Face(14); practiceHelp.TextAlign=ContentAlignment.MiddleLeft; practiceMenu.Controls.Add(practiceHelp);
        practiceSave.Text="SAVE"; practiceSave.AccessibleName="Save AI target";
        practiceSave.SetBounds(0,180,167,38); practiceSave.Font=Face(14,true); practiceMenu.Controls.Add(practiceSave);
        practiceReset.Text="RESET RATING"; practiceReset.AccessibleName="Reset AI rating"; practiceReset.Danger=true;
        practiceReset.SetBounds(181,180,167,38); practiceReset.Font=Face(14,true); practiceMenu.Controls.Add(practiceReset);
        seasonLevel.SetBounds(0,221,349,26); seasonLevel.ForeColor=Cyan; seasonLevel.Font=Face(13,true);
        seasonLevel.TextAlign=ContentAlignment.MiddleLeft; practiceMenu.Controls.Add(seasonLevel);
        seasonUnlock.SetBounds(0,248,167,38); seasonUnlock.Font=Face(14,true); practiceMenu.Controls.Add(seasonUnlock);
        seasonReset.SetBounds(181,248,167,38); seasonReset.Font=Face(14,true); practiceMenu.Controls.Add(seasonReset);
        seasonReset.Click += delegate {
            if(installed==null || launching || !ReadyToPlay())return;
            // Leave Cancel under the pointer so a double click cannot erase XP.
            if(confirmingSeasonReset) {
                try { RefreshSeason(); }
                catch(Exception e) { status.Text="Could not read Battle Pass. "+e.Message; }
                return;
            }
            confirmingSeasonReset=true;
            seasonLevel.Text="Clear Battle Pass XP and relock all 20 rewards?";
            seasonLevel.ForeColor=Color.Salmon;
            seasonUnlock.Text="CONFIRM RESET";
            seasonUnlock.AccessibleName="Confirm Battle Pass reset and turn off Unlock All";
            seasonUnlock.Danger=true;
            seasonReset.Text="CANCEL";
            seasonReset.AccessibleName="Cancel Battle Pass reset";
            seasonReset.Danger=false;
        };
        seasonUnlock.Click += delegate {
            if(installed==null || launching || !ReadyToPlay())return;
            bool resetPass=confirmingSeasonReset;
            try {
                SaveSeason(installed,!seasonAll,resetPass);
                RefreshSeason();
                status.Text=resetPass ? "Battle Pass reset to 0 XP. Unlock All is off. MMR is unchanged."
                    : seasonAll ? "All cosmetics unlocked. You still earn Battle Pass XP."
                    : "Using earned Battle Pass rewards. Your XP is unchanged.";
            } catch(IOException) { status.Text="Close the game and check that your profile is writable."; }
              catch(Exception e) { status.Text="Could not save Battle Pass settings. "+e.Message; }
        };
        practiceSave.Click += delegate {
            if(installed==null)return;
            try { SetAiTarget(installed,practiceAuto.Checked?-1:(int)practiceFixed.Value,practiceGrounds.Checked); RefreshPracticeProfile(); status.Text="Play options saved."; }
            catch(Exception e) { status.Text="Could not save the local AI target: "+e.Message; }
        };
        practiceReset.Click += delegate {
            if(installed==null || MessageBox.Show(this,"Reset your shared AI and multiplayer MMR to 0, restart Proving Grounds at 0/5 wins and return to Auto?","Reset rating",MessageBoxButtons.YesNo,MessageBoxIcon.Question)!=DialogResult.Yes)return;
            try { ResetAiRating(installed); RefreshPracticeProfile(); status.Text="Rating reset to 0. Proving Grounds restarted at 0/5 wins."; }
            catch(Exception e) { status.Text="Could not reset the local AI rating: "+e.Message; }
        };
    }
    void UpdatePracticeTarget() {
        practiceFixed.Enabled=!practiceAuto.Checked;
        practiceGrounds.Enabled=practiceAuto.Checked;
        practiceGrounds.Text="Proving Grounds"+(provingWins<5 ? "    "+provingWins+" / 5 wins" : "");
        practiceHelp.Text=practiceAuto.Checked
            ? (practiceGrounds.Checked ? "Save and play offline. Win five solo 1v1 games to complete the series."
                : (provingWins>0 && provingWins<5 ? "Saving ends this series. You keep your MMR."
                    : "Auto matches AI strength to your MMR. Human matches share the same rating."))
            : "Fixed AI pauses solo MMR and Proving Grounds. Human matches still count.";
    }
    void RefreshSeason() {
        confirmingSeasonReset=false;
        seasonUnlock.Enabled=seasonReset.Enabled=false;
        seasonLevel.ForeColor=Cyan;
        seasonLevel.Text="BATTLE PASS    Unavailable";
        seasonUnlock.Text="UNLOCK ALL";
        seasonUnlock.Danger=false;
        seasonReset.Text="RESET PASS";
        seasonReset.AccessibleName="Reset Battle Pass";
        seasonReset.Danger=true;
        string[] state=ReadSeason(installed);
        int xp=Int32.Parse(state[0],System.Globalization.CultureInfo.InvariantCulture);
        seasonAll=state[1]=="1";
        seasonLevel.Text="BATTLE PASS    "+(xp/5500)+"/20      "+(xp==110000?"Complete":(xp%5500)+" / 5500 XP");
        seasonUnlock.Text=seasonAll?"USE EARNED":"UNLOCK ALL";
        seasonUnlock.AccessibleName=seasonAll?"Use earned Battle Pass cosmetics":"Unlock all cosmetics and keep earning XP";
        seasonUnlock.Enabled=seasonReset.Enabled=true;
    }
    void RefreshPracticeProfile() {
        if(installed==null)return;
        int[] data=ReadAiProfile(installed);
        int rating=data[0],target=data[1]; provingWins=data[2];
        string[] leagues={"Iron","Bronze","Silver","Gold","Platinum","Emerald","Diamond","Legend"};
        practiceRating.Text=leagues[Math.Min(7,rating/250)]+"    "+rating+" MMR";
        practiceGrounds.Checked=provingWins<5;
        practiceAuto.Checked=target<0; practiceFixed.Value=target<0?rating:target; UpdatePracticeTarget();
    }
    void ShowPracticeMenu() {
        if(Server || !ReadyToPlay() || launching || worker.IsBusy || !install.Enabled) { HidePracticeMenu(); return; }
        try { RefreshSeason(); }
        catch(Exception e) { status.Text="Could not read Battle Pass. "+e.Message; }
        try { RefreshPracticeProfile(); }
        catch(Exception e) { practiceRating.Text="Rating unavailable"; status.Text="Could not read local profile. "+e.Message; }
        changes.Visible=false;
        panelTitle.Text="PLAY OPTIONS";
        practiceMenu.BringToFront(); practiceMenu.Visible=true;
    }
    void HidePracticeMenu() {
        practiceMenuOpen=false;
        practiceMenu.Visible=false;
        if (!Editor && !Server && changes!=null) { changes.Visible=true; panelTitle.Text="CHANGELOG"; }
    }
    void HidePracticeOptions() { HidePracticeMenu(); practiceChevron.Visible=false; practiceChevron.Enabled=false; if(install!=null)install.SetBounds(695,565,267,60); }
}
