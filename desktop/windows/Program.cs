using System;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("研迹 Paper2Lab")]
[assembly: AssemblyProduct("研迹 Paper2Lab")]
[assembly: AssemblyCompany("Paper2Lab")]
[assembly: AssemblyDescription("文献阅读、实验核验与课题交接")]

internal static class Program
{
    // Also checked by Setup and Uninstall. One profile may only have one writer.
    const string Instance = @"Local\Paper2Lab-6FB26D59-480E-4928-91EB-6FC5BDA32BF3";

    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        bool first;
        using (var bringToFront = new EventWaitHandle(false, EventResetMode.AutoReset,
                                                     Instance + "-activate"))
        using (var mutex = new Mutex(true, Instance, out first)) {
            if (!first) { bringToFront.Set(); return; }
            using (var service = new LocalService())
            using (var window = new Workbench(service)) {
                var listener = ThreadPool.RegisterWaitForSingleObject(bringToFront,
                    (state, timedOut) => window.BringBack(), null, Timeout.Infinite, false);
                try { Application.Run(window); }
                finally { listener.Unregister(null); }
            }
        }
    }
}
