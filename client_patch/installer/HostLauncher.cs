using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Reflection;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

internal sealed partial class Installer {
    readonly ComboBox network = new ComboBox();
    readonly NumericUpDown gamePort = new NumericUpDown(), rooms = new NumericUpDown();
    readonly ActionButton copyHost = new ActionButton(), useHost = new ActionButton(), refreshHost = new ActionButton();
    readonly ActionButton restartHost = new ActionButton();
    bool restartAfterStop;
    int hostPlayers=-1;
    string liveSummary="";
    Label hostState, joinAddress, hostHelp;
    readonly Timer folderDelay = new Timer();
    enum HostState { New, Checking, Invalid, Installed, Starting, Running, Stopping }
    HostState hostStateValue;
    int folderCheck;
    bool closeAfterStop, saveHostPreferences;
    string hostDetail, activeEndpoint;
    System.Threading.CancellationTokenSource hostStop;
    static readonly string Preferences = Path.Combine(Environment.GetFolderPath(
        Environment.SpecialFolder.LocalApplicationData),"BattleAcesResurrection","launcher-lan.json");

    sealed class NetworkChoice {
        internal string Address, Name;
        public override string ToString() { return Name+"   /   "+Address; }
    }

    void NumberInput(NumericUpDown input, string title, int x, int maximum, int value) {
        Caption(title,x,322,150,19,Muted,14,true);
        input.Minimum=1; input.Maximum=maximum; input.Value=value;
        input.Font=Face(18,true); input.AccessibleName=title;
        input.BackColor=Input; input.ForeColor=White; input.BorderStyle=BorderStyle.None;
        input.SetBounds(x+12,352,136,27); Controls.Add(input);
    }

    void LayoutHost() {
        Caption("HOST STATUS",32,411,168,22,Muted,14,true);
        hostState=Caption("",208,410,348,24,Cyan,16,true,true);
        joinAddress=Caption("",31,441,374,40,White,23,true);
        joinAddress.AutoEllipsis=true;
        Place(copyHost,"COPY ADDRESS",411,442,145,37);
        hostHelp=Caption("",32,485,527,49,Muted,14);
        hostHelp.TextAlign=ContentAlignment.TopLeft;
        Caption("NETWORK ADAPTER",612,244,340,20,Muted,14,true);
        network.AccessibleName="Network adapter";
        network.DropDownStyle=ComboBoxStyle.DropDownList;
        network.FlatStyle=FlatStyle.Flat; network.BackColor=Input; network.ForeColor=White;
        network.Font=Face(16); network.DrawMode=DrawMode.OwnerDrawFixed; network.ItemHeight=28;
        network.DrawItem += delegate(object sender, DrawItemEventArgs e) {
            if (e.Index<0) return;
            bool hot=(e.State & DrawItemState.Selected)!=0 && network.DroppedDown;
            using (var b=new SolidBrush(hot ? Line : Input)) e.Graphics.FillRectangle(b,e.Bounds);
            var text=e.Bounds;
            text.X+=6; text.Width-=10;
            TextRenderer.DrawText(e.Graphics,network.Items[e.Index].ToString(),network.Font,text,network.Enabled ? White : Muted,
                TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);
        };
        network.SetBounds(614,270,347,34);
        network.DropDownWidth=410; Controls.Add(network);
        NumberInput(gamePort,"GAME PORT",612,65535,47623);
        NumberInput(rooms,"MAX ROOMS",800,64,4);
        Caption("HOW TO JOIN",612,396,340,23,Cyan,15,true);
        var guide=Caption("On each PC, open Client > Play. Paste the shared address, then select Save Changes and Play. Keep the host launcher open during the match.",
            612,424,353,107,White,15);
        guide.TextAlign=ContentAlignment.TopLeft;
        Place(refreshHost,"REFRESH NETWORKS",34,599,195,34);
        Place(restartHost,"RESTART SERVER",425,599,175,34);
        Place(useHost,"USE ON THIS PC",241,599,172,34);
        network.TabIndex=6; gamePort.TabIndex=7; rooms.TabIndex=8;
        copyHost.TabIndex=9; refreshHost.TabIndex=10; useHost.TabIndex=11;
    }

    string HostIP {
        get { return ((NetworkChoice)network.SelectedItem).Address; }
    }

    void Networks(string previous) {
        var choices = new List<NetworkChoice>();
        try {
            foreach (var nic in NetworkInterface.GetAllNetworkInterfaces()) {
                if (nic.OperationalStatus!=OperationalStatus.Up) continue;
                var properties=nic.GetIPProperties();
                foreach(var entry in properties.UnicastAddresses) {
                    if (entry.Address.AddressFamily!=AddressFamily.InterNetwork) continue;
                    byte[] ip=entry.Address.GetAddressBytes();
                    if (ip[0]!=10 && !(ip[0]==172 && ip[1]>=16 && ip[1]<=31) && !(ip[0]==192 && ip[1]==168)) continue;
                    string name=nic.Name;
                    if (name.Length>18) name=name.Substring(0,16)+"…";
                    var choice=new NetworkChoice { Address=entry.Address.ToString(), Name=name };
                    if (properties.GatewayAddresses.Count>0) choices.Insert(0,choice);
                    else choices.Add(choice);
                }
            }
        } catch (NetworkInformationException) { }
        choices.Add(new NetworkChoice { Address="127.0.0.1", Name="This PC only" });
        network.Items.Clear();
        foreach (var choice in choices) network.Items.Add(choice);
        network.SelectedIndex=Math.Max(0,choices.FindIndex(item=>item.Address==previous));
    }

    void SetupHost(bool interactive) {
        saveHostPreferences=interactive;
        string folder="", preferred=null;
        if (interactive) {
            folder=DesktopShortcut.CurrentGame(true);
            // Leave 47624 available for a standalone server's dashboard.
            try {
                var used=new HashSet<int>();
                foreach (var listener in IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners())
                    used.Add(listener.Port);
                if (used.Contains(47623)) {
                    for (int p=47625;p<=47645;p++) if (!used.Contains(p)) { gamePort.Value=p; break; }
                }
            } catch (NetworkInformationException) { }
            try {
                var saved=ReadState(Preferences,16384);
                string last=Field(saved,"folder") as string;
                if (folder==null && LocalDirectory(last) && Directory.Exists(last)) folder=last;
                if (last!=null && String.Equals(folder,last,StringComparison.OrdinalIgnoreCase)) {
                    preferred=Field(saved,"address") as string;
                    gamePort.Value=(int)Field(saved,"port");
                    rooms.Value=(int)Field(saved,"rooms");
                }
            } catch (Exception) { /* Missing or outdated preferences use the form defaults. */ }
            if (folder==null) folder=Path.Combine(Path.GetDirectoryName(Preferences),"LAN Server");
        }
        serverFolder.Text=folder;
        Networks(preferred);
        network.SelectedIndexChanged += delegate { if (network.SelectedIndex>=0) DisplayHost(); };
        gamePort.ValueChanged += delegate { DisplayHost(); };
        restartHost.Click += delegate {
            if (hostStateValue==HostState.Running) RequestStop(false,true);
        };
        refreshHost.Click += delegate { Networks(HostIP); InspectHost(); };
        copyHost.Click += delegate {
            try { Clipboard.SetText(activeEndpoint); status.Text="Address copied. Share it with the other players."; }
            catch (System.Runtime.InteropServices.ExternalException) { status.Text="Clipboard busy. Copy the address shown above."; }
        };
        useHost.Click += delegate {
            if (hostStateValue!=HostState.Running || launching) return;
            SwitchTab(LauncherTab.Client);
            if (Server) return;
            address.Text=activeEndpoint;
            if (installed!=null && !ReadyToPlay()) status.Text="Select Save Changes to use this server address.";
        };
        serverFolder.TextChanged += delegate {
            if (!Server || Hosting()) return;
            ++folderCheck;
            folderDelay.Stop(); folderDelay.Start();
            HostStage(HostState.Checking,"Checking the server folder...");
        };
        folderDelay.Interval=350;
        folderDelay.Tick += delegate { folderDelay.Stop(); InspectHost(); };
        FormClosing += ConfirmHostClose;
        Disposed += delegate { folderDelay.Dispose(); };
        if (Server) Shown += delegate { InspectHost(); };
    }

    void RememberHost() {
        if (!saveHostPreferences) return;
        try {
            Directory.CreateDirectory(Path.GetDirectoryName(Preferences));
            var data=new JavaScriptSerializer().Serialize(new { folder=serverFolder.Text.Trim(),
                address=HostIP, port=(int)gamePort.Value, rooms=(int)rooms.Value });
            File.WriteAllText(Preferences,data,new UTF8Encoding(false));
        } catch (Exception) { hostDetail+=" Settings could not be saved."; }
    }

    static bool LocalDirectory(string root) {
        return !String.IsNullOrWhiteSpace(root) && Path.IsPathRooted(root) && root.Length>=3 &&
            root[1]==':' && (root[2]=='\\' || root[2]=='/');
    }

    // Only launch the embedded build or a reviewed, manifest-pinned server.
    const string Stable050="d62e67cb6a4fd804633fc0ef4d929980c87bb56a80da483959fc0c8df55fa434";
    const string PreviewMaps051="f6f7bded1731c925a35d805e74441f61a658b8ebd428ccedc4f677d66a8a907d";
    const string Preview051="12528d47c2dea6b34e308f8f8d12c74f9c552d5a9755c2221674d2a7be8d411d";
    const string PreviewProfiles051="d63186fb2994436c946d0be0cba48716598a79960401a57822c9b7add0ba53a7";
    static bool InspectServer(string root) {
        if (!LocalDirectory(root)) throw new IOException();
        if (!Directory.Exists(root) && !File.Exists(root)) return false;
        if ((File.GetAttributes(root) & FileAttributes.ReparsePoint)!=0) throw new IOException();
        using (var items=Directory.EnumerateFileSystemEntries(root).GetEnumerator())
            if (!items.MoveNext()) return false;
        string manifest=Path.Combine(root,PackageManifest);
        if (!MatchesFile(manifest,PackageDigest(true)) && !MatchesFile(manifest,Stable050) &&
            !MatchesFile(manifest,Preview051) && !MatchesFile(manifest,PreviewMaps051) &&
            !MatchesFile(manifest,PreviewProfiles051)) throw new InvalidDataException();
        var meta=ReadState(manifest,1024*1024);
        var files=Field(meta,"files") as Dictionary<string,object>;
        if (Field(meta,"product") as string!="server" || files==null || !files.ContainsKey("program/runtime/python.exe") ||
            !files.ContainsKey("program/app/tools/package_server.py") || !files.ContainsKey("Start Server.exe") ||
            !File.Exists(Path.Combine(root,"assets","build-37822","asset-manifest.json"))) throw new InvalidDataException();
        // Recheck the full interpreter tree before it gets a chance to load
        // a module. Never follow a junction out of the selected package.
        var directories=new Stack<string>();
        directories.Push(Path.Combine(root,"program"));
        while (directories.Count>0) {
            string dir=directories.Pop();
            if ((File.GetAttributes(dir) & FileAttributes.ReparsePoint)!=0) throw new InvalidDataException();
            foreach (string member in Directory.EnumerateFileSystemEntries(dir)) {
                FileAttributes attributes=File.GetAttributes(member);
                if ((attributes & FileAttributes.ReparsePoint)!=0) throw new InvalidDataException();
                if ((attributes & FileAttributes.Directory)!=0) directories.Push(member);
                else if (!files.ContainsKey(member.Substring(root.Length).TrimStart('\\').Replace('\\','/')))
                    throw new InvalidDataException();
            }
        }
        foreach (var pair in files) {
            string file=Path.Combine(root,pair.Key.Replace('/','\\'));
            if (!MatchesFile(file,Field(pair.Value as Dictionary<string,object>,"sha256") as string))
                throw new InvalidDataException();
        }
        return true;
    }

    bool Hosting() {
        return hostStateValue==HostState.Starting || hostStateValue==HostState.Running || hostStateValue==HostState.Stopping;
    }

    void LockHostOptions(bool locked) {
        serverFolder.Enabled=destination.Enabled=network.Enabled=gamePort.Enabled=rooms.Enabled=refreshHost.Enabled=!locked;
    }

    void HostStage(HostState state, string detail) {
        hostStateValue=state; hostDetail=detail; DisplayHost();
    }

    void DisplayHost() {
        bool live=hostStateValue==HostState.Running, busy=Hosting();
        serverTab.Text=live ? "SERVER  •" : "SERVER";
        if (!Server || worker.IsBusy) return;
        bool installed=hostStateValue==HostState.Installed;
        string ip=HostIP;
        LockHostOptions(busy);
        game.Enabled=browse.Enabled=!busy && !installed;
        install.Text=live ? "STOP SERVER" : installed ? "START SERVER" :
            hostStateValue==HostState.Starting ? "STARTING..." :
            hostStateValue==HostState.Stopping ? "STOPPING..." : "INSTALL SERVER";
        install.Enabled=live || installed || hostStateValue==HostState.New;
        hostState.Text=live ? "Online" : installed ? "Ready to start" :
            hostStateValue==HostState.Checking ? "Checking..." : hostStateValue==HostState.Invalid ? "Check folder" :
            busy ? "Please wait" : "Not installed";
        hostState.ForeColor=live ? Color.FromArgb(92,230,178) : hostStateValue==HostState.Invalid ? Gold : Cyan;
        restartHost.Enabled=live;
        copyHost.Enabled=live;
        useHost.Visible=Combined;
        useHost.Enabled=live;
        joinAddress.Text=live ? activeEndpoint : Endpoint(ip,(int)gamePort.Value);
        hostHelp.Text=ip=="127.0.0.1" ? "This PC only. Select a LAN adapter to host for other computers." :
            "Use this address on the same network. Allow the server on private networks if Windows asks. UPnP is off.";
        if (live && liveSummary.Length!=0) hostHelp.Text=liveSummary;
        status.Text=hostDetail;
    }

    void InspectHost() {
        folderDelay.Stop();
        if (!Server || worker.IsBusy) return;
        if (Hosting()) { DisplayHost(); return; }
        string folder=serverFolder.Text.Trim().Replace('/','\\');
        int checkId=++folderCheck;
        const string fresh="Choose your game and a separate empty folder, then install the server.";
        if (folder.Length==0) { HostStage(HostState.New,fresh); return; }
        HostStage(HostState.Checking,"Checking the server folder...");
        Task.Run(()=>{
            bool? found;
            try { found=InspectServer(folder); }
            catch (Exception) { found=null; }
            OnForm(()=>{
                if (!Server || IsDisposed || checkId!=folderCheck || worker.IsBusy) return;
                if (!found.HasValue) HostStage(HostState.Invalid,"Select a matching installed server with game data or a new empty local folder. Existing files are preserved.");
                else HostStage(found.Value ? HostState.Installed : HostState.New, found.Value ?
                    "Choose the adapter, port and room limit, then select Start Server." : fresh);
            });
        });
    }

    bool HandleHostAction() {
        if (hostStateValue==HostState.New) return false;
        if (hostStateValue==HostState.Running) RequestStop(false);
        else if (hostStateValue==HostState.Installed) StartHost();
        return true;
    }

    void ConfirmHostClose(object sender,FormClosingEventArgs e) {
        if (!Hosting() || e.Cancel || worker.IsBusy) return;
        e.Cancel=true;
        if (hostStateValue!=HostState.Stopping) RequestStop(true);
    }

    void RequestStop(bool closing,bool restart=false) {
        string warning=hostPlayers<0 ? "Stopping this server disconnects any players. " :
            "Players connected at last check: "+hostPlayers+". Stopping disconnects everyone. ";
        if (MessageBox.Show(this,warning+
            (restart ? "Restart this LAN server now?" : closing ? "Stop it and close the launcher?" : "Stop it now?"),
            restart ? "Restart LAN server" : "Stop LAN server",
            MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return;
        if (!Hosting() || hostStateValue==HostState.Stopping) return;
        restartAfterStop=restart;
        StopHost(closing);
    }

    void StopHost(bool closing) {
        if (!Hosting()) return;
        closeAfterStop=closing;
        HostStage(HostState.Stopping,"Stopping the server and saving player data...");
        hostStop.Cancel();
    }

    static ProcessStartInfo HostStartInfo(string folder,string ip,int port,int limit) {
        string script;
        using (var reader=new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream("BattleAces.HostSession")))
            script=reader.ReadToEnd();
        // The session code is a fixed assembly resource. Pass the validated
        // adapter and numbers separately to the verified isolated runtime.
        return new ProcessStartInfo(Path.Combine(folder,"program","runtime","python.exe")) {
            Arguments="-I -B -u -c "+Quote(script)+" "+Quote(ip)+" "+port+" "+limit,
            WorkingDirectory=folder, UseShellExecute=false, CreateNoWindow=true,
            RedirectStandardInput=true, RedirectStandardOutput=true, RedirectStandardError=true
        };
    }

    static bool PortInUse(string ip,int port) {
        try {
            var selected=IPAddress.Parse(ip);
            foreach (var listener in IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners())
                if (listener.Port==port && (listener.Address.Equals(IPAddress.Any) ||
                    listener.Address.Equals(selected))) return true;
        } catch (NetworkInformationException) { }
        return false; // HostSession also checks the exclusive bind before starting.
    }

    static bool ReadHostStatus(string line,out int players,out string summary) {
        players=-1; summary="";
        if (line.Length>100) return false;
        var parts=line.Split(' ');
        int starting,active,elapsed,code;
        if (parts.Length!=6 || parts[0]!="BA_LAN_STATUS" || !Int32.TryParse(parts[1],out players) ||
            !Int32.TryParse(parts[2],out starting) || !Int32.TryParse(parts[3],out active) ||
            !Int32.TryParse(parts[4],out elapsed) || !Int32.TryParse(parts[5],out code) ||
            players<0 || players>136 || starting<0 || active<0 || starting>64 || active>64 ||
            starting+active>64 || elapsed< -1 || elapsed>3600000 || code<0 || code>6) return false;
        string[] advice={
            "Share the address on your LAN. Keep the launcher open.",
            "Last start timed out. Check disk activity and retry.",
            "Map loading timed out. Check both clients and retry.",
            "Player input stalled. Check the network and reconnect.",
            "Simulation failed. Check server files and retry.",
            "A player disconnected. Rejoin the lobby to retry.",
            "A match ended early. Check server logs before retrying."
        };
        summary="Players "+players+"    Starting "+starting+"    Active "+active+
            (elapsed<0?"":"    Last start "+elapsed+" ms")+Environment.NewLine+advice[code];
        return true;
    }

    void StartHost() {
        string folder=serverFolder.Text.Trim().Replace('/','\\'), ip=HostIP;
        int port=(int)gamePort.Value, limit=(int)rooms.Value;
        if (Hosting()) return;
        if (PortInUse(ip,port)) {
            HostStage(HostState.Installed,"Port "+port+" is in use on this address. Choose a free port or stop the other host in its launcher.");
            return;
        }
        liveSummary="";hostPlayers=-1;
        activeEndpoint=Endpoint(ip,port);
        HostStage(HostState.Starting,"Checking the server and loading game data...");
        var owner = new System.Threading.CancellationTokenSource();
        hostStop=owner;
        Task.Run(()=>{
            string error="Could not start the server. Check its files, network adapter and port.";
            try {
                if (!InspectServer(folder)) throw new InvalidDataException();
                if (owner.IsCancellationRequested) { error=null; return; }
                using (var process=new Process()) {
                    process.StartInfo=HostStartInfo(folder,ip,port,limit);
                    process.Start();
                    process.BeginErrorReadLine();
                    using (owner.Token.Register(()=>{
                        try { process.StandardInput.Close(); } catch (IOException) { }
                    })) {
                        string line;
                        while ((line=process.StandardOutput.ReadLine())!=null) {
                            if (line=="BA_LAN_READY") {
                                error="Server exited unexpectedly. Check the server logs before restarting.";
                                OnForm(()=>{
                                    if (hostStop!=owner || hostStateValue!=HostState.Starting) return;
                                    hostDetail="Server running. Keep the launcher open. Minimize it or switch to Client to play.";
                                    RememberHost();
                                    HostStage(HostState.Running,hostDetail);
                                });
                            }
                            if (line.StartsWith("BA_LAN_STATUS ",StringComparison.Ordinal)) {
                                string summary;int players;
                                if (ReadHostStatus(line,out players,out summary)) OnForm(()=>{
                                    if (hostStop!=owner || hostStateValue!=HostState.Running) return;
                                    hostPlayers=players;liveSummary=summary;
                                    if (Server) hostHelp.Text=summary;
                                });
                            }
                            if (line.StartsWith("BA_LAN_ERROR ",StringComparison.Ordinal)) error=line.Substring(13);
                        }
                        process.WaitForExit();
                        if (process.ExitCode==0 && owner.IsCancellationRequested) error=null;
                    }
                }
            } catch (Exception) {
                error="Server could not start or lost its connection. Check the installation and port.";
            } finally {
                OnForm(()=>{
                    hostStop=null;
                    owner.Dispose();
                    HostStage(HostState.Installed,error ?? "Server stopped. Player data is saved.");
                    bool restart=restartAfterStop && !closeAfterStop && error==null;
                    restartAfterStop=false;
                    if (closeAfterStop && error==null) Close();
                    closeAfterStop=false;
                    if (restart && !IsDisposed) StartHost();
                });
            }
        });
    }
}
