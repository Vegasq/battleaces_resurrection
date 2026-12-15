using System;
using System.IO;
using System.Reflection;

class LauncherLocation {
    [STAThread] static void Main(string[] args) {
        const BindingFlags flags=BindingFlags.Static|BindingFlags.NonPublic;
        string source=Path.GetFullPath(args[0]), game=Path.GetFullPath(args[1]);
        string desktop=Path.Combine(game,"Test desktop");
        string command=Path.Combine(game,"Start Battle Aces.cmd");
        string save=Path.Combine(game,".battleaces-resurrection");
        var assembly=Assembly.LoadFile(source);
        var links=assembly.GetType("DesktopShortcut");
        var owner=assembly.GetType("ClientLauncher");
        Func<string,string> link=file=>(string)links.GetMethod("Create",flags).Invoke(null,new object[]{desktop,file,false});
        Func<string> current=()=>(string)links.GetMethod("FromDirectory",flags).Invoke(null,new object[]{desktop,false});
        Func<string> publish=()=>(string)owner.GetMethod("Publish",flags).Invoke(null,new object[]{game,"unused"});
        if(args.Length==2) {
            Directory.CreateDirectory(desktop);
            Directory.CreateDirectory(save);
            File.WriteAllText(Path.Combine(game,"Battle Aces.exe"),"fixture");
            File.WriteAllText(command,"fixture");
            File.WriteAllText(Path.Combine(save,"client-config.json"),"{}");
            link(command);
            if(current()!=game)throw new Exception("Legacy shortcut was not recognized");
            string target=publish();
            if(publish()!=target || !target.StartsWith(save+Path.DirectorySeparatorChar) ||
                Path.GetFileName(target)!="Battle Aces Launcher.exe")throw new Exception("Local publication");
            string path=link(target);
            if(current()!=game)throw new Exception("New shortcut did not resolve to the game");
            dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            dynamic shortcut=shell.CreateShortcut(path);
            if(shortcut.TargetPath!=target || shortcut.WorkingDirectory!=Path.GetDirectoryName(target) ||
                shortcut.Arguments!="")throw new Exception("Desktop still launches direct play");
            string editor=Path.Combine(desktop,"Battle Aces Map Editor.lnk");
            dynamic entry=shell.CreateShortcut(editor);
            entry.TargetPath=source;
            entry.Description="Open the Battle Aces Map Editor";
            entry.Arguments="--map-editor";
            entry.Save();
            links.GetMethod("RefreshEditor",flags).Invoke(null,new object[]{desktop,target});
            if(shell.CreateShortcut(editor).TargetPath!=target)throw new Exception("Stale editor target");
            File.WriteAllText(Path.Combine(game,"installed.txt"),target);
        } else {
            if(publish()!=source || current()!=game ||
               (string)links.GetMethod("CurrentGame",flags).Invoke(null,new object[]{false})!=game)
                throw new Exception("Reinstall lost game path without the download");
            File.Delete(command);
            if(current()!=game)throw new Exception("Shortcut lost its reinstallation path");
        }
    }
}
