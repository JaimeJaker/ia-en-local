// Lanzador del Generador de Voz local: inicia app.py en segundo plano,
// espera a que responda y abre http://127.0.0.1:7860. El servidor se detiene
// automáticamente cuando no quedan pestañas activas de Voz en el navegador.
// Si la interfaz ya está activa, solo abre el navegador.
// Guarda el PID en C:\llm\cache\voz-tts-server.pid para que iniciar_voz.ps1
// -Stop también pueda detener este servidor.
using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Text;
using System.Threading;
using System.Windows.Forms;

internal static class GeneradorDeVoz
{
    const string Url = "http://127.0.0.1:7860/";
    const string ProjectDir = @"F:\IA en local\voz-tts";
    const string PythonExe = @"C:\llm\envs\voz-tts\Scripts\python.exe";
    const string AppPath = @"F:\IA en local\voz-tts\app.py";
    const string CacheDir = @"C:\llm\cache";
    const string PidFile = @"C:\llm\cache\voz-tts-server.pid";

    [STAThread]
    static int Main()
    {
        try
        {
            if (ServerResponds()) { OpenBrowser(); return 0; }

            bool soyElPrimero;
            using (Mutex mutex = new Mutex(true, @"Local\GeneradorDeVozLanzador", out soyElPrimero))
            {
                if (!soyElPrimero) return 0; // Otro lanzador ya está iniciando el servidor.

                if (!File.Exists(PythonExe)) { Error("No encuentro el entorno de Python:\n" + PythonExe); return 1; }
                if (!File.Exists(AppPath)) { Error("No encuentro la aplicación:\n" + AppPath); return 1; }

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