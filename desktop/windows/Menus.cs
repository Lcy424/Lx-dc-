using System;
using System.Windows.Forms;

internal sealed partial class Workbench
{
    private static ToolStripMenuItem AddItem(ToolStripMenuItem parent, string symbol, string title,
                                             string shortcut, Action action)
    {
        var item = new PaperMenuItem(title, symbol) {
            ShortcutKeyDisplayString = shortcut
        };
        item.Click += (s, e) => action();
        parent.DropDownItems.Add(item);
        return item;
    }

    private MenuStrip MakeMenu(Form owner, Func<PaperPane> active)
    {
        bool floating = owner != this;
        var bar = new MenuStrip {
            AccessibleName = "应用菜单",
            GripStyle = ToolStripGripStyle.Hidden,
            Font = owner.Font
        };
        var file = new ToolStripMenuItem("文件");
        var edit = new ToolStripMenuItem("编辑");
        var view = new ToolStripMenuItem("查看");
        var tools = new ToolStripMenuItem("工具");
        var help = new ToolStripMenuItem("帮助");
        bar.Items.AddRange(new ToolStripItem[] {file, edit, view, tools, help});
        AddItem(file, "\uE8B5", "导入 PDF…", "Ctrl+O", () => ClickButton(active(), "btn-open-pdf-upload"));
        AddItem(file, "\uE721", "联网检索…", "", () => ClickButton(active(), "btn-online-search"));
        file.DropDownItems.Add(new ToolStripSeparator());
        var detach = AddItem(file, floating ? "\uE73F" : "\uE78B", floating ? "移回主窗口" : "移至新窗口", "Ctrl+Shift+N",
            () => ToggleWindow(active()));
        var close = AddItem(file, "\uE8BB", "关闭标签页", "Ctrl+W", () => ClosePane(active()));
        var reopen = AddItem(file, "\uE81C", "重新打开关闭的标签页", "Ctrl+Shift+T", Reopen);
        file.DropDownOpening += delegate {
            close.Enabled = detach.Enabled = active() != home;
            reopen.Enabled = closed.Count > 0;
        };
        file.DropDownItems.Add(new ToolStripSeparator());
        AddItem(file, "\uE838", "打开数据目录", "Ctrl+Shift+D", () => Open(LocalService.Data));
        AddItem(file, "\uE7E8", "退出研迹", floating ? "" : "Alt+F4", Close);
        AddItem(edit, "\uE7A7", "撤销", "Ctrl+Z", () => Edit(active(), "^z"));
        AddItem(edit, "\uE7A6", "重做", "Ctrl+Y", () => Edit(active(), "^y"));
        edit.DropDownItems.Add(new ToolStripSeparator());
        AddItem(edit, "\uE8C6", "剪切", "Ctrl+X", () => Edit(active(), "^x"));
        AddItem(edit, "\uE8C8", "复制", "Ctrl+C", () => Edit(active(), "^c"));
        AddItem(edit, "\uE77F", "粘贴", "Ctrl+V", () => Edit(active(), "^v"));
        AddItem(edit, "\uE8B3", "全选", "Ctrl+A", () => Edit(active(), "^a"));
        AddItem(view, "\uE8F1", "我的文库", "Ctrl+L", FocusLibrary);
        AddItem(view, "\uE761", "下一个标签页", "Ctrl+Tab", () => Cycle(1));
        AddItem(view, "\uE760", "上一个标签页", "Ctrl+Shift+Tab", () => Cycle(-1));
        view.DropDownItems.Add(new ToolStripSeparator());
        AddItem(view, "\uE8A3", "放大", "Ctrl++", () => Zoom(active(), 1));
        AddItem(view, "\uE71F", "缩小", "Ctrl+-", () => Zoom(active(), -1));
        AddItem(view, "\uE9A6", "实际大小", "Ctrl+0", () => Zoom(active(), 0));
        AddItem(view, "\uE72C", "刷新", "F5", () => RefreshPane(active()));
        AddItem(tools, "\uE716", "课题组文献库…", "", () => ClickButton(active(), "btn-group-library"));
        AddItem(tools, "\uE713", "AI 配置…", "", () => ClickButton(active(), "btn-ai-settings"));
        AddItem(help, "\uE897", "使用说明", "F1", () => ShowText("使用说明.txt"));
        AddItem(help, "\uE7B8", "第三方组件", "", () => ShowText("第三方组件.txt"));
        AddItem(help, "\uE946", "关于研迹", "", () =>
            MessageBox.Show(owner, Product + "   " + Application.ProductVersion +
                "\r\n文献阅读、实验核验与课题交接\r\n\r\n文献库保存在本机\r\n" +
                LocalService.Data, "关于研迹", MessageBoxButtons.OK, MessageBoxIcon.Information));
        PaperMenuRenderer.Apply(bar);
        owner.MainMenuStrip = bar;
        return bar;
    }

    private void Shortcut(PaperPane pane, KeyEventArgs e)
    {
        Action action;
        switch (e.KeyData) {
            case Keys.Control | Keys.O: action = () => ClickButton(pane, "btn-open-pdf-upload"); break;
            case Keys.Control | Keys.L: action = FocusLibrary; break;
            case Keys.Control | Keys.Tab: action = () => Cycle(1); break;
            case Keys.Control | Keys.Shift | Keys.Tab: action = () => Cycle(-1); break;
            case Keys.Control | Keys.W: action = () => ClosePane(pane); break;
            case Keys.Control | Keys.Shift | Keys.T: action = Reopen; break;
            case Keys.Control | Keys.Shift | Keys.N: action = () => ToggleWindow(pane); break;
            case Keys.Control | Keys.Shift | Keys.D: action = () => Open(LocalService.Data); break;
            case Keys.Control | Keys.Add:
            case Keys.Control | Keys.Shift | Keys.Oemplus:
            case Keys.Control | Keys.Oemplus: action = () => Zoom(pane, 1); break;
            case Keys.Control | Keys.Subtract:
            case Keys.Control | Keys.OemMinus: action = () => Zoom(pane, -1); break;
            case Keys.Control | Keys.D0:
            case Keys.Control | Keys.NumPad0: action = () => Zoom(pane, 0); break;
            case Keys.Control | Keys.R:
            case Keys.F5: action = () => RefreshPane(pane); break;
            case Keys.F1: action = () => ShowText("使用说明.txt"); break;
            default: return;
        }
        e.Handled = e.SuppressKeyPress = true;
        // WebView accelerator callbacks are synchronous. Return before moving
        // or disposing a controller or opening a modal system picker.
        InWindow(() => { if (!closing && !pane.Browser.IsDisposed) action(); });
    }

    private static void Zoom(PaperPane pane, int direction)
    {
        var browser = pane.Browser;
        if (pane.Ready && !browser.IsDisposed)
            browser.ZoomFactor = direction == 0 ? 1 :
                Math.Max(0.5, Math.Min(3, browser.ZoomFactor * Math.Pow(1.1, direction)));
    }

    private void Edit(PaperPane pane, string keys)
    {
        // Use WebView's normal selection and clipboard permissions after the
        // menu releases focus. Do not read clipboard or field data in the host.
        InWindow(() => {
            var browser = pane.Browser;
            if (closing || !pane.Ready || browser.IsDisposed || !browser.Visible ||
                Form.ActiveForm != (pane.Window ?? this)) return;
            browser.Focus();
            if (browser.ContainsFocus) SendKeys.Send(keys);
        });
    }

    private static void RefreshPane(PaperPane pane) { ClickButton(pane, "btn-refresh-all"); }

    private static void ClickButton(PaperPane pane, string id)
    {
        Run(pane, "document.getElementById('" + id + "')?.click()");
    }

    private static async void Run(PaperPane pane, string code)
    {
        if (pane.Browser.IsDisposed || !pane.Ready) return;
        try { await pane.Browser.CoreWebView2.ExecuteScriptAsync(code); }
        catch (InvalidOperationException) { } // View closed during dispatch.
    }
}
