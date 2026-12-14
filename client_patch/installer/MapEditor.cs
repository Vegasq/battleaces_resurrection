using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Windows.Forms;

internal sealed partial class Installer {
    bool Editor;
    readonly ActionButton editorTab = new ActionButton(), openEditor = new ActionButton();
    readonly List<Control> editorFields = new List<Control>(), gameFields = new List<Control>();

    void LayoutEditor() {
        Place(editorTab,"MAP EDITOR",220,188,124,40);
        editorTab.AccessibleRole = AccessibleRole.PageTab;
        editorTab.TabIndex = 2;
        editorTab.Font = Face(16,true);
        editorTab.Click += delegate { SwitchEditor(); };
        int start = Controls.Count;
        Caption("OFFLINE WORKSPACE",34,250,510,22,Cyan,14,true);
        Caption("Edit a map",32,277,510,47,White,32,true);
        Caption("Pick a map and paint trees, grass, dunes and more. Use Movement to check the routes between bases.",
                34,329,491,92,White,18);
        Caption("Choose Save for Try Deck and save the .bamap file in Documents / Battle Aces / Maps.",
                34,400,491,70,Muted,17);
        Caption("SYMMETRY",614,252,344,22,Cyan,14,true);
        Caption("Use a half turn or a quarter turn to repeat your edits across the map.",
                614,280,333,66,White,16);
        Caption("SHORTCUTS",614,363,340,22,Cyan,14,true);
        Caption("F             Fit the map to the window\r\nCtrl + Z    Undo the last edit\r\nCtrl + Y    Redo an edit\r\nCtrl + S    Save a project",
                614,392,338,111,White,16);
        Caption("In Edit Deck, choose your local map above Try Deck. You can save again between matches.",
                34,469,500,65,Muted,16);
        var folder = new ActionButton();
        Place(folder,"OPEN MAPS FOLDER",34,565,252,60);
        folder.TabIndex = 21;
        folder.Click += delegate {
            try {
                Process.Start(new ProcessStartInfo(MapsFolder()) { UseShellExecute=true });
            } catch (Exception error) {
                MessageBox.Show(this,"Could not open Maps. " + error.Message,
                                "Map Editor",MessageBoxButtons.OK,MessageBoxIcon.Error);
            }
        };
        openEditor.Primary = true;
        Place(openEditor,"OPEN MAP EDITOR",695,565,267,60);
        openEditor.TabIndex = 20;
        openEditor.Click += delegate {
            try {
                MapsFolder();
                string file = EditorFile();
                Process.Start(new ProcessStartInfo(file) {UseShellExecute=true});
            } catch (Exception error) {
                MessageBox.Show(this,"Could not open the map editor. " + error.Message,
                                "Map Editor",MessageBoxButtons.OK,MessageBoxIcon.Error);
            }
        };
        for (int i=start; i<Controls.Count; i++) editorFields.Add(Controls[i]);
    }

    static string MapsFolder() {
        string path = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments),
                                   "Battle Aces","Maps");
        Directory.CreateDirectory(path);
        return path;
    }

    // The executable contains a self-contained HTML page, with no local game
    // paths or executable attachments. Never open a project as an HTML file.
    static string EditorFile() {
        using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("BattleAces.MapEditor"))
        using (var sha = SHA256.Create()) {
            if (stream == null) throw new InvalidOperationException("Use the combined installer.");
            string folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                         "BattleAcesResurrection","Map Editor");
            Directory.CreateDirectory(folder);
            string hash = BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","");
            string path = Path.Combine(folder,"editor-"+hash.Substring(0,16)+".html");
            if (File.Exists(path)) {
                using (var existing=File.OpenRead(path))
                    if (existing.Length == stream.Length && BitConverter.ToString(sha.ComputeHash(existing)).Replace("-","")==hash)
                        return path;
                path = Path.Combine(folder,"editor-"+Guid.NewGuid().ToString("N")+".html");
            }
            stream.Position = 0;
            using (var output = new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                stream.CopyTo(output);
            return path;
        }
    }

    void SwitchEditor() {
        if (!Combined || Editor || worker.IsBusy || launching) return;
        if (Server) SwitchTab(false);
        probeDelay.Stop(); CancelProbe(); ++inspection;
        Editor = true;
        SuspendLayout();
        try { ShowProduct(); }
        finally { ResumeLayout(); Invalidate(true); }
    }
}
