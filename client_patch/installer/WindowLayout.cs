using System;
using System.Collections.Generic;
using System.Drawing;
using System.Windows.Forms;

internal sealed partial class Installer {
    // Keep a single set of design coordinates. Repeated drags, tab switches
    // and restores must not scale bounds that have already been rounded.
    readonly Dictionary<Control,Rectangle> design=new Dictionary<Control,Rectangle>();
    readonly Dictionary<Control,Font> faces=new Dictionary<Control,Font>();
    readonly List<Font> scaledFaces=new List<Font>();
    float horizontal=1f, fontScale=1f;
    int extraHeight;
    bool resizeReady, arranging;

    void SetupResize() {
        var area=Screen.FromPoint(Cursor.Position).WorkingArea;
        int width=Math.Min(W,Math.Max(640,area.Width-12));
        int height=Math.Min(H,Math.Max(430,area.Height-12));
        MinimumSize=new Size(Math.Min(width,850),Math.Min(height,562));
        Size=new Size(width,height);
        foreach(Control control in Controls) {
            if(control==minimizeWindow || control==maximizeWindow || control==closeWindow)continue;
            design[control]=control.Bounds;
            faces[control]=control.Font;
            if(control==practiceMenu || control==progressMenu)foreach(Control row in control.Controls) {
                design[row]=row.Bounds;
                faces[row]=row.Font;
            }
        }
        resizeReady=true;
        ArrangeWindow();
    }
    protected override void OnClientSizeChanged(EventArgs e) {
        base.OnClientSizeChanged(e);
        if(resizeReady && !arranging && !Disposing && !IsDisposed &&
           WindowState!=FormWindowState.Minimized && ClientSize.Width>0 && ClientSize.Height>0)
            ArrangeWindow();
    }
    void Box(Control control,int x,int y,int w,int h) {
        var bounds=new Rectangle(x,y,w,h);
        if(resizeReady)design[control]=bounds;
        Fit(control,bounds);
    }
    void Fit(Control c,Rectangle r) {
        bool row=c.Parent==practiceMenu || c.Parent==progressMenu;
        int y=(int)Math.Round(r.Y*scale);
        int h=(int)Math.Round(r.Height*scale);
        if(!row) {
            if(r.Y>=540)y+=extraHeight;
            else if(c==changes || c==practiceMenu || c==progressMenu || c==replayList)h+=extraHeight;
        }
        int x=(int)Math.Round(r.X*horizontal);
        c.SetBounds(x,y,(int)Math.Round(r.Right*horizontal)-x,h);
    }
    void ResizeFaces() {
        // Discrete steps avoid recreating fonts at every pixel of a drag.
        float next=(float)Math.Floor(scale*20f+.01f)/20f;
        if(next==fontScale)return;
        fontScale=next;
        var old=scaledFaces.ToArray();
        scaledFaces.Clear();
        var sizes=new Dictionary<Font,Font>();
        foreach(var pair in faces) {
            var original=pair.Value;
            Font font=original;
            if(next!=1f && !sizes.TryGetValue(original,out font)) {
                font=new Font(original.FontFamily,original.Size*next,original.Style,GraphicsUnit.Pixel);
                scaledFaces.Add(font);
                sizes.Add(original,font);
            }
            pair.Key.Font=font;
        }
        foreach(var font in old)font.Dispose();
    }
    void ArrangeWindow() {
        arranging=true;
        SuspendLayout();
        var lists=new[]{practiceMenu,progressMenu};
        var scroll=new int[lists.Length];
        try {
            for(int i=0;i<lists.Length;i++) {
                var panel=lists[i];
                scroll[i]=(int)Math.Round(-panel.AutoScrollPosition.Y/scale);
                panel.SuspendLayout();
                panel.AutoScrollPosition=Point.Empty;
            }
            horizontal=(float)ClientSize.Width/W;
            float vertical=(float)ClientSize.Height/H;
            float fit=Math.Min(horizontal,vertical);
            // Larger windows make the scrollable areas taller as well as
            // enlarging text. Keep the action row at the bottom on every tab.
            scale=fit<=1f ? fit : Math.Min(1.5f,1f+(fit-1f)*.43f);
            extraHeight=ClientSize.Height-(int)Math.Round(H*scale);
            ResizeFaces();
            foreach(var pair in design)Fit(pair.Key,pair.Value);
            ArrangeWindowButtons();
        } finally {
            for(int i=0;i<lists.Length;i++) {
                var panel=lists[i];
                panel.ResumeLayout(true);
                panel.AutoScrollPosition=new Point(0,(int)Math.Round(scroll[i]*scale));
            }
            ResumeLayout(true);
            arranging=false;
            Invalidate(true);
        }
    }
}
