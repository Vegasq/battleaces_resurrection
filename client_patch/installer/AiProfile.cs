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
    static void ResetAiRating(InstalledClient client) { WriteAiProfile(client, -1, true); }
    static void SetAiTarget(InstalledClient client, int target, bool proving) { WriteAiProfile(client, target, false, proving); }

    static void WriteAiProfile(InstalledClient client, int target, bool reset, bool proving=false) {
        if (target < -1 || target > 2000) throw new ArgumentOutOfRangeException("target");
        string folder = AiDirectory(client, true);
        string guard = Path.Combine(folder, "native-settings.lock");
        if (File.Exists(guard) && (File.GetAttributes(guard) & FileAttributes.ReparsePoint) != 0)
            throw new InvalidDataException();
        // A running game holds this lock through shutdown. Never let a stale
        // launcher snapshot replace a completed game's new rating.
        using (var lease = new FileStream(guard, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.Read)) {
            var current = reset ? new [] {0, -1, 5} : ReadAiProfile(client);
            int wins = proving ? (current[2]==5 ? 0 : current[2]) : 5;
            string file = Path.Combine(folder, "ai-ladder.txt");
            string temp = file + "." + Guid.NewGuid().ToString("N") + ".tmp";
            byte[] data = Encoding.ASCII.GetBytes(String.Format(CultureInfo.InvariantCulture, "{0} {1}{2}\n",
                current[0], target, wins==5 ? "" : " "+wins.ToString(CultureInfo.InvariantCulture)));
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
}
