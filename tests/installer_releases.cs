using System;
using System.IO;
using System.Reflection;
using System.Text;
using System.Windows.Forms;

class ReleaseChecks {
    const BindingFlags Static = BindingFlags.Static|BindingFlags.NonPublic;
    const BindingFlags Instance = BindingFlags.Instance|BindingFlags.NonPublic;
    static void Require(bool value) {
        if (!value) throw new Exception("Unexpected launcher release result");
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
        const string name = "BattleAces-Installer-0.5.1.exe";
        string json = "{\"tag_name\":\"v0.5.1\",\"draft\":false,\"prerelease\":false,\"published_at\":\"2026-12-01\","+
            "\"html_url\":\""+repository+"tag/v0.5.1\",\"assets\":[{\"name\":\""+name+"\",\"state\":\"uploaded\"}]}";
        object found = parse("0.5.0 (build abcd123)", json);
        Require(found != null);
        Require((string)stable.GetField("Download",Instance).GetValue(found)==repository+"download/v0.5.1/"+name);
        Require(parse("0.5.1-rc4.2",json)!=null);
        Require(parse("0.5.1",json)==null && parse("0.6.0",json)==null);
        Require(parse("0.5.0",json.Replace("draft\":false","draft\":true"))==null);
        Require(parse("0.5.0",json.Replace("prerelease\":false","prerelease\":true"))==null);
        Require(parse("0.5.0",json.Replace("v0.5.1","v0.5.1-rc1"))==null);
        Require(parse("0.5.0",json.Replace("github.com","invalid.example"))==null);
        Require(parse("0.5.0","bad json")==null && parse("unavailable",json)==null);
        Require((string)stable.GetField("Download",Instance).GetValue(parse("0.5.0",json.Replace(name,"other.exe")))==repository+"tag/v0.5.1");
        using (var form = (Form)Activator.CreateInstance(type,Instance,null,new object[]{null,false},null)) {
            form.Opacity=0; form.ShowInTaskbar=false; form.Show(); Application.DoEvents();
            var button=(Button)type.GetField("update",Instance).GetValue(form);
            Require(!button.Visible);
            var set=type.GetMethod("SetUpdate",Instance);
            set.Invoke(form,new[]{found});
            Require(button.Visible && button.Enabled && button.Text.Contains("0.5.1"));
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
