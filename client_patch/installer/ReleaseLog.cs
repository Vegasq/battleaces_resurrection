using System;
using System.Collections.Generic;
using System.Drawing;
using System.Windows.Forms;

// Display the very same Markdown section used in the GitHub release.
internal sealed class ReleaseLog : Control {
    readonly string[] lines;
    const int Rail = 12;
    int position, maximum, dragOffset;
    bool dragging;
    Rectangle thumb;
    internal readonly int Entries;

    internal ReleaseLog(string text) {
        DoubleBuffered = true;
        BackColor = Installer.Side;
        AccessibleRole = AccessibleRole.Document;
        AccessibleName = "Release changes";
        AccessibleDescription = text;
        TabStop = true;
        SetStyle(ControlStyles.Selectable | ControlStyles.ResizeRedraw, true);
        var rows = new List<string>();
        foreach (string line in text.Replace("\r","").Split('\n')) {
            if (line.StartsWith("### ")) rows.Add("#"+line.Substring(4));
            else if (line.StartsWith("- **")) {
                int end = line.IndexOf("** ",4,StringComparison.Ordinal);
                if (end < 0) continue;
                rows.Add("*"+line.Substring(4,end-4));
                rows.Add(" "+line.Substring(end+3));
                Entries++;
            }
        }
        lines = rows.ToArray();
    }

    protected override void OnPaint(PaintEventArgs e) {
        int width = Width-Rail-10, y = 0;
        var flags = TextFormatFlags.WordBreak | TextFormatFlags.NoPrefix | TextFormatFlags.NoPadding;
        using (var bold = new Font(Font.FontFamily,Font.Size+1,FontStyle.Bold,GraphicsUnit.Pixel)) {
            foreach (string line in lines) {
                bool body = line[0]==' ', section = line[0]=='#';
                Font font = body ? Font : bold;
                Color ink = section ? Installer.Cyan : body ? Installer.Muted : Installer.White;
                string text = line.Substring(1);
                int height = TextRenderer.MeasureText(e.Graphics,text,font,new Size(width,Int32.MaxValue),flags).Height;
                if (y+height >= position && y < position+Height)
                    TextRenderer.DrawText(e.Graphics,text,font,new Rectangle(0,y-position,width,height),ink,flags);
                y += height + (section ? 10 : body ? 14 : 3);
            }
        }
        maximum = Math.Max(0,y-Height);
        position = Math.Min(position,maximum);
        if (maximum == 0) return;
        int size = Math.Max(24,Height*Height/y);
        thumb = new Rectangle(Width-7,position*(Height-size)/maximum,5,size);
        using (var rail = new SolidBrush(Installer.Line))
            e.Graphics.FillRectangle(rail,Width-6,0,3,Height);
        using (var brush = new SolidBrush(Focused || dragging ? Color.White : Installer.Cyan))
            e.Graphics.FillRectangle(brush,thumb);
    }
    void ScrollTo(int y) {
        position = Math.Max(0,Math.Min(maximum,y));
        Invalidate();
    }
    protected override bool IsInputKey(Keys key) {
        return key==Keys.Up || key==Keys.Down || key==Keys.PageUp || key==Keys.PageDown ||
               key==Keys.Home || key==Keys.End || base.IsInputKey(key);
    }
    protected override void OnKeyDown(KeyEventArgs e) {
        switch (e.KeyCode) {
            case Keys.Home: ScrollTo(0); break;
            case Keys.End: ScrollTo(maximum); break;
            case Keys.Up: ScrollTo(position-40); break;
            case Keys.Down: ScrollTo(position+40); break;
            case Keys.PageUp: ScrollTo(position-Height+32); break;
            case Keys.PageDown: ScrollTo(position+Height-32); break;
            default: base.OnKeyDown(e); return;
        }
        e.Handled=true;
    }
    protected override void OnMouseWheel(MouseEventArgs e) { ScrollTo(position-e.Delta/2); }
    protected override void OnMouseDown(MouseEventArgs e) {
        Focus();
        if (e.X < Width-Rail || maximum==0) return;
        if (e.Y < thumb.Top) ScrollTo(position-Height+32);
        else if (e.Y >= thumb.Bottom) ScrollTo(position+Height-32);
        else { Capture = dragging = true; dragOffset = e.Y-thumb.Top; }
    }
    protected override void OnMouseMove(MouseEventArgs e) {
        Cursor next = maximum > 0 && e.X >= Width-Rail ? LauncherPointer.Link : Cursors.Default;
        if (Cursor != next) Cursor = next;
        if (dragging) ScrollTo((e.Y-dragOffset)*maximum/Math.Max(1,Height-thumb.Height));
    }
    protected override void OnMouseUp(MouseEventArgs e) { Capture = dragging = false; }
    protected override void OnMouseCaptureChanged(EventArgs e) { if(!Capture) dragging = false; }
    protected override void OnGotFocus(EventArgs e) { Invalidate(); }
    protected override void OnLostFocus(EventArgs e) { Invalidate(); }
}
