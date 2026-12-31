using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Drawing;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Collections.Generic;
using System.Reflection;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: AssemblyTitle("Ensemble Preview")]
[assembly: AssemblyProduct("Ensemble")]
[assembly: AssemblyDescription("Ensemble isolated local preview viewer")]
[assembly: AssemblyCompany("Ensemble")]
[assembly: AssemblyVersion("0.5.0.0")]
[assembly: AssemblyFileVersion("0.5.0.0")]

namespace EnsemblePreview {
    // A WebView with no Ensemble messaging bridge. Its entire website comes from
    // a length-delimited pipe. Requests can only match keys in this dictionary.
    internal sealed class Bundle {
        static readonly UTF8Encoding Utf8 = new UTF8Encoding(false, true);
        internal readonly Dictionary<string, byte[]> Files = new Dictionary<string, byte[]>(StringComparer.Ordinal);
        internal readonly string Entry;
        internal readonly string Origin = "https://" + Guid.NewGuid().ToString("N") + ".invalid/";
        internal string Url { get { return Origin + String.Join("/",Entry.Split('/').Select(Uri.EscapeDataString)); } }

        static byte[] Block(BinaryReader stream, int max) {
            int len = stream.ReadInt32();
            if (len < 0 || len > max) throw new InvalidDataException();
            byte[] data = stream.ReadBytes(len);
            if(data.Length!=len)throw new EndOfStreamException();
            return data;
        }
        static string Name(BinaryReader stream) {
            string name = Utf8.GetString(Block(stream,1500));
            if(name.IndexOfAny(new[]{'\\',':','\0','\r','\n'})>=0 ||
               name.Split('/').Any(part=>part.Length==0 || part.StartsWith(".")))
                throw new InvalidDataException();
            return name;
        }
        internal static string TypeOf(string path) {
            switch(Path.GetExtension(path).ToLowerInvariant()) {
                case ".html": case ".htm": return "text/html";
                case ".js": case ".mjs": return "text/javascript";
                case ".css": return "text/css";
                case ".svg": return "image/svg+xml";
                case ".json": return "application/json";
                case ".txt": return "text/plain";
                default: throw new InvalidDataException();
            }
        }
        internal Bundle(Stream stream) {
            using(var reader=new BinaryReader(stream,Utf8)) {
                if(Utf8.GetString(reader.ReadBytes(4))!="EVP1")throw new InvalidDataException();
                Entry=Name(reader);
                int count=reader.ReadInt32(), remaining=5*1024*1024;
                if(count<1 || count>120 || TypeOf(Entry)!="text/html")throw new InvalidDataException();
                for(int i=0;i<count;++i){
                    string path=Name(reader);
                    if(TypeOf(path)=="text/html" && path!=Entry)throw new InvalidDataException();
                    byte[] data=Block(reader,Math.Min(640*1024,remaining));
                    remaining-=data.Length;
                    Files.Add(path,data);
                }
                if(!Files.ContainsKey(Entry))throw new InvalidDataException();
            }
        }
        internal string Key(string url) {
            Uri uri;
            if(!Uri.TryCreate(url,UriKind.Absolute,out uri) ||
               !uri.AbsoluteUri.StartsWith(Origin,StringComparison.Ordinal))return null;
            return Uri.UnescapeDataString(uri.AbsolutePath.Substring(1));
        }
    }

    internal sealed class Viewer : Form {
        internal readonly WebView2 Browser = new WebView2();
        readonly Bundle data;
        readonly string title;
        bool loaded;
        internal event Action<bool> Started;
        internal Viewer(Bundle bundle) {
            data=bundle;
            title="Ensemble  ·  " + data.Entry + "  ·  本地预览";
            Text=title;
            Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            StartPosition=FormStartPosition.CenterScreen;
            var area=Screen.PrimaryScreen.WorkingArea;
            ClientSize=new Size(Math.Min(1440,(int)(area.Width*.88)),Math.Min(900,(int)(area.Height*.84)));
            Browser.Dock=DockStyle.Fill;
            Controls.Add(Browser);
        }
        void Finish(bool ok) {
            if(loaded || IsDisposed)return;
            loaded=true;
            var callback=Started;
            if(callback!=null)callback(ok);
            if(!ok)Close();
            else Browser.Focus();
        }
        internal async Task Start(string profile) {
            try {
                // Neither cookies nor origin storage are shared with the workbench.
                Browser.CreationProperties=new CoreWebView2CreationProperties {
                    UserDataFolder=profile,IsInPrivateModeEnabled=true
                };
                await Browser.EnsureCoreWebView2Async();
                if(IsDisposed)return;
                var web=Browser.CoreWebView2;
                var prefs=web.Settings;
                prefs.AreHostObjectsAllowed=false;
                prefs.IsWebMessageEnabled=false;
                prefs.AreDevToolsEnabled=false;
                prefs.AreDefaultScriptDialogsEnabled=false;
                prefs.AreDefaultContextMenusEnabled=false;
                prefs.IsGeneralAutofillEnabled=false;
                prefs.IsPasswordAutosaveEnabled=false;
                prefs.IsBuiltInErrorPageEnabled=false;
                prefs.IsStatusBarEnabled=false;
                Browser.AllowExternalDrop=false;
                web.NavigationStarting+=(s,a)=>{if(data.Key(a.Uri)!=data.Entry)a.Cancel=true;};
                web.FrameNavigationStarting+=(s,a)=>a.Cancel=true;
                web.NewWindowRequested+=(s,a)=>a.Handled=true;
                web.DownloadStarting+=(s,a)=>a.Cancel=true;
                web.PermissionRequested+=(s,a)=>a.State=CoreWebView2PermissionState.Deny;
                web.AddWebResourceRequestedFilter("*",CoreWebView2WebResourceContext.All);
                web.WebResourceRequested+=(s,a)=>{
                    byte[] bytes;
                    string key=data.Key(a.Request.Uri);
                    if(key!=null && a.Request.Method=="GET" && data.Files.TryGetValue(key,out bytes)){
                        string policy="default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; " +
                            "img-src 'self' data: blob:; font-src data:; media-src data: blob:; " +
                            "connect-src 'none'; worker-src 'none'; base-uri 'none'; form-action 'none'; " +
                            "object-src 'none'; frame-src 'none'; sandbox allow-scripts";
                        string headers="Content-Type: "+Bundle.TypeOf(key)+"; charset=utf-8\r\n"+
                            "Cache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n"+
                            "Referrer-Policy: no-referrer\r\nAccess-Control-Allow-Origin: *\r\nContent-Security-Policy: "+policy;
                        a.Response=web.Environment.CreateWebResourceResponse(new MemoryStream(bytes,false),200,"OK",headers);
                    } else {
                        a.Response=web.Environment.CreateWebResourceResponse(null,403,"Blocked","Cache-Control: no-store");
                        if(key!=null && key!="favicon.ico")Text=title+"  ·  部分资源不在草稿中";
                    }
                };
                web.NavigationCompleted+=(s,a)=>Finish(a.IsSuccess);
                web.ProcessFailed+=(s,a)=>{if(!loaded)Finish(false);else Close();};
                web.Navigate(data.Url);
            } catch(Exception){Finish(false);}
        }
    }

    internal static class Program {
        static void Announce(bool ok){
            using(Stream output=Console.OpenStandardOutput()){
                byte[] msg=Encoding.ASCII.GetBytes(ok?"READY\n":"ERROR\n");
                output.Write(msg,0,msg.Length);
                output.Flush();
            }
        }
        static string ResolveProfileDir() {
            string raw = Environment.GetEnvironmentVariable("ENSEMBLE_PREVIEW_PROFILE");
            if (!string.IsNullOrWhiteSpace(raw) && raw.IndexOf('\0') < 0 && !raw.StartsWith(@"\\") && !raw.StartsWith("//")) {
                try {
                    string full = Path.GetFullPath(raw.Trim()).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
                    string root = Path.GetPathRoot(full);
                    if (!string.IsNullOrEmpty(root) && !string.Equals(full + Path.DirectorySeparatorChar, root, StringComparison.OrdinalIgnoreCase)) {
                        var current = new DirectoryInfo(full);
                        bool bad = false;
                        while (current != null) {
                            if (current.Exists && (current.Attributes & FileAttributes.ReparsePoint) != 0) { bad = true; break; }
                            current = current.Parent;
                        }
                        if (!bad) return full;
                    }
                } catch (Exception) { }
            }
            return Path.Combine(Path.GetTempPath(), "Ensemble-Preview");
        }
        [STAThread] public static int Main(string[] args) {
            if(args.Length!=0)return 2;
            try {
                var data=new Bundle(Console.OpenStandardInput());
                string here=AppDomain.CurrentDomain.BaseDirectory;
                CoreWebView2Environment.SetLoaderDllFolderPath(here);
                string dir=ResolveProfileDir();
                Directory.CreateDirectory(dir);
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                using(var form=new Viewer(data)){
                    form.Started+=Announce;
                    form.Shown+=async (s,e)=>await form.Start(dir);
                    Application.Run(form);
                }
                return 0;
            } catch(Exception){return 1;}
        }
    }
}
