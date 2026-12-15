using System;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;

internal static class DesktopShortcut {
    internal static string Name(bool server) {
        return server ? "Battle Aces Server.lnk" : "Battle Aces Resurrection.lnk";
    }

    static string Marker(bool server) {
        return server ? "Battle Aces Resurrection server shortcut" : "Battle Aces Resurrection client shortcut";
    }

    static object Member(object value, string name, BindingFlags action, object[] arguments) {
        return value.GetType().InvokeMember(name, action, null, value, arguments);
    }

    static void Set(object value, string name, object item) {
        Member(value, name, BindingFlags.SetProperty, new object[] { item });
    }

    internal static string CurrentGame(bool server = false) {
        if(!server) {
            var local=ClientLauncher.Owner(Assembly.GetExecutingAssembly().Location);
            if(local!=null)return local;
        }
        return FromDirectory(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),server);
    }

    // Accept legacy game links too so upgrades preselect the existing folder.
    internal static string FromDirectory(string directory,bool server) {
        object shell = null, link = null;
        try {
            string path = Path.Combine(directory, Name(server));
            if (!File.Exists(path) || (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) return null;
            shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            link = Member(shell, "CreateShortcut", BindingFlags.InvokeMethod, new object[] { path });
            if ((string)Member(link, "Description", BindingFlags.GetProperty, null) != Marker(server)) return null;
            string file = (string)Member(link, "TargetPath", BindingFlags.GetProperty, null);
            if(!server) {
                var installed=ClientLauncher.Owner(file);
                if(installed!=null)return installed;
            }
            if (!Path.IsPathRooted(file) || file.StartsWith(@"\\") ||
                !String.Equals(Path.GetFileName(file), server ? "Start Server.exe" : "Start Battle Aces.cmd", StringComparison.OrdinalIgnoreCase)) return null;
            string game = Path.GetDirectoryName(file);
            if (server) return File.Exists(file) ? game : null;
            if (File.Exists(file) && File.Exists(Path.Combine(game, "Battle Aces.exe")) &&
                File.Exists(Path.Combine(game, ".battleaces-resurrection", "client-config.json"))) return game;
        } catch (Exception) { /* Manual folder selection remains available. */ }
        finally {
            if (link != null) Marshal.FinalReleaseComObject(link);
            if (shell != null) Marshal.FinalReleaseComObject(shell);
        }
        return null;
    }

    internal static string Create(string directory, string launcher, bool server) {
        if (String.IsNullOrWhiteSpace(directory) || !Directory.Exists(directory))
            throw new IOException("The desktop folder is unavailable.");
        launcher = Path.GetFullPath(launcher);
        if (!File.Exists(launcher)) throw new IOException("The installed launcher is missing.");
        string path = Path.Combine(directory, Name(server));
        Type kind = Type.GetTypeFromProgID("WScript.Shell");
        if (kind == null) throw new IOException("Windows shortcut support is unavailable.");
        object shell = null, link = null;
        try {
            shell = Activator.CreateInstance(kind);
            link = Member(shell, "CreateShortcut", BindingFlags.InvokeMethod, new object[] { path });
            if (File.Exists(path)) {
                if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("An unrelated desktop shortcut with the same name was preserved.");
                string description = (string)Member(link, "Description", BindingFlags.GetProperty, null);
                if (description != Marker(server))
                    throw new IOException("An unrelated desktop shortcut with the same name was preserved.");
            }
            Set(link, "TargetPath", launcher);
            Set(link, "Arguments", "");
            Set(link, "WorkingDirectory", Path.GetDirectoryName(launcher));
            string icon=launcher.EndsWith(".cmd",StringComparison.OrdinalIgnoreCase)
                ? Path.Combine(Path.GetDirectoryName(launcher),"Battle Aces.exe") : launcher;
            Set(link, "IconLocation", icon + ",0");
            Set(link, "Description", Marker(server));
            Member(link, "Save", BindingFlags.InvokeMethod, null);
            if (!File.Exists(path)) throw new IOException("Windows did not save the desktop shortcut.");
            return path;
        } finally {
            if (link != null && Marshal.IsComObject(link)) Marshal.FinalReleaseComObject(link);
            if (shell != null && Marshal.IsComObject(shell)) Marshal.FinalReleaseComObject(shell);
        }
    }

    // Retarget only the existing shortcut we recognize. Do not add a second
    // shortcut or change a user-created editor link with a similar name.
    internal static void RefreshEditor(string directory,string launcher) {
        string path=Path.Combine(directory,"Battle Aces Map Editor.lnk");
        if(!File.Exists(path) || (File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)return;
        object shell=null,link=null;
        try {
            shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            link=Member(shell,"CreateShortcut",BindingFlags.InvokeMethod,new object[]{path});
            if((string)Member(link,"Description",BindingFlags.GetProperty,null)!="Open the Battle Aces Map Editor" ||
                (string)Member(link,"Arguments",BindingFlags.GetProperty,null)!="--map-editor")return;
            Set(link,"TargetPath",launcher);
            Set(link,"WorkingDirectory",Path.GetDirectoryName(launcher));
            Set(link,"IconLocation",launcher+",0");
            Member(link,"Save",BindingFlags.InvokeMethod,null);
        } finally {
            if(link!=null)Marshal.FinalReleaseComObject(link);
            if(shell!=null)Marshal.FinalReleaseComObject(shell);
        }
    }

    internal static string CreateOnDesktop(string launcher, bool server) {
        string desktop=Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
        string path=Create(desktop, launcher, server);
        if(!server && Assembly.GetExecutingAssembly().GetManifestResourceInfo("BattleAces.MapEditor")!=null)
            RefreshEditor(desktop,launcher);
        return path;
    }
}
