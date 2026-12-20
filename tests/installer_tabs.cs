using System;
using System.IO;
using System.Reflection;
using System.Windows.Forms;
class TestTabs {
  [STAThread] static void Main(string[] args) {
    Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
    var type=Assembly.LoadFile(Path.GetFullPath(args[0])).GetType("Installer");
    const BindingFlags access=BindingFlags.Instance|BindingFlags.NonPublic;
    string root=Path.Combine(Path.GetTempPath(),"BA-tabs-"+Guid.NewGuid().ToString("N"));
    Directory.CreateDirectory(root);
    try { Verify(type,access,root,args[1]); }
    finally { Directory.Delete(root,true); }
  }
  static void Verify(Type type,BindingFlags access,string root,string version) {
    string client=Path.Combine(root,"Test Game"), host=Path.Combine(root,"Host Game"), destination=Path.Combine(root,"Dedicated");
    using(var form=(Form)Activator.CreateInstance(type,access,null,new object[]{null,false},null)) {
      Func<string, Control> field=key=>(Control)type.GetField(key,access).GetValue(form);
      Action<string> click=key=>{((Button)field(key)).PerformClick();Application.DoEvents();};
      Action<bool> verify=server=>{
        if(!field("game").Visible || !field("serverTab").Visible || !field("clientTab").Visible ||
           field("install").Text!=(server?"INSTALL SERVER":"INSTALL") ||
           !field("version").Text.StartsWith("Version "+version+" ") ||
           field("serverFolder").Visible!=server || field("destination").Visible!=server)
           throw new Exception("Product mismatch");
        foreach(var key in new[]{"check","connection","latency","remoteVersion","playerName","reset","uninstall","address"})
            if(field(key).Visible==server)throw new Exception("Wrong client control visibility "+key);
      };
      form.Opacity=0;form.ShowInTaskbar=false;form.Show();Application.DoEvents();
      verify(false);
      foreach(var key in new[]{"install","clientTab","serverTab","editorTab","check","closeWindow"}) {
          var button=field(key);
          foreach(var action in new[]{"OnMouseEnter","OnMouseLeave"}) {
              button.GetType().GetMethod(action,access).Invoke(button,new object[]{EventArgs.Empty});
              if(button.Cursor.Handle!=form.Cursor.Handle || button.Cursor.Handle!=Cursors.Default.Handle)
                  throw new Exception("Unexpected pointer change over "+key+" during "+action);
              bool hovered=(bool)button.GetType().GetField("hovering",access).GetValue(button);
              if(hovered!=(action=="OnMouseEnter"))throw new Exception("Hover feedback missing on "+key);
          }
      }

      if(!field("editorTab").Visible || field("openEditor").Visible)throw new Exception("Editor tab default");
      field("game").Text=client;
      field("address").Text="example.test";field("playerName").Text="Play tester";
      click("serverTab");verify(true);
      if(field("changes").Visible || !field("network").Visible || field("copyHost").Enabled ||
         field("useHost").Enabled || field("restartHost").Enabled || ((NumericUpDown)field("gamePort")).Value!=47623)
          throw new Exception("Wrong LAN setup defaults");
      var flags=BindingFlags.NonPublic|BindingFlags.Static;
      var inspect=type.GetMethod("InspectServer",flags);
      string old=Path.Combine(root,"Older Server");
      Directory.CreateDirectory(old);
      if((bool)inspect.Invoke(null,new object[]{old}))throw new Exception("Empty folder reported installed");
      string oldFile=Path.Combine(old,"package-manifest.json");
      File.WriteAllText(oldFile,"{}");
      try {inspect.Invoke(null,new object[]{old});throw new Exception("Other build accepted");}
      catch(TargetInvocationException ex){if(ex.InnerException.GetType().Name!="DifferentServerBuild")throw;}
      if(File.ReadAllText(oldFile)!="{}")throw new Exception("Old server modified");
      var pause=Path.Combine(root,"disabled");
      var lease=type.GetMethod("TemporaryFlag",flags);
      var managed=type.GetMethod("ManagedHost",flags);
      var record=Path.Combine(root,"community.status");
      string id=Guid.NewGuid().ToString("N");
      using(var hold=(FileStream)lease.Invoke(null,new object[]{pause})) {
        if(!File.Exists(pause))throw new Exception("Pause invisible");
        try {lease.Invoke(null,new object[]{pause});throw new Exception("Pause replaced");}
        catch(TargetInvocationException ex){if(!(ex.InnerException is IOException))throw;}
        File.WriteAllText(record,id+" 47623 3");
        var args2=new object[]{root,47623,null};
        if((string)managed.Invoke(null,args2)!=id || (int)args2[2]!=3)throw new Exception("Managed host not found");
        File.SetLastWriteTimeUtc(record,DateTime.UtcNow.AddMinutes(-1));
        if(managed.Invoke(null,args2)!=null)throw new Exception("Stale host accepted");
        File.Delete(record);
      }
      if(File.Exists(pause))throw new Exception("Pause not released");
      var parse=type.GetMethod("ReadHostStatus", BindingFlags.NonPublic|BindingFlags.Static);
      var fields=new object[]{"BA_LAN_STATUS 3 1 2 2310 2",null,null};
      if(!(bool)parse.Invoke(null,fields) || (int)fields[1]!=3 || !fields[2].ToString().Contains("2310 ms") ||
         !fields[2].ToString().Contains("Map loading"))throw new Exception("Missing host diagnostics");
      fields[0]="BA_LAN_STATUS 3 1 2 2310 player";
      if((bool)parse.Invoke(null,fields))throw new Exception("Accepted arbitrary diagnostic");
      using (var socket=new System.Net.Sockets.Socket(System.Net.Sockets.AddressFamily.InterNetwork,
                System.Net.Sockets.SocketType.Stream,System.Net.Sockets.ProtocolType.Tcp)) {
        socket.Bind(new System.Net.IPEndPoint(System.Net.IPAddress.Loopback,0));socket.Listen(1);
        var port=((System.Net.IPEndPoint)socket.LocalEndPoint).Port;
        var occupied=type.GetMethod("PortInUse",BindingFlags.NonPublic|BindingFlags.Static);
        if(!(bool)occupied.Invoke(null,new object[]{"127.0.0.1",port}) || !socket.IsBound)
          throw new Exception("Port conflict not preserved");
        socket.Close();
        if((bool)occupied.Invoke(null,new object[]{"127.0.0.1",port}))throw new Exception("Port still blocked");
      }
      ((NumericUpDown)field("gamePort")).Value=49337;
      ((NumericUpDown)field("rooms")).Value=3;
      if(!field("joinAddress").Text.EndsWith(":49337"))throw new Exception("Missing custom port");
      if(field("game").Text!=client)throw new Exception("Missing initial game path");
      field("game").Text=host; field("serverFolder").Text=destination;
      for(int i=0;i<3;i++){
       click("editorTab");
       if(!field("openEditor").Visible || !field("openEditor").Enabled || field("install").Visible ||
          field("game").Visible || field("playerName").Visible || field("network").Visible ||
          field("changes").Visible || field("status").Visible) throw new Exception("Editor controls");
       click("serverTab");verify(true);
       click("editorTab");
       click("clientTab");verify(false);
       if(field("network").Visible || !field("changes").Visible || !field("game").Enabled)
           throw new Exception("Host settings leaked into Client");
       if(field("game").Text!=client || field("address").Text!="example.test" || field("playerName").Text!="Play tester")throw new Exception("Client values changed");
       click("serverTab");verify(true);
       if(((NumericUpDown)field("gamePort")).Value!=49337 || ((NumericUpDown)field("rooms")).Value!=3)
           throw new Exception("Lost LAN settings");
       if(field("game").Text!=host || field("serverFolder").Text!=destination)throw new Exception("Server values changed");
      }
      click("clientTab");verify(false);
      FormClosingEventHandler cancelClose=(sender,e)=>e.Cancel=true;
      form.FormClosing+=cancelClose;
      click("closeWindow");
      if(!form.Visible || form.IsDisposed)throw new Exception("Close button ignored a pending operation");
      form.FormClosing-=cancelClose;
      click("closeWindow");
      if(!form.IsDisposed)throw new Exception("Close button failed");
    }
    Console.WriteLine("PASS Client default, product labels, controls, independent fields and repeated tab switches");
  }
}
