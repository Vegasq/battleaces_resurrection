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
    bool launching, inspectingClient;
    bool ClientIdle { get { return !worker.IsBusy && !launching && !inspectingClient; } }
    readonly ActionButton reinstall = new ActionButton();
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
            int port=(int)(Field(settings,"server_port") ?? 47623);
            if(String.IsNullOrWhiteSpace(Field(settings,"display_name") as string) ||
               !(Field(settings,"server_host") is string) || port<1 || port>65535)return null;
            var patch = ReadState(Path.Combine(state,"patch-manifest.json"),131072);
            string helper = Field(Field(files, "program/client-helper/BattleAcesOffline.dll") as Dictionary<string,object>, "sha256") as string;
            if (Field(patch,"state") as string=="restored" || helper == null || helper != Field(patch,"helper_sha256") as string ||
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
                Port = port,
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

    void StartClient(bool offline) {
        if(installed==null || !ClientIdle || (!offline && (!ReadyToPlay() || ServerUnavailable)) || !ResolveAiEdits())return;
        RefreshClient(true,false,offline);
    }

    const string ServerDownHint="Server unavailable. Select Check to retry or Play Offline to play locally.";
    const string VersionMismatchHint="Install the same version on client and server, then select Check. Play Offline is available.";
    string PlayHint() {
        if(ServerUnavailable)return versionMismatch ? VersionMismatchHint : ServerDownHint;
        return String.IsNullOrEmpty(installed.Host)?"Ready for offline play. Add a server to play online.":
            "Ready to play. Play Offline skips the server for one session.";
    }

    string SetupAction() {
        if(!HasGame())return "INSTALL";
        string path=Path.Combine(game.Text,".battleaces-resurrection","patch-manifest.json");
        if(!File.Exists(path))return "INSTALL";
        // Uninstall retains the manifest for recovery after restoring the game.
        try { if(Field(ReadState(path,131072),"state") as string=="restored")return "INSTALL"; }
        catch(Exception) { /* Setup will check incomplete patch metadata before writing. */ }
        return "UPDATE";
    }
    void UpdateAction() {
        if(Workspace || Server || changingTab || !ClientIdle)return;
        bool ready=ReadyToPlay();
        install.Enabled=!ready || !ServerUnavailable;
        install.Text=ready?"PLAY":installed!=null?"SAVE CHANGES":SetupAction();
        dashboard=installed!=null;
        LayoutClient();
        if(dashboard)status.Text=ready ? PlayHint()
            : "Save Changes applies your name and server. Play Offline keeps these edits unsaved.";
        RetryIfOffline();
    }

    void OnForm(Action action) {
        try { BeginInvoke(action); }
        catch (InvalidOperationException) { /* Setup closed during the background check. */ }
    }

    void RefreshClient(bool play = false, bool deckReset = false, bool offline = false) {
        int current = ++inspection;
        inspectingClient = false;
        installed = null;
        reinstall.Visible = false;
        if (Workspace || Server) return;
        string folder = game.Text;
        if (!HasGame() || !File.Exists(Path.Combine(folder, "Start Battle Aces.cmd"))) {
            install.Enabled = true;
            UpdateAction();
            if(install.Text=="UPDATE")status.Text="Update this game folder to use the current patch.";
            else if (play) status.Text = "The installation changed. Install the patch again to play.";
            return;
        }
        inspectingClient = true;
        install.Enabled = false;
        LayoutClient();
        install.Text = play ? "STARTING..." : "CHECKING...";
        status.Text = play ? "Checking the client before launch..." : "Checking the installed patch...";
        Task.Run(() => {
            var match = InspectClient(folder);
            OnForm(() => FinishInspection(current, match, play, deckReset, offline));
        });
    }

    void FinishInspection(int current, InstalledClient match, bool play, bool deckReset, bool offline) {
        if (IsDisposed || Disposing || current != inspection || Workspace || Server || worker.IsBusy) return;
        if(match!=null && (!dashboard || !play)) {
            section=ClientSection.Play;
            practiceMenu.AutoScrollPosition=progressMenu.AutoScrollPosition=Point.Empty;
        }
        inspectingClient = false;
        installed = match;
        install.Enabled = true;
        UpdateAction();
        if (match!=null) { RememberServer(match); LoadClientSettings(); }
        if (!play) {
            if (deckReset) status.Text = "Starter deck restored with Crab and King Crab.";
            else if (match == null) status.Text = install.Text=="UPDATE"?"Update this game folder to use the current patch.":"Install the patch to play.";
            return;
        }
        if (match==null || (!offline && !ReadyToPlay())) {
            status.Text = "The installation or settings changed. Check them before you play.";
            return;
        }
        // A status check may have failed while the files were being verified.
        if (!offline && ServerUnavailable) return;
        LaunchClient(match, offline ? " --offline" : "");
    }

    void LaunchClient(InstalledClient match, string arguments) {
        launching = true;
        probeDelay.Stop();
        // Keep live activity fresh while the launcher is visible during online play.
        // Offline launches and replays must not start new background checks.
        if (arguments.Length != 0) {
            CancelProbe();
            check.Enabled = true;
            activity.Text = "";
        }
        install.Enabled = reset.Enabled = uninstall.Enabled = reinstall.Enabled = false;
        LayoutClient();
        install.Text = "STARTING...";
        game.ReadOnly = address.ReadOnly = playerName.ReadOnly = true;
        browse.Enabled = false;
        replayTab.Enabled = editorTab.Enabled = clientTab.Enabled = serverTab.Enabled = false;
        var start = new ProcessStartInfo(match.Start.FileName) {
            WorkingDirectory=match.Start.WorkingDirectory, UseShellExecute=match.Start.UseShellExecute,
            CreateNoWindow=match.Start.CreateNoWindow,
            Arguments=match.Start.Arguments+arguments
        };
        Task.Run(() => {
            bool success = false;
            try {
                using (var process = Process.Start(start)) {
                    OnForm(() => {
                        if (IsDisposed || Disposing) return;
                        install.Text = "IN GAME";
                        status.Text = "Game running. You can close this launcher without ending the game.";
                        if (Replays) {
                            watchReplay.Text = "IN GAME";
                            replayStatus.Text = "Use Options > Leave Replay to return to the game menu. Quit the game to watch another match.";
                        }
                    });
                    // The existing client process follows the game through normal exit.
                    process.WaitForExit();
                    success = process.ExitCode == 0;
                }
            } catch (Exception) { /* Leave the launcher usable for retry. */ }
            OnForm(() => {
                if (IsDisposed || Disposing) return;
                launching = false;
                game.ReadOnly = address.ReadOnly = playerName.ReadOnly = false;
                browse.Enabled = true;
                replayTab.Enabled = editorTab.Enabled = clientTab.Enabled = serverTab.Enabled = true;
                install.Enabled = reset.Enabled = uninstall.Enabled = reinstall.Enabled = true;
                if (Replays) {
                    RefreshReplays(success ? null : "Could not play this replay. Close any running game and try again.");
                } else if (success) {
                    RefreshPlayerName(); RefreshServerAddress();
                    RefreshClient();
                    ScheduleProbe(300);
                } else {
                    UpdateAction();
                    ScheduleProbe(300);
                    status.Text = "The game exited with an error. Close any running copy or use Reinstall.";
                }
            });
        });
    }

    void ConnectProgressActions() {
        fundUnits.Click += delegate {
            if(installed==null || !ClientIdle)return;
            try { status.Text=FundBlueprints(installed); }
            catch(IOException) { status.Text="Close the game and check that your profile is writable."; }
            catch(Exception e) { status.Text="Could not add War Credits. "+e.Message; }
        };
        seasonReset.Click += delegate {
            if(installed==null || launching || worker.IsBusy)return;
            // Leave Cancel under the pointer so a double click cannot erase XP.
            if(confirmingSeasonReset) {
                try { RefreshSeason(); }
                catch(Exception e) { status.Text="Could not read Battle Pass. "+e.Message; }
                return;
            }
            confirmingSeasonReset=true;
            seasonLevel.Text="Clear Battle Pass XP and relock all 20 rewards?";
            progressMenu.AutoScrollPosition=Point.Empty;
            seasonLevel.ForeColor=Color.Salmon;
            seasonUnlock.Text="CONFIRM RESET";
            seasonUnlock.AccessibleName="Confirm Battle Pass reset and turn off Unlock All";
            seasonUnlock.Danger=true;
            seasonReset.Text="CANCEL";
            seasonReset.AccessibleName="Cancel Battle Pass reset";
            seasonReset.Danger=false;
        };
        seasonUnlock.Click += delegate {
            if(installed==null || launching || worker.IsBusy)return;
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
            if(installed==null || !TargetEdited())return;
            try { SetAiTarget(installed,practiceAuto.Checked?-1:(int)practiceFixed.Value,practiceGrounds.Checked); LoadAi(); status.Text="AI settings saved."; }
            catch(Exception e) { status.Text="Could not save the local AI target: "+e.Message; }
        };
        practiceReset.Click += delegate {
            if(installed==null || !ResolveAiEdits() || MessageBox.Show(this,"Reset your shared AI and multiplayer MMR to 0, restart Proving Grounds at 0/5 wins and return to Auto?","Reset rating",MessageBoxButtons.YesNo,MessageBoxIcon.Question)!=DialogResult.Yes)return;
            try { ResetAiRating(installed); LoadAi(); status.Text="Rating reset to 0. Proving Grounds restarted at 0/5 wins."; }
            catch(Exception e) { status.Text="Could not reset the local AI rating: "+e.Message; }
        };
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
        DisplayWarpath(-1);
        string[] state=ReadSeason(installed);
        int xp=Int32.Parse(state[0],System.Globalization.CultureInfo.InvariantCulture);
        seasonAll=state[1]=="1";
        DisplayWarpath(xp);
        seasonLevel.Text="BATTLE PASS    "+(xp/5500)+"/20      "+(xp==110000?"Complete":(xp%5500)+" / 5500 XP");
        seasonUnlock.Text=seasonAll?"USE EARNED":"UNLOCK ALL";
        seasonUnlock.AccessibleName=seasonAll?"Use earned Battle Pass cosmetics":"Unlock all cosmetics and keep earning XP";
        seasonUnlock.Enabled=seasonReset.Enabled=true;
    }
}
