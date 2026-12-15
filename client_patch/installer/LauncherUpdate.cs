using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

internal sealed partial class Installer {
    bool updating, applyingUpdate;
    CancellationTokenSource downloadStop;
    const string UpdateEvent = @"Local\BattleAcesResurrection.Update.";

    void CancelUpdate() {
        if (downloadStop == null) return;
        downloadStop.Cancel();
        update.Text="CANCELLING...";
    }

    static bool GameRunning() {
        var games=Process.GetProcessesByName("Battle Aces");
        foreach (var game in games) game.Dispose();
        return games.Length!=0;
    }

    async void BeginUpdate(StableRelease release) {
        if (updating) return;
        if (!ClientIdle || Hosting() || GameRunning()) {
            MessageBox.Show(this,"Finish the current task, close the game and stop any server started here before updating.",
                WindowTitle,MessageBoxButtons.OK,MessageBoxIcon.Information);
            return;
        }
        if (Workspace || Server) {
            SwitchTab(LauncherTab.Client);
            int pending=inspection;
            while (inspectingClient && pending==inspection && !IsDisposed) await Task.Delay(50);
            if (IsDisposed || pending!=inspection || !ClientIdle || Workspace || Server || updating) return;
        }
        if (!ResolveAiEdits()) return;
        if (installed!=null && !ReadyToPlay()) {
            SelectSection(ClientSection.Play);
            status.Text="Save your player name and server changes before updating.";
            return;
        }
        // Before first install, open the new setup without writing to an
        // unverified game folder or moving any shortcuts.
        string folder=installed==null ? null : game.Text;
        bool success=false;
        var disabled=new List<Control>();
        updating=true;
        probeDelay.Stop(); CancelProbe();
        foreach (Control control in Controls) {
            if (!control.Enabled || control==update || control==minimizeWindow ||
                control==closeWindow || control==maximizeWindow) continue;
            if (!(control is ButtonBase) && !(control is TextBoxBase) &&
                control!=practiceMenu && control!=progressMenu) continue;
            disabled.Add(control);
            control.Enabled=false;
        }
        update.DownloadPercent=0;
        update.Text="VERIFYING   /   CANCEL";
        status.Text="Checking the signature for version "+release.VersionText+"...";
        update.AccessibleName="Cancel update";
        try {
            using (var stop=new CancellationTokenSource()) {
                downloadStop=stop;
                Action<int> report=percent=>OnForm(delegate {
                    if (downloadStop!=stop || stop.IsCancellationRequested) return;
                    update.DownloadPercent=percent;
                    update.Text=percent+"%   /   CANCEL";
                    status.Text="Downloading version "+release.VersionText+"...";
                });
                using (var next=await Task.Run(()=>UpdateDownload.Stage(release,folder,report,stop.Token))) {
                    stop.Token.ThrowIfCancellationRequested();
                    downloadStop=null;
                    update.Enabled=false;
                    update.Text="UPDATING...";
                    update.AccessibleName="Applying update";
                    update.DownloadPercent=-1;
                    status.Text="Installing "+release.VersionText+". The launcher will restart automatically.";
                    await Task.Run(()=>InstallUpdate(folder,next.Name,release.VersionText));
                    success=true;
                }
            }
        } catch (Exception error) {
            bool cancelled=downloadStop!=null && downloadStop.IsCancellationRequested;
            status.Text=cancelled ? "Download cancelled. Your current installation is unchanged." :
                error is UpdateFailed ? error.Message :
                error is InvalidDataException ? "Update verification failed. Your existing version is unchanged." :
                "Could not download or prepare the update. Check your connection and disk space, then retry.";
        } finally {
            updating=false; downloadStop=null;
            if (!success) {
                foreach (var control in disabled) control.Enabled=true;
                update.DownloadPercent=-1;
                update.Enabled=true; SetUpdate(release);
                ScheduleProbe(300);
            }
        }
        if (success) Close();
    }

    sealed class UpdateFailed : Exception {
        internal UpdateFailed(string message) : base(message) {}
    }

    // Only files that the patcher and desktop publisher can change are in the
    // transaction. Runtime and launcher directories are already versioned.
    sealed class UpdateBackup {
        const string Plugins=@"Battle Aces_Data\Plugins\x86_64\VuplexWebViewChromium\";
        readonly string root;
        readonly Dictionary<string,string> copies=new Dictionary<string,string>();
        internal UpdateBackup(string folder) {
            root=Path.Combine(folder,".battleaces-resurrection","rollback-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(root);
            try {
                foreach (var relative in new[]{
                    "GameAssembly.dll","UnityPlayer.dll","BattleAcesOffline.dll",
                    Plugins+"chrome_elf.dll",Plugins+"libcef.dll",
                    @"Battle Aces_Data\StreamingAssets\aa\catalog.json",
                    @".battleaces-resurrection\bundle-verification.json",
                    @".battleaces-resurrection\patch-manifest.json",
                    "Start Battle Aces.cmd","Watch Replay.cmd"
                }) {
                    string path=folder;
                    foreach (string part in relative.Split('\\')) {
                        path=Path.Combine(path,part);
                        if (Directory.Exists(path) || File.Exists(path)) UpdateDownload.Ordinary(path);
                    }
                    Save(path);
                }
                string desktop=Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
                Save(Path.Combine(desktop,"Battle Aces Resurrection.lnk"));
                Save(Path.Combine(desktop,"Battle Aces Map Editor.lnk"));
            } catch { Clean(); throw; }
        }
        void Save(string path) {
            if (!File.Exists(path)) { copies.Add(path,null); return; }
            UpdateDownload.Ordinary(path);
            string copy=Path.Combine(root,Path.GetFileName(path));
            File.Copy(path,copy);
            copies.Add(path,copy);
        }
        void Restore(string path,string copy) {
            if (File.Exists(path)) {
                UpdateDownload.Ordinary(path);
                if (copy==null) { File.Delete(path); return; }
                using (var input=File.OpenRead(copy)) if (MatchesFile(path,Digest(input))) return;
            }
            if (copy==null) return;
            string temp=path+"."+Guid.NewGuid().ToString("N")+".tmp";
            try {
                File.Copy(copy,temp);
                if (File.Exists(path)) File.Replace(temp,path,null);
                else File.Move(temp,path);
            } finally { if (File.Exists(temp)) File.Delete(temp); }
        }
        internal void Rollback() {
            bool failed=false;
            foreach (var item in copies) {
                try { Restore(item.Key,item.Value); }
                catch (Exception) { failed=true; }
            }
            if (failed) throw new UpdateFailed("Recovery incomplete. Your backup is in "+root);
            Clean();
        }
        internal void Clean() {
            try {
                foreach (string file in copies.Values) if (file!=null) File.Delete(file);
                Directory.Delete(root);
            } catch (IOException) { }
              catch (UnauthorizedAccessException) { }
        }
    }

    static void InstallUpdate(string folder,string next,string version) {
        if (GameRunning() || (folder!=null && InspectClient(folder)==null))
            throw new UpdateFailed("Close the game and check your current installation before updating.");
        string token=Guid.NewGuid().ToString("N");
        using (var ready=new EventWaitHandle(false,EventResetMode.ManualReset,UpdateEvent+token)) {
            var backup=folder!=null ? new UpdateBackup(folder) : null;
            try {
                var start=new ProcessStartInfo(next,"--apply-update "+token+" "+version) {
                    UseShellExecute=false, WorkingDirectory=Path.GetDirectoryName(next)
                };
                using (var child=Process.Start(start)) {
                    // The old launcher owns recovery until the new one can display Play.
                    while (!ready.WaitOne(100)) {
                        if (child.HasExited) throw new IOException("Update exited before startup.");
                    }
                }
            } catch {
                if (backup==null) throw new UpdateFailed("Could not start the new launcher. You can retry.");
                backup.Rollback();
                throw new UpdateFailed("Update failed. The previous installation has been restored. You can retry.");
            }
            if (backup!=null) backup.Clean();
        }
    }

    // A normal second launch only focuses the first. The verified replacement
    // retains the same instance event while it takes over from the old window.
    static void ApplyUpdate(string token,string version) {
        if (!Combined || !Regex.IsMatch(token,@"\A[0-9a-f]{32}\z") ||
            !Regex.IsMatch(version,@"\A[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}\z") ||
            !PackageBuildLabel(false).StartsWith("Version "+version+" (build ",StringComparison.Ordinal))
            throw new InvalidDataException();
        string self=Assembly.GetExecutingAssembly().Location;
        string folder=ClientLauncher.Owner(self);
        if (GameRunning()) throw new InvalidOperationException();
        using (var ready=EventWaitHandle.OpenExisting(UpdateEvent+token))
        using (var show=EventWaitHandle.OpenExisting(LauncherEvent)) {
            var form=new Installer(null,true);
            if (folder==null) {
                string root=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                         "BattleAcesResurrection","launcher");
                if (!String.Equals(Directory.GetParent(self).Parent.FullName,root,StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException();
                RunOwner(show,form,ready);
                return;
            }
            var saved=ReadState(Path.Combine(folder,".battleaces-resurrection","client-config.json"),32768);
            form.selectedGame=folder;
            form.selectedAddress=(string)saved["server_host"];
            form.selectedPlayerName=(string)saved["display_name"];
            form.selectedPort=(int)(Field(saved,"server_port") ?? 47623);
            form.applyingUpdate=true;
            var args=new DoWorkEventArgs(null);
            form.RunInstall(null,args);
            form.applyingUpdate=false;
            if (!String.Equals(self,(string)args.Result,StringComparison.OrdinalIgnoreCase) || InspectClient(folder)==null)
                throw new InvalidDataException();
            DesktopShortcut.CreateOnDesktop(self,false);
            RunOwner(show,form,ready);
        }
    }
}
