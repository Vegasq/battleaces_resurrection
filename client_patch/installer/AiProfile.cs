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
    static bool ReadMenuOption(InstalledClient client,string name) {
        string path=Path.Combine(AiDirectory(client,false),name);
        try {
            var info=new FileInfo(path);
            if(info.Length!=2 || (info.Attributes & FileAttributes.ReparsePoint)!=0)
                throw new InvalidDataException("Invalid menu preference.");
            using(var input=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read|FileShare.Delete)) {
                int value=input.ReadByte();
                if((value=='0'||value=='1') && input.ReadByte()=='\n' && input.ReadByte()==-1)return value=='1';
                throw new InvalidDataException("Invalid menu preference.");
            }
        } catch(FileNotFoundException) { return false; }
          catch(DirectoryNotFoundException) { return false; }
    }

    static void SaveMenuOption(InstalledClient client,string name,bool enabled) {
        string folder=AiDirectory(client,true);
        using(var lease=LockProfile(folder)) {
            ReadMenuOption(client,name); // Refuse malformed records and redirects.
            PublishProfile(Path.Combine(folder,name),Encoding.ASCII.GetBytes(enabled?"1\n":"0\n"));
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
    // Persistent bit order in contracts.hpp. The installer test compares every price.
    static readonly int[] BlueprintPrices = {
        400,300,500,700,500,700,400,400,700,500,
        400,200,500,300,500,500,400,500,1500,400,
        700,700,700,700,1500,400,400,700,400,700,
        500,500,700,400,700,700,400,400,700,700,
    };

    static string FundBlueprints(InstalledClient client) {
        string folder=AiDirectory(client,true);
        using(var lease=LockProfile(folder)) {
            string file=Path.Combine(folder,"contracts-1.txt");
            string record;
            try {
                var info=new FileInfo(file);
                if(info.Length>256 || (info.Attributes & FileAttributes.ReparsePoint)!=0)
                    throw new InvalidDataException("Invalid War Credits file.");
                record=File.ReadAllText(file,new UTF8Encoding(false,true));
            } catch(FileNotFoundException) {
                // Match ba_contracts::read for a player who hasn't opened the menu yet.
                if(ReadAiProfile(client)[2]==5)return "All purchasable units are already unlocked.";
                int day=(int)(DateTime.UtcNow-new DateTime(1970,1,1,0,0,0,DateTimeKind.Utc)).TotalDays;
                record="WC1 300 0 "+day.ToString(CultureInfo.InvariantCulture)+" 0 0 0 0 0 0 0 0 -\n";
            }
            // Let the game migrate older contracts. Never recreate or reset a saved book.
            Match m=Regex.Match(record,@"\AWC1 (0|[1-9][0-9]{0,9}) (0|[1-9][0-9]{0,12}) ([1-9][0-9]{0,6}) (0|[1-9][0-9]{0,9}) ([01])(?: (?:0|[1-9][0-9]{0,3})){6} (?:-|[0-9a-f]{32})\n\z");
            if(!m.Success)throw new InvalidDataException("Open the game once to initialize War Credits, then close it.");
            long balance=Int64.Parse(m.Groups[1].Value,CultureInfo.InvariantCulture);
            long owned=Int64.Parse(m.Groups[2].Value,CultureInfo.InvariantCulture);
            long full=(1L<<BlueprintPrices.Length)-1;
            if(balance>1000000000 || owned>full || (m.Groups[5].Value=="1" && owned!=full) ||
               Int64.Parse(m.Groups[3].Value,CultureInfo.InvariantCulture)>3000000 ||
               Int64.Parse(m.Groups[4].Value,CultureInfo.InvariantCulture)>1000000000)
                throw new InvalidDataException("Invalid War Credits record.");
            int cost=0, count=0;
            for(int i=0;i<BlueprintPrices.Length;i++) {
                if((owned & (1L<<i))!=0)continue;
                cost+=BlueprintPrices[i];
                count++;
            }
            if(count==0)return "All purchasable units are already unlocked.";
            if(balance>=cost)return "You already have enough War Credits for every remaining blueprint.";
            // Replace only the balance. Preserve ownership, contract counters and last match.
            string next="WC1 "+cost.ToString(CultureInfo.InvariantCulture)+" "+record.Substring(m.Groups[2].Index);
            PublishProfile(file,Encoding.ASCII.GetBytes(next));
            return String.Format(CultureInfo.CurrentCulture,
                "Added {0:N0} War Credits. Buy the remaining {1} {2} in Unit Blueprints.",
                cost-balance,count,count==1?"unit":"units");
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
            PublishAiProfile(folder,current[0],target,wins);
        }
    }
    static void SetPlayerRating(InstalledClient client,int rating) {
        if(rating<0 || rating>2000)throw new ArgumentOutOfRangeException("rating");
        string folder=AiDirectory(client,true);
        using(var lease=LockProfile(folder)) {
            var current=ReadAiProfile(client);
            PublishAiProfile(folder,rating,current[1],current[2]);
        }
    }
    static void PublishAiProfile(string folder,int rating,int target,int wins) {
        byte[] data=Encoding.ASCII.GetBytes(String.Format(CultureInfo.InvariantCulture, "{0} {1}{2}\n",
            rating,target,wins==5 ? "" : " "+wins.ToString(CultureInfo.InvariantCulture)));
        PublishProfile(Path.Combine(folder,"ai-ladder.txt"),data);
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
