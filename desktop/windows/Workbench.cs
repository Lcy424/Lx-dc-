using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;

internal sealed partial class Workbench : PaperWindow
{
    private const string Product = "研迹 Paper2Lab";
    private readonly LocalService service;
    private readonly Label loading = new Label();
    private readonly MenuStrip menu;
    private bool closing, stopped;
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
        InitTabs();
        loading.Dock = DockStyle.Fill;
        loading.Font = new Font(Font.FontFamily, 14F);
        loading.TextAlign = ContentAlignment.MiddleCenter;
        loading.Text = "研迹   Paper2Lab\r\n\r\n正在打开本机文献库…";
        menu = MakeMenu(this, () => current);
        menu.Enabled = strip.Enabled = false;
        Controls.Add(loading);
        Controls.Add(content);
        Controls.Add(strip);
        InstallHeader(menu, false);
        Shown += Start;
        FormClosing += Stop;
        service.Stopped += (s, e) => InWindow(() => {
            if (home.Ready && !closing) Fail("本机服务已停止。请重新打开研迹。");
        });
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
            environment = await CoreWebView2Environment.CreateAsync(null,
                Path.Combine(LocalService.Root, "WebView"));
            if (closing) return;
            string source = service.StartPage();
            var paper = PaperRoute.Match(source);
            if (paper.Success)
                home.AfterLoad = () => OpenPaper(paper.Groups[1].Value, false, source);
            await LoadPane(home, paper.Success || !source.Contains("#")
                ? service.Address.AbsoluteUri + "#view=library" : source);
        } catch (WebView2RuntimeNotFoundException) {
            Fail("未找到 Microsoft Edge WebView2。请运行研迹完整安装包后再试。");
        } catch (Exception error) {
            Fail("启动失败。请检查程序文件是否完整，以及本机文献库和浏览器缓存是否可写。\r\n" +
                LocalService.Root + "\r\n" + error.GetType().Name + "  0x" + error.HResult.ToString("X8"));
        }
    }

    private async Task LoadPane(PaperPane pane, string source)
    {
        var browser = pane.Browser;
        var options = environment.CreateCoreWebView2ControllerOptions();
        options.IsInPrivateModeEnabled = true;
        await browser.EnsureCoreWebView2Async(environment, options);
        if (closing || browser.IsDisposed) return;
        var core = browser.CoreWebView2;
        browser.KeyDown += (s, e) => Shortcut(pane, e);
        var settings = core.Settings;
        settings.AreBrowserAcceleratorKeysEnabled = false;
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
            if (service.Owns(e.Uri)) {
                string path = new Uri(e.Uri).AbsolutePath;
                if (!path.StartsWith("/_desktop/", StringComparison.Ordinal)) return;
                e.Cancel = true;
                var match = TabRequest.Match(path);
                if (match.Success && pane.Ready)
                    InWindow(() => HandleTabRequest(pane, match));
                return;
            }
            e.Cancel = true;
            if (e.IsUserInitiated) External(e.Uri);
        };
        core.FrameNavigationStarting += (s, e) => e.Cancel = !service.Owns(e.Uri);
        core.SourceChanged += (s, e) => {
            if (service.Owns(core.Source) && new Uri(core.Source).AbsolutePath == "/")
                pane.Source = core.Source;
        };
        core.DocumentTitleChanged += (s, e) => {
            if (closing || pane == home || browser.IsDisposed) return;
            string title = core.DocumentTitle.Trim();
            if (title == "" || title == Product) return;
            pane.Title = browser.AccessibleName = title;
            if (pane.Window != null) pane.Window.Text = title + "  ·  " + Product;
            else UpdateStrip();
        };
        core.NavigationCompleted += (s, e) => {
            if (pane.Ready || closing || browser.IsDisposed) return;
            if (!e.IsSuccess || e.HttpStatusCode != 200) {
                InWindow(() => ReaderFailed(pane));
                return;
            }
            pane.Ready = true;
            if (pane == home) {
                loading.Hide();
                menu.Enabled = strip.Enabled = true;
            }
            if (pane == current || pane.Window != null) browser.Focus();
            if (pane.AfterLoad != null) InWindow(pane.AfterLoad);
            pane.AfterLoad = null;
        };
        core.ProcessFailed += (s, e) => {
            if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited)
                InWindow(() => Fail("阅读窗口已停止。请重新打开研迹。"));
            else if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited)
                InWindow(() => ReaderFailed(pane));
        };
        core.DownloadStarting += (s, e) => SaveAs(pane, e);
        await core.AddScriptToExecuteOnDocumentCreatedAsync(
            "if (self === top && location.origin === '" + service.Address.GetLeftPart(UriPartial.Authority) +
            "' && location.pathname === '/') Object.defineProperty(window, '__paperPane', {value:'" +
            (pane == home ? "library" : "reader") + "'});");
        if (!closing && !browser.IsDisposed) core.Navigate(source);
    }

    private void External(string value)
    {
        Uri link;
        if (Uri.TryCreate(value, UriKind.Absolute, out link) && link.Scheme == Uri.UriSchemeHttps &&
            link.Host.Length > 0 && link.UserInfo.Length == 0) Open(link.AbsoluteUri);
    }

    private void SaveAs(PaperPane pane, CoreWebView2DownloadStartingEventArgs args)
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
                    if (dialog.ShowDialog(pane.Window ?? this) == DialogResult.OK) {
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
        menu.Enabled = strip.Enabled = content.Visible = false;
        loading.Text = "正在关闭本机文献库…";
        loading.Visible = true;
        if (current.Ready && current.Source != null) service.Remember(current.Source);
        foreach (var pane in readers.Values) {
            if (pane.Window != null) pane.Window.Close();
            pane.Browser.Dispose();
        }
        home.Browser.Dispose();
        await Task.Yield();
        await service.StopAsync();
        stopped = true;
        Close();
    }
}
