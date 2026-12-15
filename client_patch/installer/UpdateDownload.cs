using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;

// GitHub chooses when to offer an update. The embedded release key decides
// which exact file can be started. Never execute a URL supplied by the API.
internal sealed class UpdateDownload {
    const int MaxBytes = 128*1024*1024;
    internal readonly string Hash;
    internal readonly int Length;

    internal UpdateDownload(string version, byte[] manifest, byte[] signature) {
        if (manifest.Length > 16384 || signature.Length != 384) throw Invalid();
        using (var key = Assembly.GetExecutingAssembly().GetManifestResourceStream("BattleAces.UpdateKey"))
        using (var reader = new StreamReader(key))
        using (var rsa = new RSACryptoServiceProvider(new CspParameters(24) { Flags=CspProviderFlags.CreateEphemeralKey })) {
            rsa.ImportParameters(new RSAParameters {
                Modulus=Convert.FromBase64String(reader.ReadToEnd()), Exponent=new byte[]{1,0,1}
            });
            if (!rsa.VerifyData(manifest,"SHA256",signature)) throw Invalid();
        }
        var json = new JavaScriptSerializer();
        var release = json.Deserialize<Dictionary<string,object>>(Encoding.UTF8.GetString(manifest));
        var source = (Dictionary<string,object>)release["source"];
        var artifacts = (Dictionary<string,object>)release["artifacts"];
        var setup = (Dictionary<string,object>)artifacts["setup"];
        Length = (int)setup["bytes"];
        Hash = (string)setup["sha256"];
        if ((int)release["schema"] != 1 || (string)release["product"] != "combined" ||
            (bool)source["dirty"] || (string)release["version"] != version ||
            (string)setup["file"] != "BattleAces-Launcher-"+version+".exe" ||
            Length < 1 || Length > MaxBytes || !Regex.IsMatch(Hash,@"\A[0-9a-f]{64}\z")) throw Invalid();
    }
    static InvalidDataException Invalid() {
        return new InvalidDataException("Could not verify the publisher, version or file. The update was stopped.");
    }
    internal void Verify(Stream input) {
        if (input.Length != Length) throw Invalid();
        input.Position = 0;
        using (var sha = SHA256.Create()) {
            if (BitConverter.ToString(sha.ComputeHash(input)).Replace("-","").ToLowerInvariant() != Hash)
                throw Invalid();
        }
    }
    internal static void Copy(Stream input, Stream output, int limit, Action<int> progress, CancellationToken stop) {
        byte[] buffer = new byte[65536];
        int count = 0, prior = -1;
        for (;;) {
            stop.ThrowIfCancellationRequested();
            int n = input.Read(buffer,0,buffer.Length);
            if (n == 0) break;
            count += n;
            if (count > limit) throw Invalid();
            output.Write(buffer,0,n);
            int percent = (int)(100L*count/limit);
            if (progress != null && percent != prior) progress(prior=percent);
        }
        stop.ThrowIfCancellationRequested();
    }
    static void Get(string url, Stream output, int limit, Action<int> progress, CancellationToken stop) {
        var uri = new Uri(url);
        for (int hop=0; hop<4; hop++) {
            stop.ThrowIfCancellationRequested();
            if (uri.Scheme!="https" || !uri.IsDefaultPort || uri.UserInfo.Length!=0 ||
                (uri.Host!="github.com" && uri.Host!="release-assets.githubusercontent.com" &&
                 uri.Host!="objects.githubusercontent.com")) throw Invalid();
            var request = (HttpWebRequest)WebRequest.Create(uri);
            request.AllowAutoRedirect=false;
            request.UserAgent="BattleAcesResurrection-Launcher";
            request.Timeout=15000;
            request.ReadWriteTimeout=30000;
            using (stop.Register(request.Abort))
            using (var response=(HttpWebResponse)request.GetResponse()) {
                if ((int)response.StatusCode==302 || (int)response.StatusCode==307) {
                    uri=new Uri(uri,response.Headers["Location"]);
                    continue;
                }
                if (response.StatusCode!=HttpStatusCode.OK || response.ContentLength>limit) throw Invalid();
                using (var input=response.GetResponseStream()) Copy(input,output,limit,progress,stop);
                return;
            }
        }
        throw Invalid();
    }
    static byte[] Metadata(string url, int limit, CancellationToken stop) {
        using (var stream=new MemoryStream()) {
            Get(url,stream,limit,null,stop);
            return stream.ToArray();
        }
    }
    internal static void Ordinary(string path) {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
            throw new IOException("A linked file or folder prevents this update.");
    }
    internal static FileStream Stage(StableRelease release, string game, Action<int> progress, CancellationToken stop) {
        var url=release.AssetRoot+"release-manifest.json";
        var package=new UpdateDownload(release.VersionText,Metadata(url,16384,stop),Metadata(url+".sig",384,stop));
        string folder;
        if (game==null) {
            folder=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                "BattleAcesResurrection");
            Directory.CreateDirectory(folder);
        } else folder=Path.Combine(game,".battleaces-resurrection");
        Ordinary(folder);
        foreach (string part in new[]{"launcher",package.Hash.Substring(0,20)}) {
            folder=Path.Combine(folder,part);
            Directory.CreateDirectory(folder);
            Ordinary(folder);
        }
        string target=Path.Combine(folder,ClientLauncher.FileName);
        if (!File.Exists(target)) {
            string temp=Path.Combine(folder,Guid.NewGuid().ToString("N")+".partial");
            bool created=false;
            try {
                using (var output=new FileStream(temp,FileMode.CreateNew,FileAccess.ReadWrite,FileShare.None)) {
                    created=true;
                    Get(release.Download,output,package.Length,progress,stop);
                    output.Flush(true);
                    package.Verify(output);
                }
                stop.ThrowIfCancellationRequested();
                File.Move(temp,target);
                created=false;
            } finally { if (created) File.Delete(temp); }
        }
        Ordinary(target);
        // Keep the verified file open without write/delete sharing through startup.
        var file=File.OpenRead(target);
        try { package.Verify(file); return file; }
        catch { file.Dispose(); throw; }
    }
}
