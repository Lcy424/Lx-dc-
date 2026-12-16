// Draw the same seal as frontend/index.html at every Windows icon resolution.
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.IO;

static class Brand
{
    static Color Ink = Color.FromArgb(20, 83, 105);
    static Color Gold = Color.FromArgb(242, 184, 102);
    static Color Mist = Color.FromArgb(154, 194, 209);

    static Bitmap Seal(int size)
    {
        var bitmap = new Bitmap(size, size);
        using (var g = Graphics.FromImage(bitmap))
        using (var path = new GraphicsPath()) {
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.PixelOffsetMode = PixelOffsetMode.Half;
            g.ScaleTransform(size / 36f, size / 36f);
            path.AddArc(1.5f, 1.5f, 12, 12, 180, 90);
            path.AddArc(22.5f, 1.5f, 12, 12, 270, 90);
            path.AddArc(22.5f, 22.5f, 12, 12, 0, 90);
            path.AddArc(1.5f, 22.5f, 12, 12, 90, 90);
            path.CloseFigure();
            g.FillPath(new SolidBrush(Ink), path);
            g.DrawPath(new Pen(Color.FromArgb(14, 62, 79), 1.5f), path);
            var line = new Pen(Color.White, size <= 24 ? 2.7f : 2.2f);
            line.StartCap = line.EndCap = LineCap.Round;
            g.DrawBezier(line, 8, 25.5f, 12, 24.5f, 13.5f, 14, 18, 14);
            g.DrawBezier(line, 18, 14, 22.5f, 14, 24, 22, 28.5f, 10.5f);
            g.FillEllipse(new SolidBrush(Gold), 15.6f, 11.6f, 4.8f, 4.8f);
            g.FillEllipse(Brushes.White, 26.3f, 8.3f, 4.4f, 4.4f);
            g.DrawLine(new Pen(Mist, 1.4f), 7.5f, 28.5f, 28.5f, 28.5f);
        }
        return bitmap;
    }

    static void Wizard(string filename)
    {
        using (var art = new Bitmap(656, 1256))
        using (var g = Graphics.FromImage(art)) {
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
            g.FillRectangle(new LinearGradientBrush(new Point(0, 0), new Point(600, 1256),
                Color.FromArgb(19, 88, 105), Color.FromArgb(11, 40, 61)), 0, 0, 656, 1256);
            var rule = new Pen(Color.FromArgb(32, Mist), 2);
            for (int x = 84; x < 656; x += 60) g.DrawLine(rule, x, 448, x, 1106);
            for (int y = 506; y <= 1106; y += 60) g.DrawLine(rule, 0, y, 656, y);
            for (int i = 0; i < 18; i++) {
                var wave = new Pen(Color.FromArgb(120 - 5*i, 111, 205, 205), 3);
                g.DrawBezier(wave, -40, 900+i*7, 100, 900+i*9, 108, 600+i*29, 264, 600+i*21);
                g.DrawBezier(wave, 264, 600+i*21, 410, 600+i*13, 460, 940+i*8, 708, 370+i*7);
            }
            g.DrawBezier(new Pen(Color.White, 6), -40, 900, 100, 900, 108, 600, 264, 600);
            g.DrawBezier(new Pen(Color.White, 6), 264, 600, 410, 600, 460, 940, 708, 370);
            g.FillEllipse(new SolidBrush(Gold), 245, 581, 38, 38);
            g.DrawEllipse(new Pen(Color.FromArgb(182, Gold), 2), 228, 564, 72, 72);
            g.DrawLine(new Pen(Gold, 7), 79, 108, 148, 108);
            g.DrawString("研迹", new Font("Microsoft YaHei UI", 88, FontStyle.Bold, GraphicsUnit.Pixel),
                Brushes.White, 62, 143);
            g.DrawString("Paper2Lab", new Font("Segoe UI", 46, FontStyle.Bold, GraphicsUnit.Pixel),
                new SolidBrush(Color.FromArgb(204, 234, 236)), 72, 265);
            art.Save(filename, ImageFormat.Png);
        }
    }

    static void Main(string[] args)
    {
        var folder = args[0];
        int[] sizes = {16, 20, 24, 32, 40, 48, 64, 128, 256};
        using (var file = new BinaryWriter(File.Create(Path.Combine(folder, "Paper2Lab.ico")))) {
            file.Write((short)0);
            file.Write((short)1);
            file.Write((short)sizes.Length);
            int offset = 6 + sizes.Length * 16;
            foreach (int size in sizes)
            using (var icon = Seal(size))
            using (var bytes = new MemoryStream()) {
                icon.Save(bytes, ImageFormat.Png);
                file.Write((byte)size);
                file.Write((byte)size);
                file.Write((short)0);
                file.Write((short)1);
                file.Write((short)32);
                file.Write((int)bytes.Length);
                file.Write(offset);
                long next = file.BaseStream.Position;
                file.BaseStream.Position = offset;
                file.Write(bytes.ToArray());
                offset += (int)bytes.Length;
                file.BaseStream.Position = next;
            }
        }
        using (var logo = Seal(192)) logo.Save(Path.Combine(folder, "small.png"), ImageFormat.Png);
        Wizard(Path.Combine(folder, "welcome.png"));
    }
}
