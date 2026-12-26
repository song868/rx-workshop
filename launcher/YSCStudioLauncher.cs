using System;
using System.Diagnostics;
using System.IO;
using System.Management;
using System.Net;
using System.Net.Sockets;
using System.Threading;
using System.Windows.Forms;

namespace StudioLauncher
{
    static class Program
    {
        private const int DefaultPort = 8899;
        private const string ProbePath = "/api/studio/bootstrap";
        private const string AppClass = "YSCStudioApp";
        private const string AppTitle = "YSC Studio";

        [STAThread]
        static int Main(string[] args)
        {
            bool smokeTest = false;
            if (args != null)
            {
                foreach (var a in args)
                {
                    if (string.Equals(a, "--smoke-test", StringComparison.OrdinalIgnoreCase))
                        smokeTest = true;
                }
            }

            string baseDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            string scriptPath = Path.Combine(baseDir, "ysc.py");
            if (!File.Exists(scriptPath))
            {
                if (smokeTest) return 2;
                MessageBox.Show("找不到 ysc.py:\n" + scriptPath, AppTitle, MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 2;
            }

            string pythonExe = FindPython(baseDir);
            int port = DefaultPort;
            bool reused = IsServerReady(port);
            Process backend = null;

            try
            {
                if (!reused)
                {
                    if (!IsPortFree(port)) port = PickFreePort();
                    backend = StartBackend(pythonExe, scriptPath, baseDir, port);
                    if (!WaitForServer(port, 15000, backend))
                    {
                        if (smokeTest) return 3;
                        MessageBox.Show("后端服务启动超时（端口 " + port + "）。", AppTitle, MessageBoxButtons.OK, MessageBoxIcon.Error);
                        return 3;
                    }
                }

                if (smokeTest)
                {
                    string json = FetchProbe(port);
                    bool ok = !string.IsNullOrEmpty(json) && json.Contains("assets");
                    return ok ? 0 : 4;
                }

                string url = "http://127.0.0.1:" + port + "/";
                string browser = FindAppBrowser();
                if (!string.IsNullOrEmpty(browser))
                {
                    string profileDir = Path.Combine(baseDir, "out", "_app_profile");
                    Directory.CreateDirectory(profileDir);
                    ProcessStartInfo bsi = new ProcessStartInfo();
                    bsi.FileName = browser;
                    bsi.Arguments = "--app=" + url + " --user-data-dir=\"" + profileDir + "\" --window-size=1480,920 --class=" + AppClass + " --no-first-run --no-default-browser-check --disable-background-mode";
                    bsi.UseShellExecute = false;
                    Process uiProc = Process.Start(bsi);
                    if (uiProc != null && backend != null)
                    {
                        WaitForBrowserWindow(uiProc, profileDir);
                    }
                }
                else
                {
                    Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
                    MessageBox.Show("已在默认浏览器打开 " + AppTitle + "。\n点击“确定”将停止后台服务。", AppTitle, MessageBoxButtons.OK, MessageBoxIcon.Information);
                }
                return 0;
            }
            catch (Exception ex)
            {
                if (!smokeTest)
                    MessageBox.Show("启动失败:\n" + ex.Message, AppTitle, MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 5;
            }
            finally
            {
                if (backend != null)
                {
                    try
                    {
                        if (!backend.HasExited)
                        {
                            backend.Kill();
                            backend.WaitForExit(2000);
                        }
                    }
                    catch { }
                    try { backend.Dispose(); } catch { }
                }
            }
        }

        private static string FindPython(string rootDir)
        {
            string envPy = Environment.GetEnvironmentVariable("YSC_PYTHON");
            if (!string.IsNullOrEmpty(envPy) && File.Exists(envPy)) return envPy;
            string venvPy = Path.Combine(rootDir, ".venv", "Scripts", "python.exe");
            if (File.Exists(venvPy)) return venvPy;
            return "python.exe";
        }

        private static Process StartBackend(string pythonExe, string scriptPath, string cwd, int port)
        {
            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = pythonExe;
            psi.Arguments = "\"" + scriptPath + "\" serve --port " + port + " --dir out";
            psi.WorkingDirectory = cwd;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.WindowStyle = ProcessWindowStyle.Hidden;
            psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            return Process.Start(psi);
        }

        private static bool IsPortFree(int port)
        {
            TcpListener listener = null;
            try
            {
                listener = new TcpListener(IPAddress.Loopback, port);
                listener.Start();
                return true;
            }
            catch { return false; }
            finally
            {
                try { if (listener != null) listener.Stop(); } catch { }
            }
        }

        private static int PickFreePort()
        {
            TcpListener listener = new TcpListener(IPAddress.Loopback, 0);
            listener.Start();
            int p = ((IPEndPoint)listener.LocalEndpoint).Port;
            listener.Stop();
            return p;
        }

        private static string FetchProbe(int port)
        {
            try
            {
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + port + ProbePath);
                req.Proxy = null;
                req.Timeout = 1500;
                req.ReadWriteTimeout = 1500;
                using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                using (StreamReader sr = new StreamReader(resp.GetResponseStream()))
                {
                    if (resp.StatusCode == HttpStatusCode.OK)
                        return sr.ReadToEnd();
                }
            }
            catch { }
            return null;
        }

        private static bool IsServerReady(int port)
        {
            string body = FetchProbe(port);
            return !string.IsNullOrEmpty(body) && body.Contains("assets");
        }

        private static bool WaitForServer(int port, int timeoutMs, Process backend)
        {
            Stopwatch sw = Stopwatch.StartNew();
            while (sw.ElapsedMilliseconds < timeoutMs)
            {
                if (backend != null && backend.HasExited) return false;
                if (IsServerReady(port)) return true;
                Thread.Sleep(200);
            }
            return false;
        }

        private static string FindAppBrowser()
        {
            string[] cands = new string[]
            {
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), @"Microsoft\Edge\Application\msedge.exe"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), @"Microsoft\Edge\Application\msedge.exe"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), @"Google\Chrome\Application\chrome.exe"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), @"Google\Chrome\Application\chrome.exe")
            };
            foreach (var c in cands)
            {
                if (File.Exists(c)) return c;
            }
            return null;
        }

        private static void WaitForBrowserWindow(Process uiProc, string profileDir)
        {
            Stopwatch launched = Stopwatch.StartNew();
            try
            {
                uiProc.WaitForExit();
            }
            catch { }

            if (launched.ElapsedMilliseconds < 6000)
            {
                Stopwatch waitRelaunch = Stopwatch.StartNew();
                while (waitRelaunch.ElapsedMilliseconds < 4000)
                {
                    if (HasMainBrowserForProfile(profileDir)) break;
                    Thread.Sleep(300);
                }
            }

            while (HasMainBrowserForProfile(profileDir))
            {
                Thread.Sleep(1000);
            }
        }

        private static bool HasMainBrowserForProfile(string profileDir)
        {
            try
            {
                using (ManagementObjectSearcher searcher = new ManagementObjectSearcher(
                    "SELECT ProcessId, CommandLine FROM Win32_Process WHERE Name = 'msedge.exe' OR Name = 'chrome.exe'"))
                using (ManagementObjectCollection results = searcher.Get())
                {
                    foreach (ManagementObject mo in results)
                    {
                        object cmdObj = mo["CommandLine"];
                        if (cmdObj == null) continue;
                        string cmd = cmdObj.ToString();
                        if (cmd.IndexOf(profileDir, StringComparison.OrdinalIgnoreCase) >= 0 &&
                            cmd.IndexOf("--type=", StringComparison.OrdinalIgnoreCase) < 0)
                        {
                            return true;
                        }
                    }
                }
            }
            catch
            {
                return false;
            }
            return false;
        }
    }
}
