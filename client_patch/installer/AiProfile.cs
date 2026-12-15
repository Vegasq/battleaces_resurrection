using System;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;

internal sealed partial class Installer {
    // Matches ai_ladder_profile.hpp. One small, canonical ASCII record per
    // player. A new profile starts at Normal, with automatic pairing enabled.
    static string AiDirectory(InstalledClient client, bool create) {
        if (!Regex.IsMatch(client.Profile ?? "", @"\A[a-z0-9_-]{1,48}\z") ||
            Regex.IsMatch(client.Profile, @"\A(con|prn|aux|nul|com[1-9]|lpt[1-9])\z"))
            throw new InvalidDataException("Invalid local profile.");
        string folder = client.StateDirectory;
        foreach (string part in new [] { "", "profiles", client.Profile }) {
            folder = Path.Combine(folder, part);
            if (create) Directory.CreateDirectory(folder);
            if (Directory.Exists(folder) && (File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0)
                throw new InvalidDataException("Cannot use a linked profile folder.");
        }
        return folder;
    }

    // Shared by both Play paths and the normal game shortcut. Missing is off.
    static bool ReadProfileView(InstalledClient client) {
        string path=Path.Combine(AiDirectory(client,false),"profile-view.txt");
        try {
            var info=new FileInfo(path);
            if(info.Length!=2 || (info.Attributes & FileAttributes.ReparsePoint)!=0)
                throw new InvalidDataException("Invalid profile view preference.");
            using(var input=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read|FileShare.Delete)) {
                int value=input.ReadByte();
                if((value=='0'||value=='1') && input.ReadByte()=='\n' && input.ReadByte()==-1)return value=='1';
                throw new InvalidDataException("Invalid profile view preference.");
            }
        } catch(FileNotFoundException) { return false; }
          catch(DirectoryNotFoundException) { return false; }
    }

    static void SaveProfileView(InstalledClient client,bool enabled) {
        string folder=AiDirectory(client,true);
        using(var lease=LockProfile(folder)) {
            ReadProfileView(client); // Refuse malformed records and redirects.
            PublishProfile(Path.Combine(folder,"profile-view.txt"),Encoding.ASCII.GetBytes(enabled?"1\n":"0\n"));
        }
    }

    static int[] ReadAiProfile(InstalledClient client) {
        string file = Path.Combine(AiDirectory(client, false), "ai-ladder.txt");
        try {
            var info = new FileInfo(file);
            if (info.Length > 12 || (info.Attributes & FileAttributes.ReparsePoint) != 0)
                throw new InvalidDataException();
            string content;
            using (var stream = new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.Read | FileShare.Delete))
            using (var reader = new StreamReader(stream, Encoding.ASCII, false)) content = reader.ReadToEnd();
            Match match = Regex.Match(content, @"\A(0|[1-9][0-9]{0,3}) (-1|0|[1-9][0-9]{0,3})(?: ([0-4]))?\n\z");
            if (!match.Success) throw new InvalidDataException();
            int rating = Int32.Parse(match.Groups[1].Value, CultureInfo.InvariantCulture);
            int target = Int32.Parse(match.Groups[2].Value, CultureInfo.InvariantCulture);
            if (rating > 2000 || target > 2000) throw new InvalidDataException();
            return new [] { rating, target, match.Groups[3].Success ? match.Groups[3].Value[0]-'0' : 5 };
        } catch (FileNotFoundException) { return new [] { 1000, -1, 0 }; }
          catch (DirectoryNotFoundException) { return new [] { 1000, -1, 0 }; }
    }
    static int ReadAiRating(InstalledClient client) { return ReadAiProfile(client)[0]; }
    static int ReadAiTarget(InstalledClient client) { return ReadAiProfile(client)[1]; }

    // The game owns XP. Re-read under its profile lock so changing access
    // preserves the latest match. Only a confirmed pass reset clears XP.
    static string[] ReadSeason(InstalledClient client) {
        string file=Path.Combine(AiDirectory(client,false),"battle-pass-1.txt");
        try {
            var info=new FileInfo(file);
            if (info.Length>42 || (info.Attributes & FileAttributes.ReparsePoint)!=0)
                throw new InvalidDataException("Invalid season file.");
            string line;
            using(var stream=new FileStream(file,FileMode.Open,FileAccess.Read,FileShare.Read|FileShare.Delete))
            using(var reader=new StreamReader(stream,Encoding.ASCII,false)) line=reader.ReadToEnd();
            Match m=Regex.Match(line,@"\A(0|[1-9][0-9]{0,5}) ([01]) (-|[0-9a-f]{32})\n\z");
            if(!m.Success || Int32.Parse(m.Groups[1].Value,CultureInfo.InvariantCulture)>110000)
                throw new InvalidDataException("Invalid season progress.");
            return new[]{m.Groups[1].Value,m.Groups[2].Value,m.Groups[3].Value};
        } catch(FileNotFoundException) { return new[]{"0","0","-"}; }
          catch(DirectoryNotFoundException) { return new[]{"0","0","-"}; }
    }
    static void SaveSeason(InstalledClient client,bool all,bool reset) {
        string folder=AiDirectory(client,true);
        using(var lease=LockProfile(folder)) {
            string[] data=ReadSeason(client);
            PublishProfile(Path.Combine(folder,"battle-pass-1.txt"),
                Encoding.ASCII.GetBytes(reset?"0 0 -\n":data[0]+(all?" 1 ":" 0 ")+data[2]+"\n"));
        }
    }
    static void ResetAiRating(InstalledClient client) { WriteAiProfile(client, -1, true, true); }
    static void SetAiTarget(InstalledClient client, int target, bool proving) { WriteAiProfile(client, target, false, proving); }

    static void WriteAiProfile(InstalledClient client, int target, bool reset, bool proving) {
        if (target < -1 || target > 2000) throw new ArgumentOutOfRangeException("target");
        string folder = AiDirectory(client, true);
        using(var lease=LockProfile(folder)) {
            var current = reset ? new [] {0, -1, 0} : ReadAiProfile(client);
            int wins = proving ? (current[2]==5 ? 0 : current[2]) : 5;
            byte[] data = Encoding.ASCII.GetBytes(String.Format(CultureInfo.InvariantCulture, "{0} {1}{2}\n",
                current[0], target, wins==5 ? "" : " "+wins.ToString(CultureInfo.InvariantCulture)));
            PublishProfile(Path.Combine(folder,"ai-ladder.txt"),data);
        }
    }
    static FileStream LockProfile(string folder) {
        string guard = Path.Combine(folder, "native-settings.lock");
        if (File.Exists(guard) && (File.GetAttributes(guard) & FileAttributes.ReparsePoint) != 0)
            throw new InvalidDataException();
        // Re-read each record under the same lock held by a running game.
        return new FileStream(guard, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.Read);
    }
    static void PublishProfile(string file,byte[] data) {
        string temp = file + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try {
            using (var stream = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
                stream.Write(data, 0, data.Length);
                stream.Flush(true);
            }
            if (File.Exists(file)) {
                if ((File.GetAttributes(file) & FileAttributes.ReparsePoint) != 0) throw new InvalidDataException();
                File.Replace(temp, file, null);
            } else File.Move(temp, file);
        } finally { if (File.Exists(temp)) File.Delete(temp); }
    }
}
