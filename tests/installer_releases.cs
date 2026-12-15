using System;
using System.IO;
using System.Reflection;
using System.Drawing;
using System.Windows.Forms;

class ReleaseChecks {
    const BindingFlags Static = BindingFlags.Static|BindingFlags.NonPublic;
    const BindingFlags Instance = BindingFlags.Instance|BindingFlags.NonPublic;
    static void Require(bool value) {
        if (!value) throw new Exception("Unexpected launcher release result");
    }
    // WinForms skips OnPaintBackground on opaque controls, even with a transparent BackColor.
    static void CheckButtonBackgrounds(Form form) {
        var getStyle = typeof(Control).GetMethod("GetStyle",Instance);
        foreach (Control button in form.Controls) {
            if (!(button is Button)) continue;
            if (button.BackColor.A != 0 || (bool)getStyle.Invoke(button,new object[]{ControlStyles.Opaque}))
                throw new Exception("Clipped button cannot repaint its corners: "+button.Text);
        }
    }
    // Repaint an actual button onto a surface with deliberately stale pixels.
    static void CheckCorners(Button button) {
        var size = button.Size;
        try {
            foreach (var dimensions in new[]{size, new Size(size.Width*3/4,size.Height*3/4)}) {
                button.Size = dimensions;
                button.Focus();
                using (var bitmap = new Bitmap(button.Width,button.Height))
                using (var g = Graphics.FromImage(bitmap)) {
                    g.Clear(Color.Magenta);
                    var args = new object[]{new PaintEventArgs(g,button.ClientRectangle)};
                    button.GetType().GetMethod("OnPaintBackground",Instance).Invoke(button,args);
                    int cut = Math.Min(12, Math.Min(button.Width,button.Height)/4);
                    using (var behind = (Bitmap)bitmap.Clone()) {
                        button.GetType().GetMethod("OnPaint",Instance).Invoke(button,args);
                        for (int y=0; y<cut-1; y++) for (int x=0; x+y<cut-1; x++) {
                            int right=button.Width-1-x, bottom=button.Height-1-y;
                            Require(behind.GetPixel(x,y).ToArgb()!=Color.Magenta.ToArgb());
                            Require(bitmap.GetPixel(x,y)==behind.GetPixel(x,y));
                            Require(bitmap.GetPixel(right,bottom)==behind.GetPixel(right,bottom));
                        }
                    }
                }
            }
        } finally { button.Size = size; }
    }
    [STAThread] static void Main(string[] args) {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        var asm = Assembly.LoadFile(Path.GetFullPath(args[0]));
        var type = asm.GetType("Installer");
        var stable = asm.GetType("StableRelease");
        Func<string,string,object> parse = (label,body) =>
            stable.GetMethod("Parse",Static).Invoke(null,new object[]{"Version "+label,body});
        const string repository = "https://github.com/Vegasq/battleaces_resurrection/releases/";
        const string name = "BattleAces-Installer-0.6.0.exe";
        string json = "{\"tag_name\":\"v0.6.0\",\"draft\":false,\"prerelease\":false,\"published_at\":\"2026-12-01\","+
            "\"html_url\":\""+repository+"tag/v0.6.0\",\"assets\":[{\"name\":\""+name+"\",\"state\":\"uploaded\"}]}";
        object found = parse("0.5.0 (build abcd123)", json);
        Require(found != null);
        Require((string)stable.GetField("Download",Instance).GetValue(found)==repository+"download/v0.6.0/"+name);
        const string launcher = "BattleAces-Launcher-0.6.0.exe";
        var both=json.Replace("]}",",{\"name\":\""+launcher+"\",\"state\":\"uploaded\"}]}");
        Require((string)stable.GetField("Download",Instance).GetValue(parse("0.5.0",both))==repository+"download/v0.6.0/"+launcher);
        var signed=both.Replace("]}",",{\"name\":\"release-manifest.json.sig\",\"state\":\"uploaded\"},{\"name\":\"release-manifest.json\",\"state\":\"uploaded\"}]}");
        var hasSignature=stable.GetField("HasSignature",Instance);
        Require((bool)hasSignature.GetValue(parse("0.5.0",signed)));
        Require(!(bool)hasSignature.GetValue(parse("0.5.0",signed.Replace(".sig",".missing"))));
        Require(!(bool)hasSignature.GetValue(parse("0.5.0",signed.Replace(launcher,"other.exe"))));
        Require(parse("0.6.0-rc4.2",json)!=null);
        Require(parse("0.6.0",json)==null && parse("0.6.1",json)==null);
        Require(parse("0.5.0",json.Replace("draft\":false","draft\":true"))==null);
        Require(parse("0.5.0",json.Replace("prerelease\":false","prerelease\":true"))==null);
        Require(parse("0.5.0",json.Replace("v0.6.0","v0.6.0-rc1"))==null);
        Require(parse("0.5.0",json.Replace("github.com","invalid.example"))==null);
        Require(parse("0.5.0","bad json")==null && parse("unavailable",json)==null);
        Require((string)stable.GetField("Download",Instance).GetValue(parse("0.5.0",json.Replace(name,"other.exe")))==repository+"tag/v0.6.0");
        using (var form = (Form)Activator.CreateInstance(type,Instance,null,new object[]{null,false},null)) {
            form.Opacity=0; form.ShowInTaskbar=false; form.Show(); Application.DoEvents();
            var button=(Button)type.GetField("update",Instance).GetValue(form);
            Require(!button.Visible);
            var set=type.GetMethod("SetUpdate",Instance);
            set.Invoke(form,new[]{parse("0.5.0",signed)});
            Require(button.Text=="UPDATE TO  0.6.0");
            set.Invoke(form,new[]{found});
            Require(button.Visible && button.Enabled && button.Text.Contains("0.6.0"));
            CheckButtonBackgrounds(form);
            CheckCorners(button);
            CheckCorners((Button)type.GetField("install",Instance).GetValue(form));
            var log=(Control)type.GetField("changes",Instance).GetValue(form);
            Require(log.AccessibleDescription == File.ReadAllText(args[1]));
            log.Refresh();
            var kind=log.GetType();
            var key=kind.GetMethod("OnKeyDown",Instance);
            key.Invoke(log,new object[]{new KeyEventArgs(Keys.End)});
            var pos=kind.GetField("position",Instance);
            Require((int)pos.GetValue(log)>0);
            if (args.Length==3) {
                using(var bitmap=new System.Drawing.Bitmap(form.Width,form.Height)) {
                    form.DrawToBitmap(bitmap,new System.Drawing.Rectangle(0,0,form.Width,form.Height));
                    bitmap.Save(args[2]);
                }
            }
            key.Invoke(log,new object[]{new KeyEventArgs(Keys.Home)});
            Require((int)pos.GetValue(log)==0);
            set.Invoke(form,new object[]{null});
            Require(!button.Visible);
            form.Close();
        }
        Console.WriteLine("PASS release filtering, download destination and all GitHub release changes");
    }
}
