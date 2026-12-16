using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Text.RegularExpressions;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed partial class Workbench
{
    // A paper keeps the same WebView (including its draft and scroll position)
    // while it moves between the strip and a separate top-level window.
    private sealed class PaperPane
    {
        public readonly string Id;
        public readonly WebView2 Browser = new WebView2 { Dock = DockStyle.Fill };
        public string Title, Source;
        public Form Window;
        public bool Ready;
        public Action AfterLoad;

        public PaperPane(string id, string title)
        {
            Id = id;
            Title = title;
            Browser.AccessibleName = title;
        }
    }

    private readonly PaperPane home = new PaperPane(null, "我的文库");
    private readonly List<PaperPane> docked = new List<PaperPane>();
    private readonly Dictionary<string, PaperPane> readers = new Dictionary<string, PaperPane>();
    private readonly List<string> closed = new List<string>();
    private readonly Panel content = new Panel { Dock = DockStyle.Fill, AccessibleName = "文献工作区" };
    private readonly PaperTabStrip strip = new PaperTabStrip { Dock = DockStyle.Top, AccessibleName = "文献标签栏" };
    private PaperPane current;
    private CoreWebView2Environment environment;
    private static readonly Regex PaperRoute = new Regex(
        @"(?:#|&)paper=(PAPER-[a-f0-9]{24})(?:&|\z)");
    private static readonly Regex TabRequest = new Regex(
        @"\A/_desktop/(tab|window)/(PAPER-[a-f0-9]{24})(?:/([1-9][0-9]{0,2})/([1-9][0-9]{0,9}))?\z");

    private void InitTabs()
    {
        current = home;
        docked.Add(home);
        content.Controls.Add(home.Browser);
        strip.SelectRequested = i => SelectPane(docked[i]);
        strip.CloseRequested = i => ClosePane(docked[i]);
        strip.DetachRequested = i => ToggleWindow(docked[i]);
        strip.RefreshRequested = () => RefreshPane(current);
        UpdateStrip();
    }

    private void UpdateStrip()
    {
        strip.UpdateTabs(docked.Select(p => p.Title).ToArray(), docked.IndexOf(current));
    }

    private void SelectPane(PaperPane pane)
    {
        if (closing || pane.Browser.IsDisposed) return;
        if (pane.Window != null) {
            if (pane.Window.WindowState == FormWindowState.Minimized)
                pane.Window.WindowState = FormWindowState.Normal;
            pane.Window.Activate();
        } else {
            if (current != pane && current.Window == null) current.Browser.Hide();
            current = pane;
            pane.Browser.Show();
            pane.Browser.BringToFront();
            UpdateStrip();
            if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
            if (!ContainsFocus && Visible) Activate();
        }
        if (pane.Ready) {
            pane.Browser.Focus();
            Run(pane, "window.PaperDesktop?.activate()");
        }
    }

    private void Cycle(int delta)
    {
        int index = (docked.IndexOf(current) + docked.Count + delta) % docked.Count;
        SelectPane(docked[index]);
    }

    private void FocusLibrary()
    {
        SelectPane(home);
        Run(home, "window.PaperDesktop?.focus()");
    }

    private PaperPane OpenPaper(string id, bool separate, string source)
    {
        PaperPane pane;
        if (!readers.TryGetValue(id, out pane)) {
            pane = new PaperPane(id, "正在打开…");
            readers.Add(id, pane);
            docked.Add(pane);
            content.Controls.Add(pane.Browser);
            LoadReader(pane, source ?? service.Address.AbsoluteUri + "#paper=" + id);
        }
        if (separate && pane.Window == null) ToggleWindow(pane);
        else SelectPane(pane);
        return pane;
    }

    private async void LoadReader(PaperPane pane, string source)
    {
        try { await LoadPane(pane, source); }
        catch (Exception) {
            if (!closing && !pane.Browser.IsDisposed) ReaderFailed(pane);
        }
    }

    private void ReaderFailed(PaperPane pane)
    {
        if (closing || pane.Browser.IsDisposed) return;
        if (pane == home) {
            Fail("无法加载本机文献库。请关闭研迹后重试。");
            return;
        }
        MessageBox.Show(pane.Window ?? this, "无法打开这篇文献，请回到文库重试。", Product);
        ClosePane(pane);
    }

    private void ToggleWindow(PaperPane pane)
    {
        if (closing || pane == home || pane.Browser.IsDisposed) return;
        if (pane.Window != null) {
            pane.Window.Close(); // FormClosing docks the live view again.
            return;
        }
        var window = new PaperWindow {
            Text = pane.Title + "  ·  " + Product, Icon = Icon, Font = Font,
            AutoScaleDimensions = new SizeF(96F, 96F), AutoScaleMode = AutoScaleMode.Dpi,
            StartPosition = FormStartPosition.CenterScreen, MinimumSize = MinimumSize,
            Size = new Size(Math.Min(1120, Width), Math.Min(840, Height))
        };
        pane.Window = window;
        int index = docked.IndexOf(pane);
        docked.Remove(pane);
        if (current == pane) SelectPane(docked[Math.Min(index, docked.Count - 1)]);
        else UpdateStrip();
        window.Controls.Add(pane.Browser);
        window.InstallHeader(MakeMenu(window, () => pane), true);
        window.FormClosing += (s, e) => {
            if (closing || pane.Window == null) return;
            pane.Window = null;
            docked.Insert(Math.Min(index, docked.Count), pane);
            content.Controls.Add(pane.Browser);
            SelectPane(pane);
        };
        pane.Browser.Show();
        window.Show();
        SelectPane(pane);
    }

    private void ClosePane(PaperPane pane)
    {
        if (closing || pane == home || pane.Browser.IsDisposed) return;
        if (downloads.Count > 0) {
            MessageBox.Show(pane.Window ?? this, "文件保存中，请稍后再关闭标签页。", Product);
            return;
        }
        readers.Remove(pane.Id);
        if (pane.Ready && pane.Source != null && PaperRoute.IsMatch(pane.Source)) {
            if (closed.Count >= 20) closed.RemoveAt(0);
            closed.Add(pane.Source);
        }
        if (pane.Window != null) {
            var window = pane.Window;
            pane.Window = null;
            window.Close();
        } else {
            int index = docked.IndexOf(pane);
            docked.RemoveAt(index);
            if (current == pane) SelectPane(docked[Math.Min(index, docked.Count - 1)]);
            else UpdateStrip();
        }
        pane.Browser.Dispose();
    }

    private void Reopen()
    {
        if (closed.Count == 0) return;
        string source = closed[closed.Count - 1];
        closed.RemoveAt(closed.Count - 1);
        OpenPaper(PaperRoute.Match(source).Groups[1].Value, false, source);
    }

    // Only the two internal open actions may cross this boundary. No key,
    // path, arbitrary command or host object is exposed to a WebView.
    private async void HandleTabRequest(PaperPane sender, Match request)
    {
        if (closing || sender.Browser.IsDisposed) return;
        var fields = request.Groups;
        var pane = OpenPaper(fields[2].Value, fields[1].Value == "window", null);
        if (!fields[3].Success) return;
        string page = fields[3].Value;
        string quote = "\"\"";
        try {
            // ExecuteScriptAsync returns a JSON string literal, including its
            // quotes and escapes. Never interpolate raw document text.
            quote = await sender.Browser.CoreWebView2.ExecuteScriptAsync(
                "window.PaperDesktop?.takeQuote(" + fields[4].Value + ") || ''");
        } catch (InvalidOperationException) { } // Source closed; page still works.
        if (closing || pane.Browser.IsDisposed) return;
        Action reveal = () => Run(pane, "window.PaperDesktop?.reveal(" + page + "," + quote + ")");
        if (pane.Ready) reveal();
        else pane.AfterLoad = reveal;
    }
}
