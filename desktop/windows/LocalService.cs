using System;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text.RegularExpressions;
using System.Threading.Tasks;

// The host is compiled with the .NET Framework compiler built into Windows.
internal sealed class LocalService : IDisposable
{
    public static readonly string Root = Path.Combine(
        Environment.GetEnvironmentVariable("LOCALAPPDATA"), "Paper2Lab");
    public static readonly string ProgramDir = AppDomain.CurrentDomain.BaseDirectory;
    public static readonly string Data = Path.Combine(Root, "data");
    public readonly string Token;
    public Uri Address { get; private set; }
    public event EventHandler Stopped;
    private Process process;

    public LocalService()
    {
        byte[] bytes = new byte[32];
        using (var rng = RandomNumberGenerator.Create()) rng.GetBytes(bytes);
        Token = BitConverter.ToString(bytes).Replace("-", "").ToLowerInvariant();
    }

    public async Task StartAsync()
    {
        if (!Path.IsPathRooted(Root)) throw new IOException();
        Directory.CreateDirectory(Data);
        var runtime = Path.Combine(ProgramDir, "runtime");
        var start = new ProcessStartInfo(Path.Combine(runtime, "python.exe"),
            "-I -S -B -X utf8 -m desktop.windows.server");
        start.WorkingDirectory = Path.Combine(ProgramDir, "app");
        start.UseShellExecute = false;
        start.CreateNoWindow = true;
        start.RedirectStandardInput = start.RedirectStandardOutput = true;
        start.RedirectStandardError = true;
        // No inherited API credentials, developer database overrides or Python paths.
        start.EnvironmentVariables.Clear();
        foreach (var name in new string[] {
            "SystemRoot", "WINDIR", "SystemDrive", "TEMP", "TMP", "LOCALAPPDATA",
            "APPDATA", "USERPROFILE", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
            "COMMONPROGRAMFILES", "USERNAME", "COMSPEC", "PATHEXT", "NUMBER_OF_PROCESSORS"
        }) {
            string value = Environment.GetEnvironmentVariable(name);
            if (value != null) start.EnvironmentVariables[name] = value;
        }
        start.EnvironmentVariables["PATH"] = runtime + ";" + Environment.SystemDirectory
            + ";" + Environment.GetEnvironmentVariable("SystemRoot");
        process = Process.Start(start);
        process.Exited += (sender, args) => {
            var stopped = Stopped;
            if (stopped != null) stopped(this, EventArgs.Empty);
        };
        process.EnableRaisingEvents = true;
        process.BeginErrorReadLine();  // Keep private request data off disk.
        process.StandardInput.WriteLine(Token);
        process.StandardInput.Flush();
        Task<string> ready = process.StandardOutput.ReadLineAsync();
        if (await Task.WhenAny(ready, Task.Delay(45000)) != ready) throw new TimeoutException();
        string line = await ready;
        int port;
        if (line == null || !line.StartsWith("READY ", StringComparison.Ordinal) ||
            !Int32.TryParse(line.Substring(6), out port) || port < 1 || port > 65535)
            throw new IOException();
        Address = new Uri("http://127.0.0.1:" + port + "/");
    }

    public bool Owns(string address)
    {
        Uri uri;
        return Address != null && Uri.TryCreate(address, UriKind.Absolute, out uri) &&
            uri.Scheme == Address.Scheme && uri.Host == Address.Host &&
            uri.Port == Address.Port && uri.UserInfo.Length == 0;
    }

    // Only the workbench's existing navigation fields survive a restart.
    private static readonly string BookmarkFile = Path.Combine(Root, "last-view.txt");
    private const string Route = @"\A(?:paper=PAPER-[a-f0-9]{24}|page=[1-9][0-9]{0,2}|" +
        @"view=(?:library|evidence|compare)|tab=(?:methods|review|run|params|reading)|section=(?:plot|trace)|" +
        @"run=EXP-[a-f0-9]{16}|plot=PLOT-[a-f0-9]{16}|group=(?:[a-f0-9]{32}|library)|" +
        @"groupView=(?:reading|handover|history|experience))\z";

    private static string Bookmark(string fragment)
    {
        if (fragment.Length > 320) return "";
        string[] parts = fragment.TrimStart('#').Split('&');
        return String.Join("&", Array.FindAll(parts, part => Regex.IsMatch(part, Route)));
    }

    public string StartPage()
    {
        try {
            var file = new FileInfo(BookmarkFile);
            if (file.Exists && file.Length < 512)
                return Address.AbsoluteUri + "#" + Bookmark(File.ReadAllText(BookmarkFile));
        } catch (IOException) { }
        catch (UnauthorizedAccessException) { }
        return Address.AbsoluteUri;
    }

    public void Remember(string address)
    {
        if (!Owns(address)) return;
        string route = Bookmark(new Uri(address).Fragment);
        if (route == "") return;
        // Saving a reading position is optional. Never block closing the database.
        try { File.WriteAllText(BookmarkFile, route); }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    public Task StopAsync()
    {
        if (process == null) return Task.FromResult(false);
        var child = process;
        try { child.StandardInput.Close(); }
        catch (IOException) { }
        // Do not interrupt a SQLite commit or a pending send by killing the service.
        return Task.Run(() => child.WaitForExit());
    }

    public void Dispose()
    {
        if (process != null) process.Dispose();
    }
}
