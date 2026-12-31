using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Security.Cryptography;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using System.Runtime.InteropServices;
using System.Reflection;
using Microsoft.Web.WebView2.Core;

[assembly: AssemblyTitle(Collab.Program.ProductName)]
[assembly: AssemblyProduct(Collab.Program.ProductName)]
[assembly: AssemblyDescription("Ensemble multi-agent workspace")]
[assembly: AssemblyCompany("Ensemble")]
[assembly: AssemblyVersion("0.5.0.0")]
[assembly: AssemblyFileVersion("0.5.0.0")]

namespace Collab {
    internal static class Program {
        internal const string ProductName = "Ensemble";
        internal static readonly string Home = Path.GetFullPath(AppDomain.CurrentDomain.BaseDirectory).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
        internal static readonly string BaseData = ResolveDataDir();
        internal static readonly string TempDir = Path.Combine(BaseData, "tmp");
        internal static string CheckId;
        internal static bool Measuring, StartMinimized, Profile;
        internal static bool Checking { get { return CheckId != null && !Profile; } }
        internal static string Data { get { return CheckId != null ? Path.Combine(BaseData, "checks", CheckId) : BaseData; } }
        internal static readonly UTF8Encoding Utf8 = new UTF8Encoding(false);

        static bool HasReparsePoint(string path) {
            try {
                var current = new DirectoryInfo(path);
                while (current != null) {
                    if (current.Exists && (current.Attributes & FileAttributes.ReparsePoint) != 0) return true;
                    current = current.Parent;
                }
            } catch (Exception) { return true; }
            return false;
        }

        static string NormalizeLocalDir(string raw, string baseDir) {
            if (string.IsNullOrWhiteSpace(raw) || raw.IndexOf('\0') >= 0) return null;
            string cleaned = raw.Trim().Trim('"');
            if (cleaned.StartsWith(@"\\") || cleaned.StartsWith("//")) return null;
            string[] parts = cleaned.Split(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            if (parts.Any(p => p == "..")) return null;
            string combined = Path.IsPathRooted(cleaned) ? cleaned : (baseDir == null ? null : Path.Combine(baseDir, cleaned));
            if (string.IsNullOrEmpty(combined)) return null;
            string full = Path.GetFullPath(combined).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            string root = Path.GetPathRoot(full);
            if (string.IsNullOrEmpty(root) || string.Equals(full + Path.DirectorySeparatorChar, root, StringComparison.OrdinalIgnoreCase)) return null;
            try {
                var drive = new DriveInfo(root);
                if (drive.DriveType != DriveType.Fixed && drive.DriveType != DriveType.Removable && drive.DriveType != DriveType.Ram) return null;
            } catch (Exception) { return null; }
            if (HasReparsePoint(full)) return null;
            return full;
        }

        static bool IsWritable(string dir) {
            try {
                Directory.CreateDirectory(dir);
                string probe = Path.Combine(dir, ".write-check-" + Guid.NewGuid().ToString("N"));
                File.WriteAllText(probe, "ok", Utf8);
                File.Delete(probe);
                return true;
            } catch (Exception) { return false; }
        }

        static string ResolveDataDir() {
            string envDir = Environment.GetEnvironmentVariable("ENSEMBLE_DATA_DIR");
            if (!string.IsNullOrWhiteSpace(envDir)) {
                string parsed = NormalizeLocalDir(envDir, null);
                if (!string.IsNullOrEmpty(parsed)) return parsed;
            }
            string pathsFile = Path.Combine(Home, "paths.json");
            try {
                if (File.Exists(pathsFile) && (File.GetAttributes(pathsFile) & FileAttributes.ReparsePoint) == 0) {
                    var serializer = new JavaScriptSerializer();
                    var dict = serializer.Deserialize<System.Collections.Generic.Dictionary<string, object>>(File.ReadAllText(pathsFile, Utf8));
                    object val;
                    if (dict != null && dict.TryGetValue("dataDir", out val) && val is string) {
                        string parsed = NormalizeLocalDir((string)val, Home);
                        if (!string.IsNullOrEmpty(parsed)) return parsed;
                    }
                }
            } catch (Exception) { /* fall back to writable portable or LocalAppData */ }
            string portable = Path.Combine(Home, "data");
            if (IsWritable(portable)) return portable;
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (string.IsNullOrEmpty(local)) local = Path.GetTempPath();
            return Path.Combine(local, "Ensemble");
        }

        static string HomeHash() {
            using (var sha = SHA256.Create()) {
                byte[] bytes = sha.ComputeHash(Utf8.GetBytes(Home.ToLowerInvariant()));
                return BitConverter.ToString(bytes).Replace("-", "").Substring(0, 12).ToLowerInvariant();
            }
        }

        [STAThread] public static int Main(string[] args) {
            Profile=args.Length>=2 && args[0]=="--profile";
            StartMinimized=(args.Length==1 && args[0]=="--minimized") ||
                (Profile && args.Length==3 && args[2]=="--minimized");
            if (args.Length>0 && (Profile || !StartMinimized)) {
                Guid check;
                Measuring = args[0]=="--measure";
                int expected=(Profile && StartMinimized)?3:2;
                if (args.Length!=expected || (!Profile && !Measuring && args[0]!="--verify") ||
                    !Guid.TryParseExact(args[1],"N",out check))return 2;
                CheckId=check.ToString("N");
            }
            try {
                // Interactive trial profiles reopen an existing library only. Never
                // accept arbitrary paths or create an empty substitute for a missing run.
                if (Profile) {
                    var state=Path.Combine(Data,"state");
                    var library=Path.Combine(state,"library.json");
                    if (!File.Exists(library))return 2;
                    foreach (string part in new[]{BaseData,Path.GetDirectoryName(Data),Data,state,library})
                        if ((File.GetAttributes(part)&FileAttributes.ReparsePoint)!=0)return 2;
                }
                string scope=@"Local\Ensemble.Workspace." + HomeHash() + "." + (CheckId ?? "Desktop");
                bool created;
                using (var restore=new EventWaitHandle(false,EventResetMode.AutoReset,scope,out created)) {
                    if(!created) { if(!StartMinimized)restore.Set(); return 0; }
                    Directory.CreateDirectory(Data);
                    Directory.CreateDirectory(TempDir);
                    Environment.SetEnvironmentVariable("TEMP", TempDir);
                    Environment.SetEnvironmentVariable("TMP", TempDir);
                    Application.EnableVisualStyles();
                    Application.SetCompatibleTextRenderingDefault(false);
                    CoreWebView2Environment.SetLoaderDllFolderPath(Path.Combine(Home,@"runtime\desktop"));
                    using (var form = new Workspace(restore)) {
                        Application.Run(form);
                        return form.Code;
                    }
                }
            } catch (Exception ex) {
                Report(ex);
                return 1;
            }
        }

        internal static void Report(Exception ex) {
            var message=ex.GetBaseException().Message;
            if (Checking) {
                File.WriteAllText(Path.Combine(Data,"error.txt"),ex.GetType().Name + " " + message,Utf8);
            } else {
                MessageBox.Show("无法启动 Ensemble。请检查运行组件与数据目录。\n\n"+message,ProductName,
                    MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }
    }
}
