#if EDITOR_DESKTOP
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed partial class Installer {
    internal static byte[] EditorBytes(string resource) {
        using (var input = Assembly.GetExecutingAssembly().GetManifestResourceStream("BattleAces."+resource))
        using (var buffer = new MemoryStream()) {
            if (input == null) throw new InvalidDataException("Missing editor component.");
            input.CopyTo(buffer);
            return buffer.ToArray();
        }
    }

    static string PrepareEditor() {
        // Resolve the managed SDK in memory before JIT compilation of the form.
        var core = new Lazy<Assembly>(()=>Assembly.Load(EditorBytes("WebView.Microsoft.Web.WebView2.Core.dll")));
        var forms = new Lazy<Assembly>(()=>Assembly.Load(EditorBytes("WebView.Microsoft.Web.WebView2.WinForms.dll")));
        AppDomain.CurrentDomain.AssemblyResolve += delegate(object sender, ResolveEventArgs e) {
            string name = new AssemblyName(e.Name).Name;
            if (name == "Microsoft.Web.WebView2.Core") return core.Value;
            if (name == "Microsoft.Web.WebView2.WinForms") return forms.Value;
            return null;
        };
        string root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                   "BattleAcesResurrection","Map Editor");
        byte[] loader = EditorBytes("WebView.WebView2Loader.dll");
        using (var sha = SHA256.Create()) {
            string version = BitConverter.ToString(sha.ComputeHash(loader),0,10).Replace("-","");
            string folder = Path.Combine(root, "Runtime-"+version);
            Directory.CreateDirectory(folder);
            foreach (string file in new[]{"LICENSE.txt","NOTICE.txt","WebView2Loader.dll"}) {
                byte[] data = EditorBytes("WebView."+file);
                string path = Path.Combine(folder,file);
                if (!File.Exists(path))
                    using (var output = new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                        output.Write(data,0,data.Length);
                using (var stream = File.OpenRead(path)) {
                    if (stream.Length != data.Length ||
                        BitConverter.ToString(sha.ComputeHash(stream)) != BitConverter.ToString(sha.ComputeHash(data)))
                        throw new InvalidDataException("Unexpected editor component in "+folder);
                }
            }
            return folder;
        }
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    static Form CreateEditor(string maps, string runtime) {
        return new EditorWindow(maps, runtime);
    }
    static void RunEditor() {
        string runtime = PrepareEditor();
        using (var editor = CreateEditor(MapsFolder(),runtime)) Application.Run(editor);
    }
}

// Only the embedded editor can request file operations. An input document
// is always data. The page receives a display name and an opaque document ID,
// never authority to read or overwrite an arbitrary path.
internal sealed class EditorWindow : Form {
    const string Origin = "https://map-editor.invalid/";
    const int Limit = 2 * 1024 * 1024;
    readonly string maps, runtime;
    readonly WebView2 view = new WebView2();
    readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = 4*1024*1024, RecursionLimit=5 };
    string current, identity, digest;
    string selected, selectedId, selectedDigest;
    bool closing, confirmed, ready, busy;
    public EditorWindow(string folder, string bindings) {
        maps=folder; runtime=bindings;
        Text="Battle Aces Map Editor";
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        BackColor=Color.FromArgb(8,17,29);
        StartPosition=FormStartPosition.CenterScreen;
        var screen=Screen.FromPoint(Cursor.Position).WorkingArea;
        Size=new Size(Math.Min(1500,screen.Width-40),Math.Min(960,screen.Height-40));
        MinimumSize=new Size(800,550);
        view.Dock=DockStyle.Fill;
        view.DefaultBackgroundColor=BackColor;
        view.AllowExternalDrop=false;
        Controls.Add(view);
        Shown+=Start;
        FormClosing+=ConfirmClose;
    }

    async void Start(object sender, EventArgs e) {
        try {
            CoreWebView2Environment.SetLoaderDllFolderPath(runtime);
            var env=await CoreWebView2Environment.CreateAsync(null,
                Path.Combine(Path.GetDirectoryName(runtime),"Window data"));
            if (IsDisposed) return;
            await view.EnsureCoreWebView2Async(env);
            var browser=view.CoreWebView2;
            browser.Settings.AreDevToolsEnabled=false;
            browser.Settings.AreHostObjectsAllowed=false;
            browser.Settings.AreBrowserAcceleratorKeysEnabled=false;
            browser.Settings.AreDefaultContextMenusEnabled=false;
            browser.Settings.IsStatusBarEnabled=false;
            browser.Settings.IsWebMessageEnabled=true;
            browser.Settings.IsZoomControlEnabled=false;
            browser.PermissionRequested+=(s,a)=>a.State=CoreWebView2PermissionState.Deny;
            browser.NewWindowRequested+=(s,a)=>a.Handled=true;
            browser.NavigationStarting+=(s,a)=>a.Cancel=a.Uri!=Origin || ready;
            browser.DownloadStarting+=(s,a)=>a.Cancel=true;
            browser.AddWebResourceRequestedFilter("*",CoreWebView2WebResourceContext.All);
            browser.WebResourceRequested+=(s,a)=>{
                if(a.Request.Uri==Origin && a.ResourceContext==CoreWebView2WebResourceContext.Document) {
                    a.Response=env.CreateWebResourceResponse(new MemoryStream(Installer.EditorBytes("MapEditor")),
                        200,"OK","Content-Type: text/html; charset=utf-8\r\nCache-Control: no-store");
                } else a.Response=env.CreateWebResourceResponse(null,403,"Offline","");
            };
            browser.WebMessageReceived+=(s,a)=>{
                if(a.Source!=Origin || browser.Source!=Origin)return;
                string request=a.TryGetWebMessageAsString();
                if(request!=null && request.Length<=json.MaxJsonLength)
                    BeginInvoke(new Action(()=>HandleRequest(request)));
            };
            browser.NavigationCompleted+=(s,a)=>{if(a.IsSuccess)ready=true;};
            browser.Navigate(Origin);
        } catch(Exception error) {
            if(IsDisposed)return;
            MessageBox.Show(this,"Could not start Map Editor. Check the Microsoft Edge WebView2 Runtime.\n\n"+
                error.Message,Text,MessageBoxButtons.OK,MessageBoxIcon.Error);
            confirmed=true;Close();
        }
    }

    async void ConfirmClose(object sender,FormClosingEventArgs e) {
        if(confirmed || !ready || view.CoreWebView2==null)return;
        e.Cancel=true;
        if(closing||busy)return;
        closing=true;
        try {
            bool saved=await view.CoreWebView2.ExecuteScriptAsync("!drag && clean()")=="true";
            confirmed=saved || MessageBox.Show(this,"Discard unsaved changes and close the editor?",
                Text,MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)==DialogResult.Yes;
        } catch(Exception) {
            confirmed=MessageBox.Show(this,"The editor is unavailable. Close the window?",Text,
                MessageBoxButtons.YesNo)==DialogResult.Yes;
        } finally { closing=false; }
        if(confirmed)BeginInvoke(new Action(Close));
    }

    static string Digest(byte[] data) {
        using(var sha=SHA256.Create())return Convert.ToBase64String(sha.ComputeHash(data));
    }
    static byte[] ReadDocument(string path) {
        using(var input=File.OpenRead(path)) {
            if(input.Length<1 || input.Length>Limit)throw new InvalidDataException("Expected a map under 2 MiB.");
            using(var reader=new BinaryReader(input))return reader.ReadBytes((int)input.Length);
        }
    }
    static void ValidatePath(string path,string extension) {
        if(!String.Equals(Path.GetExtension(path),extension,StringComparison.OrdinalIgnoreCase) ||
            (File.Exists(path) && (File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0))
            throw new InvalidDataException("Choose a regular "+extension+" file.");
    }
    static string Suggested(string name) {
        if(String.IsNullOrWhiteSpace(name) || name.Length>80 || name.IndexOfAny(Path.GetInvalidFileNameChars())>=0 ||
            name!=Path.GetFileName(name) || name.Trim(' ','.').Length==0)
            throw new InvalidDataException("Enter a valid map name.");
        return name;
    }
    // Keep the previous file intact if a disk or sharing error interrupts a save.
    static void WriteDocument(string path,byte[] data,bool replace) {
        string tmp=Path.Combine(Path.GetDirectoryName(path),Guid.NewGuid().ToString("N")+".tmp");
        using(var output=new FileStream(tmp,FileMode.CreateNew,FileAccess.Write,FileShare.None)) {
            try {output.Write(data,0,data.Length);output.Flush(true);}
            catch {output.Dispose(); File.Delete(tmp);throw;}
        }
        try {
            if(replace) File.Replace(tmp,path,null);
            else File.Move(tmp,path);
        } finally {if(File.Exists(tmp))File.Delete(tmp);}
    }
    object SelectDocument() {
        using(var dialog=new OpenFileDialog {
            InitialDirectory=maps, Filter="Battle Aces maps and projects|*.bamap;*.json",
            Title="Open map or project",RestoreDirectory=true, CheckFileExists=true,Multiselect=false
        }) {
            if(dialog.ShowDialog(this)!=DialogResult.OK)return null;
            string path=dialog.FileName;
            ValidatePath(path,path.EndsWith(".json",StringComparison.OrdinalIgnoreCase)?".json":".bamap");
            // Keep the existing save target until the editor validates the
            // new file and accepts any discard prompt.
            return StageDocument(path);
        }
    }
    object StageDocument(string path) {
        byte[] data=ReadDocument(path);
        selected=path;
        selectedId=Guid.NewGuid().ToString("N");
        selectedDigest=Digest(data);
        return new {name=Path.GetFileName(path),id=selectedId,content=Convert.ToBase64String(data)};
    }
    object AdoptDocument(string id) {
        if(selected==null || id!=selectedId)throw new InvalidDataException("Open the file again.");
        current=selected;identity=selectedId;digest=selectedDigest;
        selected=selectedId=selectedDigest=null;
        return new {name=Path.GetFileName(current),id=identity};
    }

    object SaveDocument(string operation,string id,string name,string encoded) {
        bool active=current!=null && id==identity;
        bool publish=operation=="practice";
        bool direct=operation=="save" && active;
        bool playable=publish || (direct && current.EndsWith(".bamap",StringComparison.OrdinalIgnoreCase));
        string extension=playable?".bamap":".json";
        byte[] data=Convert.FromBase64String(encoded);
        if(data.Length<1 || data.Length>Limit)throw new InvalidDataException("Map exceeds 2 MiB.");
        if(playable) {
            string magic=data.Length>=8?Encoding.ASCII.GetString(data,0,8):"";
            if(!((magic=="BAMAP001" && data.Length==200714) ||
                (magic=="BAMAP002" && data.Length>=200739 && data.Length<=200775 &&
                 data[200714]>=4 && data[200714]<=10 && data.Length==200715+6*data[200714])))
                throw new InvalidDataException("Invalid playable map.");
        } else if(data[0]!='{')throw new InvalidDataException("Invalid project.");
        string path;
        bool prompted=false;
        if(publish)path=Path.Combine(maps,Suggested(name)+extension);
        else if(direct)path=current;
        else using(var dialog=new SaveFileDialog {
            InitialDirectory=maps,FileName=Suggested(name)+extension,OverwritePrompt=true,
            RestoreDirectory=true,DefaultExt="json",Filter="Map project|*.json",Title="Save project as"
        }) {
            if(dialog.ShowDialog(this)!=DialogResult.OK)return null;
            path=dialog.FileName;prompted=true;
        }
        ValidatePath(path,extension);
        bool exists=File.Exists(path);
        bool same=active && String.Equals(current,path,StringComparison.OrdinalIgnoreCase);
        if(exists && !prompted && (!same || digest!=Digest(ReadDocument(path)))) {
            string question=same?"This file changed outside the editor. Replace it?":"Replace the existing map?";
            if(MessageBox.Show(this,question+"\n\n"+path,Text,MessageBoxButtons.YesNo,
                MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)return null;
        }
        WriteDocument(path,data,exists);
        if(publish && active && !same)return new {name=Path.GetFileName(path),id=""};
        current=path;identity=Guid.NewGuid().ToString("N");digest=Digest(data);
        return new {name=Path.GetFileName(path),id=identity};
    }

    void HandleRequest(string raw) {
        if(busy||closing||IsDisposed)return;
        busy=true;
        try {
            var request=json.Deserialize<Dictionary<string,string>>(raw);
            string op=request["operation"];
            object result;
            if(op=="folder") {
                Process.Start(new ProcessStartInfo(maps){UseShellExecute=true});result=true;
            } else if(op=="open")result=SelectDocument();
            else if(op=="adopt")result=AdoptDocument(request["id"]);
            else if(op=="save"||op=="as"||op=="practice")
                result=SaveDocument(op,request["id"],request["name"],request["content"]);
            else throw new InvalidDataException("Unknown editor command.");
            view.CoreWebView2.PostWebMessageAsJson(json.Serialize(new { result=result }));
        } catch(Exception ex) {
            if(!IsDisposed)view.CoreWebView2.PostWebMessageAsJson(json.Serialize(new { error=ex.Message }));
        } finally {busy=false;}
    }
}
#endif
