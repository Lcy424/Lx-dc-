using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;

internal sealed class PaperTabStrip : UserControl
{
    private const int LogicalHeight = 36;
    private const string DefaultLibraryTitle = "我的文库";
    private const string UntitledPaperTitle = "未命名文献";

    // Paper2Lab archival teal-ink palette
    private static readonly Color StripBackground = Color.FromArgb(237, 242, 245);
    private static readonly Color BorderTopColor = Color.FromArgb(223, 230, 235);
    private static readonly Color BorderBottomColor = Color.FromArgb(204, 215, 223);
    private static readonly Color DividerColor = Color.FromArgb(204, 215, 223);

    private static readonly Color TabActiveFill = Color.White;
    private static readonly Color TabActiveBorder = Color.FromArgb(182, 204, 216);
    private static readonly Color TabHoverFill = Color.FromArgb(247, 250, 252);
    private static readonly Color TabHoverBorder = Color.FromArgb(208, 220, 228);
    private static readonly Color TabPressFill = Color.FromArgb(230, 240, 244);

    private static readonly Color AccentPrimary = Color.FromArgb(20, 83, 105);
    private static readonly Color InkPrimary = Color.FromArgb(25, 47, 64);
    private static readonly Color InkSecondary = Color.FromArgb(67, 88, 104);
    private static readonly Color InkMuted = Color.FromArgb(96, 113, 128);
    private static readonly Color InkDisabled = Color.FromArgb(164, 178, 188);

    private static readonly Color PdfStrokeColor = Color.FromArgb(184, 51, 64);
    private static readonly Color PdfFillColor = Color.FromArgb(255, 250, 250);
    private static readonly Color PdfLineColor = Color.FromArgb(214, 126, 134);

    private static readonly Color CloseHoverFill = Color.FromArgb(248, 228, 231);
    private static readonly Color ClosePressFill = Color.FromArgb(238, 206, 212);
    private static readonly Color CloseHoverStroke = Color.FromArgb(155, 44, 56);

    private static readonly Color ToolHoverFill = Color.FromArgb(223, 233, 239);
    private static readonly Color ToolPressFill = Color.FromArgb(206, 222, 231);

    private enum HitPart
    {
        None,
        Tab,
        TabClose,
        ScrollLeft,
        ScrollRight,
        Dropdown,
        Refresh
    }

    private struct HitResult
    {
        public HitPart Part;
        public int Index;

        public HitResult(HitPart part, int index)
        {
            Part = part;
            Index = index;
        }
    }

    private struct TabLayout
    {
        public Rectangle Bounds;
        public Rectangle IconBounds;
        public Rectangle TextBounds;
        public Rectangle CloseBounds;
    }

    private string[] titles = new string[] { DefaultLibraryTitle };
    private int selectedIndex;
    private int scrollOffset;
    private int maxScroll;
    private int totalPapersWidth;
    private bool showScrollButtons;

    private TabLayout[] layouts = new TabLayout[0];
    private Rectangle paperViewport;
    private Rectangle scrollLeftRect;
    private Rectangle scrollRightRect;
    private Rectangle dropdownRect;
    private Rectangle refreshRect;
    private int libraryDividerX;
    private int rightDividerX;

    private HitResult hoverHit = new HitResult(HitPart.None, -1);
    private HitResult pressHit = new HitResult(HitPart.None, -1);
    private bool isMouseDown;
    private string currentTooltipText;

    private readonly ToolTip toolTip;
    private readonly ContextMenuStrip tabMenu;
    private readonly ToolStripMenuItem menuDetach;
    private readonly ToolStripMenuItem menuClose;
    private readonly ContextMenuStrip allTabsMenu;
    private int contextMenuIndex = -1;
    private Font ownedDefaultFont;
    private Font activeFont;

    public Action<int> SelectRequested { get; set; }
    public Action<int> CloseRequested { get; set; }
    public Action<int> DetachRequested { get; set; }
    public Action RefreshRequested { get; set; }

    public PaperTabStrip()
    {
        SetStyle(
            ControlStyles.AllPaintingInWmPaint |
            ControlStyles.OptimizedDoubleBuffer |
            ControlStyles.UserPaint |
            ControlStyles.ResizeRedraw,
            true);
        SetStyle(ControlStyles.Selectable, false);

        AutoScaleMode = AutoScaleMode.None;
        BackColor = StripBackground;
        ForeColor = InkPrimary;
        Dock = DockStyle.Top;
        ownedDefaultFont = new Font("Microsoft YaHei UI", 9F, FontStyle.Regular);
        Font = ownedDefaultFont;
        RebuildActiveFont();

        toolTip = new ToolTip();
        toolTip.ShowAlways = true;
        toolTip.InitialDelay = 420;
        toolTip.ReshowDelay = 120;
        toolTip.AutoPopDelay = 6000;

        tabMenu = new ContextMenuStrip();
        tabMenu.ShowImageMargin = true;
        tabMenu.Font = Font;
        menuDetach = new PaperMenuItem("移至新窗口", "\uE78B");
        menuDetach.Click += OnMenuDetachClick;
        menuClose = new PaperMenuItem("关闭", "\uE8BB");
        menuClose.Click += OnMenuCloseClick;
        tabMenu.Items.Add(menuDetach);
        tabMenu.Items.Add(menuClose);
        PaperMenuRenderer.Apply(tabMenu);

        allTabsMenu = new ContextMenuStrip();
        allTabsMenu.ShowImageMargin = true;
        allTabsMenu.Font = Font;
        PaperMenuRenderer.Apply(allTabsMenu);

        Height = S(LogicalHeight);
        RecalculateLayout();
    }

    protected override Size DefaultSize
    {
        get { return new Size(640, LogicalHeight); }
    }

    public void UpdateTabs(string[] nextTitles, int selected)
    {
        int count = (nextTitles != null && nextTitles.Length > 0) ? nextTitles.Length : 1;
        string[] normalized = new string[count];
        if (nextTitles != null && nextTitles.Length > 0)
        {
            normalized[0] = string.IsNullOrWhiteSpace(nextTitles[0])
                ? DefaultLibraryTitle
                : nextTitles[0].Trim();
            for (int i = 1; i < count; i++)
            {
                string item = nextTitles[i];
                normalized[i] = string.IsNullOrWhiteSpace(item)
                    ? UntitledPaperTitle
                    : item.Trim();
            }
        }
        else
        {
            normalized[0] = DefaultLibraryTitle;
        }

        if (selected < 0 || selected >= count)
        {
            selected = 0;
        }

        titles = normalized;
        selectedIndex = selected;
        contextMenuIndex = -1;
        pressHit = new HitResult(HitPart.None, -1);
        isMouseDown = false;

        RecalculateLayout();
        EnsureSelectedVisible();
        RecalculateLayout();

        if (IsHandleCreated && !IsDisposed)
        {
            Point clientPt = PointToClient(Control.MousePosition);
            if (ClientRectangle.Contains(clientPt))
            {
                hoverHit = HitTest(clientPt);
                UpdateTooltipForHit(hoverHit);
            }
            else
            {
                hoverHit = new HitResult(HitPart.None, -1);
                SetTooltipText(null);
            }
        }

        Invalidate();
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            ClearAllTabsMenuItems();
            if (activeFont != null)
            {
                activeFont.Dispose();
                activeFont = null;
            }
            if (ownedDefaultFont != null)
            {
                if (ReferenceEquals(Font, ownedDefaultFont))
                {
                    base.Font = null;
                }
                ownedDefaultFont.Dispose();
                ownedDefaultFont = null;
            }
            toolTip.Dispose();
            tabMenu.Dispose();
            allTabsMenu.Dispose();
        }
        base.Dispose(disposing);
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        SyncHeightToDpi();
        RecalculateLayout();
    }

    protected override void OnDpiChangedAfterParent(EventArgs e)
    {
        base.OnDpiChangedAfterParent(e);
        SyncHeightToDpi();
        RecalculateLayout();
        EnsureSelectedVisible();
        RecalculateLayout();
        Invalidate();
    }

    protected override void ScaleControl(SizeF factor, BoundsSpecified specified)
    {
        // Prevent WinForms from double-scaling; height tracks DeviceDpi directly.
        base.ScaleControl(new SizeF(1F, 1F), specified);
        SyncHeightToDpi();
    }

    protected override void OnFontChanged(EventArgs e)
    {
        base.OnFontChanged(e);
        RebuildActiveFont();
        if (tabMenu != null) tabMenu.Font = Font;
        if (allTabsMenu != null) allTabsMenu.Font = Font;
        RecalculateLayout();
        Invalidate();
    }

    protected override void OnResize(EventArgs e)
    {
        base.OnResize(e);
        RecalculateLayout();
        EnsureSelectedVisible();
        RecalculateLayout();
        Invalidate();
    }

    private void SyncHeightToDpi()
    {
        int target = S(LogicalHeight);
        if (Height != target)
        {
            Height = target;
        }
    }

    private void RebuildActiveFont()
    {
        if (activeFont != null)
        {
            activeFont.Dispose();
            activeFont = null;
        }
        if (Font != null)
        {
            activeFont = new Font(Font, FontStyle.Bold);
        }
    }

    private float GetScale()
    {
        int dpi = DeviceDpi;
        return dpi > 0 ? dpi / 96F : 1F;
    }

    private int S(int logicalPx)
    {
        return (int)Math.Round(logicalPx * GetScale());
    }

    private float Sf(float logicalPx)
    {
        return logicalPx * GetScale();
    }

    private void RecalculateLayout()
    {
        int w = ClientSize.Width;
        int h = ClientSize.Height;
        int count = titles.Length;
        if (layouts.Length != count)
        {
            layouts = new TabLayout[count];
        }

        if (w <= 0 || h <= 0)
        {
            paperViewport = Rectangle.Empty;
            return;
        }

        int padLeft = S(6);
        int padRight = S(4);
        int tabTop = S(4);
        int tabBottom = S(4);
        int tabHeight = Math.Max(S(20), h - tabTop - tabBottom);

        int toolBtnH = Math.Max(S(20), h - S(10));
        int toolBtnTop = (h - toolBtnH) / 2;
        int refreshW = S(28);
        int dropdownW = S(26);
        int scrollBtnW = S(18);
        int toolGap = S(2);

        // Pinned right controls: [scrollLeft][scrollRight] [dropdown] | [refresh]
        refreshRect = new Rectangle(w - padRight - refreshW, toolBtnTop, refreshW, toolBtnH);
        rightDividerX = refreshRect.Left - S(3);
        dropdownRect = new Rectangle(rightDividerX - S(3) - dropdownW, toolBtnTop, dropdownW, toolBtnH);

        // Pinned left library tab (index 0)
        Font libFont = activeFont ?? Font;
        Size libTextSize = TextRenderer.MeasureText(
            titles[0],
            libFont,
            new Size(int.MaxValue, tabHeight),
            TextFormatFlags.SingleLine | TextFormatFlags.NoPrefix | TextFormatFlags.NoPadding);
        int libIconW = S(15);
        int libIconH = S(14);
        int libPadL = S(10);
        int libIconGap = S(6);
        int libPadR = S(11);
        int libWidth = Math.Max(S(86), libPadL + libIconW + libIconGap + libTextSize.Width + libPadR);
        int maxLibWidth = Math.Max(S(64), dropdownRect.Left - padLeft - S(16));
        if (libWidth > maxLibWidth)
        {
            libWidth = maxLibWidth;
        }

        Rectangle libBounds = new Rectangle(padLeft, tabTop, libWidth, tabHeight);
        Rectangle libIconBounds = new Rectangle(
            libBounds.Left + libPadL,
            libBounds.Top + (libBounds.Height - libIconH) / 2,
            libIconW,
            libIconH);
        int libTextLeft = libIconBounds.Right + libIconGap;
        Rectangle libTextBounds = new Rectangle(
            libTextLeft,
            libBounds.Top,
            Math.Max(0, libBounds.Right - libPadR - libTextLeft),
            libBounds.Height);

        layouts[0] = new TabLayout
        {
            Bounds = libBounds,
            IconBounds = libIconBounds,
            TextBounds = libTextBounds,
            CloseBounds = Rectangle.Empty
        };

        libraryDividerX = libBounds.Right + S(6);
        int paperStartX = libraryDividerX + S(6);
        int baseRightLimit = dropdownRect.Left - S(4);
        int baseViewportW = Math.Max(0, baseRightLimit - paperStartX);

        int paperCount = count - 1;
        int tabGap = S(3);
        int minTabW = S(112);
        int maxTabW = S(204);

        // Determine whether paper tabs overflow the base viewport
        bool needsScroll = false;
        int tabW = maxTabW;
        if (paperCount > 0 && baseViewportW > 0)
        {
            int totalGaps = (paperCount - 1) * tabGap;
            int fitEach = (baseViewportW - totalGaps) / paperCount;
            if (fitEach >= minTabW)
            {
                tabW = Math.Min(maxTabW, fitEach);
                needsScroll = false;
            }
            else
            {
                needsScroll = true;
            }
        }

        // Only show scroll buttons when overflowing and there is sufficient width
        int scrollBlockW = scrollBtnW * 2 + toolGap + S(4);
        showScrollButtons = needsScroll && baseViewportW >= S(140) + scrollBlockW;

        int viewportRight;
        if (showScrollButtons)
        {
            scrollRightRect = new Rectangle(dropdownRect.Left - S(4) - scrollBtnW, toolBtnTop, scrollBtnW, toolBtnH);
            scrollLeftRect = new Rectangle(scrollRightRect.Left - toolGap - scrollBtnW, toolBtnTop, scrollBtnW, toolBtnH);
            viewportRight = scrollLeftRect.Left - S(4);
        }
        else
        {
            scrollLeftRect = Rectangle.Empty;
            scrollRightRect = Rectangle.Empty;
            viewportRight = baseRightLimit;
        }

        int viewportW = Math.Max(0, viewportRight - paperStartX);
        paperViewport = new Rectangle(paperStartX, 0, viewportW, h);

        if (needsScroll && paperCount > 0)
        {
            // When viewport is too narrow to show multiple tabs comfortably, let active tab fill cleanly
            int scrollTabW = (viewportW > 0 && viewportW < S(210)) ? viewportW : S(146);
            if (viewportW > 0 && scrollTabW > viewportW)
            {
                scrollTabW = viewportW;
            }
            tabW = Math.Max(S(56), scrollTabW);
        }
        else if (paperCount > 0 && viewportW > 0 && tabW > viewportW)
        {
            tabW = viewportW;
        }

        if (paperCount > 0)
        {
            totalPapersWidth = paperCount * tabW + (paperCount - 1) * tabGap;
        }
        else
        {
            totalPapersWidth = 0;
        }

        maxScroll = Math.Max(0, totalPapersWidth - viewportW);
        if (scrollOffset > maxScroll) scrollOffset = maxScroll;
        if (scrollOffset < 0) scrollOffset = 0;

        int pdfIconW = S(13);
        int pdfIconH = S(15);
        int closeSize = S(18);
        int innerPadL = S(8);
        int innerPadR = S(5);
        int iconTextGap = S(6);
        int textCloseGap = S(4);

        int cursorX = paperStartX - scrollOffset;
        for (int i = 1; i < count; i++)
        {
            Rectangle bounds = new Rectangle(cursorX, tabTop, tabW, tabHeight);

            int closeX = bounds.Right - innerPadR - closeSize;
            int closeY = bounds.Top + (bounds.Height - closeSize) / 2;
            Rectangle closeBounds = new Rectangle(closeX, closeY, closeSize, closeSize);

            Rectangle iconBounds = new Rectangle(
                bounds.Left + innerPadL,
                bounds.Top + (bounds.Height - pdfIconH) / 2,
                pdfIconW,
                pdfIconH);

            // If tab is extremely narrow, hide icon before ever letting text/icon overlap close button
            if (iconBounds.Right + S(4) > closeBounds.Left)
            {
                iconBounds = Rectangle.Empty;
            }

            int textLeft = iconBounds.IsEmpty ? (bounds.Left + S(6)) : (iconBounds.Right + iconTextGap);
            int textRight = closeBounds.Left - textCloseGap;
            Rectangle textBounds = new Rectangle(
                textLeft,
                bounds.Top,
                Math.Max(0, textRight - textLeft),
                bounds.Height);

            layouts[i] = new TabLayout
            {
                Bounds = bounds,
                IconBounds = iconBounds,
                TextBounds = textBounds,
                CloseBounds = closeBounds
            };

            cursorX += tabW + tabGap;
        }
    }

    private void EnsureSelectedVisible()
    {
        if (selectedIndex <= 0 || selectedIndex >= layouts.Length || paperViewport.Width <= 0)
        {
            return;
        }

        Rectangle tab = layouts[selectedIndex].Bounds;
        if (tab.Right > paperViewport.Right)
        {
            scrollOffset += tab.Right - paperViewport.Right;
        }
        if (tab.Left < paperViewport.Left)
        {
            scrollOffset -= paperViewport.Left - tab.Left;
        }

        if (scrollOffset > maxScroll) scrollOffset = maxScroll;
        if (scrollOffset < 0) scrollOffset = 0;
    }

    private void ScrollBy(int delta)
    {
        if (maxScroll <= 0) return;
        int next = scrollOffset + delta;
        if (next < 0) next = 0;
        if (next > maxScroll) next = maxScroll;
        if (next != scrollOffset)
        {
            scrollOffset = next;
            RecalculateLayout();
            Invalidate();
        }
    }

    private HitResult HitTest(Point pt)
    {
        if (refreshRect.Contains(pt))
        {
            return new HitResult(HitPart.Refresh, -1);
        }
        if (dropdownRect.Contains(pt))
        {
            return new HitResult(HitPart.Dropdown, -1);
        }
        if (showScrollButtons)
        {
            if (scrollLeftRect.Contains(pt)) return new HitResult(HitPart.ScrollLeft, -1);
            if (scrollRightRect.Contains(pt)) return new HitResult(HitPart.ScrollRight, -1);
        }
        if (layouts.Length > 0 && layouts[0].Bounds.Contains(pt))
        {
            return new HitResult(HitPart.Tab, 0);
        }
        if (paperViewport.Contains(pt))
        {
            for (int i = 1; i < layouts.Length; i++)
            {
                Rectangle clippedTab = Rectangle.Intersect(layouts[i].Bounds, paperViewport);
                if (!clippedTab.IsEmpty && clippedTab.Contains(pt))
                {
                    if (ShouldShowCloseButton(layouts[i]))
                    {
                        Rectangle clippedClose = Rectangle.Intersect(layouts[i].CloseBounds, paperViewport);
                        if (clippedClose.Width >= S(10) && clippedClose.Contains(pt))
                        {
                            return new HitResult(HitPart.TabClose, i);
                        }
                    }
                    return new HitResult(HitPart.Tab, i);
                }
            }
        }
        return new HitResult(HitPart.None, -1);
    }

    protected override void OnMouseMove(MouseEventArgs e)
    {
        base.OnMouseMove(e);
        HitResult next = HitTest(e.Location);
        if (next.Part != hoverHit.Part || next.Index != hoverHit.Index)
        {
            hoverHit = next;
            Cursor = (next.Part == HitPart.None) ? Cursors.Default : Cursors.Hand;
            UpdateTooltipForHit(next);
            Invalidate();
        }
    }

    protected override void OnMouseLeave(EventArgs e)
    {
        base.OnMouseLeave(e);
        if (hoverHit.Part != HitPart.None || hoverHit.Index != -1)
        {
            hoverHit = new HitResult(HitPart.None, -1);
            Cursor = Cursors.Default;
            SetTooltipText(null);
            Invalidate();
        }
    }

    protected override void OnMouseDown(MouseEventArgs e)
    {
        base.OnMouseDown(e);
        HitResult hit = HitTest(e.Location);

        if (e.Button == MouseButtons.Left)
        {
            isMouseDown = true;
            pressHit = hit;
            Invalidate();
        }
        else if (e.Button == MouseButtons.Middle)
        {
            if ((hit.Part == HitPart.Tab || hit.Part == HitPart.TabClose) && hit.Index > 0)
            {
                RaiseClose(hit.Index);
            }
        }
        else if (e.Button == MouseButtons.Right)
        {
            if ((hit.Part == HitPart.Tab || hit.Part == HitPart.TabClose) && hit.Index > 0)
            {
                contextMenuIndex = hit.Index;
                tabMenu.Show(this, e.Location);
            }
        }
    }

    protected override void OnMouseUp(MouseEventArgs e)
    {
        base.OnMouseUp(e);
        if (e.Button != MouseButtons.Left || !isMouseDown)
        {
            return;
        }

        HitResult started = pressHit;
        HitResult ended = HitTest(e.Location);
        isMouseDown = false;
        pressHit = new HitResult(HitPart.None, -1);
        hoverHit = ended;
        Invalidate();

        if (started.Part != ended.Part || started.Index != ended.Index)
        {
            return;
        }

        switch (ended.Part)
        {
            case HitPart.Tab:
                RaiseSelect(ended.Index);
                break;
            case HitPart.TabClose:
                if (ended.Index > 0) RaiseClose(ended.Index);
                break;
            case HitPart.ScrollLeft:
                ScrollBy(-GetScrollStep());
                break;
            case HitPart.ScrollRight:
                ScrollBy(GetScrollStep());
                break;
            case HitPart.Dropdown:
                ShowAllTabsMenu();
                break;
            case HitPart.Refresh:
                RaiseRefresh();
                break;
        }
    }

    protected override void OnMouseWheel(MouseEventArgs e)
    {
        base.OnMouseWheel(e);
        if (maxScroll > 0 && e.Delta != 0)
        {
            int step = GetScrollStep();
            ScrollBy(e.Delta > 0 ? -step : step);
        }
    }

    private int GetScrollStep()
    {
        if (layouts.Length > 1 && layouts[1].Bounds.Width > 0)
        {
            return Math.Max(S(64), layouts[1].Bounds.Width);
        }
        return S(120);
    }

    private void ClearAllTabsMenuItems()
    {
        for (int i = allTabsMenu.Items.Count - 1; i >= 0; i--)
        {
            ToolStripItem item = allTabsMenu.Items[i];
            allTabsMenu.Items.RemoveAt(i);
            item.Dispose();
        }
    }

    private void PopulateAllTabsMenu()
    {
        ClearAllTabsMenuItems();
        for (int i = 0; i < titles.Length; i++)
        {
            if (i == 1)
            {
                allTabsMenu.Items.Add(new ToolStripSeparator());
            }

            string full = titles[i];
            string label = TruncateMenuLabel(full, 56);
            var item = new PaperMenuItem(label, i == 0 ? "\uE8F1" : "\uE7C3");
            item.Tag = i;
            item.Checked = (i == selectedIndex);
            item.ToolTipText = full;
            item.Click += OnAllTabsItemClick;
            allTabsMenu.Items.Add(item);
        }
    }

    private void ShowAllTabsMenu()
    {
        PopulateAllTabsMenu();
        Point anchor = new Point(dropdownRect.Right, dropdownRect.Bottom + S(2));
        allTabsMenu.Show(this, anchor, ToolStripDropDownDirection.BelowLeft);
    }

    private static string TruncateMenuLabel(string text, int maxChars)
    {
        if (string.IsNullOrEmpty(text)) return string.Empty;
        string trimmed = text.Length <= maxChars ? text : (text.Substring(0, maxChars - 1) + "…");
        return trimmed.Replace("&", "&&");
    }

    private void OnAllTabsItemClick(object sender, EventArgs e)
    {
        var item = sender as ToolStripMenuItem;
        if (item != null && item.Tag is int)
        {
            RaiseSelect((int)item.Tag);
        }
    }

    private void OnMenuDetachClick(object sender, EventArgs e)
    {
        if (contextMenuIndex > 0 && contextMenuIndex < titles.Length)
        {
            RaiseDetach(contextMenuIndex);
        }
    }

    private void OnMenuCloseClick(object sender, EventArgs e)
    {
        if (contextMenuIndex > 0 && contextMenuIndex < titles.Length)
        {
            RaiseClose(contextMenuIndex);
        }
    }

    private void RaiseSelect(int index)
    {
        Action<int> handler = SelectRequested;
        if (handler != null) handler(index);
    }

    private void RaiseClose(int index)
    {
        Action<int> handler = CloseRequested;
        if (handler != null) handler(index);
    }

    private void RaiseDetach(int index)
    {
        Action<int> handler = DetachRequested;
        if (handler != null) handler(index);
    }

    private void RaiseRefresh()
    {
        Action handler = RefreshRequested;
        if (handler != null) handler();
    }

    private void UpdateTooltipForHit(HitResult hit)
    {
        string tip = null;
        switch (hit.Part)
        {
            case HitPart.Tab:
                if (hit.Index >= 0 && hit.Index < titles.Length)
                {
                    tip = titles[hit.Index];
                }
                break;
            case HitPart.TabClose:
                tip = "关闭";
                break;
            case HitPart.Dropdown:
                tip = "全部标签";
                break;
            case HitPart.Refresh:
                tip = "刷新";
                break;
            case HitPart.ScrollLeft:
                tip = "向左滚动";
                break;
            case HitPart.ScrollRight:
                tip = "向右滚动";
                break;
        }
        SetTooltipText(tip);
    }

    private void SetTooltipText(string text)
    {
        if (string.Equals(currentTooltipText, text, StringComparison.Ordinal))
        {
            return;
        }
        currentTooltipText = text;
        toolTip.SetToolTip(this, text ?? string.Empty);
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        Graphics g = e.Graphics;
        int w = ClientSize.Width;
        int h = ClientSize.Height;
        if (w <= 0 || h <= 0) return;

        using (var bg = new SolidBrush(StripBackground))
        {
            g.FillRectangle(bg, 0, 0, w, h);
        }

        // Top & bottom hairlines
        using (var topPen = new Pen(BorderTopColor, 1F))
        using (var bottomPen = new Pen(BorderBottomColor, 1F))
        {
            g.DrawLine(topPen, 0, 0, w, 0);
            g.DrawLine(bottomPen, 0, h - 1, w, h - 1);
        }

        // Draw pinned Library tab (index 0)
        if (layouts.Length > 0)
        {
            DrawLibraryTab(g, layouts[0]);
        }

        // Divider between pinned library tab and paper tabs
        DrawVerticalDivider(g, libraryDividerX, S(9), h - S(9));

        // Draw scrollable paper tabs (index 1..N) clipped strictly to paperViewport
        if (layouts.Length > 1 && paperViewport.Width > 0)
        {
            GraphicsState state = g.Save();
            g.SetClip(paperViewport);

            for (int i = 1; i < layouts.Length; i++)
            {
                TabLayout tl = layouts[i];
                if (tl.Bounds.Right < paperViewport.Left || tl.Bounds.Left > paperViewport.Right)
                {
                    continue;
                }

                DrawPaperTab(g, i, tl);

                // Subtle divider between adjacent inactive paper tabs
                if (i < layouts.Length - 1)
                {
                    bool currSpecial = IsTabHighlighted(i);
                    bool nextSpecial = IsTabHighlighted(i + 1);
                    if (!currSpecial && !nextSpecial)
                    {
                        int divX = tl.Bounds.Right + S(1);
                        DrawVerticalDivider(g, divX, S(10), h - S(10));
                    }
                }
            }

            g.Restore(state);
        }

        // Right pinned controls
        if (showScrollButtons)
        {
            DrawScrollButton(g, scrollLeftRect, true, scrollOffset > 0, HitPart.ScrollLeft);
            DrawScrollButton(g, scrollRightRect, false, scrollOffset < maxScroll, HitPart.ScrollRight);
        }

        DrawDropdownButton(g, dropdownRect);
        DrawVerticalDivider(g, rightDividerX, S(9), h - S(9));
        DrawRefreshButton(g, refreshRect);
    }

    private bool IsTabHighlighted(int index)
    {
        if (index == selectedIndex) return true;
        if ((hoverHit.Part == HitPart.Tab || hoverHit.Part == HitPart.TabClose) && hoverHit.Index == index)
        {
            return true;
        }
        return false;
    }

    private void DrawLibraryTab(Graphics g, TabLayout tl)
    {
        bool active = (selectedIndex == 0);
        bool hovered = (hoverHit.Part == HitPart.Tab && hoverHit.Index == 0);
        bool pressed = (isMouseDown && pressHit.Part == HitPart.Tab && pressHit.Index == 0 && hovered);

        DrawTabSurface(g, tl.Bounds, active, hovered, pressed);

        Color iconColor = active ? AccentPrimary : (hovered ? InkPrimary : InkSecondary);
        DrawLibraryBookshelfIcon(g, tl.IconBounds, iconColor);

        Color textColor = active ? AccentPrimary : (hovered ? InkPrimary : InkSecondary);
        Color backColor = active ? TabActiveFill : (pressed ? TabPressFill : (hovered ? TabHoverFill : StripBackground));
        Font textFont = active ? (activeFont ?? Font) : Font;
        DrawTabText(g, titles[0], textFont, tl.TextBounds, textColor, backColor);
    }

    private bool ShouldShowCloseButton(TabLayout tl)
    {
        if (tl.CloseBounds.IsEmpty) return false;
        // Suppress orphaned close button when left side of tab is scrolled mostly out of view
        if (tl.Bounds.Left < paperViewport.Left)
        {
            Rectangle visibleText = Rectangle.Intersect(tl.TextBounds, paperViewport);
            if (visibleText.Width < S(24))
            {
                return false;
            }
        }
        return true;
    }

    private void DrawPaperTab(Graphics g, int index, TabLayout tl)
    {
        bool active = (index == selectedIndex);
        bool tabHover = ((hoverHit.Part == HitPart.Tab || hoverHit.Part == HitPart.TabClose) && hoverHit.Index == index);
        bool tabPressed = (isMouseDown && pressHit.Part == HitPart.Tab && pressHit.Index == index && hoverHit.Part == HitPart.Tab && hoverHit.Index == index);

        DrawTabSurface(g, tl.Bounds, active, tabHover, tabPressed);

        if (!tl.IconBounds.IsEmpty)
        {
            DrawPdfPageIcon(g, tl.IconBounds, active);
        }

        if (tl.TextBounds.Width > 0)
        {
            Color textColor = active ? InkPrimary : (tabHover ? InkPrimary : InkSecondary);
            Color backColor = active ? TabActiveFill : (tabPressed ? TabPressFill : (tabHover ? TabHoverFill : StripBackground));
            Font textFont = active ? (activeFont ?? Font) : Font;
            DrawTabText(g, titles[index], textFont, tl.TextBounds, textColor, backColor);
        }

        if (ShouldShowCloseButton(tl))
        {
            bool closeHover = (hoverHit.Part == HitPart.TabClose && hoverHit.Index == index);
            bool closePressed = (isMouseDown && pressHit.Part == HitPart.TabClose && pressHit.Index == index && closeHover);
            DrawCloseButton(g, tl.CloseBounds, closeHover, closePressed, active || tabHover);
        }
    }

    private void DrawTabSurface(Graphics g, Rectangle bounds, bool active, bool hovered, bool pressed)
    {
        if (!active && !hovered && !pressed)
        {
            return;
        }

        Color fill = active
            ? TabActiveFill
            : (pressed ? TabPressFill : TabHoverFill);
        Color border = active ? TabActiveBorder : TabHoverBorder;

        float radius = Sf(5F);
        RectangleF rectF = new RectangleF(bounds.X, bounds.Y, bounds.Width - 1F, bounds.Height - 1F);

        SmoothingMode prev = g.SmoothingMode;
        g.SmoothingMode = SmoothingMode.AntiAlias;

        using (GraphicsPath path = CreateRoundedRect(rectF, radius))
        using (var brush = new SolidBrush(fill))
        using (var pen = new Pen(border, 1F))
        {
            g.FillPath(brush, path);
            g.DrawPath(pen, path);

            if (active)
            {
                // Crisp archival teal ink accent indicator along top of active tab
                float inset = Sf(6F);
                float x1 = bounds.Left + inset;
                float x2 = bounds.Right - 1F - inset;
                if (x2 > x1)
                {
                    using (var accentPen = new Pen(AccentPrimary, Math.Max(1.5F, Sf(1.8F))))
                    {
                        accentPen.StartCap = LineCap.Round;
                        accentPen.EndCap = LineCap.Round;
                        float y = bounds.Top + Math.Max(1F, Sf(1.1F));
                        g.DrawLine(accentPen, x1, y, x2, y);
                    }
                }
            }
        }

        g.SmoothingMode = prev;
    }

    private void DrawTabText(Graphics g, string text, Font font, Rectangle bounds, Color color, Color backColor)
    {
        if (bounds.Width <= 2 || string.IsNullOrEmpty(text)) return;

        TextRenderer.DrawText(
            g,
            text,
            font,
            bounds,
            color,
            backColor,
            TextFormatFlags.EndEllipsis |
            TextFormatFlags.SingleLine |
            TextFormatFlags.VerticalCenter |
            TextFormatFlags.Left |
            TextFormatFlags.NoPrefix |
            TextFormatFlags.NoPadding |
            TextFormatFlags.PreserveGraphicsClipping);
    }

    private void DrawLibraryBookshelfIcon(Graphics g, Rectangle r, Color color)
    {
        if (r.Width <= 0 || r.Height <= 0) return;

        SmoothingMode prev = g.SmoothingMode;
        g.SmoothingMode = SmoothingMode.AntiAlias;

        float stroke = Math.Max(1.15F, Sf(1.25F));
        float x = r.X;
        float y = r.Y;
        float w = r.Width;
        float h = r.Height;

        using (var pen = new Pen(color, stroke))
        {
            pen.LineJoin = LineJoin.Round;
            pen.StartCap = LineCap.Round;
            pen.EndCap = LineCap.Round;

            // Shelf baseline
            float shelfY = y + h - stroke * 0.6F;
            g.DrawLine(pen, x + w * 0.06F, shelfY, x + w * 0.94F, shelfY);

            // First upright archival volume
            float b1X = x + w * 0.12F;
            float b1W = w * 0.21F;
            float b1Top = y + h * 0.14F;
            g.DrawRectangle(pen, b1X, b1Top, b1W, shelfY - b1Top);

            // Second taller upright volume
            float b2X = x + w * 0.40F;
            float b2W = w * 0.21F;
            float b2Top = y + h * 0.06F;
            g.DrawRectangle(pen, b2X, b2Top, b2W, shelfY - b2Top);

            // Third tilted spine leaning against the second volume
            PointF[] leaning = new PointF[]
            {
                new PointF(x + w * 0.68F, y + h * 0.24F),
                new PointF(x + w * 0.87F, y + h * 0.20F),
                new PointF(x + w * 0.94F, shelfY),
                new PointF(x + w * 0.75F, shelfY)
            };
            g.DrawPolygon(pen, leaning);
        }

        g.SmoothingMode = prev;
    }

    private void DrawPdfPageIcon(Graphics g, Rectangle r, bool active)
    {
        if (r.Width <= 0 || r.Height <= 0) return;

        SmoothingMode prev = g.SmoothingMode;
        g.SmoothingMode = SmoothingMode.AntiAlias;

        float x = r.X + 0.5F;
        float y = r.Y + 0.5F;
        float w = r.Width - 1F;
        float h = r.Height - 1F;
        float fold = Math.Max(3.2F, w * 0.34F);
        float stroke = Math.Max(1.05F, Sf(1.15F));

        PointF[] pageOutline = new PointF[]
        {
            new PointF(x, y),
            new PointF(x + w - fold, y),
            new PointF(x + w, y + fold),
            new PointF(x + w, y + h),
            new PointF(x, y + h)
        };

        PointF[] foldCorner = new PointF[]
        {
            new PointF(x + w - fold, y),
            new PointF(x + w - fold, y + fold),
            new PointF(x + w, y + fold)
        };

        Color outlineColor = active ? PdfStrokeColor : Color.FromArgb(192, 68, 79);

        using (var fillBrush = new SolidBrush(PdfFillColor))
        using (var outlinePen = new Pen(outlineColor, stroke))
        using (var innerPen = new Pen(PdfLineColor, Math.Max(0.9F, Sf(0.95F))))
        {
            outlinePen.LineJoin = LineJoin.Round;
            g.FillPolygon(fillBrush, pageOutline);
            g.DrawPolygon(outlinePen, pageOutline);
            g.DrawLines(outlinePen, foldCorner);

            // Minimal horizontal red text-line cues inside page
            float lineLeft = x + w * 0.22F;
            float lineRightLong = x + w * 0.76F;
            float lineRightShort = x + w * 0.60F;
            float y1 = y + h * 0.56F;
            float y2 = y + h * 0.75F;
            g.DrawLine(innerPen, lineLeft, y1, lineRightLong, y1);
            g.DrawLine(innerPen, lineLeft, y2, lineRightShort, y2);
        }

        g.SmoothingMode = prev;
    }

    private void DrawCloseButton(Graphics g, Rectangle r, bool hovered, bool pressed, bool prominent)
    {
        if (r.Width <= 0 || r.Height <= 0) return;

        SmoothingMode prev = g.SmoothingMode;
        g.SmoothingMode = SmoothingMode.AntiAlias;

        if (hovered || pressed)
        {
            using (var fill = new SolidBrush(pressed ? ClosePressFill : CloseHoverFill))
            using (GraphicsPath pill = CreateRoundedRect(new RectangleF(r.X, r.Y, r.Width - 1F, r.Height - 1F), Sf(4F)))
            {
                g.FillPath(fill, pill);
            }
        }

        Color crossColor = (hovered || pressed)
            ? CloseHoverStroke
            : (prominent ? InkSecondary : InkMuted);
        float pad = Math.Max(4.5F, r.Width * 0.29F);
        float stroke = Math.Max(1.15F, Sf(1.25F));

        using (var pen = new Pen(crossColor, stroke))
        {
            pen.StartCap = LineCap.Round;
            pen.EndCap = LineCap.Round;
            g.DrawLine(pen, r.Left + pad, r.Top + pad, r.Right - pad, r.Bottom - pad);
            g.DrawLine(pen, r.Right - pad, r.Top + pad, r.Left + pad, r.Bottom - pad);
        }

        g.SmoothingMode = prev;
    }

    private void DrawScrollButton(Graphics g, Rectangle r, bool isLeft, bool enabled, HitPart part)
    {
        if (r.IsEmpty) return;

        bool hovered = enabled && hoverHit.Part == part;
        bool pressed = enabled && isMouseDown && pressHit.Part == part && hovered;
        DrawToolButtonBackground(g, r, hovered, pressed);

        SmoothingMode prev = g.SmoothingMode;
        g.SmoothingMode = SmoothingMode.AntiAlias;

        Color color = !enabled ? InkDisabled : (hovered ? InkPrimary : InkSecondary);
        float cx = r.Left + r.Width / 2F;
        float cy = r.Top + r.Height / 2F;
        float dx = Sf(2.5F);
        float dy = Sf(4.2F);

        PointF[] arrow = isLeft
            ? new PointF[] { new PointF(cx + dx, cy - dy), new PointF(cx - dx, cy), new PointF(cx + dx, cy + dy) }
            : new PointF[] { new PointF(cx - dx, cy - dy), new PointF(cx + dx, cy), new PointF(cx - dx, cy + dy) };

        using (var pen = new Pen(color, Math.Max(1.3F, Sf(1.4F))))
        {
            pen.StartCap = LineCap.Round;
            pen.EndCap = LineCap.Round;
            pen.LineJoin = LineJoin.Round;
            g.DrawLines(pen, arrow);
        }

        g.SmoothingMode = prev;
    }

    private void DrawDropdownButton(Graphics g, Rectangle r)
    {
        bool hovered = (hoverHit.Part == HitPart.Dropdown);
        bool pressed = (isMouseDown && pressHit.Part == HitPart.Dropdown && hovered);
        DrawToolButtonBackground(g, r, hovered, pressed);

        SmoothingMode prev = g.SmoothingMode;
        g.SmoothingMode = SmoothingMode.AntiAlias;

        Color color = hovered ? AccentPrimary : InkSecondary;
        float cx = r.Left + r.Width / 2F;
        float cy = r.Top + r.Height / 2F;
        float halfW = Sf(4.2F);
        float halfH = Sf(2.2F);

        PointF[] chevron = new PointF[]
        {
            new PointF(cx - halfW, cy - halfH),
            new PointF(cx, cy + halfH),
            new PointF(cx + halfW, cy - halfH)
        };

        using (var pen = new Pen(color, Math.Max(1.35F, Sf(1.45F))))
        {
            pen.StartCap = LineCap.Round;
            pen.EndCap = LineCap.Round;
            pen.LineJoin = LineJoin.Round;
            g.DrawLines(pen, chevron);
        }

        g.SmoothingMode = prev;
    }

    private void DrawRefreshButton(Graphics g, Rectangle r)
    {
        bool hovered = (hoverHit.Part == HitPart.Refresh);
        bool pressed = (isMouseDown && pressHit.Part == HitPart.Refresh && hovered);
        DrawToolButtonBackground(g, r, hovered, pressed);

        SmoothingMode prev = g.SmoothingMode;
        g.SmoothingMode = SmoothingMode.AntiAlias;

        Color color = hovered ? AccentPrimary : InkSecondary;
        float cx = r.Left + r.Width / 2F;
        float cy = r.Top + r.Height / 2F;
        float radius = Sf(5.5F);
        RectangleF arcRect = new RectangleF(cx - radius, cy - radius, radius * 2F, radius * 2F);
        float stroke = Math.Max(1.3F, Sf(1.4F));

        using (var pen = new Pen(color, stroke))
        {
            pen.StartCap = LineCap.Round;
            pen.EndCap = LineCap.Round;
            pen.LineJoin = LineJoin.Round;

            // Open circular arc (~290 degrees) ending at upper-right with crisp tangent-aligned arrowhead
            g.DrawArc(pen, arcRect, 35F, 290F);

            double tipAngle = 325.0 * Math.PI / 180.0;
            float tipX = cx + (float)(radius * Math.Cos(tipAngle));
            float tipY = cy + (float)(radius * Math.Sin(tipAngle));
            double tangent = tipAngle + Math.PI / 2.0;
            double barb1 = tangent + 2.45;
            double barb2 = tangent - 2.35;
            float barbLen = Sf(3.4F);

            PointF[] head = new PointF[]
            {
                new PointF(tipX + (float)(barbLen * Math.Cos(barb1)), tipY + (float)(barbLen * Math.Sin(barb1))),
                new PointF(tipX, tipY),
                new PointF(tipX + (float)(barbLen * Math.Cos(barb2)), tipY + (float)(barbLen * Math.Sin(barb2)))
            };
            g.DrawLines(pen, head);
        }

        g.SmoothingMode = prev;
    }

    private void DrawToolButtonBackground(Graphics g, Rectangle r, bool hovered, bool pressed)
    {
        if (!hovered && !pressed) return;

        SmoothingMode prev = g.SmoothingMode;
        g.SmoothingMode = SmoothingMode.AntiAlias;

        using (var fill = new SolidBrush(pressed ? ToolPressFill : ToolHoverFill))
        using (GraphicsPath path = CreateRoundedRect(new RectangleF(r.X, r.Y, r.Width - 1F, r.Height - 1F), Sf(4F)))
        {
            g.FillPath(fill, path);
        }

        g.SmoothingMode = prev;
    }

    private void DrawVerticalDivider(Graphics g, int x, int y1, int y2)
    {
        if (y2 <= y1) return;
        using (var pen = new Pen(DividerColor, 1F))
        {
            g.DrawLine(pen, x, y1, x, y2);
        }
    }

    private static GraphicsPath CreateRoundedRect(RectangleF bounds, float radius)
    {
        GraphicsPath path = new GraphicsPath();
        float d = radius * 2F;
        if (d <= 0F || bounds.Width <= 0F || bounds.Height <= 0F)
        {
            path.AddRectangle(bounds);
            return path;
        }
        if (d > bounds.Width) d = bounds.Width;
        if (d > bounds.Height) d = bounds.Height;

        path.AddArc(bounds.X, bounds.Y, d, d, 180F, 90F);
        path.AddArc(bounds.Right - d, bounds.Y, d, d, 270F, 90F);
        path.AddArc(bounds.Right - d, bounds.Bottom - d, d, d, 0F, 90F);
        path.AddArc(bounds.X, bounds.Bottom - d, d, d, 90F, 90F);
        path.CloseFigure();
        return path;
    }
}
