using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Threading.Tasks;
using System.Windows.Forms;

internal sealed partial class Installer {
    readonly ActionButton replayTab=new ActionButton(), watchReplay=new ActionButton(), refreshReplay=new ActionButton();
    readonly ListBox replayList=new ListBox();
    readonly List<Control> replayFields=new List<Control>();
    Label replayCount,replayStatus,replayMode,replaySaved,replayArena,firstTeam,secondTeam,versus;
    string replayProfile;

    void LayoutReplays() {
        Place(replayTab,"REPLAYS",Combined?350:124,188,96,40);
        replayTab.Font=Face(16,true);
        replayTab.TabIndex=Combined?3:1;
        replayTab.AccessibleRole=AccessibleRole.PageTab;
        replayTab.Click+=delegate{SwitchTab(LauncherTab.Replays);};
        int start=Controls.Count;
        replayCount=Caption("SAVED MATCHES",34,237,382,30,Cyan,16,true);
        Place(refreshReplay,"REFRESH",445,236,111,32);
        refreshReplay.TabIndex=5;
        refreshReplay.Click+=delegate{RefreshReplays();};
        replayList.SetBounds(34,278,522,250);
        replayList.TabIndex=4;
        replayList.AccessibleName="Saved matches, newest first";
        replayList.Font=Face(15);
        replayList.DrawMode=DrawMode.OwnerDrawFixed;
        replayList.BorderStyle=BorderStyle.None;
        replayList.IntegralHeight=false;
        replayList.BackColor=Base;replayList.ForeColor=White;
        replayList.ItemHeight=50;
        replayList.FontChanged+=delegate{replayList.ItemHeight=(int)Math.Round(50*scale);};
        replayList.DrawItem+=DrawReplay;
        replayList.SelectedIndexChanged+=delegate{ReplayDetails();};
        replayList.MouseDoubleClick+=delegate(object sender,MouseEventArgs e) {
            if(e.Button==MouseButtons.Left && replayList.IndexFromPoint(e.Location)>=0)Watch();
        };
        replayList.KeyDown+=delegate(object sender,KeyEventArgs e) {
            if(e.KeyCode==Keys.Enter){e.SuppressKeyPress=true;Watch();}
        };
        Controls.Add(replayList);
        replayMode=Caption("",612,245,350,37,Cyan,25,true);
        replaySaved=Caption("",612,284,350,27,Muted,16);
        replayArena=Caption("",612,314,350,26,White,17);
        firstTeam=Caption("",612,350,350,65,White,21,true);
        versus=Caption("VS",612,418,350,22,Gold,15,true);
        secondTeam=Caption("",612,442,350,66,White,21,true);
        foreach(var field in new[]{firstTeam,secondTeam,replayArena})field.AutoEllipsis=true;
        replayStatus=Caption("",34,554,622,80,Muted,16);
        watchReplay.Primary=true;
        Place(watchReplay,"WATCH",695,565,267,60);
        watchReplay.TabIndex=6;
        watchReplay.Click+=delegate{Watch();};
        for(int i=start;i<Controls.Count;++i)replayFields.Add(Controls[i]);
    }
    void DrawReplay(object sender,DrawItemEventArgs e) {
        if(e.Index<0 || e.Index>=replayList.Items.Count)return;
        var match=(ReplayInfo)replayList.Items[e.Index];
        var r=e.Bounds;
        bool selected=(e.State&DrawItemState.Selected)!=0;
        using(var brush=new SolidBrush(selected?Color.FromArgb(22,66,94):Input))
            e.Graphics.FillRectangle(brush,r.X,r.Y,r.Width,r.Height-2);
        if(selected)using(var brush=new SolidBrush(Cyan))e.Graphics.FillRectangle(brush,r.X,r.Y,3,r.Height-2);
        const TextFormatFlags flags=TextFormatFlags.NoPrefix|TextFormatFlags.EndEllipsis|
            TextFormatFlags.VerticalCenter|TextFormatFlags.SingleLine;
        int pad=(int)(11*scale),width=(int)(124*scale);
        var left=new Rectangle(r.Left+pad,r.Top,r.Width-width-pad,r.Height/2);
        var right=new Rectangle(r.Right-width,r.Top,width-pad,r.Height/2);
        TextRenderer.DrawText(e.Graphics,match.Available?match.Left+"  vs  "+match.Right:"Recording unavailable",
            e.Font,left,White,flags);
        TextRenderer.DrawText(e.Graphics,match.Duration,e.Font,right,White,flags|TextFormatFlags.Right);
        left.Y+=left.Height;right.Y+=right.Height;
        TextRenderer.DrawText(e.Graphics,match.Saved.ToString("MMM d, yyyy   h:mm tt"),e.Font,left,Muted,flags);
        TextRenderer.DrawText(e.Graphics,match.Mode,e.Font,right,Cyan,flags|TextFormatFlags.Right);
        e.DrawFocusRectangle();
    }
    void ReplayDetails() {
        var item=replayList.SelectedItem as ReplayInfo;
        bool valid=item!=null && item.Available;
        watchReplay.Enabled=valid && !launching && replayList.Enabled;
        versus.Visible=valid && Replays;
        replayMode.Text=valid?item.Mode+"     /     "+item.Duration:item==null?"":"Unavailable";
        replaySaved.Text=item==null?"":item.Saved.ToString("MMMM d, yyyy   h:mm:ss tt");
        replayArena.Text=valid?item.Arena:"";
        firstTeam.Text=valid?item.Left:item==null?"":"Incomplete or incompatible recording";
        secondTeam.Text=valid?item.Right:"";
    }
    static string ReplayFolder(InstalledClient client) {
        var path=Path.Combine(AiDirectory(client,false),"AutoSaveReplays");
        if(Directory.Exists(path) && (File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)
            throw new InvalidDataException();
        return path;
    }
    void RefreshReplays(string notice=null) {
        if(!Replays || launching || worker.IsBusy)return;
        int current=++inspection;
        string folder=game.Text;
        var previous=replayList.SelectedItem as ReplayInfo;
        watchReplay.Text="WATCH";
        replayList.Enabled=refreshReplay.Enabled=false;
        replayList.Items.Clear(); ReplayDetails();
        replayStatus.Text="Checking the installed client and saved replays...";
        replayCount.Text="SAVED MATCHES";
        Task.Run(()=>{
            var items=new List<ReplayInfo>();
            string error=null,profile=null;
            try {
                var client=InspectClient(folder);
                if(client==null)error="Install or update the patch on the Client tab to watch replays.";
                else {
                    profile=client.Profile;
                    string directory=ReplayFolder(client);
                    if(Directory.Exists(directory)) {
                        var files=new DirectoryInfo(directory).GetFiles("*.rep");
                        Array.Sort(files,(a,b)=>b.LastWriteTimeUtc.CompareTo(a.LastWriteTimeUtc));
                        foreach(var file in files) {
                            if(current!=System.Threading.Volatile.Read(ref inspection))return;
                            if(!file.Extension.Equals(".rep",StringComparison.OrdinalIgnoreCase))continue;
                            try { items.Add(ReplayInfo.Read(file)); }
                            catch(IOException) { continue; }
                            if(items.Count==100)break; // Native autosave retention.
                        }
                    }
                }
            } catch(Exception) { error="Cannot read this profile's replay folder. Check access and refresh."; }
            OnForm(()=>{
                if(IsDisposed || Disposing || current!=inspection || !Replays)return;
                replayProfile=profile;
                replayList.Enabled=refreshReplay.Enabled=true;
                replayList.BeginUpdate();
                try {
                    replayList.Items.AddRange(items.ToArray());
                    int index=previous==null?-1:items.FindIndex(x=>x.FileName==previous.FileName);
                    if(index<0)index=items.FindIndex(x=>x.Available);
                    replayList.SelectedIndex=index==-1 && items.Count>0?0:index;
                } finally { replayList.EndUpdate(); }
                ReplayDetails();
                replayCount.Text="SAVED MATCHES    /    "+items.Count;
                replayStatus.Text=notice??error??(items.Count==0?
                    "No replays yet. Finish a match, then return here to watch it.":
                    "Watch opens the game offline. Use Options > Leave Replay to return to the game menu.");
            });
        });
    }
    void Watch() {
        var selected=replayList.SelectedItem as ReplayInfo;
        if(!Replays || !watchReplay.Enabled || launching || selected==null || !selected.Available)return;
        replayList.Enabled=watchReplay.Enabled=refreshReplay.Enabled=false;
        replayStatus.Text="Checking the client and selected recording...";
        watchReplay.Text="STARTING...";
        int current=++inspection;
        string folder=game.Text,profile=replayProfile;
        Task.Run(()=>{
            var client=InspectClient(folder);
            bool ready=false;
            try {
                var file=new FileInfo(selected.FileName);
                ready=client!=null && client.Profile==profile && file.DirectoryName==ReplayFolder(client) &&
                    file.Exists && file.Length==selected.Bytes && file.LastWriteTime==selected.Saved &&
                    (file.Attributes&FileAttributes.ReparsePoint)==0;
            } catch(Exception) { ready=false; }
            OnForm(()=>{
                if(IsDisposed || Disposing || current!=inspection || !Replays)return;
                if(!ready){ RefreshReplays("The installation or recording changed. Check your selection and try again."); return; }
                LaunchClient(client," --offline --replay "+Quote(selected.FileName));
            });
        });
    }
}
