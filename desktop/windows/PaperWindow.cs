using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Windows.Forms;

// Keep the resizable Win32 frame, system menu and taskbar title. Only the top
// non-client area is replaced, so both kinds of reader use the same header.
internal class PaperWindow : Form
{
    private const int WM_WINDOWPOSCHANGED = 0x47;
    private const int WM_NCCALCSIZE = 0x83, WM_NCHITTEST = 0x84;
    private const int WM_NCMOUSEMOVE = 0xa0, WM_NCMOUSELEAVE = 0x2a2;
    private const int HTCLIENT = 1, HTCAPTION = 2, HTSYSMENU = 3, HTMAXBUTTON = 9;
    private const int HTTOP = 12, HTTOPLEFT = 13, HTTOPRIGHT = 14;
    private const int WM_SYSCOMMAND = 0x112, SC_MINIMIZE = 0xf020;
    private const int SC_MAXIMIZE = 0xf030, SC_RESTORE = 0xf120;
    private static readonly Color Ink = Color.FromArgb(23, 49, 65);
    private static readonly Color Hover = Color.FromArgb(217, 229, 236);

    [DllImport("user32.dll")]
    private static extern bool IsZoomed(IntPtr handle);

    [DllImport("user32.dll")]
    private static extern bool PostMessage(IntPtr handle, int msg, IntPtr wParam, IntPtr lParam);

    private sealed class Header : Panel
    {
        public Header()
        {
            Dock = DockStyle.Top;
            DoubleBuffered = true;
            ResizeRedraw = true;
            AccessibleName = "研迹窗口栏";
            BackColor = Color.FromArgb(237, 242, 245);
        }
    }

    private readonly Header header = new Header();
    private readonly Button minimize = new Button(), maximize = new Button(), close = new Button();
    private readonly Font symbols = new Font("Segoe MDL2 Assets", 7.5F);
    private MenuStrip commands;
    private bool showTitle, applyingWindowPosition;
    private const int LeaveNonClient = 0x00000002 | 0x00000010; // TME_LEAVE | TME_NONCLIENT

    [StructLayout(LayoutKind.Sequential)]
    private struct MouseTracking
    {
        public int Size, Flags;
        public IntPtr Window;
        public int HoverTime;
    }

    [DllImport("user32.dll")]
    private static extern bool TrackMouseEvent(ref MouseTracking tracking);

    public void InstallHeader(MenuStrip menu, bool displayPaper)
    {
        commands = menu;
        showTitle = displayPaper;
        menu.Dock = DockStyle.None;
        menu.AutoSize = false;
        menu.BackColor = header.BackColor;
        menu.ForeColor = Ink;
        menu.CanOverflow = false;
        header.Controls.Add(menu);
        AddButton(minimize, "最小化", "\uE921", () => SystemCommand(SC_MINIMIZE));
        AddButton(maximize, "最大化", "\uE922", () =>
            SystemCommand(IsZoomed(Handle) ? SC_RESTORE : SC_MAXIMIZE));
        AddButton(close, "关闭", "\uE8BB", Close);
        close.FlatAppearance.MouseOverBackColor = Color.FromArgb(196, 43, 28);
        close.FlatAppearance.MouseDownBackColor = Color.FromArgb(160, 31, 20);
        close.MouseEnter += (s, e) => close.ForeColor = Color.White;
        close.MouseLeave += (s, e) => close.ForeColor = Ink;
        header.Paint += PaintHeader;
        header.Resize += (s, e) => LayoutHeader();
        TextChanged += (s, e) => header.Invalidate();
        Controls.Add(header);
        LayoutHeader();
    }

    private void AddButton(Button button, string name, string glyph, Action action)
    {
        button.AccessibleName = name;
        button.Text = glyph;
        button.Font = symbols;
        button.FlatStyle = FlatStyle.Flat;
        button.FlatAppearance.BorderSize = 0;
        button.FlatAppearance.MouseOverBackColor = Hover;
        button.ForeColor = Ink;
        button.TabStop = false;
        button.Click += (s, e) => action();
        header.Controls.Add(button);
    }

    private void SystemCommand(int command)
    {
        PostMessage(Handle, WM_SYSCOMMAND, (IntPtr)command, IntPtr.Zero);
    }

    private int Px(int value) { return (value * DeviceDpi + 48) / 96; }

    private void LayoutHeader()
    {
        if (commands == null || IsDisposed || Disposing) return;
        int height = Math.Max(Px(34), Font.Height + Px(12));
        int width = Px(46);
        header.Height = height;
        close.SetBounds(header.Width - width, 0, width, height);
        maximize.SetBounds(close.Left - width, 0, width, height);
        minimize.SetBounds(maximize.Left - width, 0, width, height);
        int itemWidth = Math.Max(Px(46), TextRenderer.MeasureText("文件", commands.Font).Width + Px(12));
        commands.SuspendLayout();
        commands.Padding = new Padding(0, Px(4), 0, Px(4));
        foreach (ToolStripItem item in commands.Items) {
            item.AutoSize = false;
            item.Margin = Padding.Empty;
            item.Size = new Size(itemWidth, height - commands.Padding.Vertical);
        }
        commands.SetBounds(Px(47), 0, itemWidth * commands.Items.Count + Px(2), height);
        commands.ResumeLayout();
        bool zoomed = WindowState == FormWindowState.Maximized;
        maximize.AccessibleName = zoomed ? "还原" : "最大化";
        maximize.Text = zoomed ? "\uE923" : "\uE922";
    }

    private void PaintHeader(object sender, PaintEventArgs e)
    {
        var g = e.Graphics;
        int mid = header.Height / 2;
        if (Icon != null) g.DrawIcon(Icon, new Rectangle(Px(12), mid - Px(10), Px(20), Px(20)));
        using (var pen = new Pen(Color.FromArgb(198, 213, 222)))
            g.DrawLine(pen, Px(43), mid - Px(8), Px(43), mid + Px(8));
        if (!showTitle) return;
        var title = Rectangle.FromLTRB(commands.Right + Px(20), 0, minimize.Left - Px(16), header.Height);
        if (title.Width > Px(32))
            TextRenderer.DrawText(g, Text, Font, title, Color.FromArgb(68, 91, 105),
                TextFormatFlags.SingleLine | TextFormatFlags.EndEllipsis |
                TextFormatFlags.NoPrefix | TextFormatFlags.VerticalCenter | TextFormatFlags.HorizontalCenter);
    }

    protected override void OnDpiChanged(DpiChangedEventArgs e)
    {
        base.OnDpiChanged(e);
        LayoutHeader();
    }

    protected override void OnResize(EventArgs e)
    {
        base.OnResize(e);
        LayoutHeader();
    }

    private int HitHeader(Point p)
    {
        if (!IsZoomed(Handle) && p.Y < Px(4)) {
            if (p.X < Px(9)) return HTTOPLEFT;
            if (p.X >= ClientSize.Width - Px(9)) return HTTOPRIGHT;
            return HTTOP;
        }
        if (p.X < Px(42)) return HTSYSMENU;
        if (maximize.Bounds.Contains(p)) return HTMAXBUTTON;
        if (commands.Bounds.Contains(p) || minimize.Bounds.Contains(p) || close.Bounds.Contains(p))
            return HTCLIENT;
        return HTCAPTION;
    }

    protected override void SetBoundsCore(int x, int y, int width, int height, BoundsSpecified specified)
    {
        // On restore .NET Framework converts the saved client height back to
        // a window height with AdjustWindowRectEx, including the removed
        // caption. Windows has already restored the correct outer rectangle.
        if (applyingWindowPosition && WindowState == FormWindowState.Normal && width == Width &&
            (specified & BoundsSpecified.Height) != 0 &&
            height == base.SizeFromClientSize(ClientSize).Height)
            height = Height;
        base.SetBoundsCore(x, y, width, height, specified);
    }

    protected override void WndProc(ref Message m)
    {
        // WindowState is already Normal when the OS reports the restored size.
        // Restrict the correction to the synchronous WinForms resize, never
        // to application requests such as initial size or manual positioning.
        if (m.Msg == WM_WINDOWPOSCHANGED && !applyingWindowPosition) {
            applyingWindowPosition = true;
            try { base.WndProc(ref m); }
            finally { applyingWindowPosition = false; }
            return;
        }
        if (m.Msg == WM_NCCALCSIZE) {
            // Both NCCALCSIZE_PARAMS and RECT begin with the proposed window
            // rectangle. Retain Windows' side/bottom sizes and the maximized
            // border that sits outside the monitor's work area.
            int left = Marshal.ReadInt32(m.LParam);
            int top = Marshal.ReadInt32(m.LParam, sizeof(int));
            base.WndProc(ref m);
            int inset = IsZoomed(m.HWnd) ? Marshal.ReadInt32(m.LParam) - left : 0;
            Marshal.WriteInt32(m.LParam, sizeof(int), top + inset);
            m.Result = IntPtr.Zero;
            return;
        }
        if (commands != null && !Disposing && !IsDisposed) {
            if (m.Msg == WM_NCHITTEST) {
                int xy = unchecked((int)m.LParam.ToInt64());
                Point point = PointToClient(new Point((short)xy, (short)(xy >> 16)));
                if (header.Bounds.Contains(point)) {
                    m.Result = (IntPtr)HitHeader(point);
                    return;
                }
            }
            // HTMAXBUTTON keeps the Windows 11 snap picker and the system's
            // click tracking. Mirror the non-client hover in our own button.
            if (m.Msg == WM_NCMOUSEMOVE || m.Msg == WM_NCMOUSELEAVE) {
                bool over = m.Msg == WM_NCMOUSEMOVE && m.WParam == (IntPtr)HTMAXBUTTON;
                if (over && maximize.BackColor != Hover) {
                    var tracking = new MouseTracking {
                        Size = Marshal.SizeOf(typeof(MouseTracking)),
                        Flags = LeaveNonClient, Window = m.HWnd
                    };
                    TrackMouseEvent(ref tracking);
                }
                maximize.BackColor = over ? Hover : header.BackColor;
            }
        }
        base.WndProc(ref m);
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing) symbols.Dispose();
        base.Dispose(disposing);
    }
}
