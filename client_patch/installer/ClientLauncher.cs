using System;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.RegularExpressions;

// A download can be renamed or deleted after installation. The shortcut
// always uses the executable in the game it belongs to, never a temp folder.
internal static class ClientLauncher {
    internal const string FileName="Battle Aces Launcher.exe";
    const string State=".battleaces-resurrection";
    static bool Same(string a,string b) { return String.Equals(a,b,StringComparison.OrdinalIgnoreCase); }
    static string Hash(Stream source) {
        using(var sha=new SHA256CryptoServiceProvider())
            return BitConverter.ToString(sha.ComputeHash(source)).Replace("-","").ToLowerInvariant();
    }
    static void Check(string path) {
        if((File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)
            throw new IOException("The launcher cannot be stored in a linked folder or file.");
    }
    // Both the self-contained build and the unpacked client have a versioned
    // location. Prefer that location over a link to another game installation.
    internal static string Owner(string path) {
        try {
            if(String.IsNullOrEmpty(path) || !Path.IsPathRooted(path) || path.StartsWith(@"\\") ||
                !Same(Path.GetFileName(path),FileName) || !File.Exists(path))return null;
            var build=Directory.GetParent(path);
            if(build==null || !Regex.IsMatch(build.Name,@"\A[0-9a-f]{20}\z"))return null;
            var parent=build.Parent;
            if(parent==null || !(Same(parent.Name,"launcher") || Same(parent.Name,"client-runtime")))return null;
            var state=parent.Parent;
            if(state==null || !Same(state.Name,State) || state.Parent==null)return null;
            Check(path);Check(build.FullName);Check(parent.FullName);Check(state.FullName);
            string game=state.Parent.FullName;
            return File.Exists(Path.Combine(game,"Battle Aces.exe")) ? game : null;
        } catch(IOException) { return null; }
          catch(UnauthorizedAccessException) { return null; }
          catch(ArgumentException) { return null; }
    }
    internal static string Publish(string game,string runtimeId) {
        game=Path.GetFullPath(game);
        var assembly=Assembly.GetExecutingAssembly();
        string source=assembly.Location;
        bool bundled=assembly.GetManifestResourceInfo("BattleAces.Payload.zip")!=null;
        Check(source);
        using(var input=File.OpenRead(source)) {
            string digest=Hash(input);
            string folder=Path.Combine(game,State);
            Check(folder);
            if(!File.Exists(Path.Combine(game,"Start Battle Aces.cmd")) ||
               !File.Exists(Path.Combine(folder,"client-config.json")))
                throw new IOException("The installed client is incomplete.");
            string id=bundled?digest.Substring(0,20):runtimeId;
            if(!Regex.IsMatch(id,@"\A[0-9a-f]{20}\z"))throw new IOException("Invalid launcher build.");
            foreach(string part in new[]{bundled?"launcher":"client-runtime",id}) {
                folder=Path.Combine(folder,part);
                if(bundled)Directory.CreateDirectory(folder);
                Check(folder);
            }
            string target=Path.Combine(folder,FileName);
            // The ZIP version needs its siblings. The verified client-runtime
            // already contains that exact launcher and all its dependencies.
            if(bundled && !File.Exists(target)) {
                string temp=Path.Combine(folder,Guid.NewGuid().ToString("N")+".tmp");
                bool created=false;
                try {
                    using(var staged=new FileStream(temp,FileMode.CreateNew,FileAccess.ReadWrite,FileShare.None)) {
                        created=true;
                        input.Position=0;
                        input.CopyTo(staged);staged.Flush(true);staged.Position=0;
                        if(Hash(staged)!=digest)throw new IOException("The launcher copy failed verification.");
                    }
                    File.Move(temp,target);
                    created=false;
                } finally { if(created)File.Delete(temp); }
            }
            Check(target);
            using(var actual=File.OpenRead(target)) {
                if(input.Length!=actual.Length || Hash(actual)!=digest)
                    throw new IOException("A different file already occupies the launcher location. It was preserved.");
            }
            return target;
        }
    }
}
