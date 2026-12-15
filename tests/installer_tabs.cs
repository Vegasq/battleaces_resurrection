using System;
using System.IO;
using System.Reflection;
using System.Windows.Forms;
class TestTabs {
  [STAThread] static void Main(string[] args) {
    Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
    var type=Assembly.LoadFile(Path.GetFullPath(args[0])).GetType("Installer");
    const BindingFlags access=BindingFlags.Instance|BindingFlags.NonPublic;
    string root=Path.GetDirectoryName(Path.GetFullPath(args[0]));
    string client=Path.Combine(root,"Test Game"), host=Path.Combine(root,"Host Game"), destination=Path.Combine(root,"Dedicated");
    using(var form=(Form)Activator.CreateInstance(type,access,null,new object[]{null,false},null)) {
      Func<string, Control> field=key=>(Control)type.GetField(key,access).GetValue(form);
      Action<string> click=key=>{((Button)field(key)).PerformClick();Application.DoEvents();};
      Action<bool> verify=server=>{
        if(!field("game").Visible || !field("serverTab").Visible || !field("clientTab").Visible ||
           field("install").Text!=(server?"INSTALL SERVER":"INSTALL / UPDATE") ||
           !field("version").Text.StartsWith("Version "+args[1]+" ") ||
           field("serverFolder").Visible!=server || field("destination").Visible!=server)
           throw new Exception("Product mismatch");
        foreach(var key in new[]{"check","connection","latency","remoteVersion","playerName","reset","uninstall","address"})
            if(field(key).Visible==server)throw new Exception("Wrong client control visibility "+key);
      };
      form.Opacity=0;form.ShowInTaskbar=false;form.Show();Application.DoEvents();
      verify(false);
      if(!field("editorTab").Visible || field("openEditor").Visible)throw new Exception("Editor tab default");
      field("game").Text=client;
      field("address").Text="example.test";field("playerName").Text="Play tester";
      click("serverTab");verify(true);
      if(field("changes").Visible || !field("network").Visible || field("copyHost").Enabled ||
         field("useHost").Enabled || ((NumericUpDown)field("gamePort")).Value!=47623)
          throw new Exception("Wrong LAN setup defaults");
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
