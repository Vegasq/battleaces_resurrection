using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Windows.Forms;

internal sealed partial class Installer {
    readonly ActionButton minimizeWindow=new ActionButton(), maximizeWindow=new ActionButton(), closeWindow=new ActionButton();
    readonly ToolTip windowHints=new ToolTip();

    void SetWindowIcon(ActionButton button,ActionButton.WindowIcon icon) {
        if(button.Glyph==icon)return;
        button.Glyph=icon;
        button.AccessibleName=icon.ToString();
        windowHints.SetToolTip(button,button.AccessibleName);
        button.Invalidate();
    }
    void SetupWindowButtons() {
        int order=30;
        foreach(var button in new[]{minimizeWindow,maximizeWindow,closeWindow}) {
            button.TabIndex=order++;
            button.AccessibleRole=AccessibleRole.PushButton;
            Controls.Add(button);
        }
        SetWindowIcon(minimizeWindow,ActionButton.WindowIcon.Minimize);
        SetWindowIcon(closeWindow,ActionButton.WindowIcon.Close);
        minimizeWindow.Click+=delegate{ WindowState=FormWindowState.Minimized; };
        maximizeWindow.Click+=delegate{ ToggleMaximize(); };
        // Use the normal close path so setup and running host checks still apply.
        closeWindow.Click+=delegate{ Close(); };
    }
    void ToggleMaximize() {
        WindowState=WindowState==FormWindowState.Maximized?FormWindowState.Normal:FormWindowState.Maximized;
    }
    void ArrangeWindowButtons() {
        SetWindowIcon(maximizeWindow,WindowState==FormWindowState.Maximized?
            ActionButton.WindowIcon.Restore:ActionButton.WindowIcon.Maximize);
        // Keep square glyphs and usable targets even on a short, wide window.
        float factor=Math.Max(.9f,scale);
        int right=ClientSize.Width-(int)Math.Round(20*factor);
        int width=(int)Math.Round(46*factor),height=(int)Math.Round(34*factor);
        foreach(var button in new[]{closeWindow,maximizeWindow,minimizeWindow}) {
            button.SetBounds(right-width,(int)Math.Round(16*factor),width,height);
            right-=width+(int)Math.Round(5*factor);
        }
    }

    // Retain the Windows move, snap and sizing behaviours while giving the
    // artwork the entire window rectangle. There is no title bar to measure.
    const int WS_THICKFRAME=0x40000, WS_SYSMENU=0x80000, WS_MINIMIZEBOX=0x20000, WS_MAXIMIZEBOX=0x10000;
    const int WM_GETMINMAXINFO=0x24, WM_NCCALCSIZE=0x83, WM_NCHITTEST=0x84,
              WM_NCPAINT=0x85, WM_NCACTIVATE=0x86, WM_NCLBUTTONDBLCLK=0xA3;
    const int HTCLIENT=1, HTCAPTION=2, HTLEFT=10, HTRIGHT=11, HTTOP=12, HTTOPLEFT=13, HTTOPRIGHT=14,
              HTBOTTOM=15, HTBOTTOMLEFT=16, HTBOTTOMRIGHT=17;

    protected override CreateParams CreateParams {
        get {
            var parameters=base.CreateParams;
            parameters.Style|=WS_SYSMENU|WS_MINIMIZEBOX|WS_MAXIMIZEBOX;
            return parameters;
        }
    }
    [DllImport("user32.dll")]
    static extern int GetWindowLong(IntPtr window,int index);
    [DllImport("user32.dll")]
    static extern int SetWindowLong(IntPtr window,int index,int value);
    protected override void OnShown(EventArgs e) {
        base.OnShown(e);
        // Apply native sizing to the HWND only. With WS_THICKFRAME in
        // CreateParams, WinForms adds the absent border back on restore.
        const int GWL_STYLE=-16;
        SetWindowLong(Handle,GWL_STYLE,GetWindowLong(Handle,GWL_STYLE)|WS_THICKFRAME);
    }
    protected override Size SizeFromClientSize(Size size) { return size; }

    [StructLayout(LayoutKind.Sequential)]
    struct MinMaxInfo {
        internal Point reserved,maxSize,maxPosition,minTrackSize,maxTrackSize;
    }
    int HitTest(Point p) {
        if(WindowState!=FormWindowState.Maximized) {
            int edge=Math.Max(6,(int)Math.Round(7*scale));
            bool left=p.X<edge, right=p.X>=ClientSize.Width-edge;
            if(p.Y<edge)return left?HTTOPLEFT:right?HTTOPRIGHT:HTTOP;
            if(p.Y>=ClientSize.Height-edge)return left?HTBOTTOMLEFT:right?HTBOTTOMRIGHT:HTBOTTOM;
            if(left)return HTLEFT;
            if(right)return HTRIGHT;
        }
        // ChildWindowFromPoint can miss a button on a layered window.
        if(p.Y<Header*scale && !minimizeWindow.Bounds.Contains(p) &&
           !maximizeWindow.Bounds.Contains(p) && !closeWindow.Bounds.Contains(p))return HTCAPTION;
        return HTCLIENT;
    }
    protected override void WndProc(ref Message m) {
        switch(m.Msg) {
            case WM_NCCALCSIZE:
            case WM_NCPAINT:
                m.Result=IntPtr.Zero;
                return;
            case WM_NCACTIVATE:
                // Keep normal activation, but don't let DefWindowProc paint
                // WS_THICKFRAME over the artwork when focus moves to the game.
                m.LParam=new IntPtr(-1);
                break;
            case WM_NCHITTEST:
                m.Result=(IntPtr)HitTest(PointToClient(new Point(unchecked((int)m.LParam.ToInt64()))));
                return;
            case WM_NCLBUTTONDBLCLK:
                if(m.WParam==(IntPtr)HTCAPTION) {
                    ToggleMaximize();
                    return;
                }
                break;
        }
        base.WndProc(ref m);
        if(m.Msg==WM_GETMINMAXINFO) {
            // Maximized bounds are relative to this monitor, including when
            // the monitor is left of primary or the taskbar is at the top.
            var display=Screen.FromHandle(m.HWnd);
            var work=display.WorkingArea;
            var limits=(MinMaxInfo)Marshal.PtrToStructure(m.LParam,typeof(MinMaxInfo));
            limits.maxSize=new Point(work.Width,work.Height);
            limits.maxPosition=new Point(work.Left-display.Bounds.Left,work.Top-display.Bounds.Top);
            Marshal.StructureToPtr(limits,m.LParam,false);
        }
    }
}
