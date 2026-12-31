using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;

namespace Collab {
    internal sealed class JobGuard : IDisposable {
        const int JobObjectExtendedLimitInformation = 9;
        const uint JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000;

        [StructLayout(LayoutKind.Sequential)]
        struct JOBOBJECT_BASIC_LIMIT_INFORMATION {
            public long PerProcessUserTimeLimit;
            public long PerJobUserTimeLimit;
            public uint LimitFlags;
            public UIntPtr MinimumWorkingSetSize;
            public UIntPtr MaximumWorkingSetSize;
            public uint ActiveProcessLimit;
            public UIntPtr Affinity;
            public uint PriorityClass;
            public uint SchedulingClass;
        }

        [StructLayout(LayoutKind.Sequential)]
        struct IO_COUNTERS {
            public ulong ReadOperationCount;
            public ulong WriteOperationCount;
            public ulong OtherOperationCount;
            public ulong ReadTransferCount;
            public ulong WriteTransferCount;
            public ulong OtherTransferCount;
        }

        [StructLayout(LayoutKind.Sequential)]
        struct JOBOBJECT_EXTENDED_LIMIT_INFORMATION {
            public JOBOBJECT_BASIC_LIMIT_INFORMATION BasicLimitInformation;
            public IO_COUNTERS IoInfo;
            public UIntPtr ProcessMemoryLimit;
            public UIntPtr JobMemoryLimit;
            public UIntPtr PeakProcessMemoryUsed;
            public UIntPtr PeakJobMemoryUsed;
        }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
        static extern IntPtr CreateJobObject(IntPtr lpJobAttributes, string lpName);

        [DllImport("kernel32.dll")]
        static extern bool SetInformationJobObject(IntPtr hJob, int infoType, IntPtr lpJobObjectInfo, uint cbJobObjectInfoLength);

        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);

        [DllImport("kernel32.dll")]
        static extern bool CloseHandle(IntPtr handle);

        IntPtr handle;

        internal JobGuard() {
            handle = CreateJobObject(IntPtr.Zero, null);
            if (handle == IntPtr.Zero) return;
            var info = new JOBOBJECT_EXTENDED_LIMIT_INFORMATION();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            int length = Marshal.SizeOf(typeof(JOBOBJECT_EXTENDED_LIMIT_INFORMATION));
            IntPtr ptr = Marshal.AllocHGlobal(length);
            try {
                Marshal.StructureToPtr(info, ptr, false);
                if (!SetInformationJobObject(handle, JobObjectExtendedLimitInformation, ptr, (uint)length)) {
                    CloseHandle(handle);
                    handle = IntPtr.Zero;
                }
            } finally {
                Marshal.FreeHGlobal(ptr);
            }
        }

        internal bool Attach(Process process) {
            if (handle == IntPtr.Zero || process == null) return false;
            try {
                return AssignProcessToJobObject(handle, process.Handle);
            } catch (Exception) {
                return false;
            }
        }

        public void Dispose() {
            if (handle != IntPtr.Zero) {
                CloseHandle(handle);
                handle = IntPtr.Zero;
            }
        }
    }

    sealed class Worker : IDisposable {
        readonly Process process = new Process();
        readonly JobGuard job = new JobGuard();
        readonly SemaphoreSlim writes = new SemaphoreSlim(1, 1);
        readonly object errLock = new object();
        readonly Queue<string> stderrRing = new Queue<string>(50);
        volatile bool stopping;
        volatile bool logFlushed;
        const string Prefix = "AGFLOW ";
        const int MaxStderrLines = 50;
        static readonly Regex SecretPattern = new Regex(
            @"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9]{16,}|github_pat_\w{16,}|AKIA[A-Z0-9]{16}|xox[baprs]-[\w-]{12,})\b|https?://[^/\s:]+:[^/\s]+@|\bbearer\s+[\w.-]{12,}|(?i:(?:api.?key|passwo?rd|token|private.?key|secret|access.?key)\s*[:=]\s*[^\s""']{6,})",
            RegexOptions.Compiled | RegexOptions.IgnoreCase);

        static string SanitizeLine(string raw) {
            if (string.IsNullOrEmpty(raw)) return "";
            string clean = raw.Trim();
            if (clean.Length > 400) clean = clean.Substring(0, 400) + "...";
            if (SecretPattern.IsMatch(clean)) return "[已脱敏的敏感输出]";
            return clean;
        }

        static string FindPython() {
            string embedded = Path.Combine(Program.Home, @"runtime\python\python.exe");
            if (File.Exists(embedded)) return embedded;
            string venv = Path.Combine(Program.Home, @"runtime\bridge\Scripts\python.exe");
            if (File.Exists(venv)) return venv;
            return embedded;
        }

        internal string FlushCrashLog() {
            List<string> lines;
            lock (errLock) {
                if (logFlushed) return "";
                logFlushed = true;
                lines = new List<string>(stderrRing);
            }
            string logDir = Path.Combine(Program.BaseData, "logs");
            string logPath = Path.Combine(logDir, "worker-last-error.log");
            try {
                Directory.CreateDirectory(logDir);
                var sb = new StringBuilder();
                sb.AppendLine("Ensemble Worker Diagnostic Log");
                sb.AppendLine("Time: " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"));
                try {
                    if (process.HasExited) sb.AppendLine("ExitCode: " + process.ExitCode);
                } catch (Exception) { }
                sb.AppendLine("--- stderr (last " + MaxStderrLines + " lines, redacted) ---");
                if (lines.Count == 0) sb.AppendLine("(empty)");
                else foreach (var line in lines) sb.AppendLine(line);
                File.WriteAllText(logPath, sb.ToString(), Program.Utf8);
            } catch (Exception) {
                logPath = "";
            }
            if (lines.Count == 0) return logPath;
            return logPath;
        }

        public Worker(Action<string> receive, Action<string> lost) {
            var info = new ProcessStartInfo {
                FileName = FindPython(),
                Arguments = "-I -X utf8 -u -B worker.py" + (Program.Profile ? " --profile " + Program.CheckId : Program.Checking ? " --verify " + Program.CheckId : ""),
                WorkingDirectory = Program.Home,
                CreateNoWindow = true,
                UseShellExecute = false,
                RedirectStandardInput = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardOutputEncoding = Program.Utf8,
                StandardErrorEncoding = Program.Utf8
            };
            info.EnvironmentVariables["ENSEMBLE_DATA_DIR"] = Program.BaseData;
            info.EnvironmentVariables["TEMP"] = Program.TempDir;
            info.EnvironmentVariables["TMP"] = Program.TempDir;
            process.StartInfo = info;
            process.OutputDataReceived += (s, e) => {
                if (e.Data == null) {
                    if (!stopping) {
                        string logFile = FlushCrashLog();
                        lost(logFile);
                    }
                    return;
                }
                if (e.Data.StartsWith(Prefix, StringComparison.Ordinal))
                    receive(e.Data.Substring(Prefix.Length));
            };
            process.ErrorDataReceived += (s, e) => {
                if (e.Data == null) return;
                string safe = SanitizeLine(e.Data);
                if (safe.Length == 0) return;
                lock (errLock) {
                    if (stderrRing.Count >= MaxStderrLines) stderrRing.Dequeue();
                    stderrRing.Enqueue(safe);
                }
            };
            process.Start();
            job.Attach(process);
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
        }

        public async Task Send(string body) {
            if (body.IndexOfAny(new[] { '\n', '\r' }) >= 0 || body.Length > 4000000) throw new InvalidDataException();
            byte[] data = Program.Utf8.GetBytes(body + "\n");
            await writes.WaitAsync();
            try {
                if (stopping || process.HasExited) throw new IOException();
                var pipe = process.StandardInput.BaseStream;
                await pipe.WriteAsync(data, 0, data.Length);
                await pipe.FlushAsync();
            } finally { writes.Release(); }
        }

        static void KillProcessTree(int pid) {
            try {
                var kill = new ProcessStartInfo {
                    FileName = Path.Combine(Environment.SystemDirectory, "taskkill.exe"),
                    Arguments = "/T /F /PID " + pid,
                    CreateNoWindow = true,
                    UseShellExecute = false
                };
                using (var p = Process.Start(kill)) {
                    if (p != null) p.WaitForExit(3000);
                }
            } catch (Exception) { }
        }

        public void Dispose() {
            stopping = true;
            try {
                if (!process.HasExited) {
                    try { process.StandardInput.Close(); } catch (Exception) { }
                    if (!process.WaitForExit(6500)) {
                        KillProcessTree(process.Id);
                        try { process.Kill(); } catch (Exception) { }
                        try { process.WaitForExit(2000); } catch (Exception) { }
                    }
                }
            } catch (InvalidOperationException) { }
            catch (IOException) { }
            job.Dispose();
            process.Dispose();
        }
    }
}
