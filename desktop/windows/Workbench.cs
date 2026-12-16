using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed class Workbench : Form
{
    private const string Product = "研迹 Paper2Lab";
    private readonly LocalService service;
    private readonly WebView2 browser = new WebView2();
    private readonly Label loading = new Label();
    private readonly MenuStrip menu = new MenuStrip();
    private bool ready, closing, stopped;
    private string lastSource;
    private readonly HashSet<CoreWebView2DownloadOperation> downloads =
        new HashSet<CoreWebView2DownloadOperation>();
    private bool closeAfterSave;

    public Workbench(LocalService service)
    {
        this.service = service;
        Text = Product;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        Font = new Font("Microsoft YaHei UI", 9F);
        BackColor = Color.FromArgb(252, 251, 248);
        ForeColor = Color.FromArgb(20, 83, 105);
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleDimensions = new SizeF(96F, 96F);
        AutoScaleMode = AutoScaleMode.Dpi;
        MinimumSize = new Size(700, 500);
        Size = new Size(1420, 940);
        Rectangle area = Screen.PrimaryScreen.WorkingArea;
        if (Width > area.Width || Height > area.Height) WindowState = FormWindowState.Maximized;
        browser.Dock = loading.Dock = DockStyle.Fill;
        browser.Visible = false;
        loading.Font = new Font(Font.FontFamily, 14F);
        loading.TextAlign = ContentAlignment.MiddleCenter;
        loading.Text = "研迹   Paper2Lab\r\n\r\n正在打开本机文献库…";
        menu.Font = Font;
        menu.BackColor = BackColor;
        menu.RenderMode = ToolStripRenderMode.System;
        menu.Enabled = false;
        var files = new ToolStripMenuItem("文件(&F)");
        files.DropDownItems.Add(ActionItem("打开数据目录", Keys.Control | Keys.Shift | Keys.D,
            () => Open(LocalService.Data)));
        files.DropDownItems.Add(new ToolStripSeparator());
        files.DropDownItems.Add(ActionItem("退出", Keys.None, Close));
        var view = new ToolStripMenuItem("视图(&V)");
        view.DropDownItems.Add(ActionItem("放大", Keys.None, () => Zoom(1.1)));
        view.DropDownItems.Add(ActionItem("缩小", Keys.None, () => Zoom(1 / 1.1)));
        view.DropDownItems.Add(ActionItem("实际大小", Keys.None, () => browser.ZoomFactor = 1));
        var help = new ToolStripMenuItem("帮助(&H)");
        help.DropDownItems.Add(ActionItem("使用说明", Keys.F1, () => ShowText("使用说明.txt")));
        help.DropDownItems.Add(ActionItem("第三方组件", Keys.None, () => ShowText("第三方组件.txt")));
        help.DropDownItems.Add(ActionItem("关于研迹", Keys.None, () =>
            MessageBox.Show(this, Product + "   " + Application.ProductVersion +
                "\r\n文献阅读、实验核验与课题交接\r\n\r\n文献库保存在本机\r\n" +
                LocalService.Data, "关于研迹", MessageBoxButtons.OK, MessageBoxIcon.Information)));
        menu.Items.AddRange(new ToolStripItem[] { files, view, help });
        MainMenuStrip = menu;
        Controls.Add(browser);
        Controls.Add(loading);
        Controls.Add(menu);
        Shown += Start;
        FormClosing += Stop;
        service.Stopped += (s, e) => InWindow(() => {
            if (ready && !closing) Fail("本机服务已停止。请重新打开研迹。");
        });
    }

    private static ToolStripMenuItem ActionItem(string label, Keys shortcut, Action run)
    {
        return new ToolStripMenuItem(label, null, (s, e) => run(), shortcut);
    }

    private void Zoom(double factor)
    {
        browser.ZoomFactor = Math.Max(0.5, Math.Min(3, browser.ZoomFactor * factor));
    }

    private void ShowText(string name) { Open(Path.Combine(LocalService.ProgramDir, name)); }

    private void Open(string target)
    {
        try { Process.Start(new ProcessStartInfo(target) { UseShellExecute = true }); }
        catch (System.ComponentModel.Win32Exception) {
            MessageBox.Show(this, "请检查 Windows 默认打开方式。", Product);
        }
    }

    private void InWindow(Action task)
    {
        try { if (IsHandleCreated && !IsDisposed) BeginInvoke(task); }
        catch (InvalidOperationException) { } // Window was closed before dispatch.
    }

    public void BringBack()
    {
        InWindow(() => {
            if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
            Activate();
        });
    }

    private async void Start(object sender, EventArgs args)
    {
        try {
            await service.StartAsync();
            if (closing) return;
            var env = await CoreWebView2Environment.CreateAsync(null,
                Path.Combine(LocalService.Root, "WebView"));
            if (closing) return;
            var options = env.CreateCoreWebView2ControllerOptions();
            options.IsInPrivateModeEnabled = true;
            await browser.EnsureCoreWebView2Async(env, options);
            if (closing) return;
            Configure(browser.CoreWebView2);
            browser.CoreWebView2.Navigate(service.StartPage());
        } catch (WebView2RuntimeNotFoundException) {
            Fail("未找到 Microsoft Edge WebView2。请运行研迹完整安装包后再试。");
        } catch (Exception error) {
            Fail("启动失败。请检查程序文件是否完整，以及本机文献库和浏览器缓存是否可写。\r\n" +
                LocalService.Root + "\r\n" + error.GetType().Name + "  0x" + error.HResult.ToString("X8"));
        }
    }

    private void Configure(CoreWebView2 core)
    {
        var settings = core.Settings;
        settings.AreHostObjectsAllowed = settings.IsWebMessageEnabled = false;
        settings.IsPasswordAutosaveEnabled = settings.IsGeneralAutofillEnabled = false;
        settings.AreDevToolsEnabled = settings.IsStatusBarEnabled = false;
        settings.IsBuiltInErrorPageEnabled = false;
        core.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All);
        core.WebResourceRequested += (s, e) => {
            if (service.Owns(e.Request.Uri)) {
                e.Request.Headers.SetHeader("X-Paper2Lab-Session", service.Token);
            } else if (e.Request.Uri.StartsWith("http:", StringComparison.OrdinalIgnoreCase) ||
                       e.Request.Uri.StartsWith("https:", StringComparison.OrdinalIgnoreCase)) {
                e.Response = core.Environment.CreateWebResourceResponse(null, 403, "Forbidden", "");
            }
        };
        core.NewWindowRequested += (s, e) => {
            e.Handled = true;
            if (e.IsUserInitiated) External(e.Uri);
        };
        core.NavigationStarting += (s, e) => {
            if (service.Owns(e.Uri)) return;
            e.Cancel = true;
            if (e.IsUserInitiated) External(e.Uri);
        };
        core.FrameNavigationStarting += (s, e) => e.Cancel = !service.Owns(e.Uri);
        core.SourceChanged += (s, e) => lastSource = core.Source;
        core.NavigationCompleted += (s, e) => {
            if (ready || closing) return;
            if (!e.IsSuccess || e.HttpStatusCode != 200) {
                InWindow(() => Fail("无法加载本机工作台。请关闭研迹后重试。"));
                return;
            }
            ready = true;
            loading.Visible = false;
            browser.Visible = menu.Enabled = true;
            browser.Focus();
        };
        core.ProcessFailed += (s, e) => {
            if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited ||
                e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited)
                InWindow(() => Fail("阅读窗口已停止。请重新打开研迹。"));
        };
        core.DownloadStarting += SaveAs;
    }

    private void External(string value)
    {
        Uri link;
        if (Uri.TryCreate(value, UriKind.Absolute, out link) && link.Scheme == Uri.UriSchemeHttps &&
            link.Host.Length > 0 && link.UserInfo.Length == 0) Open(link.AbsoluteUri);
    }

    private void SaveAs(object sender, CoreWebView2DownloadStartingEventArgs args)
    {
        // Show the native file picker outside of the WebView callback.
        var deferral = args.GetDeferral();
        BeginInvoke(new Action(() => {
            try {
                using (var dialog = new SaveFileDialog()) {
                    dialog.Title = "保存到电脑";
                    dialog.FileName = Path.GetFileName(args.ResultFilePath);
                    dialog.DefaultExt = Path.GetExtension(dialog.FileName).TrimStart('.');
                    dialog.RestoreDirectory = true;
                    if (dialog.ShowDialog(this) == DialogResult.OK) {
                        args.ResultFilePath = dialog.FileName;
                        var download = args.DownloadOperation;
                        downloads.Add(download);
                        download.StateChanged += DownloadChanged;
                    } else args.Cancel = true;
                }
            } finally { deferral.Complete(); }
        }));
    }

    private void DownloadChanged(object sender, object args)
    {
        var download = (CoreWebView2DownloadOperation)sender;
        if (download.State == CoreWebView2DownloadState.InProgress) return;
        download.StateChanged -= DownloadChanged;
        downloads.Remove(download);
        if (download.State == CoreWebView2DownloadState.Interrupted) {
            closeAfterSave = false;
            Text = Product;
            InWindow(() => MessageBox.Show(this, "导出已中断，请检查保存位置后重试。", Product));
        } else if (closeAfterSave && downloads.Count == 0) {
            InWindow(Close);
        }
    }

    private void Fail(string message)
    {
        if (closing) return;
        MessageBox.Show(this, message, Product, MessageBoxButtons.OK, MessageBoxIcon.Warning);
        Close();
    }

    private async void Stop(object sender, FormClosingEventArgs args)
    {
        if (stopped) return;
        args.Cancel = true;
        if (closing) return;
        // A file can already have its final name and length while WebView2 is
        // still finalizing it. Disposing the controller then removes the file.
        if (downloads.Count != 0) {
            closeAfterSave = true;
            Text = "文件保存完成后将自动退出  ·  " + Product;
            return;
        }
        closing = true;
        menu.Enabled = browser.Visible = false;
        loading.Text = "正在关闭本机文献库…";
        loading.Visible = true;
        if (ready && lastSource != null) service.Remember(lastSource);
        browser.Dispose();
        await Task.Yield();
        await service.StopAsync();
        stopped = true;
        Close();
    }
}
