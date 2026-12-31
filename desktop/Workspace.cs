using System;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace Collab {
    internal sealed partial class Workspace : Form {
        const string HostName="workspace.example";
        const string Page="https://workspace.example/index.html";
        static readonly Color Night=Color.FromArgb(17,20,26);
        static readonly Color Day=Color.FromArgb(250,251,253);
        readonly Icon dayMark=new Icon(typeof(Workspace),"workspace.ico");
        readonly Icon nightMark=new Icon(typeof(Workspace),"workspace-dark.ico");
        readonly WebView2 view = new WebView2();
        readonly EventWaitHandle restore;
        readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = 16 * 1024 * 1024 };
        RegisteredWaitHandle listener;
        Worker worker;
        bool ready,closing,english,connected;
        DateTime pendingClose;
        internal int Code=0;
        [DllImport("user32.dll")] static extern uint GetDpiForWindow(IntPtr hwnd);
        [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr hwnd,int attr,ref int value,int size);

        internal Workspace(EventWaitHandle signal) {
            restore=signal;
            AutoScaleMode=AutoScaleMode.None;
            TitleState();
            Icon=nightMark;
            StartPosition=FormStartPosition.Manual;
            BackColor=Night;
            view.DefaultBackgroundColor=Night;
            view.Dock=DockStyle.Fill;
            Controls.Add(view);
            if(Program.Checking) { ShowInTaskbar=false; Opacity=0; }
        }

        protected override bool ShowWithoutActivation { get { return Program.Checking || Program.StartMinimized; } }
        void TitleState() {
            Text=Program.ProductName;
            if(!connected) Text+=english ? " · Connecting" : " · 正在连接";
            if(Program.Profile) Text+=english?" · Separate history":" · 独立记录";
        }

        void Reopen() {
            if(closing||Program.Checking)return;
            if (WindowState==FormWindowState.Minimized) WindowState=FormWindowState.Normal;
            Show();
            Activate();
            view.Focus();
        }
        void Post(Action action) {
            if(IsHandleCreated && !IsDisposed && !closing) {
                try { BeginInvoke(action); } catch (InvalidOperationException) {}
            }
        }

        void Frame() {
            Color bg=Night;
            var area=Screen.FromHandle(Handle).WorkingArea;
            double scale=GetDpiForWindow(Handle)/96.0;
            MinimumSize=new Size(Math.Min(area.Width,(int)(560*scale)),Math.Min(area.Height,(int)(430*scale)));
            var size=new Size(Math.Min((int)(1300*scale),area.Width-30),Math.Min((int)(852*scale),area.Height-32));
            Bounds=new Rectangle(area.Left+(area.Width-size.Width)/2,area.Top+(area.Height-size.Height)/2,size.Width,size.Height);
            if(!Program.Checking) {
                string file=Path.Combine(Program.Data,"bounds.txt");
                try {
                    if(File.Exists(file)) {
                        var fields=File.ReadAllLines(file);
                        int[] data=fields.Select(int.Parse).ToArray();
                        if(data.Length==6 && data[4]>0) {
                            var desired=new Rectangle(data[0],data[1],data[2],data[3]);
                            Rectangle bestWork=Rectangle.Empty;
                            long bestArea=0;
                            foreach(var s in Screen.AllScreens) {
                                var inter=Rectangle.Intersect(s.WorkingArea,desired);
                                long overlap=(long)inter.Width*inter.Height;
                                if(overlap>bestArea) { bestArea=overlap; bestWork=s.WorkingArea; }
                            }
                            int minW=Math.Min(180,Math.Max(1,desired.Width/3));
                            int minH=Math.Min(120,Math.Max(1,desired.Height/3));
                            if(!bestWork.IsEmpty && data[4]==GetDpiForWindow(Handle)) {
                                var inter=Rectangle.Intersect(bestWork,desired);
                                if(inter.Width>=minW && inter.Height>=minH) {
                                    int w=Math.Min(Math.Max(desired.Width,MinimumSize.Width),bestWork.Width);
                                    int h=Math.Min(Math.Max(desired.Height,MinimumSize.Height),bestWork.Height);
                                    int x=Math.Max(bestWork.Left,Math.Min(desired.X,bestWork.Right-w));
                                    int y=Math.Max(bestWork.Top,Math.Min(desired.Y,bestWork.Bottom-h));
                                    Bounds=new Rectangle(x,y,w,h);
                                }
                            }
                            if(data[5]==1)WindowState=FormWindowState.Maximized;
                        }
                    }
                } catch (Exception) { /* invalid saved bounds use the centered size */ }
                try {
                    var mode=Path.Combine(Program.Data,"mode.txt");
                    if(File.Exists(mode)&&File.ReadAllText(mode)=="light") bg=Day;
                } catch(IOException) {}
            }
            Appearance(bg==Night);
        }
        bool memoryLow;
        void SetMemoryTarget() {
            bool low = WindowState==FormWindowState.Minimized;
            if (low==memoryLow || closing || view==null || view.CoreWebView2==null) return;
            try {
                // Keep communication flowing while a minimized window has no need for a full cache.
                view.CoreWebView2.MemoryUsageTargetLevel = low
                    ? CoreWebView2MemoryUsageTargetLevel.Low : CoreWebView2MemoryUsageTargetLevel.Normal;
                memoryLow=low;
            } catch(NotImplementedException) { /* Optional on earlier WebView2 releases. */ }
              catch(InvalidOperationException) { /* Window is closing. */ }
              catch(COMException) { /* Memory target is a hint, not a startup requirement. */ }
        }
        protected override void OnResize(EventArgs e) {
            base.OnResize(e);
            SetMemoryTarget();
        }

        void Appearance(bool dark) {
            Icon=dark?nightMark:dayMark;
            Color bg=dark?Night:Day;
            BackColor=bg;
            view.DefaultBackgroundColor=bg;
            int mode=dark?1:0, caption=ColorTranslator.ToWin32(bg),foreground=ColorTranslator.ToWin32(dark?Color.White:Color.Black);
            DwmSetWindowAttribute(Handle,20,ref mode,4);
            DwmSetWindowAttribute(Handle,35,ref caption,4);
            DwmSetWindowAttribute(Handle,36,ref foreground,4);
        }

        protected override async void OnLoad(EventArgs e) {
            base.OnLoad(e);
            try {
                Frame();
                if(Program.StartMinimized)WindowState=FormWindowState.Minimized;
                listener=ThreadPool.RegisterWaitForSingleObject(restore,(o,t)=>Post(Reopen),null,Timeout.Infinite,false);
                var env=await CoreWebView2Environment.CreateAsync(null,Path.Combine(Program.Data,"WebView"));
                await view.EnsureCoreWebView2Async(env);
                if(closing)return;
                var web=view.CoreWebView2;
                SetMemoryTarget();
                var opt=web.Settings;
                opt.AreBrowserAcceleratorKeysEnabled=false;
                opt.IsStatusBarEnabled=false;
                opt.AreDevToolsEnabled=false;
                opt.AreHostObjectsAllowed=false;
                opt.IsWebMessageEnabled=true;
                opt.IsZoomControlEnabled=false;
                opt.IsPinchZoomEnabled=false;
                opt.AreDefaultScriptDialogsEnabled=false;
                opt.IsPasswordAutosaveEnabled=false;
                opt.IsGeneralAutofillEnabled=false;
                opt.IsBuiltInErrorPageEnabled=false;
                view.AllowExternalDrop=true;
                web.SetVirtualHostNameToFolderMapping(HostName,Path.Combine(Program.Home,"ui"),CoreWebView2HostResourceAccessKind.Deny);
                web.NavigationStarting+=(s,a)=>{ if(a.Uri!=Page || ready)a.Cancel=true; };
                web.FrameNavigationStarting+=(s,a)=>a.Cancel=true;
                web.NewWindowRequested+=(s,a)=>a.Handled=true;
                web.PermissionRequested+=(s,a)=>a.State=CoreWebView2PermissionState.Deny;
                web.DownloadStarting+=(s,a)=>a.Cancel=true;
                web.ProcessFailed+=(s,a)=>{ if(a.ProcessFailedKind==CoreWebView2ProcessFailedKind.RenderProcessExited)
                    Fail(new IOException("页面意外退出，请重新打开 Ensemble。")); };
                web.WebMessageReceived+=OnMessage;
                web.NavigationCompleted+=(s,a)=>{ if(!a.IsSuccess && !ready) Fail(new IOException("无法加载本地界面。")); };
                web.Navigate(Page);
                if(Program.Checking) await Inspect();
            } catch(Exception ex) { if(!closing)Fail(ex); }
        }
        void Fail(Exception ex) {
            if(closing)return;
            Code=1;
            Program.Report(ex);
            ExitNow();
        }
        void Send(string line) {
            if (!closing && ready && view.CoreWebView2!=null && view.CoreWebView2.Source==Page)
                view.CoreWebView2.PostWebMessageAsJson(line);
        }
        void Reply(object data) { Send(json.Serialize(data)); }
        async void OnMessage(object sender,CoreWebView2WebMessageReceivedEventArgs e) {
            if(e.Source!=Page||view.CoreWebView2.Source!=Page||closing)return;
            try {
                string data=e.TryGetWebMessageAsString();
                if(data=="ready"&&!ready) {
                    ready=true;
                    worker=new Worker(line=>Post(()=>Send(line)),logFile=>Post(()=>{
                        string detail=string.IsNullOrEmpty(logFile)?"":(english?" Diagnostic log: ":" 诊断日志：")+logFile;
                        Reply(new {fatal=(english?"The local worker stopped. Reopen Ensemble.":"本机调度进程已停止，请重新打开 Ensemble。")+detail});
                    }));
                    return;
                }
                if(!ready)return;
                if(data.StartsWith("cmd:",StringComparison.Ordinal)) {
                    await worker.Send(data.Substring(4));
                } else if(data=="choose") {
                    string chosen=null;
                    try { chosen=ProjectPicker.Choose(Handle,english); }
                    finally { Reply(new {picker=true,path=chosen}); }
                } else if(data=="quit") {
                    ExitNow();
                } else if(data=="minimize") {
                    WindowState=FormWindowState.Minimized;
                } else if(data=="cancel-close") {
                    pendingClose=DateTime.MinValue;
                } else if(data=="dark"||data=="light") {
                    Appearance(data=="dark");
                } else if(data=="zh-CN"||data=="en") {
                    english=data=="en";
                    TitleState();
                } else if(data=="online"||data=="offline") {
                    connected=data=="online";
                    TitleState();
                } else if(data.StartsWith("scale:",StringComparison.Ordinal)) {
                    int pct;
                    if(!int.TryParse(data.Substring(6),out pct) || pct<75 || pct>200) return;
                    view.ZoomFactor=pct/100.0;
                    Reply(new {scale=(int)Math.Round(view.ZoomFactor*100),requested=pct});
                }
            } catch (Exception ex) {
                if(worker==null||Program.Checking)Fail(ex);
                else Reply(new {fatal=english?"Local request failed. Reopen Ensemble.":"本机请求失败，请重新打开 Ensemble。"});
            }
        }
        protected override void Dispose(bool disposing) {
            base.Dispose(disposing);
            if(disposing) {
                dayMark.Dispose();
                nightMark.Dispose();
            }
        }
        void ExitNow() { closing=true; Close(); }
        protected override void OnFormClosing(FormClosingEventArgs e) {
            if(!closing && !Program.Checking && ready && e.CloseReason==CloseReason.UserClosing) {
                if(pendingClose==DateTime.MinValue || DateTime.UtcNow-pendingClose < TimeSpan.FromSeconds(5)) {
                    e.Cancel=true;
                    pendingClose=DateTime.UtcNow;
                    Reply(new {requestClose=true});
                    return;
                }
                // Last resort if a crashed renderer no longer answers the close handshake.
                if(MessageBox.Show(english?"Close the window? Unsent changes may be lost.":"关闭窗口？未发送的内容可能丢失。",
                    Text,MessageBoxButtons.OKCancel)!=DialogResult.OK) { e.Cancel=true;pendingClose=DateTime.MinValue;return; }
            }
            closing=true;
            if(!Program.Checking) {
                var frame=WindowState==FormWindowState.Normal?Bounds:RestoreBounds;
                try {
                    File.WriteAllLines(Path.Combine(Program.Data,"bounds.txt"),new[]{
                        frame.X,frame.Y,frame.Width,frame.Height,(int)GetDpiForWindow(Handle),WindowState==FormWindowState.Maximized?1:0
                    }.Select(v=>v.ToString(CultureInfo.InvariantCulture)),Program.Utf8);
                    File.WriteAllText(Path.Combine(Program.Data,"mode.txt"),BackColor==Day?"light":"dark",Program.Utf8);
                } catch (IOException) {} catch (UnauthorizedAccessException) {}
            }
            if(listener!=null)listener.Unregister(null);
            if(worker!=null)worker.Dispose();
            base.OnFormClosing(e);
        }
    }
}
