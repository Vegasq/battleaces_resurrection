using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

// WinForms supplies a legacy monochrome hand. IDC_HAND follows the
// user's Windows pointer scheme and size. Windows owns this shared handle.
internal static class LauncherPointer {
    [System.Runtime.InteropServices.DllImport("user32.dll", EntryPoint="LoadCursorW", ExactSpelling=true)]
    static extern IntPtr LoadCursor(IntPtr instance, IntPtr name);

    internal static readonly Cursor Link = SystemHand();
    static Cursor SystemHand() {
        IntPtr handle = LoadCursor(IntPtr.Zero, new IntPtr(32649)); // IDC_HAND
        return handle == IntPtr.Zero ? Cursors.Default : new Cursor(handle);
    }
}

internal sealed class ActionButton : Button {
    internal enum WindowIcon { None, Minimize, Maximize, Restore, Close, DropDown }
    internal WindowIcon Glyph;
    internal bool Primary, Danger, SelectedTab;
    internal int DownloadPercent = -1;
    bool hovering, pressed;
    internal ActionButton() {
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                 ControlStyles.SupportsTransparentBackColor | ControlStyles.ResizeRedraw, true);
        Cursor = LauncherPointer.Link;
        FlatStyle = FlatStyle.Flat;
        FlatAppearance.BorderSize = 0;
        UseVisualStyleBackColor = false;
        // Flat buttons default to opaque. Let WinForms paint the parent in both cutouts
        // so a reused paint buffer cannot leave another button's color there.
        SetStyle(ControlStyles.Opaque, false);
        BackColor = Color.Transparent;
    }
    protected override void OnMouseEnter(EventArgs e) { base.OnMouseEnter(e); hovering = true; Invalidate(); }
    protected override void OnMouseLeave(EventArgs e) { base.OnMouseLeave(e); hovering = pressed = false; Invalidate(); }
    protected override void OnMouseDown(MouseEventArgs e) { base.OnMouseDown(e); pressed = true; Invalidate(); }
    protected override void OnMouseUp(MouseEventArgs e) { base.OnMouseUp(e); pressed = false; Invalidate(); }
    Point[] Outline(int inset) {
        int right = Width-1-inset, bottom = Height-1-inset;
        int corner = Math.Min(Primary ? 12 : 6, Math.Min(Width, Height)/4);
        // Parallel 45-degree edges get a shorter diagonal on the inner ring.
        int cut = Math.Max(1, corner - (int)Math.Round(inset * (2 - Math.Sqrt(2))));
        return new [] {
            new Point(inset+cut,inset), new Point(right,inset), new Point(right,bottom-cut),
            new Point(right-cut,bottom), new Point(inset,bottom), new Point(inset,inset+cut)
        };
    }
    protected override void OnPaint(PaintEventArgs e) {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        bool active = (Focused || hovering) && Enabled;
        Color border = !Enabled ? Installer.Line : active ? (Danger ? Color.Salmon : Color.White) :
                       Primary ? Color.FromArgb(255,230,130) : Color.FromArgb(81,123,149);
        Color top = Primary ? (active ? Color.FromArgb(255,233,126) : Color.FromArgb(255,209,68)) :
                    (active ? Color.FromArgb(46,94,119) : Color.FromArgb(31,58,77));
        Color bottom = Primary ? Color.FromArgb(241,161,29) : Color.FromArgb(13,29,41);
        if (Glyph!=WindowIcon.None) {
            bool close=Glyph==WindowIcon.Close;
            top=active ? (close?Color.FromArgb(183,55,55):Color.FromArgb(32,108,146)) : Color.FromArgb(21,46,64);
            bottom=active && close ? Color.FromArgb(106,28,37) : Installer.Base;
            border=active ? (close?Color.Salmon:Installer.Cyan) : Color.FromArgb(96,143,167);
        }
        if (SelectedTab) {
            top = Color.FromArgb(37,107,143); bottom = Color.FromArgb(20,54,80);
            border = Color.FromArgb(116,214,255);
        }
        if (!Enabled) top = bottom = Color.FromArgb(27,39,49);
        if (Width < 2 || Height < 2) return;
        var points = Outline(0);
        using (var fill = new LinearGradientBrush(ClientRectangle, pressed ? bottom : top, pressed ? top : bottom, 90f))
        using (var pen = new Pen(border)) {
            g.FillPolygon(fill, points); g.DrawPolygon(pen, points);
        }
        Color ink = !Enabled ? Installer.Muted : Primary ? Color.FromArgb(14,26,36) :
                    Danger && active ? Color.MistyRose : Installer.White;
        if (Enabled && SelectedTab) using (var b = new SolidBrush(Color.FromArgb(109,208,250)))
            g.FillRectangle(b, 1, Height-3, Width-8, 3);
        var area = ClientRectangle;
        if (Primary) {
            area.Width -= 24;
            using (var brush = new SolidBrush(ink)) for (int i = 0; i < 2; ++i) {
                int x = Width - 37 + i*8, y = Height/2;
                g.FillPolygon(brush, new [] {new Point(x,y-7),new Point(x+4,y-7),new Point(x+9,y),
                    new Point(x+4,y+7),new Point(x,y+7),new Point(x+5,y)});
            }
        }
        if(Glyph!=WindowIcon.None)DrawWindowIcon(g,ink);
        else TextRenderer.DrawText(g, Text, Font, area, ink, TextFormatFlags.HorizontalCenter |
            TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine | TextFormatFlags.NoPrefix);
        if (DownloadPercent>=0 && Width>32) {
            int width=Width-32;
            using (var track=new SolidBrush(Color.FromArgb(64,Installer.Base)))
            using (var bar=new SolidBrush(Installer.Base)) {
                g.FillRectangle(track,16,Height-6,width,3);
                g.FillRectangle(bar,16,Height-6,width*DownloadPercent/100,3);
            }
        }
        if (Enabled && Focused && ShowFocusCues && Width > 14 && Height > 14) {
            using (var focus = new Pen(Primary ? Installer.Base : Installer.Cyan))
                g.DrawPolygon(focus, Outline(3));
        }
    }
    void DrawWindowIcon(Graphics g,Color ink) {
        int x=Width/2, y=Height/2+(pressed?1:0);
        int r=Math.Max(5,(int)Math.Round(Height*.17));
        using(var pen=new Pen(ink,Math.Max(2f,Height/18f))) {
            switch(Glyph) {
                case WindowIcon.DropDown:
                    g.DrawLines(pen,new[]{new Point(x-r,y-r/2),new Point(x,y+r/2),new Point(x+r,y-r/2)});
                    break;
                case WindowIcon.Minimize:
                    g.DrawLine(pen,x-r,y+r-1,x+r,y+r-1);
                    break;
                case WindowIcon.Maximize:
                    g.DrawRectangle(pen,x-r,y-r,2*r,2*r);
                    break;
                case WindowIcon.Restore:
                    int offset=Math.Max(3,r/2);
                    g.DrawRectangle(pen,x-r,y-r+offset,2*r-offset,2*r-offset);
                    g.DrawLines(pen,new[]{new Point(x-r+offset,y-r+offset),new Point(x-r+offset,y-r),
                        new Point(x+r,y-r),new Point(x+r,y+r-offset),new Point(x+r-offset,y+r-offset)});
                    break;
                case WindowIcon.Close:
                    g.DrawLine(pen,x-r,y-r,x+r,y+r);
                    g.DrawLine(pen,x-r,y+r,x+r,y-r);
                    break;
            }
        }
    }
}

internal sealed partial class Installer {
    internal static readonly Color Base = Color.FromArgb(8,16,25), White = Color.FromArgb(231,243,249),
        Muted = Color.FromArgb(155,181,198), Line = Color.FromArgb(42,74,95);
    internal static readonly Color Cyan = Color.FromArgb(109,208,250), Gold = Color.FromArgb(255,202,62),
        Input = Color.FromArgb(15,31,44), Side = Color.FromArgb(12,24,36);
    readonly ActionButton check = new ActionButton(), destination = new ActionButton();
    readonly ActionButton clientTab = new ActionButton(), serverTab = new ActionButton();
    readonly List<Control> clientFields = new List<Control>(), hostFields = new List<Control>();
    readonly Label connection = new Label(), latency = new Label(), remoteVersion = new Label(), activity = new Label();
    readonly Image hero = Artwork("library_hero.jpg"), logo = Artwork("logo.png");
    ReleaseLog changes;
    Label version, panelTitle;
    int noteCount;
    const int W=996, H=652, Header=174;
    float scale = 1f;

    static Font Face(int pixels, bool bold = false) {
        return new Font(bold ? "Bahnschrift" : "Segoe UI", pixels, bold ? FontStyle.Bold : FontStyle.Regular, GraphicsUnit.Pixel);
    }
    static Image Artwork(string name) {
        using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("BattleAces."+name)) {
            if (stream == null) return null;
            using (var img = Image.FromStream(stream)) return new Bitmap(img);
        }
    }
    Label Caption(string text, int x, int y, int w, int h, Color color, int pixels, bool bold=false, bool right=false) {
        var label = new Label();
        label.Text = text; label.ForeColor = color; label.UseMnemonic = false;
        label.Font = Face(pixels, bold);
        label.BackColor = x >= 588 && y < 542 ? Side : Base;
        label.TextAlign = right ? ContentAlignment.MiddleRight : ContentAlignment.MiddleLeft;
        label.SetBounds(x,y,w,h); Controls.Add(label); return label;
    }
    void Place(ActionButton button, string text, int x, int y, int w, int h) {
        button.Text = text; button.Font = Face(button.Primary ? 18 : 14,true);
        button.SetBounds(x,y,w,h); Controls.Add(button);
    }
    Label Entry(TextBox box, string text, int y, int width) {
        var caption=Caption(text,32,y,224,20,Muted,14,true);
        box.AccessibleName = text;
        box.Font = Face(16); box.BackColor = Input; box.ForeColor = White; box.BorderStyle = BorderStyle.None;
        box.SetBounds(46,y+34,width-24,24); Controls.Add(box);
        box.Enter += delegate { Invalidate(); }; box.Leave += delegate { Invalidate(); };
        return caption;
    }
    void ShowProduct() {
        dashboard=false;
        foreach (var field in editorFields) field.Visible = Editor;
        status.Visible = install.Visible = !Workspace;
        foreach (var field in replayFields) field.Visible = Replays;
        replayTab.SelectedTab = Replays;
        replayTab.AccessibleName = Replays ? "Replays, selected" : "Replays";
        editorTab.SelectedTab = Editor;
        editorTab.AccessibleName = Editor ? "Map Editor, selected" : "Map Editor";
        foreach (var field in hostFields) field.Visible = Server;
        panelTitle.Text = Replays ? "MATCH DETAILS" : Editor ? "EDITOR TIPS" : Server ? "LAN SETTINGS" : "CHANGELOG";
        install.Text = Server ? "INSTALL SERVER" : "INSTALL";
        clientTab.SelectedTab = !Server && !Workspace; serverTab.SelectedTab = Server;
        clientTab.AccessibleName = (Server || Workspace) ? "Client" : "Client, selected";
        serverTab.AccessibleName = Server ? "Server, selected" : "Server";
        LayoutClient();
    }
    void LayoutWindow() {
        SuspendLayout();
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.None;
        AutoScaleMode = AutoScaleMode.None; Font = Face(15);
        Size = new Size(W,H); BackColor = Base; ForeColor = White;
        DoubleBuffered = true;
        if (!ServerOnly) {
            Place(clientTab,"CLIENT",34,188,84,40);
            if (Combined) Place(serverTab,"SERVER",124,188,90,40);
            clientTab.AccessibleRole = serverTab.AccessibleRole = AccessibleRole.PageTab;
            clientTab.TabIndex = 0; serverTab.TabIndex = 1;
            clientTab.Font = serverTab.Font = Face(16,true);
            clientTab.Click += delegate { SwitchTab(LauncherTab.Client); };
            serverTab.Click += delegate { SwitchTab(LauncherTab.Server); };
        } else Caption("SERVER SETUP", 32,190,184,34,White,23,true);
        version = Caption(PackageBuildLabel(Server),Combined?449:254,185,Combined?111:304,42,Cyan,14,false,true);
        version.AutoEllipsis = true;
        int firstGame = Controls.Count;
        gameTitle=Entry(game,"GAME FOLDER",243,396); Place(browse,"BROWSE",442,267,114,40);
        for (int i=firstGame; i<Controls.Count; i++) gameFields.Add(Controls[i]);
        int start = Controls.Count;
        if (!ServerOnly) {
            nameTitle=Entry(playerName,"PLAYER NAME",326,522);
            nameHint=Caption("1\u201332 characters",300,326,256,20,Muted,13,false,true);
            addressTitle=Entry(address,"SERVER ADDRESS",409,396);
            addressHint=Caption("IP or host[:port]   /   Blank for offline",263,409,293,20,Muted,13,false,true);
            Place(check,"CHECK",442,433,114,40);
            check.AccessibleName = "Check server status";
            connection.SetBounds(53,486,122,30); remoteVersion.SetBounds(181,486,246,30); latency.SetBounds(435,486,121,30);
            foreach (Label cell in new [] {connection, remoteVersion, latency}) {
                cell.ForeColor = White; cell.BackColor = Base; cell.Font = Face(15,cell == connection);
                cell.AutoEllipsis = true; cell.TextAlign = cell == latency ? ContentAlignment.MiddleRight : ContentAlignment.MiddleLeft;
                Controls.Add(cell);
            }
            activity.SetBounds(53,514,503,23);
            activity.Font = Face(15,true); activity.ForeColor = Cyan; activity.BackColor = Base;
            activity.TextAlign = ContentAlignment.MiddleLeft;
            Controls.Add(activity);
            check.Click += delegate { ScheduleProbe(1); };
            address.TextChanged += delegate { ScheduleProbe(750); };
            for (int i=start; i<Controls.Count; i++) clientFields.Add(Controls[i]);
        }
        if (ServerOnly || Combined) {
            start = Controls.Count;
            Entry(serverFolder,"SERVER FOLDER",326,396); Place(destination,"BROWSE",442,350,114,40);
            Caption("New or installed server",300,326,256,20,Muted,13,false,true);
            LayoutHost();
            for (int i=start; i<Controls.Count; i++) hostFields.Add(Controls[i]);
        }
        panelTitle = Caption("CHANGELOG",611,190,330,34,White,23,true);
        if (!ServerOnly) {
            using (var reader = new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream("BattleAces.Changes")))
                changes = new ReleaseLog(reader.ReadToEnd());
            changes.SetBounds(614,239,354,289);
            changes.Font = Face(14); changes.TabIndex = 24;
            noteCount = changes.Entries;
            Controls.Add(changes);
            update.Primary = true; Place(update,"DOWNLOAD",655,112,307,44);
            update.Font = Face(16,true); update.TabIndex = 25;
            update.Visible = false; update.Click += OpenUpdate;
        }
        progress.SetBounds(1,540,W-2,5); progress.Style = ProgressBarStyle.Marquee;
        progress.Visible = false; Controls.Add(progress);
        status.SetBounds(32,551,635,46); status.ForeColor = White;
        status.UseMnemonic = false; status.TextAlign = ContentAlignment.MiddleLeft;
        status.Text = Server ? "The launcher will create Start Server.exe and a desktop shortcut." :
            "Choose the folder containing Battle Aces.exe.";
        Controls.Add(status);
        Place(reset,"RESET SELECTED DECK",34,599,202,34);
        Place(uninstall,"UNINSTALL PATCH",248,599,174,34);
        uninstall.Danger = true;
        Place(reinstall,"REINSTALL",434,599,134,34);
        reinstall.Visible = false; reinstall.TabIndex = 23;
        install.Primary = true; Place(install,Server ? "INSTALL SERVER" : "INSTALL",695,565,267,60);
        install.TabIndex = 20; reset.TabIndex = 21; uninstall.TabIndex = 22;
        SetupClientSections();
        if (Combined) LayoutEditor();
        if (!ServerOnly) LayoutReplays();
        SetupWindowButtons();
        game.TabIndex = 7; browse.TabIndex = 8;
        playerName.TabIndex = serverFolder.TabIndex = 9;
        address.TabIndex = destination.TabIndex = 10; serverList.TabIndex=11; check.TabIndex = 12;
        ShowProduct();
        SetupResize();
        ResumeLayout();
    }
    protected override void OnPaint(PaintEventArgs e) {
        var g=e.Graphics;
        float tall=extraHeight/scale;
        int bannerWidth=(int)Math.Ceiling(ClientSize.Width/scale);
        g.ScaleTransform(scale,scale);
        g.InterpolationMode=InterpolationMode.HighQualityBicubic;

        if (hero != null) {
            float sourceHeight=1920f*Header/bannerWidth;
            g.DrawImage(hero,new Rectangle(0,0,bannerWidth,Header),0,316-sourceHeight/2,1920,sourceHeight,GraphicsUnit.Pixel);
        }
        using (var glass = new LinearGradientBrush(new Rectangle(0,0,bannerWidth+1,Header),Base,Color.Transparent,0f)) {
            glass.InterpolationColors = new ColorBlend {
                Colors = new [] {Base,Color.FromArgb(240,Base),Color.FromArgb(95,Base),Color.FromArgb(15,Base),Color.FromArgb(60,Base)},
                Positions = new float[]{0f,.21f,.47f,.65f,1f}};
            g.FillRectangle(glass,0,0,bannerWidth,Header);
        }
        using (var shade = new LinearGradientBrush(new Rectangle(0,85,bannerWidth,91),Color.Transparent,Color.FromArgb(235,Base),90f))
            g.FillRectangle(shade,0,86,bannerWidth,88);
        if (logo != null) {
            // The supplied transparent Steam logo has space above the lettering.
            float factor = 298f/logo.Width;
            g.DrawImage(logo, 24, 124-logo.Height*factor, logo.Width*factor, logo.Height*factor);
        } else using (var f=Face(43,true)) g.DrawString("BATTLE ACES",f,Brushes.White,32,49);
        using (var b=new SolidBrush(Gold)) using (var f=Face(19,true)) {
            g.DrawString("R E S U R R E C T I O N",f,b,72,128);
            g.FillRectangle(b,0,Header-2,285,3);
            for(int i=0;i<3;i++)g.FillRectangle(b,292+8*i,Header-2,4,3);
        }
        g.ResetTransform();
        g.ScaleTransform(horizontal,scale);
        bool home=dashboard && !Server && !Workspace;
        if(!home)using(var b=new SolidBrush(Side))g.FillRectangle(b,584,Header,W-585,542+tall-Header);
        using(var p=new Pen(Line)) {
            g.DrawRectangle(p,0,0,W-1,H-1+tall);
            g.DrawLine(p,315*scale/horizontal,Header-1,W-1,Header-1);
            g.DrawLine(p,1,542+tall,W-1,542+tall);
            if(home) {
                g.DrawLine(p,34,228,962,228);
                if(section==ClientSection.Play) {
                    g.DrawLine(p,582,298,582,511);
                    g.DrawLine(p,606,411,960,411);
                }
            } else {
                g.DrawLine(p,584,Header,584,542+tall);
                g.DrawLine(p,34,228,556,228); g.DrawLine(p,614,228,962,228);
            }
        }
        using (var b=new SolidBrush(Cyan)) {
            if (!Combined) g.FillRectangle(b,34,227,56,2);
            if(!home)g.FillRectangle(b,614,227,56,2);
        }
        if (Workspace) return;
        if(home) {
            if(section==ClientSection.Install)DrawEntry(g,game,315,798);
            if(section==ClientSection.Play) {
                DrawEntry(g,playerName,322,522);
                DrawEntry(g,address,426,380);
                g.SmoothingMode=SmoothingMode.AntiAlias;
                using(var brush=new SolidBrush(connection.ForeColor))g.FillEllipse(brush,35,488,9,9);
            }
            base.OnPaint(e);
            return;
        }
        DrawEntry(g,game,267,396);
        DrawEntry(g,Server ? serverFolder : address,Server ? 350 : 433,Server ? 396 : 360);
        if (Server) {
            foreach (int x in new [] {614,802}) {
                using (var brush=new SolidBrush(Input)) g.FillRectangle(brush,x,344,156,37);
                using (var pen=new Pen(Line)) g.DrawRectangle(pen,x,344,155,36);
            }
        } else {
            DrawEntry(g,playerName,350,522);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            using(var brush=new SolidBrush(connection.ForeColor)) g.FillEllipse(brush,36,496,9,9);
        }
        base.OnPaint(e);
    }
    void DrawEntry(Graphics g, TextBox box, int y, int w, int x=34) {
        using (var brush=new SolidBrush(Input)) g.FillRectangle(brush,x,y,w,40);
        using (var pen=new Pen(box.Focused ? Cyan : Color.FromArgb(54,85,105))) g.DrawRectangle(pen,x,y,w-1,39);
    }
    protected override void Dispose(bool disposing) {
        if (disposing) {
            resizeReady=false;
            windowHints.Dispose();
            serverMenu.Dispose();
            if(leagueBadge.Image!=null)leagueBadge.Image.Dispose();
            foreach(var font in scaledFaces)font.Dispose();
            scaledFaces.Clear();
            if (hero!=null) hero.Dispose(); if (logo!=null) logo.Dispose();
            updateTimer.Dispose(); timer.Dispose(); probeDelay.Dispose(); CancelProbe(); activityRefresh.Dispose();
        }
        base.Dispose(disposing);
    }
}
