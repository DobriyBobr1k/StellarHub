"""Custom window frame: no Windows title bar, but with native move, resize, maximize and snap.
Windows' own loops are used (WM_NCLBUTTONDOWN with HTCAPTION / HTLEFT...) so moving and resizing
are as smooth as in a normal window."""
import ctypes
import threading
from ctypes import wintypes

user32 = ctypes.windll.user32
dwmapi = ctypes.windll.dwmapi
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

WM_NCLBUTTONDOWN = 0x00A1
WM_SETICON = 0x0080
ICON_SMALL, ICON_BIG = 0, 1
IMAGE_ICON, LR_LOADFROMFILE = 1, 0x10
SM_CXICON, SM_CXSMICON = 11, 49
_ICONS = []  # HICONs the window keeps using: never freed for the life of the process
HT = {"move": 2, "w": 10, "e": 11, "n": 12, "nw": 13, "ne": 14, "s": 15, "sw": 16, "se": 17}
DWMWA_WINDOW_CORNER_PREFERENCE, DWMWA_BORDER_COLOR = 33, 34
ROUND, NO_ROUND = 2, 1
BORDER = 0x00382A1E  # #1E2A38 in BGR: a subtle edge around the window
BORDER_LIGHT = 0x00E8DCD5  # #D5DCE8 in BGR: the same edge in light mode (3.0.0)
BORDER_NONE = 0xFFFFFFFE


def _dwm(hwnd, attr, value):
    v = ctypes.c_int(value)
    try:
        dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), 4)
    except Exception:
        pass


def _crisp_icons(hwnd, path):
    """WM_SETICON with the hand-tuned frame for the taskbar's own size (System.Drawing's Icon picks one frame and
    Windows scales it). LoadImage reads the .ico, whose frames are PNG, which System.Drawing.Icon cannot use."""
    u32 = ctypes.WinDLL("user32")  # own instance: the shared one carries chrome's own prototypes
    load = u32.LoadImageW
    load.restype = ctypes.c_void_p
    load.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint)
    u32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    for which, metric in ((ICON_BIG, SM_CXICON), (ICON_SMALL, SM_CXSMICON)):
        size = u32.GetSystemMetrics(metric) or (32 if which == ICON_BIG else 16)
        h = load(None, path, IMAGE_ICON, size, size, LR_LOADFROMFILE)
        if h:
            _ICONS.append(h)
            u32.SendMessageW(hwnd, WM_SETICON, which, h)


class Chrome:
    def __init__(self, window, on_state=None):
        self.window = window
        self.max = False
        self.normal = None  # (x, y, w, h) before maximizing
        self.on_state = on_state or (lambda maxed: None)
        self._guard = False
        self.light = False  # light mode (3.0.0): a light edge; set_light() follows SH.applyMode

    @property
    def border(self):
        return BORDER_LIGHT if self.light else BORDER

    def set_light(self, light):
        """Light or dark edge (Api.set_color_mode). None while maximized: there is no edge then."""
        self.light = bool(light)
        if getattr(self, "_done", False) and not self.max:
            self._ui(lambda: _dwm(self.hwnd, DWMWA_BORDER_COLOR, self.border))

    # ---------- utilities ----------
    @property
    def form(self):
        return self.window.native

    @property
    def hwnd(self):
        return self.form.Handle.ToInt32()

    def _ui(self, fn, wait=False):
        from System import Action
        (self.form.Invoke if wait else self.form.BeginInvoke)(Action(fn))

    def _work_area(self):
        from System.Windows.Forms import Screen
        return Screen.FromHandle(self.form.Handle).WorkingArea

    # ---------- when shown ----------
    def setup(self, start_max=True):
        if getattr(self, "_done", False):
            return
        self._done = True

        def go():
            _dwm(self.hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ROUND)
            _dwm(self.hwnd, DWMWA_BORDER_COLOR, self.border)
            from System import EventHandler
            self.form.Resize += EventHandler(self._on_resize)
            if start_max:
                self._maximize()
        self._ui(go)
        # off the start path: drawing the .ico costs ~0.5 s the first time, and the window must not wait for it
        threading.Thread(target=self._load_icon, daemon=True, name="window-icon").start()

    def _load_icon(self):
        try:
            from . import icon
            self.set_icon(icon.ensure_ico())
        except Exception as e:
            print("window icon:", e)  # Python's icon is a cosmetic loss, never a reason not to start

    def set_icon(self, path):
        """StellarHub's own icon on the taskbar button, Alt-Tab and the window. System.Drawing keeps it through a
        handle recreation; the WM_SETICONs after it use the frame drawn for the taskbar's exact size."""
        def go():
            try:
                import clr
                clr.AddReference("System.Drawing")
                from System.Drawing import Icon
                self.form.ShowIcon = True  # a frameless window draws no caption: this only makes the icon stick
                self._icon = Icon(path)
                self.form.Icon = self._icon
                _crisp_icons(self.hwnd, path)
            except Exception as e:
                print("window icon:", e)
        self._ui(go)

    def _on_resize(self, sender, args):
        """Windows snap (drag to the top, Win+↑) does a "real" maximize that would cover the taskbar:
        it is turned into our own maximize, which respects the work area."""
        from System.Windows.Forms import FormWindowState
        if self._guard:
            return
        if self.form.WindowState == FormWindowState.Maximized:
            self._guard = True
            try:
                b = self.form.RestoreBounds
                self.form.WindowState = FormWindowState.Normal
                self.normal = (b.X, b.Y, b.Width, b.Height)
                self._maximize(keep_normal=True)
            finally:
                self._guard = False

    def _maximize(self, keep_normal=False):
        wa = self._work_area()
        if not keep_normal or self.normal is None:
            b = self.form.Bounds
            if not self.max:
                self.normal = (b.X, b.Y, b.Width, b.Height)
        self._guard = True
        try:
            self.form.SetBounds(wa.X, wa.Y, wa.Width, wa.Height)
        finally:
            self._guard = False
        self.max = True
        _dwm(self.hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, NO_ROUND)
        _dwm(self.hwnd, DWMWA_BORDER_COLOR, BORDER_NONE)
        self.on_state(True)

    def _restore(self, center_on_cursor=False):
        wa = self._work_area()
        x, y, w, h = self.normal or (wa.X + wa.Width // 8, wa.Y + wa.Height // 10, wa.Width * 3 // 4, wa.Height * 4 // 5)
        if center_on_cursor:
            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            x = max(wa.X, min(pt.x - w // 2, wa.X + wa.Width - w))
            y = max(wa.Y, pt.y - 22)
        self._guard = True
        try:
            self.form.SetBounds(x, y, w, h)
        finally:
            self._guard = False
        self.max = False
        _dwm(self.hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ROUND)
        _dwm(self.hwnd, DWMWA_BORDER_COLOR, self.border)
        self.on_state(False)

    # ---------- actions called by the UI ----------
    @staticmethod
    def _button_down():
        """Windows' move/resize loop must only start while the button is still down;
        if it was already released, the window would stick to the cursor."""
        return bool(user32.GetAsyncKeyState(0x01) & 0x8000)

    def drag(self):
        def go():
            if not self._button_down():
                return
            if self.max:
                self._restore(center_on_cursor=True)
            user32.ReleaseCapture()
            user32.SendMessageW(self.hwnd, WM_NCLBUTTONDOWN, HT["move"], 0)
        self._ui(go)

    def resize(self, edge):
        if self.max or edge not in HT or edge == "move":
            return

        def go():
            if not self._button_down():
                return
            user32.ReleaseCapture()
            user32.SendMessageW(self.hwnd, WM_NCLBUTTONDOWN, HT[edge], 0)
        self._ui(go)

    def toggle_max(self):
        self._ui(lambda: self._restore() if self.max else self._maximize(), wait=True)
        return self.max

    def minimize(self):
        self.window.minimize()
