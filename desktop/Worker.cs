using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace Collab {
    sealed class Worker : IDisposable {
        readonly Process process = new Process();
        readonly SemaphoreSlim writes = new SemaphoreSlim(1,1);
        volatile bool stopping;
        const string Prefix="AGFLOW ";

        static string FindPython() {
            string embedded = Path.Combine(Program.Home, @"runtime\python\python.exe");
            if (File.Exists(embedded)) return embedded;
            string venv = Path.Combine(Program.Home, @"runtime\bridge\Scripts\python.exe");
            if (File.Exists(venv)) return venv;
            return embedded;
        }

        public Worker(Action<string> receive, Action lost) {
            var info=new ProcessStartInfo {
                FileName=FindPython(),
                Arguments="-I -X utf8 -u -B worker.py" + (Program.Profile?" --profile "+Program.CheckId:Program.Checking?" --verify "+Program.CheckId:""),
                WorkingDirectory=Program.Home,
                CreateNoWindow=true,UseShellExecute=false,
                RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,
                StandardOutputEncoding=Program.Utf8, StandardErrorEncoding=Program.Utf8
            };
            info.EnvironmentVariables["ENSEMBLE_DATA_DIR"] = Program.BaseData;
            info.EnvironmentVariables["TEMP"] = Program.TempDir;
            info.EnvironmentVariables["TMP"] = Program.TempDir;
            process.StartInfo=info;
            process.OutputDataReceived+=(s,e)=>{
                if (e.Data==null) { if(!stopping)lost(); return; }
                if (e.Data.StartsWith(Prefix,StringComparison.Ordinal))
                    receive(e.Data.Substring(Prefix.Length));
            };
            // Engine logs can contain private project or account information.
            process.ErrorDataReceived+=(s,e)=>{};
            process.Start();
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
        }

        public async Task Send(string body) {
            if(body.IndexOfAny(new[]{'\n','\r'})>=0 || body.Length>4000000) throw new InvalidDataException();
            byte[] data=Program.Utf8.GetBytes(body+"\n");
            await writes.WaitAsync();
            try {
                if(stopping || process.HasExited) throw new IOException();
                var pipe=process.StandardInput.BaseStream;
                await pipe.WriteAsync(data,0,data.Length);
                await pipe.FlushAsync();
            } finally { writes.Release(); }
        }

        public void Dispose() {
            stopping=true;
            try {
                if (!process.HasExited) {
                    process.StandardInput.Close();
                    process.WaitForExit(6500);
                }
            } catch (InvalidOperationException) {} catch (IOException) {}
            process.Dispose();
        }
    }
}
