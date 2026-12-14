using System;
using System.Collections.Generic;
using System.Diagnostics;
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
        internal int Port;
        internal ProcessStartInfo Start;
    }

    InstalledClient installed;
    int inspection;
    bool launching;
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
        if (Server || changingTab || launching || worker.IsBusy || !install.Enabled) return;
        bool ready = ReadyToPlay();
        install.Text = ready ? "PLAY" : "INSTALL / UPDATE";
        reinstall.Visible = ready;
        if (installed != null) status.Text = ready ? "Your patch is up to date. Ready to play." :
            "Install / Update will save your changes before you play.";
    }

    void OnForm(Action action) {
        try { BeginInvoke(action); }
        catch (InvalidOperationException) { /* Setup closed during the background check. */ }
    }

    void RefreshClient(bool play = false, bool deckReset = false) {
        int current = ++inspection;
        installed = null;
        reinstall.Visible = false;
        if (Server) return;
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
            OnForm(() => FinishInspection(current, match, play, deckReset));
        });
    }

    void FinishInspection(int current, InstalledClient match, bool play, bool deckReset) {
        if (IsDisposed || Disposing || current != inspection || Server || worker.IsBusy) return;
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
        install.Enabled = reset.Enabled = uninstall.Enabled = reinstall.Enabled = false;
        install.Text = "STARTING...";
        game.Enabled = address.Enabled = playerName.Enabled = browse.Enabled = false;
        clientTab.Enabled = serverTab.Enabled = false;
        Task.Run(() => {
            bool success = false;
            try {
                using (var process = Process.Start(match.Start)) {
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
                clientTab.Enabled = serverTab.Enabled = true;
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
}
