using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;

// Keep native ToolStrip focus, keyboard navigation, shortcuts and accessibility.
internal sealed class PaperMenuItem : ToolStripMenuItem
{
    internal readonly string Symbol;

    internal PaperMenuItem(string text, string symbol) : base(text)
    {
        Symbol = symbol;
    }

    public override Size GetPreferredSize(Size constraint)
    {
        Size size = base.GetPreferredSize(constraint);
        if (SystemInformation.HighContrast || Owner == null) return size;
        int dpi = Owner.DeviceDpi;
        size.Width = Math.Max(184 * dpi / 96, size.Width + 16 * dpi / 96);
        size.Height = Math.Max(32 * dpi / 96, Font.Height + 12 * dpi / 96);
        return size;
    }
}

internal sealed class PaperMenuRenderer : ToolStripProfessionalRenderer
{
    private static readonly Color Ink = Color.FromArgb(27, 49, 64);
    private static readonly Color Teal = Color.FromArgb(16, 83, 105);
    private static readonly Color Muted = Color.FromArgb(83, 104, 117);
    private static readonly Color Disabled = Color.FromArgb(142, 155, 163);
    private static readonly Color Border = Color.FromArgb(206, 218, 225);
    private static readonly Color Selected = Color.FromArgb(227, 241, 245);

    public static void Apply(ToolStrip strip)
    {
        if (SystemInformation.HighContrast) {
            strip.RenderMode = ToolStripRenderMode.System;
            return;
        }
        var renderer = new PaperMenuRenderer { RoundedEdges = false };
        strip.Renderer = renderer;
        if (strip is MenuStrip) {
            foreach (ToolStripMenuItem item in strip.Items) item.DropDown.Renderer = renderer;
        }
    }

    protected override void OnRenderToolStripBackground(ToolStripRenderEventArgs e)
    {
        using (var brush = new SolidBrush(e.ToolStrip is ToolStripDropDown ? Color.White : e.ToolStrip.BackColor))
            e.Graphics.FillRectangle(brush, e.AffectedBounds);
    }

    protected override void OnRenderToolStripBorder(ToolStripRenderEventArgs e)
    {
        if (!(e.ToolStrip is ToolStripDropDown)) return;
        using (var pen = new Pen(Border))
            e.Graphics.DrawRectangle(pen, 0, 0, e.ToolStrip.Width - 1, e.ToolStrip.Height - 1);
    }

    // The icon and the command share one surface, including the selected row.
    protected override void OnRenderImageMargin(ToolStripRenderEventArgs e) { }
    protected override void OnRenderItemCheck(ToolStripItemImageRenderEventArgs e) { }

    protected override void OnRenderSeparator(ToolStripSeparatorRenderEventArgs e)
    {
        int inset = 12 * e.ToolStrip.DeviceDpi / 96;
        int y = e.Item.Height / 2;
        using (var pen = new Pen(Color.FromArgb(222, 231, 236)))
            e.Graphics.DrawLine(pen, inset, y, e.Item.Width - inset, y);
    }

    protected override void OnRenderMenuItemBackground(ToolStripItemRenderEventArgs e)
    {
        var item = e.Item;
        int dpi = e.ToolStrip.DeviceDpi;
        var command = item as PaperMenuItem;
        if (item.Enabled && (item.Selected || item.Pressed)) {
            int dx = (command == null ? 2 : 4) * dpi / 96;
            int dy = Math.Max(1, dpi / 96);
            int d = 8 * dpi / 96;
            int right = item.Width - dx, bottom = item.Height - dy;
            using (var path = new GraphicsPath())
            using (var brush = new SolidBrush(item.Pressed ? Color.FromArgb(211, 230, 237) : Selected)) {
                path.AddArc(dx, dy, d, d, 180, 90);
                path.AddArc(right - d, dy, d, d, 270, 90);
                path.AddArc(right - d, bottom - d, d, d, 0, 90);
                path.AddArc(dx, bottom - d, d, d, 90, 90);
                path.CloseFigure();
                var mode = e.Graphics.SmoothingMode;
                e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
                e.Graphics.FillPath(brush, path);
                e.Graphics.SmoothingMode = mode;
            }
        }
        if (command == null) return;
        var box = new Rectangle(5 * dpi / 96, 0, 25 * dpi / 96, item.Height);
        using (var font = new Font("Segoe MDL2 Assets", 14 * dpi / 96f, GraphicsUnit.Pixel))
            TextRenderer.DrawText(e.Graphics, command.Checked ? "\uE73E" : command.Symbol, font, box,
                !item.Enabled ? Disabled : command.Checked || item.Selected ? Teal : Muted,
                TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter |
                TextFormatFlags.SingleLine | TextFormatFlags.NoPadding);
    }

    protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e)
    {
        var command = e.Item as PaperMenuItem;
        bool shortcut = command != null && !String.IsNullOrEmpty(command.ShortcutKeyDisplayString)
            && e.Text == command.ShortcutKeyDisplayString;
        e.TextColor = !e.Item.Enabled ? Disabled : shortcut ? Muted :
            e.Item.Selected || e.Item.Pressed || (command != null && command.Checked) ? Teal : Ink;
        if (command != null) {
            int dpi = e.ToolStrip.DeviceDpi;
            int left = 36 * dpi / 96;
            int right = e.Item.Width - 16 * dpi / 96;
            if (!shortcut && !String.IsNullOrEmpty(command.ShortcutKeyDisplayString))
                right -= TextRenderer.MeasureText(command.ShortcutKeyDisplayString, e.TextFont).Width + 12 * dpi / 96;
            e.TextRectangle = new Rectangle(left, 0, Math.Max(0, right - left), e.Item.Height);
            e.TextFormat = TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine |
                TextFormatFlags.NoPadding | TextFormatFlags.EndEllipsis | TextFormatFlags.HidePrefix |
                (shortcut ? TextFormatFlags.Right : TextFormatFlags.Left);
        }
        base.OnRenderItemText(e);
    }
}
