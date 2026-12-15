using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Text;
using System.Windows.Forms;
using System.Web.Script.Serialization;

internal sealed partial class Installer {
    readonly ActionButton playTab=new ActionButton(), changelogTab=new ActionButton(), serverList=new ActionButton();
    readonly PictureBox leagueBadge=new PictureBox();
    readonly Panel xpTrack=new Panel(), xpFill=new Panel();
    Label leagueTitle, leagueName, leagueRating, passTitle, passTier, passProgress, passNext;
    readonly List<Control> playSummary=new List<Control>();
    readonly ContextMenuStrip serverMenu=new ContextMenuStrip();
    readonly List<string> recentServers=new List<string>();
    string badgeGame, clientVersion;
    int badgeIndex=-1, passXP=-1;
    const int TierXp=5500, TierCount=20;
    static readonly string[] Leagues={"Iron","Bronze","Silver","Gold","Platinum","Emerald","Diamond","Legend"};

    void SetupPlay() {
        // Read the package version once. Switching to Server changes the header.
        string[] parts=version.Text.Split(' ');
        clientVersion=parts.Length>1 && parts[1]!="unavailable"?parts[1]:"";
        Place(serverList,"",0,0,42,40);
        serverList.Glyph=ActionButton.WindowIcon.DropDown;
        serverList.AccessibleName="Choose a recent server";
        serverList.Click+=delegate { ShowServers(); };
        address.KeyDown+=delegate(object sender,KeyEventArgs e) {
            if(e.KeyCode==Keys.Down && !address.ReadOnly) {
                e.SuppressKeyPress=true;
                ShowServers();
            }
        };
        serverMenu.ShowImageMargin=false;
        serverMenu.BackColor=Input;serverMenu.ForeColor=White;
        serverMenu.Renderer=new ServerMenuRenderer();
        var first=Controls.Count;
        leagueBadge.SizeMode=PictureBoxSizeMode.Zoom;
        leagueBadge.SetBounds(608,295,108,104);
        leagueBadge.TabStop=false;
        Controls.Add(leagueBadge);
        leagueTitle=Caption("CURRENT LEAGUE",740,298,220,20,Muted,14,true);
        leagueName=Caption("",739,319,224,43,White,31,true);
        leagueRating=Caption("",740,363,218,28,Cyan,20,true);
        passTitle=Caption("WARPATH",605,426,180,26,White,18,true);
        passTier=Caption("",786,426,174,26,Gold,16,true,true);
        xpTrack.BackColor=Line;xpFill.BackColor=Gold;
        xpTrack.SetBounds(606,463,354,9);
        xpTrack.Controls.Add(xpFill);Controls.Add(xpTrack);
        xpTrack.SizeChanged+=delegate{SizeXpBar();};
        passNext=Caption("",605,480,162,28,Muted,14);
        passProgress=Caption("",767,480,195,28,White,15,true,true);
        for(int i=first;i<Controls.Count;i++) {
            var control=Controls[i];
            if(control!=xpTrack)control.BackColor=Base;
            playSummary.Add(control);
        }
    }
    void SizeXpBar() {
        int value=passXP==TierXp*TierCount?TierXp:Math.Max(0,passXP)%TierXp;
        xpFill.SetBounds(0,0,xpTrack.ClientSize.Width*value/TierXp,xpTrack.ClientSize.Height);
    }
    void DisplayWarpath(int xp) {
        passXP=xp;
        bool complete=xp==TierCount*TierXp;
        passTier.Text=xp<0?"Unavailable":"Tier "+(xp/TierXp)+" / "+TierCount;
        passNext.Text=xp<0?"":complete?"All tiers earned":"Next reward";
        passProgress.Text=xp<0?"":complete?"Complete":(xp%TierXp).ToString("N0",CultureInfo.InvariantCulture)+" / 5,500 XP";
        xpTrack.AccessibleName="Warpath "+passTier.Text+" "+passProgress.Text;
        SizeXpBar();
    }
    void DisplayRating(int mmr) {
        int index=mmr<0?-1:Math.Min(Leagues.Length-1,mmr/250);
        leagueName.Text=index<0?"Unavailable":Leagues[index].ToUpperInvariant();
        leagueRating.Text=index<0?"":mmr+" MMR";
        practiceRating.Text=index<0?"Rating unavailable":Leagues[index]+"    "+leagueRating.Text;
        leagueBadge.AccessibleName=leagueName.Text+" league";
        if(badgeIndex==index && badgeGame==game.Text)return;
        badgeGame=game.Text;badgeIndex=index;
        var previous=leagueBadge.Image;leagueBadge.Image=null;
        if(previous!=null)previous.Dispose();
        if(index>=0) {
            try { leagueBadge.Image=LeagueIcon.Read(badgeGame,index); }
            catch(IOException) { }
            catch(InvalidDataException) { }
            catch(UnauthorizedAccessException) { }
        }
    }

    sealed class ServerMenuRenderer : ToolStripProfessionalRenderer {
        protected override void OnRenderMenuItemBackground(ToolStripItemRenderEventArgs e) {
            using(var brush=new SolidBrush(e.Item.Selected?Line:Input))
                e.Graphics.FillRectangle(brush,new Rectangle(Point.Empty,e.Item.Size));
        }
        protected override void OnRenderToolStripBorder(ToolStripRenderEventArgs e) {
            using(var pen=new Pen(Line))e.Graphics.DrawRectangle(pen,0,0,e.ToolStrip.Width-1,e.ToolStrip.Height-1);
        }
    }
    static bool ValidServer(string value) {
        string host;int port;
        return !String.IsNullOrWhiteSpace(value) && value.Length<=261 && ParseEndpoint(value,out host,out port);
    }
    void RememberServer(InstalledClient client) {
        // Only verified configurations go into the local list, never each keystroke.
        recentServers.Clear();
        string current=Endpoint(client.Host,client.Port);
        if(ValidServer(current))recentServers.Add(current);
        string path=Path.Combine(client.StateDirectory,"recent-servers.txt");
        try {
            if((File.GetAttributes(client.StateDirectory)&FileAttributes.ReparsePoint)!=0)return;
            string before="";
            if(File.Exists(path)) {
                var info=new FileInfo(path);
                if(info.Length>8192 || (info.Attributes&FileAttributes.ReparsePoint)!=0)return;
                before=File.ReadAllText(path);
                foreach(string entry in before.Split('\n')) {
                    string value=entry.Trim();
                    if(ValidServer(value) && !recentServers.Exists(s=>String.Equals(s,value,StringComparison.OrdinalIgnoreCase)))
                        recentServers.Add(value);
                    if(recentServers.Count==8)break;
                }
            }
            string after=String.Join("\n",recentServers);
            if(before!=after)PublishProfile(path,Encoding.UTF8.GetBytes(after));
        }catch(IOException){}catch(UnauthorizedAccessException){}
    }
    void AddServer(string endpoint,string label) {
        var item=new ToolStripMenuItem(label);
        item.Font=address.Font;item.ForeColor=White;
        item.Padding=new Padding(12,6,12,6);
        item.AccessibleName=label;
        item.Click+=delegate { address.Text=endpoint;address.Focus();address.SelectionStart=address.Text.Length; };
        serverMenu.Items.Add(item);
    }
    void ShowServers() {
        if(!serverList.Enabled || address.ReadOnly)return;
        for(int i=serverMenu.Items.Count-1;i>=0;--i) {
            var item=serverMenu.Items[i];
            serverMenu.Items.RemoveAt(i);
            item.Dispose();
        }
        AddServer(DefaultServerHost,DefaultServerHost+"   ·   Community");
        foreach(string endpoint in recentServers)
            if(!String.Equals(DefaultServerHost,endpoint,StringComparison.OrdinalIgnoreCase))AddServer(endpoint,endpoint);
        AddServer("","Offline only");
        serverMenu.MinimumSize=new Size(serverList.Right-address.Left+(int)(14*horizontal),0);
        serverMenu.Show(this,new Point(serverList.Right-serverMenu.MinimumSize.Width,serverList.Bottom+1));
    }

    // The installed game and package are already verified. Save these two
    // fields under the same locks and atomic replacement used by setup.
    void SaveConnection() {
        if(installed==null || !ClientIdle || !ResolveAiEdits())return;
        string host; int port;
        if(!ParseEndpoint(address.Text,out host,out port)) {
            status.Text="Enter a server address and optional port, or leave it blank.";return;
        }
        if(host.Length>0)host=ServerCheck.Normalize(host);
        string name=playerName.Text;
        int characters=0;
        foreach(char c in name)if(!Char.IsLowSurrogate(c))characters++;
        if(String.IsNullOrWhiteSpace(name) || characters>32 || System.Text.RegularExpressions.Regex.IsMatch(name,@"[\x00-\x1f\x7f""\\]")) {
            status.Text="Use 1–32 characters for your name, without control characters, quotes or backslashes.";return;
        }
        try {
            string folder=installed.StateDirectory, file=Path.Combine(folder,"client-config.json");
            string guard=Path.Combine(folder,".rc-setup.lock");
            if((File.GetAttributes(folder)&FileAttributes.ReparsePoint)!=0 ||
               (File.Exists(guard) && (File.GetAttributes(guard)&FileAttributes.ReparsePoint)!=0))throw new IOException();
            var utf8=new UTF8Encoding(false,true);
            utf8.GetByteCount(name);
            using(var lease=new FileStream(guard,FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.ReadWrite))
            using(var profile=LockProfile(AiDirectory(installed,true))) {
                lease.Lock(0,1);
                var settings=ReadState(file,32768);
                if(!Object.Equals(Field(settings,"schema"),4) ||
                   (string)Field(settings,"server_host")!=installed.Host || (int)Field(settings,"server_port")!=installed.Port ||
                   (string)Field(settings,"display_name")!=installed.Name || (string)Field(settings,"local_profile")!=installed.Profile ||
                   !String.Equals((string)Field(settings,"game_directory"),Path.GetDirectoryName(folder),StringComparison.OrdinalIgnoreCase)) {
                    status.Text="The saved player or server changed. Reopen the launcher to refresh it.";return;
                }
                settings["server_host"]=host;settings["server_port"]=port;settings["display_name"]=name;
                PublishProfile(file,utf8.GetBytes(new JavaScriptSerializer().Serialize(settings)+"\n"));
            }
            installed.Host=host;installed.Port=port;installed.Name=name;
            playerNameEdited=serverAddressEdited=false;
            RememberServer(installed);
            RefreshServerAddress();UpdateAction();
        } catch(Exception) { status.Text="Could not save changes. Close the game and check the client folder."; }
    }
}
