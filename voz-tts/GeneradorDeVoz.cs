// Lanzador del Generador de Voz local: inicia app.py en segundo plano,
// espera a que responda y abre http://127.0.0.1:7860. El servidor se detiene
// automáticamente cuando no quedan pestañas activas de Voz en el navegador.
// Si la interfaz ya está activa, solo abre el navegador.
// Las rutas se leen de config.json + config.local.json y de las variables
// VOZ_PROJECT_DIR, VOZ_VENV_DIR, VOZ_CACHE_DIR y VOZ_SERVER_PORT.
// Antes de arrancar ejecuta guard_model.ps1 para no cargar Chatterbox mientras
// Qwen u otro modelo mantiene la GPU/reserva.
// Guarda el PID en <cache_dir>\voz-tts-server.pid para que iniciar_voz.ps1
// -Stop también pueda detener este servidor.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

internal static class GeneradorDeVoz
{
    static string Url = "http://127.0.0.1:7860/";
    static string ProjectDir;
    static string PythonExe;
    static string AppPath;
    static string CacheDir;
    static string PidFile;

    [STAThread]
    static int Main()
    {
        try
        {
            string scriptDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            Dictionary<string, string> config = LoadConfig(scriptDir);
            ProjectDir = ResolvePath(GetSetting(config, "VOZ_PROJECT_DIR", "project_dir", "."), scriptDir);
            CacheDir = ResolvePath(GetSetting(config, "VOZ_CACHE_DIR", "cache_dir", "%LOCALAPPDATA%/voz-tts/cache"), scriptDir);
            string venvDir = ResolvePath(GetSetting(config, "VOZ_VENV_DIR", "venv_dir", ".venv"), scriptDir);
            PythonExe = Path.Combine(Path.Combine(venvDir, "Scripts"), "python.exe");
            AppPath = Path.Combine(ProjectDir, "app.py");
            PidFile = Path.Combine(CacheDir, "voz-tts-server.pid");
            int serverPort = ParsePort(GetSetting(config, "VOZ_SERVER_PORT", "server_port", "7860"));
            Url = "http://127.0.0.1:" + serverPort + "/";

            if (ServerResponds()) { OpenBrowser(); return 0; }

            bool soyElPrimero;
            using (Mutex mutex = new Mutex(true, @"Local\GeneradorDeVozLanzador", out soyElPrimero))
            {
                if (!soyElPrimero) return 0; // Otro lanzador ya está iniciando el servidor.

                if (!File.Exists(PythonExe)) { Error("No encuentro el entorno de Python:\n" + PythonExe); return 1; }
                if (!File.Exists(AppPath)) { Error("No encuentro la aplicación:\n" + AppPath); return 1; }

                string guardError = RunGuard();
                if (guardError != null)
                {
                    Error("Arranque de Voz bloqueado por seguridad:\n\n" + guardError);
                    return 1;
                }

                Directory.CreateDirectory(CacheDir);
                Directory.CreateDirectory(Path.Combine(ProjectDir, "voces"));
                Directory.CreateDirectory(Path.Combine(ProjectDir, "salidas"));

                string stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss");
                string stdoutLog = Path.Combine(CacheDir, "voz-tts-" + stamp + ".stdout.log");
                string stderrLog = Path.Combine(CacheDir, "voz-tts-" + stamp + ".stderr.log");

                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = PythonExe;
                psi.Arguments = "-B \"" + AppPath + "\"";
                psi.WorkingDirectory = ProjectDir;
                psi.UseShellExecute = false;
                // Habilitar el cierre automático del servidor cuando se cierra el navegador
                psi.EnvironmentVariables["VOZ_STOP_ON_BROWSER_CLOSE"] = "1";
                psi.CreateNoWindow = true;
                psi.RedirectStandardOutput = true;
                psi.RedirectStandardError = true;

                Process proc;
                try { proc = Process.Start(psi); }
                catch (Exception exc) { Error("No pude iniciar el servidor:\n" + exc.Message); return 1; }

                StreamWriter stdoutWriter = File.CreateText(stdoutLog);
                StreamWriter stderrWriter = File.CreateText(stderrLog);
                proc.OutputDataReceived += delegate(object s, DataReceivedEventArgs e)
                { if (e.Data != null) stdoutWriter.WriteLine(e.Data); };
                proc.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e)
                { if (e.Data != null) stderrWriter.WriteLine(e.Data); };
                proc.BeginOutputReadLine();
                proc.BeginErrorReadLine();

                DateTime deadline = DateTime.UtcNow.AddSeconds(90);
                while (DateTime.UtcNow < deadline)
                {
                    if (proc.HasExited)
                    {
                        stdoutWriter.Flush(); stderrWriter.Flush();
                        string tail = ReadTail(stderrLog);
                        if (string.IsNullOrWhiteSpace(tail)) tail = ReadTail(stdoutLog);
                        Error("El servidor terminó antes de estar listo.\n\n" + tail);
                        return 1;
                    }
                    if (ServerResponds())
                    {
                        stdoutWriter.Flush(); stderrWriter.Flush();
                        SavePid(proc.Id);
                        OpenBrowser();
                        return 0;
                    }
                    Thread.Sleep(500);
                }

                try { proc.Kill(); } catch { }
                stdoutWriter.Flush(); stderrWriter.Flush();
                Error("La interfaz no respondió en " + Url + " dentro de 90 segundos.\n\n" + ReadTail(stderrLog));
                return 1;
            }
        }
        catch (Exception exc) { Error("Error inesperado del lanzador:\n" + exc); return 1; }
    }

    static Dictionary<string, string> LoadConfig(string scriptDir)
    {
        Dictionary<string, string> config = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        MergeConfig(config, Path.Combine(scriptDir, "config.json"));
        MergeConfig(config, Path.Combine(scriptDir, "config.local.json"));
        return config;
    }

    static void MergeConfig(Dictionary<string, string> config, string path)
    {
        if (!File.Exists(path)) return;
        string text = File.ReadAllText(path, Encoding.UTF8);
        Regex pattern = new Regex("\"([^\"]+)\"\\s*:\\s*(?:\"((?:\\\\.|[^\"\\\\])*)\"|(-?[0-9]+(?:\\.[0-9]+)?))");
        foreach (Match match in pattern.Matches(text))
        {
            string value = match.Groups[2].Success
                ? UnescapeJson(match.Groups[2].Value)
                : match.Groups[3].Value;
            config[match.Groups[1].Value] = value;
        }
    }

    static string UnescapeJson(string value)
    {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < value.Length; i++)
        {
            char c = value[i];
            if (c == '\\' && i + 1 < value.Length)
            {
                char next = value[++i];
                if (next == 'n') sb.Append('\n');
                else if (next == 'r') sb.Append('\r');
                else if (next == 't') sb.Append('\t');
                else sb.Append(next);
            }
            else sb.Append(c);
        }
        return sb.ToString();
    }

    static string GetSetting(Dictionary<string, string> config, string envKey, string configKey, string fallback)
    {
        string env = Environment.GetEnvironmentVariable(envKey);
        if (!string.IsNullOrWhiteSpace(env)) return env.Trim();
        string value;
        if (config.TryGetValue(configKey, out value) && !string.IsNullOrWhiteSpace(value)) return value.Trim();
        return fallback;
    }

    static string ResolvePath(string value, string scriptDir)
    {
        string expanded = Environment.ExpandEnvironmentVariables(value);
        if (expanded.StartsWith("~"))
        {
            string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            expanded = Path.Combine(home, expanded.TrimStart('~', '/', '\\'));
        }
        if (!Path.IsPathRooted(expanded)) expanded = Path.Combine(scriptDir, expanded);
        return Path.GetFullPath(expanded);
    }

    static int ParsePort(string value)
    {
        int port;
        if (int.TryParse(value, out port) && port > 0 && port < 65536) return port;
        return 7860;
    }

    static string RunGuard()
    {
        string repoRoot = Path.GetDirectoryName(ProjectDir.TrimEnd('\\', '/'));
        string guardScript = string.IsNullOrEmpty(repoRoot) ? "" : Path.Combine(repoRoot, "guard_model.ps1");
        if (string.IsNullOrEmpty(guardScript) || !File.Exists(guardScript))
        {
            return "No encuentro el comprobador de seguridad:\n" + guardScript;
        }
        ProcessStartInfo psi = new ProcessStartInfo();
        psi.FileName = "powershell.exe";
        psi.Arguments = "-NoProfile -ExecutionPolicy Bypass -File \"" + guardScript + "\" -Target tts -Python \"" + PythonExe + "\"";
        psi.WorkingDirectory = repoRoot;
        psi.UseShellExecute = false;
        psi.CreateNoWindow = true;
        psi.RedirectStandardOutput = true;
        psi.RedirectStandardError = true;
        Process process;
        try { process = Process.Start(psi); }
        catch (Exception exc) { return "No pude ejecutar guard_model.ps1: " + exc.Message; }
        string stdout = process.StandardOutput.ReadToEnd();
        string stderr = process.StandardError.ReadToEnd();
        process.WaitForExit();
        if (process.ExitCode == 0) return null;
        string detail = (stdout + "\n" + stderr).Trim();
        if (detail.Length == 0) detail = "guard_model.ps1 devolvió código " + process.ExitCode + ".";
        return detail.Length > 1200 ? detail.Substring(0, 1200) : detail;
    }

    static bool ServerResponds()
    {
        try
        {
            WebRequest request = WebRequest.Create(Url);
            request.Timeout = 2500;
            using (WebResponse response = request.GetResponse())
            using (StreamReader reader = new StreamReader(response.GetResponseStream(), Encoding.UTF8))
            {
                return reader.ReadToEnd().Contains("Voz local");
            }
        }
        catch { return false; }
    }

    static void SavePid(int pid)
    {
        try { File.WriteAllText(PidFile, pid.ToString()); } catch { }
    }

    static void OpenBrowser()
    {
        try { Process.Start(new ProcessStartInfo(Url) { UseShellExecute = true }); }
        catch { }
    }

    static string ReadTail(string path)
    {
        try
        {
            if (!File.Exists(path)) return "";
            string[] lines = File.ReadAllLines(path);
            int start = Math.Max(0, lines.Length - 15);
            StringBuilder sb = new StringBuilder();
            for (int i = start; i < lines.Length; i++) sb.AppendLine(lines[i]);
            string text = sb.ToString();
            return text.Length > 1200 ? text.Substring(text.Length - 1200) : text;
        }
        catch { return ""; }
    }

    static void Error(string message)
    {
        try { MessageBox.Show(message, "Generador de Voz", MessageBoxButtons.OK, MessageBoxIcon.Error); }
        catch { }
    }
}
