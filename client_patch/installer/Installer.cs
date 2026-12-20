using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using System.Windows.Forms;

[assembly: AssemblyTitle("Battle Aces Launcher")]
[assembly: AssemblyProduct("Battle Aces Resurrection Launcher")]
// BA_RESURRECTION_NATIVE_INSTALLER_V1
internal sealed partial class Installer : Form {
    const string WindowTitle="Battle Aces Resurrection - Launcher";
    const string DefaultServerHost = "be.sendsignal.cc";
#if SERVER_INSTALLER
    static readonly bool ServerOnly = true;
#else
    static readonly bool ServerOnly = false;
#endif
    static readonly bool Combined = Assembly.GetExecutingAssembly().GetManifestResourceInfo("BattleAces.Server.zip") != null;
    enum LauncherTab { Client, Server, Editor, Replays }
    LauncherTab currentTab = ServerOnly ? LauncherTab.Server : LauncherTab.Client;
    bool Server { get { return currentTab == LauncherTab.Server; } }
    bool Editor { get { return currentTab == LauncherTab.Editor; } }
    bool Replays { get { return currentTab == LauncherTab.Replays; } }
    bool Workspace { get { return Editor || Replays; } }
    static string PackageFolder(bool server) { return server ? "battleaces-server-win64" : "battleaces-client-win64"; }
    static Stream OpenPackage(bool server) {
        return Assembly.GetExecutingAssembly().GetManifestResourceStream(server && Combined ? "BattleAces.Server.zip" : "BattleAces.Payload.zip");
    }
    readonly TextBox serverFolder = new TextBox();
    bool changingTab;
    string clientGame, serverGame, clientMessage, serverMessage;
    const string PackageManifest = "package-manifest.json";
    readonly TextBox game = new TextBox(), address = new TextBox(), playerName = new TextBox();
    readonly ActionButton browse = new ActionButton(), install = new ActionButton(), reset = new ActionButton(), uninstall = new ActionButton();
    readonly Label status = new Label();
    readonly ProgressBar progress = new ProgressBar();
    readonly BackgroundWorker worker = new BackgroundWorker();
    readonly Timer timer = new Timer();
    DateTime started;
    string selectedGame, selectedAddress, selectedPlayerName;
    bool resetRequested, uninstallRequested;
    bool playerNameEdited, loadingPlayerName;
    bool serverAddressEdited, loadingServerAddress;
    readonly string smokeReport;

    Installer(string smoke, bool interactive = false) {
        smokeReport = smoke;
#if GAME_ICON
        var gameIcon = System.Drawing.Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location);
        Icon = gameIcon;
        Disposed += delegate { if (gameIcon != null) gameIcon.Dispose(); };
#endif
        Text = WindowTitle;
        LayoutWindow();
        address.MaxLength = 261;
        if (ServerOnly || Combined) {
            SetupHost(interactive);
            destination.Click += delegate { if (worker.IsBusy) return; using (var dialog = new FolderBrowserDialog()) {
                dialog.Description = "Choose an installed server or a new empty folder";
                if (dialog.ShowDialog(this) == DialogResult.OK) serverFolder.Text = dialog.SelectedPath;
            }};
        }
        playerName.Visible = !Server;
        if (!Server) {
            playerName.MaxLength = 64;
            playerName.Text = PlayerName.Default();
            address.Text = DefaultServerHost;
            address.TextChanged += delegate { if (!loadingServerAddress) { serverAddressEdited = true; UpdateAction(); } };
            playerName.TextChanged += delegate { if (!loadingPlayerName) { playerNameEdited = true; UpdateAction(); } };
            game.TextChanged += delegate {
                if (changingTab || Server) return;
                RefreshPlayerName(); RefreshServerAddress();
                if (!worker.IsBusy) status.Text = HasGame() ?
                    "Ready to install. Your saved decks, settings and replays will be kept." :
                    "Choose the folder containing Battle Aces.exe.";
                RefreshClient();
            };
        }
        if (interactive && !ServerOnly) {
            updateTimer.Interval = 60 * 60 * 1000;
            updateTimer.Tick += delegate { RefreshRelease(); };
            Shown += delegate { RefreshRelease(); updateTimer.Start(); };
        }
        if (!Server && interactive) {
            probeDelay.Tick += delegate { RunProbe(); };
            activityRefresh.Tick += delegate {
                if (connection.Visible && WindowState != FormWindowState.Minimized) RunProbe();
            };
            Shown += delegate {
                string previous = DesktopShortcut.CurrentGame();
                if (previous != null && game.Text.Length == 0) game.Text = previous;
                probesEnabled = true; ScheduleProbe(300);
            };
        }
        browse.Click += delegate {
            using (var dialog = new FolderBrowserDialog()) {
                dialog.Description = "Choose the folder containing Battle Aces.exe";
                if (dialog.ShowDialog(this) == DialogResult.OK) game.Text = dialog.SelectedPath;
            }
        };
        EventHandler begin = delegate(object sender, EventArgs e) {
            if (Workspace || worker.IsBusy || launching) return;
            if (Server && HandleHostAction()) return;
            if (!Server && sender == install && installed!=null) {
                if (ReadyToPlay()) StartClient(false);
                else SaveConnection();
                return;
            }
            if (!Server && !ResolveAiEdits())return;
            if (!HasGame()) { status.Text = "Choose the folder containing Battle Aces.exe."; return; }
            resetRequested = !Server && sender == reset;
            uninstallRequested = !Server && sender == uninstall;
            if (resetRequested && MessageBox.Show(this, "Close the game first. Restore the Starter deck with Crab and King Crab? Only the selected deck changes. Saved decks, cosmetics and options stay unchanged. A settings backup is kept.", "Reset selected deck", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
            if (uninstallRequested && MessageBox.Show(this, "Close the game first. Restore the original game files and remove the patch? Keep the launcher for reinstallation, along with saves, settings and backups.", "Uninstall client patch", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
            selectedGame = game.Text; selectedAddress = serverFolder.Text.Trim();
            if (!Server && !ParseEndpoint(address.Text,out selectedAddress,out selectedPort) &&
                !resetRequested && !uninstallRequested) {
                status.Text = "Enter a server address, optionally followed by a port, or leave it blank."; return;
            }
            ++inspection;
            inspectingClient = false;
            installed = null;
            reinstall.Visible = false;
            install.Text = Server ? "INSTALL SERVER" : SetupAction();
            if (Server && selectedAddress.Length == 0) { status.Text = "Choose an empty folder for the server."; return; }
            selectedPlayerName = playerName.Text;
            game.Enabled = address.Enabled = playerName.Enabled = browse.Enabled = install.Enabled = reset.Enabled = uninstall.Enabled = false;
            replayTab.Enabled = editorTab.Enabled = clientTab.Enabled = serverTab.Enabled = serverFolder.Enabled = destination.Enabled = check.Enabled = false;
            probeDelay.Stop(); CancelProbe();
            progress.Visible = true; started = DateTime.UtcNow; timer.Start();
            status.Text = "Preparing installation..."; worker.RunWorkerAsync();
            if (Server) LockHostOptions(true);
            else LayoutClient();
        };
        reinstall.Click += begin; install.Click += begin; reset.Click += begin; uninstall.Click += begin;
        worker.DoWork += RunInstall;
        worker.RunWorkerCompleted += delegate(object sender, RunWorkerCompletedEventArgs e) {
            timer.Stop(); Text = WindowTitle; progress.Visible = false;
            game.Enabled = address.Enabled = playerName.Enabled = browse.Enabled = install.Enabled = reset.Enabled = uninstall.Enabled = true;
            replayTab.Enabled = editorTab.Enabled = clientTab.Enabled = serverTab.Enabled = serverFolder.Enabled = destination.Enabled = true;
            ScheduleProbe(500);
            if (e.Error != null) {
                status.Text = e.Error.Message;
                MessageBox.Show(this, e.Error.Message, "Installation failed", MessageBoxButtons.OK, MessageBoxIcon.Error);
            } else if (uninstallRequested) status.Text = "Client patch uninstalled. Original game restored; saves and recovery files kept.";
            else if (resetRequested) status.Text = "Starter deck restored with Crab and King Crab.";
            else {
                try {
                    DesktopShortcut.CreateOnDesktop((string)e.Result, Server);
                    status.Text = Server ? "Installed. Battle Aces Server shortcut created on your desktop." : "Installed. Battle Aces Resurrection on your desktop opens the launcher.";
                } catch (Exception error) {
                    status.Text = "Installed, but the desktop shortcut could not be created. Open the launcher in the installed folder.";
                    MessageBox.Show(this, error.Message, "Desktop shortcut unavailable", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }
            }
            if (Server) {
                LockHostOptions(false);
                InspectHost();
            } else if (e.Error == null && !uninstallRequested) {
                if (!resetRequested) {
                    playerNameEdited = serverAddressEdited = false;
                    RefreshPlayerName(); RefreshServerAddress();
                }
                RefreshClient(false, resetRequested);
            } else {
                dashboard=false;
                UpdateAction();
            }
        };
        timer.Interval = 1000; timer.Tick += delegate { Text = WindowTitle + " - Installing (" + (int)(DateTime.UtcNow-started).TotalSeconds + "s)"; };
        FormClosing += delegate(object sender, FormClosingEventArgs e) {
            if (updating) { e.Cancel=true; CancelUpdate(); }
            if (worker.IsBusy) { e.Cancel = true; status.Text = "Please wait for installation to finish."; }
        };
        if (smokeReport != null) Shown += delegate {
            var close = new Timer(); close.Interval = 400;
            close.Tick += delegate {
                close.Stop(); int fields = 0;
                foreach (Control control in Controls) if (control is TextBox && control.Visible && control.Enabled) fields++;
                File.WriteAllText(smokeReport, new JavaScriptSerializer().Serialize(new {
                    shown = Visible && Created && IsHandleCreated, editable_fields = fields,
                    art_loaded = hero != null && logo != null, notes = noteCount, check_visible = check.Visible,
                    game_field_visible = game.Visible, server_field_visible = (Server ? serverFolder : address).Visible, combined = Combined,
                    client_tab = clientTab.Visible, server_tab = serverTab.Visible, editor_tab = editorTab.Visible,
                    player_name_field_visible = playerName.Visible, player_name_nonempty = !String.IsNullOrWhiteSpace(playerName.Text),
                    account_default_used = !Server && !playerNameEdited && playerName.Text == PlayerName.Default(),
                    install_button_visible = install.Visible, reset_button_visible = reset.Visible,
                    uninstall_button_visible = uninstall.Visible, server_installer = Server, powershell_used = false,
                    version_label_visible = version.Visible, version_label = version.Text,
                    progress_control_attached = progress.Parent == this && Controls.Contains(progress)
                })); close.Dispose(); Close();
            };
            close.Start();
        };
    }

    void SwitchTab(LauncherTab next) {
        if (currentTab == next || ServerOnly || worker.IsBusy || launching || updating) return;
        if (!Combined && (next == LauncherTab.Editor || next == LauncherTab.Server)) return;
        if (!ResolveAiEdits()) return;
        probeDelay.Stop(); CancelProbe();
        ++inspection;
        inspectingClient = false;
        installed = null;
        SuspendLayout();
        changingTab = true;
        try {
            if (next == LauncherTab.Server) {
                clientGame = game.Text; clientMessage = status.Text;
                game.Text = serverGame ?? clientGame;
                status.Text = serverMessage ?? "Choose an empty destination outside your game folder.";
            } else if (Server) {
                game.Enabled = browse.Enabled = true;
                serverGame = game.Text; serverMessage = status.Text;
                game.Text = clientGame; status.Text = clientMessage;
            }
            currentTab = next;
            ShowProduct();
            version.Text = PackageBuildLabel(Server);
            if (next == LauncherTab.Client) ScheduleProbe(250);
        } finally {
            changingTab = false;
            install.Enabled = true;
            if (Server) InspectHost();
            else if (Replays) RefreshReplays();
            else if (!Editor) RefreshClient();
            ResumeLayout();
            Invalidate(true);
        }
    }
    protected override bool ProcessCmdKey(ref Message msg, Keys keyData) {
        if (updating) {
            if (keyData==Keys.Escape) { CancelUpdate(); return true; }
            return base.ProcessCmdKey(ref msg,keyData);
        }
        if(dashboard && currentTab == LauncherTab.Client) {
            if(keyData==Keys.Escape && section==ClientSection.Changelog) {
                SelectSection(ClientSection.Play);playTab.Focus();
                return true;
            }
            var panel=section==ClientSection.Settings?practiceMenu:progressMenu;
            var sectionTab=section==ClientSection.Settings?settingsTab:progressionTab;
            if(panel.Visible && (panel.ContainsFocus || sectionTab.Focused || msg.HWnd==sectionTab.Handle) &&
               (keyData==Keys.PageDown || keyData==Keys.PageUp)) {
                int offset=-panel.AutoScrollPosition.Y+(keyData==Keys.PageDown?1:-1)*(panel.ClientSize.Height-32);
                panel.AutoScrollPosition=new Point(0,Math.Max(0,offset));
                return true;
            }
        }
        if (!ServerOnly && !worker.IsBusy && (keyData == (Keys.Control|Keys.Tab) ||
            keyData == (Keys.Control|Keys.Shift|Keys.Tab))) {
            var tabs = new[]{clientTab,serverTab,editorTab,replayTab};
            int step = (keyData & Keys.Shift) == 0 ? 1 : tabs.Length-1;
            SwitchTab(Combined ? (LauncherTab)(((int)currentTab+step)%tabs.Length) :
                      Replays ? LauncherTab.Client : LauncherTab.Replays);
            tabs[(int)currentTab].Focus();
            return true;
        }
        return base.ProcessCmdKey(ref msg,keyData);
    }

    bool HasGame() {
        try { return !String.IsNullOrWhiteSpace(game.Text) && File.Exists(Path.Combine(game.Text, "Battle Aces.exe")); }
        catch (ArgumentException) { return false; }
        catch (NotSupportedException) { return false; }
        catch (IOException) { return false; }
    }

    readonly Timer probeDelay = new Timer();
    readonly Timer activityRefresh = new Timer { Interval = 60000 };
    System.Threading.CancellationTokenSource activeProbe;
    bool probesEnabled;
    int selectedPort;
    string failedEndpoint;
    bool versionMismatch;
    bool ServerUnavailable {
        get { return !String.IsNullOrEmpty(failedEndpoint) && String.Equals(failedEndpoint,address.Text.Trim(),StringComparison.OrdinalIgnoreCase); }
    }
    // The first probe and the file inspection can finish in either order.
    void RetryIfOffline() {
        if (!probesEnabled || !ClientIdle || !ReadyToPlay() || !ServerUnavailable ||
            activeProbe != null || probeDelay.Enabled) return;
        probeDelay.Interval = 15000;
        probeDelay.Start();
    }
    static string Endpoint(string host, int port) {
        if (String.IsNullOrEmpty(host) || port == 47623) return host ?? "";
        return (host.Contains(":") ? "["+host+"]" : host) + ":" + port;
    }
    static bool ParseEndpoint(string input, out string host, out int gamePort) {
        host = input.Trim();
        gamePort = 47623;
        if (host.Length == 0) return true;
        int colon = host.LastIndexOf(':');
        if (colon >= 0 && (colon == host.IndexOf(':') || host.StartsWith("[") && host.IndexOf(']') == colon-1)) {
            if (!Int32.TryParse(host.Substring(colon+1), System.Globalization.NumberStyles.None,
                System.Globalization.CultureInfo.InvariantCulture, out gamePort) || gamePort < 1 || gamePort > 65535) return false;
            host = host.Substring(0,colon);
        }
        if (host.StartsWith("[") && host.EndsWith("]")) host = host.Substring(1,host.Length-2);
        return ServerCheck.Normalize(host) != null;
    }
    void CancelProbe() {
        activityRefresh.Stop();
        if (activeProbe != null) { activeProbe.Cancel(); activeProbe = null; }
    }
    void ShowResult(ServerCheck result) {
        // A retry in progress is not evidence that a failed server is back.
        // Keep the failure scoped to the address and port that were checked.
        bool differs = result.State=="Online" && !String.IsNullOrEmpty(result.Version) &&
            !String.IsNullOrEmpty(clientVersion) && !String.Equals(result.Version,clientVersion,StringComparison.Ordinal);
        if (differs || result.State == "Unreachable" || result.State == "Unavailable") {
            failedEndpoint = address.Text.Trim();
            versionMismatch = differs;
        } else if (result.State == "Online" || result.State == "Reachable") {
            failedEndpoint = null;
            versionMismatch = false;
        }
        bool canPlay = !ServerUnavailable;
        if (!Workspace && !changingTab && ClientIdle && ReadyToPlay() && (install.Enabled != canPlay || status.Text == ServerDownHint || status.Text == VersionMismatchHint)) {
            install.Enabled = canPlay;
            if ((!canPlay && !AiEdited()) || status.Text == ServerDownHint || status.Text == VersionMismatchHint)
                status.Text = PlayHint();
        }
        connection.Text = differs ? "Mismatch" : result.State;
        activity.Text = result.Activity;
        connection.ForeColor = !differs && result.State == "Online" ? Color.FromArgb(92,230,178) :
            result.State == "Checking..." ? Cyan : result.State == "Offline play" ? Muted : Gold;
        latency.Text = result.Ping < 0 ? "" : "Ping  " + result.Ping + " ms";
        remoteVersion.Text = result.State == "Reachable" ? "Version unavailable" :
            result.Version == "" ? "" : "Server  " + result.Version;
        remoteVersion.ForeColor=differs?Gold:White;
        if(differs)remoteVersion.Text="Client "+clientVersion+"    /    Server "+result.Version;
        if (result.State == "Unreachable") remoteVersion.Text = "Check address or retry";
        if (result.State == "Unavailable") remoteVersion.Text = "No game server response";
        if (result.State == "Invalid host") remoteVersion.Text = "Enter an IP or hostname";
        Invalidate();
    }
    void ScheduleProbe(int milliseconds) {
        if (Workspace || Server || !probesEnabled) return;
        probeDelay.Stop(); CancelProbe();
        check.Enabled = false;
        if (String.IsNullOrWhiteSpace(address.Text)) { ShowResult(new ServerCheck("Offline play")); return; }
        string host; int gamePort;
        if (!ParseEndpoint(address.Text,out host,out gamePort)) { ShowResult(new ServerCheck("Invalid host")); return; }
        ShowResult(new ServerCheck("Checking..."));
        probeDelay.Interval = milliseconds; probeDelay.Start();
    }
    async void RunProbe() {
        activityRefresh.Stop();
        probeDelay.Stop();
        string host; int port;
        if (Workspace || Server || worker.IsBusy || !ParseEndpoint(address.Text,out host,out port) || host.Length == 0) return;
        host = ServerCheck.Normalize(host);
        using (var request = new System.Threading.CancellationTokenSource()) {
            activeProbe = request;
            var token = request.Token;
            var query = System.Threading.Tasks.Task.Run(() => ServerCheck.Probe(host, port, token), token);
            try {
                var winner = await System.Threading.Tasks.Task.WhenAny(query, System.Threading.Tasks.Task.Delay(5000,token));
                if (activeProbe != request || IsDisposed) return;
                if (winner == query) {
                    var result = await query;
                    ShowResult(result);
                    if (result.Players >= 0) activityRefresh.Start();
                }
                else { request.Cancel(); ShowResult(new ServerCheck("Unreachable")); }
            } catch (Exception) {
                if (activeProbe == request && !IsDisposed) ShowResult(new ServerCheck("Unavailable"));
            } finally {
                if (activeProbe == request) {
                    activeProbe = null;
                    if (!IsDisposed) {
                        check.Enabled = true;
                        RetryIfOffline();
                    }
                }
            }
        }
    }

    void RefreshPlayerName() {
        if (Server || playerNameEdited) return;
        string value = PlayerName.Default();
        try {
            string path = Path.Combine(game.Text, ".battleaces-resurrection", "client-config.json");
            if (File.Exists(path) && new FileInfo(path).Length <= 32768) {
                var saved = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(File.ReadAllText(path));
                object name;
                if (saved.TryGetValue("display_name", out name) && name is string) value = (string)name;
            }
        } catch (Exception) { /* Backend validates config before writing; this is only a read-only preview. */ }
        loadingPlayerName = true;
        try { playerName.Text = value; } finally { loadingPlayerName = false; }
    }

    void RefreshServerAddress() {
        if (Server) return;
        int port = 47623;
        string value = DefaultServerHost;
        try {
            string path = Path.Combine(game.Text, ".battleaces-resurrection", "client-config.json");
            if (File.Exists(path) && new FileInfo(path).Length <= 32768) {
                var saved = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(File.ReadAllText(path));
                object host, savedPort;
                if (saved.TryGetValue("server_port", out savedPort) && savedPort is int &&
                    (int)savedPort > 0 && (int)savedPort <= 65535) port = (int)savedPort;
                if (saved.TryGetValue("server_host", out host) && host is string) value = (string)host;
            }
        } catch (Exception) { /* The backend validates saved settings; this only previews the host. */ }
        value = Endpoint(value,port);
        if (serverAddressEdited || address.Text == value) { ScheduleProbe(750); return; }
        loadingServerAddress = true;
        try { address.Text = value; } finally { loadingServerAddress = false; }
    }

    static string Quote(string value) {
        var result = new StringBuilder("\""); int slashes = 0;
        foreach (char ch in value) {
            if (ch == '\\') { slashes++; continue; }
            result.Append('\\', ch == '"' ? slashes * 2 + 1 : slashes); slashes = 0; result.Append(ch);
        }
        result.Append('\\', slashes * 2); return result.Append('"').ToString();
    }

    static object Field(Dictionary<string, object> fields, string key) {
        object value;
        return fields != null && fields.TryGetValue(key, out value) ? value : null;
    }

    static string ReadBuildLabel(Stream manifest, bool server) {
        using (var reader = new StreamReader(manifest, Encoding.UTF8, true, 4096, true)) {
            var buffer = new char[1024 * 1024 + 1];
            int count = reader.ReadBlock(buffer, 0, buffer.Length);
            if (count == buffer.Length) return "Version unavailable";
            var metadata = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(new string(buffer, 0, count));
            var versions = Field(metadata, "versions") as Dictionary<string, object>;
            var source = Field(metadata, "source") as Dictionary<string, object>;
            string version = Field(versions, "package") as string;
            if ((Field(metadata, "product") as string) != (server ? "server" : "client") ||
                version == null || !Regex.IsMatch(version, @"\A[A-Za-z0-9][A-Za-z0-9.+-]{0,63}\z")) return "Version unavailable";
            string revision = Field(source, "revision") as string;
            bool modified = (Field(source, "dirty") as bool?) == true;
            if (revision == null || !Regex.IsMatch(revision, @"\A[0-9a-f]{40}\z")) return "Version " + version;
            return "Version " + version + " (build " + revision.Substring(0, 7) + (modified ? ", modified" : "") + ")";
        }
    }

    static string PackageBuildLabel(bool server) {
        try {
            using (Stream payload = OpenPackage(server)) {
                if (payload == null) {
                    using (Stream manifest = File.OpenRead(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, PackageManifest)))
                        return ReadBuildLabel(manifest,server);
                }
                using (var archive = new ZipArchive(payload, ZipArchiveMode.Read)) {
                    var entry = archive.GetEntry(PackageFolder(server) + "/" + PackageManifest);
                    if (entry != null) {
                        using (Stream manifest = entry.Open()) return ReadBuildLabel(manifest,server);
                    }
                }
            }
        } catch (IOException) { }
          catch (UnauthorizedAccessException) { }
          catch (InvalidDataException) { }
          catch (ArgumentException) { }
          catch (InvalidOperationException) { }
        return "Version unavailable";
    }

    static string PackageRoot(bool server) {
        string folder = AppDomain.CurrentDomain.BaseDirectory;
        using (Stream payload = OpenPackage(server)) {
            if (payload == null) {
                if (Combined) throw new Exception("Missing setup package.");
                if (File.Exists(Path.Combine(folder, "program", "runtime", "python.exe"))) return folder;
                throw new Exception("Extract the full ZIP, then run Battle Aces Launcher.exe.");
            }
            string root = Path.Combine(Path.GetTempPath(), "BattleAces-Setup-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(root);
            using (var archive = new ZipArchive(payload, ZipArchiveMode.Read)) {
                long total = 0;
                if (archive.Entries.Count > 2048) throw new Exception("Invalid launcher payload.");
                foreach (ZipArchiveEntry entry in archive.Entries) {
                    total += entry.Length;
                    if (!entry.FullName.StartsWith(PackageFolder(server) + "/",StringComparison.Ordinal) ||
                        total > 128L*1024*1024 || entry.FullName.IndexOf('\\') >= 0) throw new Exception("Invalid launcher payload.");
                    string path = Path.GetFullPath(Path.Combine(root, entry.FullName.Replace('/', Path.DirectorySeparatorChar)));
                    if (!path.StartsWith(root + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase) || entry.FullName.IndexOf(':') >= 0) throw new Exception("Invalid launcher payload path.");
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    using (Stream input = entry.Open()) using (Stream output = new FileStream(path, FileMode.CreateNew)) input.CopyTo(output);
                }
            }
            return Path.Combine(root, PackageFolder(server));
        }
    }

    void RunInstall(object sender, DoWorkEventArgs args) {
        string package = PackageRoot(Server), request = Path.GetTempFileName();
        try {
            var values = new Dictionary<string,string> {
                {"game_directory", selectedGame}, {Server ? "server_directory" : "server_host", selectedAddress}
            };
            if (!Server && !resetRequested && !uninstallRequested) {
                if (applyingUpdate) values.Add("keep_settings","yes");
                values.Add("display_name", selectedPlayerName);
                if (selectedAddress.Length > 0) values.Add("server_port", selectedPort.ToString(System.Globalization.CultureInfo.InvariantCulture));
            }
            File.WriteAllText(request, new JavaScriptSerializer().Serialize(values), new UTF8Encoding(false));
            var info = new ProcessStartInfo(Path.Combine(package, "program", "runtime", "python.exe"));
            info.Arguments = "-I -B -m " + (Server ? "tools.package_server install-server" : "tools.package_client " + (uninstallRequested ? "uninstall-game" : resetRequested ? "reset-deck" : "install-game")) + " --request " + Quote(request);
            info.UseShellExecute = false; info.CreateNoWindow = true;
            info.RedirectStandardOutput = info.RedirectStandardError = true;
            using (var process = new Process()) {
                process.StartInfo = info;
                process.ErrorDataReceived += delegate(object source, DataReceivedEventArgs e) {
                    if (!String.IsNullOrWhiteSpace(e.Data) && IsHandleCreated) BeginInvoke((Action)delegate { status.Text = e.Data; });
                };
                process.Start(); process.BeginErrorReadLine();
                string output = process.StandardOutput.ReadToEnd(); process.WaitForExit();
                if (process.ExitCode != 0) {
                    string message = "Installation failed. Check the game folder and available disk space.";
                    try { var parsed = new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(output); if (parsed.ContainsKey("error")) message = (string)parsed["error"]; } catch { }
                    throw new Exception(message);
                }
            }
            if (!resetRequested && !uninstallRequested) {
                if(Server)args.Result=Path.Combine(Path.GetFullPath(selectedAddress),"Start Server.exe");
                else {
                    try { args.Result=ClientLauncher.Publish(selectedGame,PackageDigest(false).Substring(0,20)); }
                    catch(Exception error) {
                        throw new IOException("The patch was installed but the launcher could not be saved. " +
                            "Run setup again to repair the shortcut. " + error.Message,error);
                    }
                }
            }
        } finally { File.Delete(request); }
    }

    // Use one name for every filename, build and copy in this Windows session.
    // Creating the event elects the owner atomically. A second launch during
    // construction leaves a pending signal until the first window is shown.
    const string LauncherEvent = @"Local\BattleAcesResurrection.Installer.Show";
    static void RunLauncher(string name, Func<Form> create) {
        bool owner;
        using (var show = new System.Threading.EventWaitHandle(false,
                System.Threading.EventResetMode.AutoReset, name, out owner)) {
            if (!owner) {
                show.Set();
                return;
            }
            RunOwner(show,create(),null);
        }
    }

    static void RunOwner(System.Threading.EventWaitHandle show, Form form, System.Threading.EventWaitHandle ready) {
        using (form) {
            System.Threading.RegisteredWaitHandle listener = null;
            form.Shown += delegate {
                listener = System.Threading.ThreadPool.RegisterWaitForSingleObject(show, delegate {
                    try {
                        form.BeginInvoke((Action)delegate {
                            if (form.IsDisposed || form.Disposing) return;
                            if (form.WindowState == FormWindowState.Minimized)
                                form.WindowState = FormWindowState.Normal;
                            form.Activate();
                        });
                    } catch (InvalidOperationException) { /* The window closed during activation. */ }
                }, null, System.Threading.Timeout.Infinite, false);
            };
            if (ready != null) form.Shown += delegate { ready.Set(); };
            try { Application.Run(form); }
            finally { if (listener != null) listener.Unregister(null); }
        }
    }

    [STAThread] static void Main(string[] args) {
        Application.EnableVisualStyles(); Application.SetCompatibleTextRenderingDefault(false);
        if (args.Length == 3 && args[0] == "--apply-update") {
            try { ApplyUpdate(args[1],args[2]); }
            catch (Exception) { Environment.ExitCode=1; }
            return;
        }
        try {
#if EDITOR_DESKTOP
            if (args.Length == 1 && args[0] == "--map-editor") { RunEditor(); return; }
#endif
            if (args.Length == 3 && args[0] == "--name-smoke") {
                var serializer = new JavaScriptSerializer();
                string[] inputs = serializer.Deserialize<string[]>(File.ReadAllText(args[1]));
                File.WriteAllText(args[2], serializer.Serialize(Array.ConvertAll(inputs, PlayerName.Clean))); return;
            }
            if (args.Length == 4 && args[0] == "--shortcut-smoke") {
                try {
                    string path = DesktopShortcut.Create(args[1], args[2], ServerOnly);
                    File.WriteAllText(args[3], new JavaScriptSerializer().Serialize(new { created = true, shortcut = path }));
                } catch (Exception error) {
                    File.WriteAllText(args[3], new JavaScriptSerializer().Serialize(new { created = false, error = error.Message }));
                    Environment.ExitCode = 1;
                }
                return;
            }
            if (args.Length == 3 && args[0] == "--ui-name-smoke") {
                var serializer = new JavaScriptSerializer();
                var input = serializer.Deserialize<Dictionary<string,string>>(File.ReadAllText(args[1]));
                using (var form = new Installer(null)) {
                    form.game.Text = input["game_directory"];
                    string saved = form.playerName.Text;
                    form.game.Text = input["other_game_directory"];
                    string other = form.playerName.Text;
                    form.playerName.Text = input["chosen_name"];
                    form.game.Text = input["game_directory"];
                    form.Show(); form.Refresh();
                    File.WriteAllText(args[2], serializer.Serialize(new {
                        shown = form.Visible, saved_name = saved, other_saved_name = other, chosen_name = form.playerName.Text,
                        player_name_visible = form.playerName.Visible, edited_name_retained = form.playerNameEdited
                    })); form.Close();
                }
                return;
            }
            if (args.Length == 3 && args[0] == "--ui-address-smoke") {
                var serializer = new JavaScriptSerializer();
                var input = serializer.Deserialize<Dictionary<string,string>>(File.ReadAllText(args[1]));
                using (var form = new Installer(null)) {
                    string initial = form.address.Text;
                    form.game.Text = input["game_directory"];
                    string saved = form.address.Text;
                    form.game.Text = input["other_game_directory"];
                    string other = form.address.Text;
                    form.address.Text = "";
                    form.game.Text = input["game_directory"];
                    File.WriteAllText(args[2], serializer.Serialize(new {
                        initial_host = initial, saved_host = saved, other_host = other,
                        manually_cleared_host = form.address.Text, manual_choice_retained = form.serverAddressEdited
                    }));
                }
                return;
            }
            if (args.Length == 2 && (args[0] == "--verify-payload" || (Combined && args[0] == "--verify-server-payload"))) {
                bool server = ServerOnly || args[0] == "--verify-server-payload";
                string package = PackageRoot(server);
                var info = new ProcessStartInfo(Path.Combine(package, "program", "runtime", "python.exe"));
                info.Arguments = "-I -B -m " + (server ? "tools.package_server" : "tools.package_client") + " verify"; info.UseShellExecute = false; info.CreateNoWindow = true;
                info.RedirectStandardOutput = info.RedirectStandardError = true;
                using (var process = Process.Start(info)) {
                    string output = process.StandardOutput.ReadToEnd(), error = process.StandardError.ReadToEnd(); process.WaitForExit();
                    File.WriteAllText(args[1], new JavaScriptSerializer().Serialize(new {
                        verified = process.ExitCode == 0, package_root = package,
                        exit_code = process.ExitCode, stdout = output, stderr = error
                    })); Environment.ExitCode = process.ExitCode;
                }
                return;
            }
            string smoke = args.Length == 2 && args[0] == "--ui-smoke" ? args[1] : null;
            bool preview = args.Length == 2 && (args[0] == "--render-preview" ||
                args[0] == "--render-server-preview" || args[0] == "--render-editor-preview");
            if (smoke == null && !preview) {
                RunLauncher(LauncherEvent, () => new Installer(null, args.Length == 0));
                return;
            }
            using (var form = new Installer(smoke)) {
                if (preview) {
                    if (args[0] == "--render-server-preview") form.SwitchTab(LauncherTab.Server);
                    form.game.Text = @"D:\Battle Aces"; form.serverFolder.Text = @"D:\Battle Aces Server"; form.address.Text = "";
                    if (!form.Server) form.playerName.Text = "Commander";
                    if (!form.Server) { form.check.Enabled = false; form.ShowResult(new ServerCheck("Offline play")); }
                    if (args[0] == "--render-editor-preview") form.SwitchTab(LauncherTab.Editor);
                    form.Show(); form.Refresh();
                    using (var bitmap = new Bitmap(form.Width, form.Height)) { form.DrawToBitmap(bitmap, new Rectangle(0,0,form.Width,form.Height)); bitmap.Save(args[1]); }
                    form.Close();
                } else Application.Run(form);
            }
        } catch (Exception error) { MessageBox.Show(error.Message, WindowTitle, MessageBoxButtons.OK, MessageBoxIcon.Error); Environment.ExitCode = 1; }
    }
}
