using System;
using System.Drawing;
using System.Windows.Forms;
using CheckBoxState = System.Windows.Forms.VisualStyles.CheckBoxState;

internal sealed partial class Installer {
    enum ClientSection { Settings, Progression, Install }
    ClientSection section;
    bool dashboard, showingNotes, readingOptions;
    readonly CheckBox developerMenu=new OptionCheckBox();
    bool aiAvailable, savedGrounds;
    int savedTarget;

    readonly ActionButton settingsTab=new ActionButton(), progressionTab=new ActionButton(), installationTab=new ActionButton();
    readonly ActionButton toggleNotes=new ActionButton(), offlinePlay=new ActionButton();
    readonly ActionButton practiceSave=new ActionButton(), practiceReset=new ActionButton(), discardAi=new ActionButton();
    readonly ActionButton seasonUnlock=new ActionButton(), seasonReset=new ActionButton();
    readonly CheckBox profileView=new OptionCheckBox(), practiceAuto=new OptionCheckBox(), practiceGrounds=new OptionCheckBox();
    readonly NumericUpDown practiceFixed=new RatingInput();
    readonly Panel practiceMenu=new Panel(), progressMenu=new Panel();
    readonly Label practiceRating=new OptionLabel(), practiceHelp=new OptionLabel(), groundsHelp=new OptionLabel(), seasonLevel=new OptionLabel();
    Label gameTitle, nameTitle, nameHint, addressTitle, addressHint, identityHelp, endpointHelp, deckHelp, repairHelp, uninstallHelp;
    bool seasonAll, confirmingSeasonReset;
    int provingWins;

    // Disabling the panel locks every input during play. The stock disabled
    // text is nearly black on our dark background, so retain each caption's ink.
    sealed class OptionLabel : Label {
        protected override void OnPaint(PaintEventArgs e) {
            if(Enabled) { base.OnPaint(e); return; }
            var flags=TextFormatFlags.NoPrefix | TextFormatFlags.WordBreak;
            if(TextAlign==ContentAlignment.MiddleLeft || TextAlign==ContentAlignment.MiddleRight)
                flags=TextFormatFlags.NoPrefix | TextFormatFlags.SingleLine | TextFormatFlags.VerticalCenter;
            if(TextAlign==ContentAlignment.MiddleRight)flags|=TextFormatFlags.Right;
            TextRenderer.DrawText(e.Graphics,Text,Font,ClientRectangle,ForeColor,flags);
        }
    }
    sealed class OptionCheckBox : CheckBox {
        protected override void OnPaint(PaintEventArgs e) {
            if(Enabled) { base.OnPaint(e); return; }
            // CheckBox paints its own background. Skipping base.OnPaint
            // otherwise leaves the previous contents of the shared buffer.
            using(var background=new SolidBrush(BackColor))
                e.Graphics.FillRectangle(background,ClientRectangle);
            var state=Checked?CheckBoxState.CheckedDisabled:CheckBoxState.UncheckedDisabled;
            var glyph=CheckBoxRenderer.GetGlyphSize(e.Graphics,state);
            CheckBoxRenderer.DrawCheckBox(e.Graphics,new Point(0,(Height-glyph.Height)/2),state);
            int left=glyph.Width+4;
            TextRenderer.DrawText(e.Graphics,Text,Font,new Rectangle(left,0,Width-left,Height),ForeColor,
                TextFormatFlags.SingleLine | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPrefix);
        }
    }

    // Scrolling a long list must not silently change the fixed rating.
    sealed class RatingInput : NumericUpDown {
        protected override void OnMouseWheel(MouseEventArgs e) {
            // Leave the event unhandled so it bubbles up to the scrolling panel.
        }
    }
    void Option(Panel parent,Control c,string text,int x,int y,int w,int h,int order) {
        c.Text=text; c.TabIndex=order; c.Font=Face(c is Button?14:16,true);
        c.SetBounds(x,y,w,h); parent.Controls.Add(c);
        var box=c as CheckBox;
        if(box!=null){box.ForeColor=White;box.BackColor=Base;box.Cursor=Cursors.Hand;}
    }
    Label Hint(Panel panel,string text,int y,int height,Label line=null) {
        if(line==null)line=new OptionLabel();
        line.Font=Face(14); line.ForeColor=Muted; line.UseMnemonic=false;
        line.Text=text; line.SetBounds(0,y,495,height); panel.Controls.Add(line);
        return line;
    }
    void Divider(Panel panel,int y) {
        var line=new Label{BackColor=Line,Height=1,Width=495,Top=y};
        panel.Controls.Add(line);
    }
    void SetupClientSections() {
        if(ServerOnly)return;
        Place(settingsTab,"SETTINGS",34,240,161,36);
        Place(progressionTab,"PROGRESSION",202,240,186,36);
        Place(installationTab,"INSTALL",395,240,161,36);
        int index=4;
        foreach(var tab in new[]{settingsTab,progressionTab,installationTab}) {
            tab.AccessibleRole=AccessibleRole.PageTab; tab.TabIndex=index++;
        }
        settingsTab.Click+=delegate{SelectSection(ClientSection.Settings);};
        progressionTab.Click+=delegate{SelectSection(ClientSection.Progression);};
        installationTab.Click+=delegate{SelectSection(ClientSection.Install);};
        Place(toggleNotes,"CHANGELOG",838,190,126,32);
        toggleNotes.TabIndex=15;
        toggleNotes.Click+=delegate{showingNotes=!showingNotes;LayoutClient();};
        identityHelp=Caption("This is the name other players see.",614,312,350,26,Muted,14);
        endpointHelp=Caption("Use a host or IP, with an optional port. Leave blank to always play offline.",614,416,348,46,Muted,14);
        deckHelp=Caption("Restore the starter deck in the selected slot. Other decks stay saved.",235,374,320,51,Muted,14);
        repairHelp=Caption("Apply this patch again. Your saves and replays stay in place.",235,428,320,49,Muted,14);
        uninstallHelp=Caption("Restore the original game files. Keep your settings, saves and backups.",235,480,320,52,Muted,14);
        Place(offlinePlay,"PLAY OFFLINE",532,565,169,60);
        offlinePlay.TabIndex=19; offlinePlay.Font=Face(16,true);
        offlinePlay.AccessibleDescription="Launch local play once without changing the saved server.";
        offlinePlay.Click+=delegate{StartClient(true);};
        foreach(var panel in new[]{practiceMenu,progressMenu}) {
            panel.SetBounds(34,289,526,239);
            panel.TabIndex=6; panel.Visible=false; panel.BackColor=Base;
            panel.AutoScroll=true; panel.AutoScrollMargin=new Size(0,9);
            Controls.Add(panel);
        }
        practiceMenu.AccessibleName="Client settings";
        progressMenu.AccessibleName="Progression";
        Option(practiceMenu,profileView,"Enable player profile",0,0,280,27,0);
        var experimental=new OptionLabel{Text="EXPERIMENTAL",Font=Face(13,true),ForeColor=Gold,
            TextAlign=ContentAlignment.MiddleRight};
        experimental.SetBounds(325,0,170,27); practiceMenu.Controls.Add(experimental);
        profileView.AccessibleDescription=Hint(practiceMenu,
            "Open your profile and Match History from your portrait. This saves immediately. Matches are recorded even when the view is off.",29,46).Text;
        ConnectMenuOption(profileView,"profile-view.txt","Profile and Match History enabled for the next launch.",
            "Profile hidden. Match history will still be recorded.");
        Divider(practiceMenu,81);
        Option(practiceMenu,practiceAuto,"Automatic AI rating",0,92,250,27,1);
        practiceRating.SetBounds(255,92,240,27);practiceRating.Font=Face(15,true);
        practiceRating.TextAlign=ContentAlignment.MiddleRight;practiceRating.ForeColor=Cyan;
        practiceMenu.Controls.Add(practiceRating);
        Hint(practiceMenu,"",122,44,practiceHelp);
        var fixedTitle=new OptionLabel{Text="Fixed AI rating   (0 to 2,000)",ForeColor=White,Font=Face(14,true),
            TextAlign=ContentAlignment.MiddleLeft};
        fixedTitle.SetBounds(0,168,296,30);practiceMenu.Controls.Add(fixedTitle);
        practiceFixed.Minimum=0;practiceFixed.Maximum=2000;practiceFixed.TabIndex=2;
        practiceFixed.SetBounds(347,169,148,29); practiceFixed.Font=Face(16,true);
        practiceFixed.BackColor=Input;practiceFixed.ForeColor=White;
        practiceFixed.BorderStyle=BorderStyle.FixedSingle;practiceFixed.TextAlign=HorizontalAlignment.Center;
        practiceFixed.AccessibleName="Fixed AI rating";
        practiceFixed.AccessibleDescription="Turn off automatic rating to set a fixed opponent strength for solo practice.";
        practiceMenu.Controls.Add(practiceFixed);
        Divider(practiceMenu,209);
        Option(practiceMenu,practiceGrounds,"Proving Grounds",0,219,495,26,3);
        Hint(practiceMenu,"",250,46,groundsHelp);
        Option(practiceMenu,practiceSave,"SAVE AI SETTINGS",0,305,220,40,4);
        Option(practiceMenu,discardAi,"DISCARD",230,305,132,40,5);
        Divider(practiceMenu,360);
        Option(practiceMenu,developerMenu,"Enable developer menu",0,370,490,27,6);
        developerMenu.AccessibleDescription=Hint(practiceMenu,
            "Show Developer on the main menu for live FPS, frame time, connection details and replay loading. Saved immediately for the next launch.",400,60).Text;
        ConnectMenuOption(developerMenu,"developer-menu.txt","Developer menu enabled for the next launch.",
            "Developer menu hidden for the next launch. Replays remain available.");
        practiceAuto.CheckedChanged+=delegate{UpdatePracticeTarget();};
        practiceGrounds.CheckedChanged+=delegate{UpdatePracticeTarget();};
        practiceFixed.ValueChanged+=delegate{UpdatePracticeTarget();};
        discardAi.Click+=delegate{LoadAi();UpdateAction();};

        seasonLevel.SetBounds(0,0,495,25);seasonLevel.Font=Face(16,true);progressMenu.Controls.Add(seasonLevel);
        Hint(progressMenu,"Unlock all 20 season cosmetics or use only earned rewards. You keep earning XP either way.",30,44);
        Option(progressMenu,seasonUnlock,"UNLOCK ALL",0,79,192,38,0);
        Option(progressMenu,seasonReset,"RESET PASS",204,79,175,38,1);
        Hint(progressMenu,"Reset Pass clears season XP and locks all 20 rewards again. Your rating and Proving Grounds wins stay intact.",128,47);
        Divider(progressMenu,181);
        var rating=new OptionLabel{Text="SHARED RATING",ForeColor=Cyan,Font=Face(16,true)};
        rating.SetBounds(0,196,490,25);progressMenu.Controls.Add(rating);
        Hint(progressMenu,"Reset solo and multiplayer MMR to zero, switch to automatic AI and restart Proving Grounds at 0 of 5 wins.",225,45);
        Option(progressMenu,practiceReset,"RESET RATING",0,276,192,38,2);
        practiceReset.Danger=true;
        ConnectProgressActions();
    }

    void SelectSection(ClientSection next) {
        if(!dashboard || worker.IsBusy || launching || !install.Enabled)return;
        if(section!=next) {
            section=next;
            if(next==ClientSection.Progression || confirmingSeasonReset)LoadSeason();
        }
        LayoutClient();
        if(next==ClientSection.Settings)practiceMenu.AutoScrollPosition=Point.Empty;
        if(next==ClientSection.Progression)progressMenu.AutoScrollPosition=Point.Empty;
    }

    // A verified client and the setup form share their fields. Move the same
    // controls rather than duplicating the saved name, endpoint or probe.
    void LayoutClient() {
        bool client=!Server && !Workspace;
        bool home=dashboard && client;
        bool setup=home && section==ClientSection.Install;
        bool notes=client && (!home || showingNotes);
        bool identity=client && (!home || !notes);
        SuspendLayout();
        try {
            bool idle=!worker.IsBusy && !launching && install.Enabled;
            foreach(var tab in new[]{settingsTab,progressionTab,installationTab}) {
                tab.Visible=home;tab.Enabled=idle;
                tab.SelectedTab=tab==(section==ClientSection.Settings?settingsTab:
                    section==ClientSection.Progression?progressionTab:installationTab);
                tab.AccessibleName=tab.Text+(tab.SelectedTab?", selected":"");tab.Invalidate();
            }
            foreach(var field in gameFields)field.Visible=!Workspace && (!home || setup);
            foreach(var field in clientFields)field.Visible=identity;
            practiceMenu.Visible=home && section==ClientSection.Settings;
            progressMenu.Visible=home && section==ClientSection.Progression;
            practiceMenu.Enabled=progressMenu.Enabled=idle;
            reset.Visible=uninstall.Visible=client && (!home || setup);
            if(client)reset.Enabled=uninstall.Enabled=idle && (home || HasGame());
            reinstall.Visible=setup && ReadyToPlay();
            offlinePlay.Visible=home && ReadyToPlay();
            offlinePlay.Enabled=idle;
            if(ServerOnly)return;
            if(changes!=null)changes.Visible=notes;
            toggleNotes.Visible=home;
            toggleNotes.Text=notes?"CONNECTION":"CHANGELOG";
            identityHelp.Visible=endpointHelp.Visible=home && identity;
            deckHelp.Visible=uninstallHelp.Visible=setup;
            repairHelp.Visible=setup && ReadyToPlay();
            if(client)panelTitle.Text=notes?"CHANGELOG":"PLAYER & SERVER";
            Box(panelTitle,611,190,home?222:330,34);
            Box(gameTitle,32,setup?290:243,224,20);
            Box(game,46,setup?324:277,372,24);
            Box(browse,442,setup?314:267,114,40);
            if(home) {
                Box(nameTitle,612,242,168,20); Box(nameHint,780,242,184,20);
                Box(playerName,626,277,324,24);
                Box(addressTitle,612,343,225,20);addressHint.Visible=false;
                Box(address,626,377,221,24); Box(check,870,367,94,40);
                Box(connection,631,467,165,28);Box(latency,800,467,164,28);Box(remoteVersion,612,494,352,26);
                Box(reset,34,379,187,40);Box(reinstall,34,432,187,40);Box(uninstall,34,485,187,40);
                Box(status,34,554,477,79);
                Box(install,712,565,250,60);
            } else {
                Box(nameTitle,32,326,224,20);Box(nameHint,300,326,256,20);
                Box(playerName,46,360,498,24);
                Box(addressTitle,32,409,224,20);Box(addressHint,263,409,293,20);
                Box(address,46,443,372,24);Box(check,442,433,114,40);
                Box(connection,53,486,122,30);Box(remoteVersion,181,486,246,30);Box(latency,435,486,121,30);
                Box(reset,34,599,202,34);Box(uninstall,248,599,174,34);
                Box(status,32,551,635,46);Box(install,695,565,267,60);
            }
            foreach(var label in new[]{nameTitle,nameHint,addressTitle,connection,remoteVersion,latency})
                label.BackColor=home?Side:Base;
        } finally { ResumeLayout(); Invalidate(); }
    }

    void ConnectMenuOption(CheckBox box,string name,string enabled,string disabled) {
        box.Tag=name;
        box.CheckedChanged+=delegate {
            if(readingOptions || installed==null)return;
            try {
                SaveMenuOption(installed,name,box.Checked);
                status.Text=box.Checked?enabled:disabled;
            } catch(Exception e) {
                readingOptions=true; box.Checked=!box.Checked; readingOptions=false;
                status.Text=e is System.IO.IOException?"Close the game to change this setting.":"Could not save this setting.";
            }
        };
    }

    void LoadClientSettings() {
        readingOptions=true;
        try {
            foreach(var box in new[]{profileView,developerMenu}) {
                try {
                    box.Checked=ReadMenuOption(installed,(string)box.Tag);
                    box.Enabled=true;
                } catch(Exception) {
                    box.Checked=box.Enabled=false;
                    status.Text="Could not read the setting for "+box.Text+".";
                }
            }
        } finally { readingOptions=false; }
        LoadAi(); LoadSeason();
    }
    void LoadSeason() {
        try { RefreshSeason(); }
        catch(Exception) { status.Text="Battle Pass data could not be read. Progress was left unchanged."; }
    }
    void LoadAi() {
        readingOptions=true;
        aiAvailable=false;
        try {
            int[] data=ReadAiProfile(installed);
            int rating=data[0]; savedTarget=data[1]; provingWins=data[2];
            string[] leagues={"Iron","Bronze","Silver","Gold","Platinum","Emerald","Diamond","Legend"};
            practiceRating.Text=leagues[Math.Min(7,rating/250)]+"    "+rating+" MMR";
            practiceGrounds.Checked=savedGrounds=provingWins<5;
            practiceAuto.Checked=savedTarget<0;
            practiceFixed.Value=savedTarget<0?rating:savedTarget;
            aiAvailable=true;
        } catch(Exception) {
            practiceRating.Text="Rating unavailable";
            status.Text="Could not read the AI settings. Your rating was left unchanged.";
        } finally {
            readingOptions=false;
            UpdatePracticeTarget();
        }
    }
    bool AiEdited() {
        return aiAvailable && (savedTarget!=(practiceAuto.Checked?-1:(int)practiceFixed.Value) ||
            savedGrounds!=practiceGrounds.Checked);
    }
    void UpdatePracticeTarget() {
        if(readingOptions)return;
        practiceAuto.Enabled=practiceReset.Enabled=aiAvailable;
        practiceFixed.Enabled=aiAvailable && !practiceAuto.Checked;
        practiceGrounds.Enabled=aiAvailable && practiceAuto.Checked;
        practiceGrounds.Text="Proving Grounds"+(provingWins<5 ? "    "+provingWins+" / 5 wins" : "");
        practiceAuto.AccessibleDescription=practiceHelp.Text=practiceAuto.Checked
            ? "Match solo opponents to your MMR. Turn this off to choose a fixed rating for practice."
            : "Choose a fixed opponent rating below. Solo games pause MMR changes and Proving Grounds. Human matches still count.";
        practiceGrounds.AccessibleDescription=groundsHelp.Text=!practiceAuto.Checked
            ? "Turn on automatic AI to resume the series. Your wins are saved."
            : practiceGrounds.Checked
                ? "Start 1v1 against the AI immediately. Win five matches to open team modes. Clear this option to skip the series."
                : "Check to start a new five-win series without resetting MMR. Team modes are locked during the series.";
        practiceSave.Enabled=discardAi.Enabled=AiEdited();
        if(!aiAvailable)return;
        if(AiEdited())status.Text="AI changes pending. Save or discard them before playing.";
        else if(status.Text.StartsWith("AI changes pending"))status.Text="Ready to play.";
    }
    bool ResolveAiEdits() {
        if(!dashboard || !AiEdited())return true;
        SelectSection(ClientSection.Settings);
        practiceMenu.ScrollControlIntoView(practiceSave);
        practiceSave.Focus();
        status.Text="AI changes pending. Save or discard them before playing.";
        return false;
    }
}
