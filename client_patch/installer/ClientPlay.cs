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
        practiceRating.SetBounds(0,57,349,30); practiceRating.ForeColor=Cyan; practiceRating.Font=Face(18,true);
        practiceRating.TextAlign=ContentAlignment.MiddleLeft; practiceMenu.Controls.Add(practiceRating);
        onlinePlay.Text="PLAY ONLINE"; offlinePlay.Text="PLAY OFFLINE";
        onlinePlay.SetBounds(0,6,167,44); offlinePlay.SetBounds(181,6,167,44);
        foreach(var button in new[]{onlinePlay,offlinePlay}) { button.Font=Face(15,true); practiceMenu.Controls.Add(button); }
        onlinePlay.Click += delegate { HidePracticeMenu(); if(ReadyToPlay())RefreshClient(true); };
        offlinePlay.Click += delegate { HidePracticeMenu(); if(ReadyToPlay())RefreshClient(true,false,true); };
        practiceTargetLabel.SetBounds(0,110,94,30); practiceTargetLabel.Text="AI TARGET";
        practiceTargetLabel.ForeColor=Muted; practiceTargetLabel.Font=Face(13,true); practiceTargetLabel.TextAlign=ContentAlignment.MiddleLeft;
        practiceMenu.Controls.Add(practiceTargetLabel);
        practiceAuto.Text="Auto"; practiceAuto.AccessibleName="Auto AI rating"; practiceAuto.SetBounds(102,110,101,30);
        practiceAuto.ForeColor=White; practiceAuto.BackColor=Side; practiceAuto.Checked=true; practiceMenu.Controls.Add(practiceAuto);
        practiceFixed.Minimum=0; practiceFixed.Maximum=2000; practiceFixed.SetBounds(211,112,137,26);
        practiceFixed.BackColor=Input; practiceFixed.ForeColor=White; practiceFixed.Font=Face(14,true);
        practiceFixed.BorderStyle=BorderStyle.FixedSingle; practiceFixed.TextAlign=HorizontalAlignment.Center;
        practiceFixed.AccessibleName="Fixed AI rating"; practiceMenu.Controls.Add(practiceFixed);
        practiceAuto.CheckedChanged += delegate { UpdatePracticeTarget(); };
        practiceGrounds.SetBounds(0,141,349,28); practiceGrounds.ForeColor=White;
        practiceGrounds.BackColor=Side; practiceGrounds.Font=Face(14,true);
        practiceGrounds.CheckedChanged += delegate { UpdatePracticeTarget(); };
        practiceMenu.Controls.Add(practiceGrounds);
        practiceHelp.SetBounds(0,168,349,58);
        practiceHelp.ForeColor=Muted; practiceHelp.Font=Face(14); practiceHelp.TextAlign=ContentAlignment.MiddleLeft; practiceMenu.Controls.Add(practiceHelp);
        practiceSave.Text="SAVE"; practiceSave.AccessibleName="Save AI target";
        practiceSave.SetBounds(0,230,167,42); practiceSave.Font=Face(14,true); practiceMenu.Controls.Add(practiceSave);
        practiceReset.Text="RESET RATING"; practiceReset.AccessibleName="Reset AI rating"; practiceReset.Danger=true;
        practiceReset.SetBounds(181,230,167,42); practiceReset.Font=Face(14,true); practiceMenu.Controls.Add(practiceReset);
        practiceSave.Click += delegate {
            if(installed==null)return;
            try { SetAiTarget(installed,practiceAuto.Checked?-1:(int)practiceFixed.Value,practiceGrounds.Checked); RefreshPracticeProfile(); status.Text="Play options saved."; }
            catch(Exception e) { status.Text="Could not save the local AI target: "+e.Message; }
        };
        practiceReset.Click += delegate {
            if(installed==null || MessageBox.Show(this,"Reset your shared AI and multiplayer MMR to 0, clear Proving Grounds progress and return to Auto?","Reset rating",MessageBoxButtons.YesNo,MessageBoxIcon.Question)!=DialogResult.Yes)return;
            try { ResetAiRating(installed); RefreshPracticeProfile(); status.Text="Rating reset to 0. AI target set to Auto."; }
            catch(Exception e) { status.Text="Could not reset the local AI rating: "+e.Message; }
        };
    }
    void UpdatePracticeTarget() {
        practiceFixed.Enabled=!practiceAuto.Checked;
        practiceGrounds.Enabled=practiceAuto.Checked;
        practiceGrounds.Text="Proving Grounds"+(provingWins<5 ? "    "+provingWins+" / 5 wins" : "");
        practiceHelp.Text=practiceAuto.Checked
            ? (practiceGrounds.Checked ? "Save, then Play Offline and choose 1v1. Win five battles to complete the series."
                : (provingWins>0 && provingWins<5 ? "Saving with Proving Grounds off will end this series. Your MMR stays the same."
                    : "Auto adjusts AI strength. Solo matches and human matches on updated hosts share your rating."))
            : "Fixed AI pauses Proving Grounds and solo rating changes. Human matches still count.";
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
