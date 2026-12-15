using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

internal sealed class StableRelease {
    const string Project = "Vegasq/battleaces_resurrection";
    const string Releases = "https://github.com/" + Project + "/releases/";
    const string Number = @"([0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9})";
    internal readonly string VersionText, Download;
    internal readonly bool HasSignature;
    internal string AssetRoot { get { return Releases+"download/v"+VersionText+"/"; } }
    StableRelease(string version, string url, bool signed = false) {
        VersionText = version; Download = url; HasSignature = signed;
    }

    internal static StableRelease Parse(string label, string json) {
        try {
            var data = new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(json);
            var local = Regex.Match(label, @"\AVersion " + Number + @"(-[0-9a-zA-Z.-]+)?(?: \(build [0-9a-f]{7}(?:, modified)?\))?\z");
            if (!local.Success || (bool)data["draft"] || (bool)data["prerelease"] ||
                String.IsNullOrWhiteSpace(data["published_at"] as string)) return null;
            string tag = data["tag_name"] as string;
            var remote = Regex.Match(tag, @"\Av" + Number + @"\z");
            string page = Releases + "tag/" + tag;
            if (!remote.Success || data["html_url"] as string != page) return null;
            var current = new Version(local.Groups[1].Value);
            var candidate = new Version(remote.Groups[1].Value);
            if (candidate < current || (candidate == current && !local.Groups[2].Success)) return null;
            // Derive destinations from the fixed project and validated numeric tag.
            string version = remote.Groups[1].Value;
            var assets = data["assets"] as System.Collections.IEnumerable;
            StableRelease legacy=null;
            bool launcher=false, manifest=false, signature=false;
            if (assets != null) foreach (var item in assets) {
                var asset = item as Dictionary<string,object>;
                if (asset == null || asset["state"] as string != "uploaded") continue;
                string name = asset["name"] as string;
                if (name == "BattleAces-Launcher-" + version + ".exe")
                    launcher=true;
                if (name == "release-manifest.json") manifest=true;
                if (name == "release-manifest.json.sig") signature=true;
                if (name == "BattleAces-Installer-" + version + ".exe" ||
                    name == "BattleAces-Client-Installer-" + version + ".exe")
                    legacy=new StableRelease(version, Releases + "download/" + tag + "/" + name);
            }
            if (launcher) return new StableRelease(version, Releases+"download/"+tag+"/BattleAces-Launcher-"+version+".exe",
                                                   manifest && signature);
            return legacy ?? new StableRelease(version, page);
        } catch (Exception) { return null; }
    }

    internal static StableRelease Check(string label) {
        try {
            // The legacy Framework compiler can default to TLS 1.0. Keep modern OS defaults.
            if (ServicePointManager.SecurityProtocol != 0)
                ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            var request = (HttpWebRequest)WebRequest.Create("https://api.github.com/repos/" + Project + "/releases/latest");
            request.UserAgent = "BattleAcesResurrection-Launcher";
            request.Accept = "application/vnd.github+json";
            request.Timeout = request.ReadWriteTimeout = 5000;
            request.AllowAutoRedirect = false;
            using (var response = (HttpWebResponse)request.GetResponse()) {
                if (response.StatusCode != HttpStatusCode.OK || response.ContentLength > 512*1024) return null;
                using (var input = new StreamReader(response.GetResponseStream(),Encoding.UTF8)) {
                    char[] buffer = new char[512*1024+1];
                    int count = input.ReadBlock(buffer,0,buffer.Length);
                    return count == buffer.Length ? null : Parse(label,new string(buffer,0,count));
                }
            }
        } catch (Exception) { return null; } // Offline play and setup never depend on GitHub.
    }
}

internal sealed partial class Installer {
    readonly ActionButton update = new ActionButton();
    readonly Timer updateTimer = new Timer();
    StableRelease available;
    bool lookingForUpdate;

    void SetUpdate(StableRelease release) {
        if (updating) return;
        available = release;
        update.Visible = release != null;
        if (release == null) return;
        update.Text = (release.HasSignature ? "UPDATE TO  " : "DOWNLOAD UPDATE  ") + release.VersionText;
        update.AccessibleName = release.HasSignature ? "Update the launcher and client to " + release.VersionText :
            "New stable release available. Download " + release.VersionText + " from GitHub";
    }

    void RefreshRelease() {
        if (lookingForUpdate || IsDisposed || Disposing) return;
        lookingForUpdate = true;
        string label = version.Text;
        Task.Run(() => {
            var release = StableRelease.Check(label);
            OnForm(() => {
                lookingForUpdate = false;
                if (!IsDisposed && !Disposing) SetUpdate(release);
            });
        });
    }

    void OpenUpdate(object sender, EventArgs args) {
        if (updating) { CancelUpdate(); return; }
        if (available == null) return;
        if (available.HasSignature) { BeginUpdate(available); return; }
        try {
            Process.Start(new ProcessStartInfo(available.Download) { UseShellExecute = true });
        } catch (Exception) {
            MessageBox.Show(this,"Open the project's GitHub Releases page to download the latest launcher.",
                "Could not open your browser",MessageBoxButtons.OK,MessageBoxIcon.Information);
        }
    }
}
