using System;
using System.Drawing;
using System.Globalization;
using System.Windows.Forms;
using CheckBoxState = System.Windows.Forms.VisualStyles.CheckBoxState;

internal sealed partial class Installer {
    enum ClientSection { Play, Settings, Progression, Install, Changelog }
    ClientSection section;
    bool dashboard, readingOptions;
    readonly CheckBox developerMenu=new OptionCheckBox();
    bool aiAvailable, savedGrounds;
    int savedTarget, savedRating;
    readonly TextBox playerMmr=new TextBox();
    readonly Label mmrProfile=new OptionLabel(), mmrHint=new OptionLabel();
    readonly ActionButton saveMmr=new ActionButton(), discardMmr=new ActionButton();

    readonly ActionButton settingsTab=new ActionButton(), progressionTab=new ActionButton(), installationTab=new ActionButton();
    readonly ActionButton offlinePlay=new ActionButton();
    readonly ActionButton practiceSave=new ActionButton(), practiceReset=new ActionButton(), discardAi=new ActionButton(), beginnerAi=new ActionButton();
    readonly ActionButton fundUnits=new ActionButton();
    readonly ActionButton seasonUnlock=new ActionButton(), seasonReset=new ActionButton();
    readonly CheckBox profileView=new OptionCheckBox(), practiceAuto=new OptionCheckBox(), practiceGrounds=new OptionCheckBox();
    readonly ComboBox aiPresets=new ComboBox();
    static readonly int[] aiTargets={5,100,200,300,400,500,600,700,800,900,1000,2000};
    readonly NumericUpDown practiceFixed=new RatingInput();
    readonly Panel practiceMenu=new Panel(), progressMenu=new Panel();
    readonly Label practiceRating=new OptionLabel(), practiceHelp=new OptionLabel(), groundsHelp=new OptionLabel(), seasonLevel=new OptionLabel();
    Label gameTitle, nameTitle, nameHint, addressTitle, addressHint, identityHelp, deckHelp, repairHelp, uninstallHelp;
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
        if(box!=null){box.ForeColor=White;box.BackColor=Base;}
    }
    Label Hint(Panel panel,string text,int y,int height,Label line=null) {
        if(line==null)line=new OptionLabel();
        line.Font=Face(14); line.ForeColor=Muted; line.UseMnemonic=false;
        line.Text=text; line.SetBounds(0,y,890,height); panel.Controls.Add(line);
        return line;
    }
    void Divider(Panel panel,int y) {
        var line=new Label{BackColor=Line,Height=1,Width=890,Top=y};
        panel.Controls.Add(line);
    }
    void SetupClientSections() {
        if(ServerOnly)return;
        SetupPlay();
        Place(playTab,"PLAY",34,241,158,36);
        Place(settingsTab,"SETTINGS",201,241,174,36);
        Place(progressionTab,"PROGRESSION",384,241,201,36);
        Place(installationTab,"INSTALL",594,241,157,36);
        Place(changelogTab,"CHANGELOG",760,241,202,36);
        int index=4;
        foreach(var tab in new[]{playTab,settingsTab,progressionTab,installationTab,changelogTab}) {
            tab.AccessibleRole=AccessibleRole.PageTab; tab.TabIndex=index++;
            var target=(ClientSection)(tab.TabIndex-4);
            tab.Click+=delegate{SelectSection(target);};
        }
        identityHelp=Caption("This is the name other players see.",34,367,520,23,Muted,14);
        deckHelp=Caption("Restore the starter deck in the selected slot. Other decks stay saved.",270,373,680,40,Muted,15);
        repairHelp=Caption("Apply this patch again. Your saves and replays stay in place.",270,426,680,40,Muted,15);
        uninstallHelp=Caption("Restore the original game files. Keep your settings, saves and backups.",270,479,680,40,Muted,15);
        Place(offlinePlay,"PLAY OFFLINE",532,565,169,60);
        offlinePlay.TabIndex=19; offlinePlay.Font=Face(16,true);
        offlinePlay.AccessibleDescription="Launch local play once without changing the saved server.";
        offlinePlay.Click+=delegate{StartClient(true);};
        foreach(var panel in new[]{practiceMenu,progressMenu}) {
            panel.SetBounds(34,292,928,236);
            panel.TabIndex=9; panel.Visible=false; panel.BackColor=Base;
            panel.AutoScroll=true; panel.AutoScrollMargin=new Size(0,9);
            Controls.Add(panel);
        }
        practiceMenu.AccessibleName="Client settings";
        progressMenu.AccessibleName="Progression";
        Option(practiceMenu,profileView,"Enable player profile",0,0,280,27,0);
        var experimental=new OptionLabel{Text="EXPERIMENTAL",Font=Face(13,true),ForeColor=Gold,
            TextAlign=ContentAlignment.MiddleRight};
        experimental.SetBounds(702,0,188,27); practiceMenu.Controls.Add(experimental);
        profileView.AccessibleDescription=Hint(practiceMenu,
            "Open your profile and Match History from your portrait. This saves immediately. Matches are recorded even when the view is off.",29,46).Text;
        ConnectMenuOption(profileView,"profile-view.txt","Profile and Match History enabled for the next launch.",
            "Profile hidden. Match history will still be recorded.");
        Divider(practiceMenu,81);
        Option(practiceMenu,practiceAuto,"Automatic AI rating",0,92,250,27,1);
        practiceRating.SetBounds(550,92,340,27);practiceRating.Font=Face(15,true);
        practiceRating.TextAlign=ContentAlignment.MiddleRight;practiceRating.ForeColor=Cyan;
        practiceMenu.Controls.Add(practiceRating);
        Hint(practiceMenu,"",122,44,practiceHelp);
        var fixedTitle=new OptionLabel{Text="Fixed AI rating   (0 to 2,000)",ForeColor=White,Font=Face(14,true),
            TextAlign=ContentAlignment.MiddleLeft};
        fixedTitle.SetBounds(0,168,296,30);practiceMenu.Controls.Add(fixedTitle);
        practiceFixed.Minimum=0;practiceFixed.Maximum=2000;practiceFixed.TabIndex=2;
        practiceFixed.SetBounds(742,169,148,29); practiceFixed.Font=Face(16,true);
        practiceFixed.BackColor=Input;practiceFixed.ForeColor=White;
        practiceFixed.BorderStyle=BorderStyle.FixedSingle;practiceFixed.TextAlign=HorizontalAlignment.Center;
        practiceFixed.AccessibleName="Fixed AI rating";
        practiceFixed.AccessibleDescription="Set bot strength for solo or co-op play. Beginner sets 5.";
        practiceMenu.Controls.Add(practiceFixed);
        aiPresets.SetBounds(302,169,202,32);
        aiPresets.Font=Face(14,true);
        aiPresets.BackColor=Input;aiPresets.ForeColor=White;
        aiPresets.DropDownStyle=ComboBoxStyle.DropDownList;
        aiPresets.AccessibleName="AI difficulty preset";
        aiPresets.Items.AddRange(new object[]{"Beginner","Easy10p","Easy20p","Easy30p","Easy40p",
            "Easy50p","Easy60p","Easy70p","Easy80p","Easy (90%)","Normal","Hard"});
        aiPresets.SelectionChangeCommitted+=delegate{
            int presetIndex=aiPresets.SelectedIndex;
            if(presetIndex<0)return;
            practiceAuto.Checked=false;
            practiceFixed.Value=aiTargets[presetIndex];
        };
        practiceMenu.Controls.Add(aiPresets);
        Option(practiceMenu,beginnerAi,"BEGINNER (5)",520,166,204,36,8);
        beginnerAi.AccessibleDescription="Set fixed AI rating to 5. Choose Save AI Settings to apply.";
        beginnerAi.Click+=delegate{practiceAuto.Checked=false;practiceFixed.Value=5;};
        Divider(practiceMenu,209);
        Option(practiceMenu,practiceGrounds,"Proving Grounds",0,219,495,26,3);
        Hint(practiceMenu,"",250,46,groundsHelp);
        Option(practiceMenu,practiceSave,"SAVE AI SETTINGS",0,305,220,40,4);
        Option(practiceMenu,discardAi,"DISCARD",230,305,132,40,5);
        Divider(practiceMenu,360);
        mmrProfile.AutoEllipsis=true; mmrProfile.UseMnemonic=false; mmrProfile.ForeColor=White;
        Option(practiceMenu,mmrProfile,"",0,377,380,32,9);
        playerMmr.BackColor=Input; playerMmr.ForeColor=White;
        playerMmr.BorderStyle=BorderStyle.FixedSingle; playerMmr.TextAlign=HorizontalAlignment.Center;
        playerMmr.AccessibleName="Player MMR";
        Option(practiceMenu,playerMmr,"",390,376,146,32,10);
        Option(practiceMenu,saveMmr,"SAVE MMR",550,370,174,40,11);
        Option(practiceMenu,discardMmr,"DISCARD",734,370,156,40,12);
        Hint(practiceMenu,"",418,46,mmrHint);
        playerMmr.TextChanged+=delegate{UpdatePracticeTarget();};
        discardMmr.Click+=delegate{LoadAi();UpdateAction();};
        saveMmr.Click+=delegate{
            int requestedMmr;
            if(installed==null || !RatingEdited() || TargetEdited() || !ReadRatingInput(out requestedMmr))return;
            try {
                SetPlayerRating(installed,requestedMmr);
                LoadAi();
                if(aiAvailable)status.Text="Player MMR saved.";
            } catch(Exception) {
                status.Text="Could not save player MMR. Close the game and check the profile folder.";
            }
        };
        Divider(practiceMenu,470);
        Option(practiceMenu,developerMenu,"Enable developer menu",0,480,490,27,13);
        developerMenu.AccessibleDescription=Hint(practiceMenu,
            "Show Developer on the main menu for live FPS, frame time, connection details and replay loading. Saved immediately for the next launch.",510,60).Text;
        ConnectMenuOption(developerMenu,"developer-menu.txt","Developer menu enabled for the next launch.",
            "Developer menu hidden for the next launch. Replays remain available.");
        practiceAuto.CheckedChanged+=delegate{UpdatePracticeTarget();};
        practiceGrounds.CheckedChanged+=delegate{UpdatePracticeTarget();};
        practiceFixed.ValueChanged+=delegate{UpdatePracticeTarget();};
        discardAi.Click+=delegate{LoadAi();UpdateAction();};

        Option(progressMenu,fundUnits,"ADD WAR CREDITS",0,4,192,38,0);
        fundUnits.AccessibleDescription="Add enough War Credits to buy all remaining unit blueprints.";
        var creditHint=Hint(progressMenu,"Top up your balance to buy every remaining unit in Unit Blueprints. Proving Grounds rewards still require wins.",0,48);
        creditHint.SetBounds(208,0,676,48);
        Divider(progressMenu,52);
        seasonLevel.SetBounds(0,64,880,25);seasonLevel.Font=Face(16,true);progressMenu.Controls.Add(seasonLevel);
        Hint(progressMenu,"Unlock all 20 season cosmetics or use only earned rewards. You keep earning XP either way.",94,44);
        Option(progressMenu,seasonUnlock,"UNLOCK ALL",0,143,192,38,1);
        Option(progressMenu,seasonReset,"RESET PASS",204,143,175,38,2);
        Hint(progressMenu,"Reset Pass clears season XP and locks all 20 rewards again. Your rating and Proving Grounds wins stay intact.",192,47);
        Divider(progressMenu,245);
        var rating=new OptionLabel{Text="SHARED RATING",ForeColor=Cyan,Font=Face(16,true)};
        rating.SetBounds(0,260,490,25);progressMenu.Controls.Add(rating);
        Hint(progressMenu,"Reset solo and multiplayer MMR to zero, switch to automatic AI and restart Proving Grounds at 0 of 5 wins.",289,45);
        Option(progressMenu,practiceReset,"RESET RATING",0,340,192,38,3);
        practiceReset.Danger=true;
        ConnectProgressActions();
    }

    void SelectSection(ClientSection next) {
        if(!dashboard || !ClientIdle)return;
        if(section!=next) {
            section=next;
            if(next==ClientSection.Progression || confirmingSeasonReset)LoadSeason();
        }
        LayoutClient();
        if(next==ClientSection.Settings)practiceMenu.AutoScrollPosition=Point.Empty;
        if(next==ClientSection.Progression)progressMenu.AutoScrollPosition=Point.Empty;
    }

    // The installed client uses the full content area. Setup, server,
    // editor and replay views keep their own layouts.
    void LayoutClient() {
        bool client=!Server && !Workspace;
        bool home=dashboard && client;
        bool setup=home && section==ClientSection.Install;
        bool play=home && section==ClientSection.Play;
        bool identity=client && (!home || play);
        SuspendLayout();
        try {
            bool idle=ClientIdle;
            var tabs=new[]{playTab,settingsTab,progressionTab,installationTab,changelogTab};
            for(int i=0;i<tabs.Length;i++) {
                var tab=tabs[i];
                tab.Visible=home;tab.Enabled=idle;
                tab.SelectedTab=i==(int)section;
                tab.AccessibleName=tab.Text+(tab.SelectedTab?", selected":"");tab.Invalidate();
            }
            foreach(var field in gameFields)field.Visible=!Workspace && (!home || setup);
            foreach(var field in clientFields)field.Visible=identity;
            foreach(var field in playSummary)field.Visible=play;
            practiceMenu.Visible=home && section==ClientSection.Settings;
            progressMenu.Visible=home && section==ClientSection.Progression;
            practiceMenu.Enabled=progressMenu.Enabled=idle;
            reset.Visible=uninstall.Visible=client && (!home || setup);
            if(client)reset.Enabled=uninstall.Enabled=idle && (home || HasGame());
            reinstall.Visible=setup && installed!=null;
            offlinePlay.Visible=home;
            offlinePlay.Enabled=idle && installed!=null;
            if(ServerOnly)return;
            panelTitle.Visible=!home;
            if(client)panelTitle.Text="CHANGELOG";
            if(changes!=null) {
                changes.Visible=client && (!home || section==ClientSection.Changelog);
                changes.BackColor=home?Base:Side;
                if(home)Box(changes,34,293,928,231);
                else Box(changes,614,239,354,289);
            }
            serverList.Visible=identity;
            serverList.Enabled=idle;
            identityHelp.Visible=play;
            deckHelp.Visible=uninstallHelp.Visible=repairHelp.Visible=setup;
            if(home) {
                Box(version,581,187,381,40);
                Box(gameTitle,34,291,400,20);Box(game,46,325,772,24);
                Box(browse,846,315,116,40);
                Box(nameTitle,34,298,265,20);Box(nameHint,310,298,248,20);
                Box(playerName,46,332,498,24);
                Box(addressTitle,34,402,202,20);Box(addressHint,240,402,316,20);
                Box(address,46,436,351,24);Box(serverList,412,426,42,40);Box(check,464,426,92,40);
                Box(connection,51,478,122,29);Box(remoteVersion,171,478,282,29);Box(latency,453,478,103,29);
                Box(activity,51,505,505,24);
                Box(reset,34,373,210,40);Box(reinstall,34,426,210,40);Box(uninstall,34,479,210,40);
                Box(status,34,554,477,79);Box(install,712,565,250,60);
            } else {
                Box(version,Combined?449:254,185,Combined?111:304,42);
                Box(gameTitle,32,243,224,20);Box(game,46,277,372,24);Box(browse,442,267,114,40);
                Box(nameTitle,32,326,224,20);Box(nameHint,300,326,256,20);
                Box(playerName,46,360,498,24);
                Box(addressTitle,32,409,224,20);Box(addressHint,263,409,293,20);
                Box(address,46,443,334,24);Box(serverList,392,433,40,40);Box(check,442,433,114,40);
                Box(connection,53,486,122,30);Box(remoteVersion,181,486,246,30);Box(latency,435,486,121,30);
                Box(activity,53,514,503,23);
                Box(reset,34,599,202,34);Box(uninstall,248,599,174,34);
                Box(status,32,551,635,46);Box(install,695,565,267,60);
            }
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
            int rating=savedRating=data[0];
            playerMmr.Text=rating.ToString(CultureInfo.InvariantCulture);
            mmrProfile.Text="Player MMR    "+installed.Name+" / "+installed.Profile;
            savedTarget=data[1]; provingWins=data[2];
            DisplayRating(rating);
            practiceGrounds.Checked=savedGrounds=provingWins<5;
            practiceAuto.Checked=savedTarget<0;
            practiceFixed.Value=savedTarget<0?rating:savedTarget;
            aiAvailable=true;
        } catch(Exception) {
            mmrProfile.Text="Player MMR unavailable";
            playerMmr.Clear();
            DisplayRating(-1);
            status.Text="Could not read the AI settings. Your rating was left unchanged.";
        } finally {
            readingOptions=false;
            UpdatePracticeTarget();
        }
    }
    bool ReadRatingInput(out int rating) {
        return int.TryParse(playerMmr.Text,NumberStyles.None,CultureInfo.InvariantCulture,out rating)
            && rating>=0 && rating<=2000;
    }
    bool RatingEdited() {
        return aiAvailable && playerMmr.Text!=savedRating.ToString(CultureInfo.InvariantCulture);
    }
    bool AiEdited() { return TargetEdited() || RatingEdited(); }
    bool TargetEdited() {
        return aiAvailable && (savedTarget!=(practiceAuto.Checked?-1:(int)practiceFixed.Value) ||
            savedGrounds!=practiceGrounds.Checked);
    }
    void UpdatePracticeTarget() {
        if(readingOptions)return;
        // Only one editor may be dirty so reloading after Save or Discard is safe.
        bool editTarget=aiAvailable && !RatingEdited();
        int rating;
        bool valid=ReadRatingInput(out rating);
        playerMmr.Enabled=aiAvailable && !TargetEdited();
        discardMmr.Enabled=RatingEdited();
        saveMmr.Enabled=RatingEdited() && valid;
        mmrHint.ForeColor=RatingEdited() && !valid ? White : Muted;
        playerMmr.AccessibleDescription=mmrHint.Text=RatingEdited() && !valid
            ? "Enter a whole number from 0 to 2000 using digits only."
            : TargetEdited() ? "Save or discard AI settings before editing player MMR."
            : "0 to 2000. Changes your rating for Auto and multiplayer. Keeps fixed AI and Proving Grounds progress.";
        practiceAuto.Enabled=practiceReset.Enabled=beginnerAi.Enabled=editTarget;
        aiPresets.Enabled=editTarget;
        aiPresets.SelectedIndex=practiceAuto.Checked?-1:Array.IndexOf(aiTargets,(int)practiceFixed.Value);
        practiceFixed.Enabled=editTarget && !practiceAuto.Checked;
        practiceGrounds.Enabled=editTarget && practiceAuto.Checked;
        practiceGrounds.Text="Proving Grounds"+(provingWins<5 ? "    "+provingWins+" / 5 wins" : "");
        practiceAuto.AccessibleDescription=practiceHelp.Text=practiceAuto.Checked
            ? "Match bots to your MMR. In co-op each player sets one opponent. Choose Beginner for a gentle start, then save."
            : "Each player sets one opponent. 100 = 10%, 900 = Easy, 1,000 = Normal. Fixed pauses solo MMR and Proving Grounds.";
        practiceGrounds.AccessibleDescription=groundsHelp.Text=!practiceAuto.Checked
            ? "Turn on automatic AI to resume the series. Your wins are saved."
            : practiceGrounds.Checked
                ? "Start 1v1 against the AI immediately. Win five matches to open team modes. Clear this option to skip the series."
                : "Check to start a new five-win series without resetting MMR. Team modes are locked during the series.";
        practiceSave.Enabled=discardAi.Enabled=TargetEdited();
        if(!aiAvailable)return;
        if(RatingEdited())status.Text="Player MMR pending. Save or discard it before playing.";
        else if(TargetEdited())status.Text="AI changes pending. Save or discard them before playing.";
        else if(status.Text.StartsWith("AI changes pending") || status.Text.StartsWith("Player MMR pending"))UpdateAction();
    }
    bool ResolveAiEdits() {
        if(!dashboard || !AiEdited())return true;
        SelectSection(ClientSection.Settings);
        Control pending=RatingEdited()?(Control)playerMmr:practiceSave;
        practiceMenu.ScrollControlIntoView(pending);
        pending.Focus();
        UpdatePracticeTarget();
        return false;
    }
}
