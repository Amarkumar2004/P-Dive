using System;
using System.Collections.Generic;
using System.Net.NetworkInformation;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows;
using System.Windows.Automation;
using System.Web.Script.Serialization;

// Read only visible Windows shell controls. No invocation or keyboard/mouse input.
static class ShellReader {
    delegate bool EnumProc(IntPtr hwnd, IntPtr data);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc fn,IntPtr data);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] static extern int GetClassName(IntPtr hwnd,StringBuilder name,int count);
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(long packedPoint);
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr hwnd,int flag);
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr ctx);
    static readonly List<object> rows=new List<object>();
    static Rect display;
    static bool verify;
    static int skipped;
    static string NetworkHint() {
        try {
            string result="";
            foreach(var adapter in NetworkInterface.GetAllNetworkInterfaces()) {
                if(adapter.OperationalStatus!=OperationalStatus.Up ||
                   adapter.GetIPProperties().GatewayAddresses.Count==0) continue;
                string type=adapter.NetworkInterfaceType.ToString();
                if(type!="Ethernet" && type!="Wireless80211") return "";
                if(result!="" && result!=type) return "";
                result=type;
            }
            return result;
        } catch {return "";}
    }
    static void Read(IntPtr h,bool tray) {
        var root=AutomationElement.FromHandle(h);
        if(!root.Current.BoundingRectangle.IntersectsWith(display)) return;
        var buttons=new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Button);
        Condition filter=tray ? (Condition)buttons : new OrCondition(buttons,
            new PropertyCondition(AutomationElement.ClassNameProperty,"UIItem"));
        var cache=new CacheRequest();
        cache.TreeFilter=Automation.RawViewCondition;
        foreach(var property in new[]{AutomationElement.ClassNameProperty,AutomationElement.NameProperty,
            AutomationElement.AutomationIdProperty,AutomationElement.IsOffscreenProperty,
            AutomationElement.BoundingRectangleProperty,AutomationElement.IsEnabledProperty,
            AutomationElement.ControlTypeProperty,AutomationElement.IsPasswordProperty}) cache.Add(property);
        AutomationElementCollection controls;
        using(cache.Activate()) controls=root.FindAll(TreeScope.Descendants,filter);
        foreach(AutomationElement el in controls) {
            try {
                var c=el.Cached;
                if(c.IsOffscreen || c.IsPassword) continue;
                string cls=c.ClassName??"", id=c.AutomationId??"", type;
                if(tray) type=cls=="Taskbar.TaskListButtonAutomationPeer"?"app":
                    cls.StartsWith("SystemTray.")?"tray":"taskbar";
                else if(cls=="UIItem" && c.ControlType==ControlType.ListItem) type="item";
                else if(cls=="AppBarButton" && (id=="backButton" || id=="forwardButton" ||
                    id=="upButton" || id=="refreshButton")) type="nav";
                else continue;
                var b=c.BoundingRectangle;
                if(b.IsEmpty || b.Width<2 || b.Height<2 || !display.Contains(b)) continue;
                int x=(int)Math.Round(b.X), y=(int)Math.Round(b.Y);
                int w=(int)Math.Round(b.Width), height=(int)Math.Round(b.Height);
                int cx=x+w/2, cy=y+height/2;
                if(GetAncestor(WindowFromPoint(((long)cy<<32) | (uint)cx),2)!=h) continue;
                string label=(c.Name??"").Trim();
                bool hit=false;
                if(verify) {
                    try {
                        var at=AutomationElement.FromPoint(new Point(cx,cy));
                        for(int depth=0;depth<6 && at!=null;depth++) {
                            if(at.Current.BoundingRectangle==b && at.Current.ClassName==cls && (at.Current.Name??"").Trim()==label) {hit=true;break;}
                            at=TreeWalker.RawViewWalker.GetParent(at);
                        }
                    } catch {}
                }
                rows.Add(new {type=type,id=type=="nav"?id:"",name=type=="nav"?"":label,
                    enabled=c.IsEnabled,box=new[]{x,y,w,height},hit=hit});
                if(rows.Count>=700) break;
            } catch { skipped++; }
        }
    }
    [MTAThread]
    static int Main(string[] args) {
        SetProcessDpiAwarenessContext(new IntPtr(-4));
        display=new Rect(int.Parse(args[0]),int.Parse(args[1]),int.Parse(args[2]),int.Parse(args[3]));
        verify=args.Length==5 && args[4]=="--check";
        EnumWindows(delegate(IntPtr h,IntPtr unused) {
            if(!IsWindowVisible(h) || IsIconic(h)) return true;
            var name=new StringBuilder(128);
            GetClassName(h,name,name.Capacity);
            string cls=name.ToString();
            bool tray=cls=="Shell_TrayWnd" || cls=="Shell_SecondaryTrayWnd";
            if(tray || cls=="CabinetWClass") {
                try {Read(h,tray);} catch {skipped++;}
            }
            return true;
        },IntPtr.Zero);
        Console.OutputEncoding=new UTF8Encoding(false);
        Console.WriteLine(new JavaScriptSerializer().Serialize(new {rows=rows,skipped=skipped,hint=NetworkHint()}));
        return 0;
    }
}


