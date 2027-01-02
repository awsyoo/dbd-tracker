"""DBD Tracker desktop palette and standard Tk/ttk control styles."""
from __future__ import annotations

BG = "#101114"
SIDEBAR = "#16171B"
SURFACE = "#16171B"
FIELD = "#1D1F25"
HOVER = "#292C34"
BORDER = "#343740"
LINE = "#292C34"
TEXT = "#EDEEF2"
MUTED = "#9CA3AF"
ACCENT = "#9B87F5"
ACCENT_HOVER = "#B4A3FF"
ACCENT_DOWN = "#8873DE"
ACCENT_TEXT = "#101114"
FOCUS = ACCENT
SELECTION = "#37314F"
NAV_ACTIVE = "#302843"
MISSING_BG = "#401D24"
MISSING_TEXT = "#F87171"
MISSING_BORDER = "#F87171"
UNCERTAIN_BG = "#3B301D"
UNCERTAIN_TEXT = "#FBBF24"
UNCERTAIN_BORDER = "#FBBF24"
OK = "#4ADE80"
KILLER = "#F87171"
SURVIVOR = "#CBD5E1"
INFO = "#60A5FA"
SPACING = (4, 8, 12, 16, 24, 32, 48)
FONT = "Segoe UI"

WARNING = {
    "missing": (MISSING_BG, MISSING_BORDER, MISSING_TEXT),
    "uncertain": (UNCERTAIN_BG, UNCERTAIN_BORDER, UNCERTAIN_TEXT),
}

APP_USER_MODEL_ID = "DBDTracker.Desktop"

def set_app_identity():
    """Give the running Windows application its own taskbar group, not Python's."""
    import ctypes
    import sys
    if sys.platform != "win32":
        return
    try:
        set_id = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
        set_id.argtypes = [ctypes.c_wchar_p]
        set_id.restype = ctypes.c_long
        set_id(APP_USER_MODEL_ID)
    except (AttributeError, OSError):
        pass

def set_app_icon(window, image, ico_path):
    """Set both the explicit window icon and the default for future dialogs."""
    import tkinter as tk
    window.iconphoto(True, image)
    try:
        window.iconbitmap(default=str(ico_path))
        window.iconbitmap(str(ico_path))
    except tk.TclError:
        # Non-Windows Tk and older builds still have the PNG icon.
        pass

def _colorref(value):
    r,g,b = (int(value[i:i+2],16) for i in (1,3,5))
    return r | (g << 8) | (b << 16)

def _high_contrast(user32):
    import ctypes
    from ctypes import wintypes
    class HighContrast(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwFlags", wintypes.DWORD),
                    ("lpszDefaultScheme", wintypes.LPWSTR)]
    settings = HighContrast()
    settings.cbSize = ctypes.sizeof(settings)
    query = user32.SystemParametersInfoW
    query.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
    query.restype = wintypes.BOOL
    # Preserve the accessible system caption if the query itself fails.
    return not query(0x0042, settings.cbSize, ctypes.byref(settings), 0) or bool(settings.dwFlags & 1)

def dark_titlebar(window, *, hide_caption=False):
    """Style the native frame; keep resizing, system buttons and Windows Snap."""
    import ctypes
    import sys
    if sys.platform != "win32":
        return
    try:
        window.update_idletasks()
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        get_ancestor = user32.GetAncestor
        get_ancestor.argtypes = [wintypes.HWND, wintypes.UINT]
        get_ancestor.restype = wintypes.HWND
        hwnd = get_ancestor(window.winfo_id(), 2) or window.winfo_id()
        set_attribute = ctypes.windll.dwmapi.DwmSetWindowAttribute
        set_attribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        set_attribute.restype = ctypes.c_long
        def attribute(key, value):
            data = ctypes.c_uint32(value)
            return set_attribute(hwnd, key, ctypes.byref(data), ctypes.sizeof(data)) == 0
        if not attribute(20, 1):
            attribute(19, 1)
        # Windows 11 DWM draws native rounded corners only when appropriate.
        attribute(33, 2)
        if hide_caption and not _high_contrast(user32):
            color = _colorref(BG)
            # Keep the actual window title for taskbar/Alt+Tab/accessibility.
            # If unsupported, keep the normal native title and controls.
            if attribute(35, color):
                attribute(36, color)
    except (AttributeError, OSError):
        pass

# Use native clam drawing for large surfaces and interactive controls.
# Tk 8.6 tiles image elements, rather than stretching them. A 1-pixel
# nine-slice centre makes a large card issue hundreds of thousands of
# individual image draws, particularly costly on the Windows GDI backend.
# Native DWM window corners and fixed-size icons are independent of this.

def apply_theme(root):
    import tkinter as tk
    from tkinter import ttk, font
    root.configure(bg=BG)
    for name in ("TkDefaultFont","TkTextFont","TkMenuFont","TkHeadingFont"):
        if name in font.names(root):font.nametofont(name,root=root).configure(family="Segoe UI",size=10)
    # Classic controls (including the native combobox list).
    for pattern,value in {
        "*Background": BG, "*Foreground": TEXT, "*insertBackground": TEXT,
        "*selectBackground": SELECTION, "*selectForeground": TEXT,
        "*Listbox.background": FIELD, "*Listbox.foreground": TEXT,
        "*Listbox.selectBackground": SELECTION, "*Listbox.selectForeground": TEXT,
        "*Listbox.highlightThickness": 0, "*Entry.background": FIELD,
        "*Entry.foreground": TEXT, "*Entry.relief": "flat",
        "*Entry.highlightBackground": BORDER, "*Entry.highlightColor": FOCUS,
        "*Entry.highlightThickness": 1,
        # Native Tk fields and the combobox dropdown inherit these options.
        "*Entry.readonlyBackground": FIELD, "*Entry.disabledBackground": SURFACE,
        "*Entry.disabledForeground": MUTED, "*Entry.insertBackground": TEXT,
        "*Spinbox.background": FIELD, "*Spinbox.foreground": TEXT,
        "*Spinbox.readonlyBackground": FIELD, "*Spinbox.disabledBackground": SURFACE,
        "*Spinbox.disabledForeground": MUTED, "*Spinbox.insertBackground": TEXT,
        "*Spinbox.buttonBackground": FIELD, "*Spinbox.highlightBackground": BORDER,
        "*Spinbox.highlightColor": FOCUS, "*Spinbox.highlightThickness": 1,
        "*Text.background": FIELD, "*Text.foreground": TEXT,
        "*Text.insertBackground": TEXT, "*Text.selectBackground": SELECTION,
        "*Text.selectForeground": TEXT,
        "*TCombobox*Listbox.background": FIELD, "*TCombobox*Listbox.foreground": TEXT,
        "*TCombobox*Listbox.selectBackground": SELECTION,
        "*TCombobox*Listbox.selectForeground": TEXT,
    }.items():
        root.option_add(pattern,value)
    style=ttk.Style(root)
    style.theme_use("clam")
    style.configure(".",background=BG,foreground=TEXT,font=("Segoe UI",10),
                    bordercolor=BORDER,lightcolor=BORDER,darkcolor=BORDER,
                    focuscolor=FOCUS,selectbackground=SELECTION,selectforeground=TEXT)
    style.configure("TFrame",background=BG)
    style.configure("Surface.TFrame",background=SURFACE)
    style.configure("Card.TFrame",background=SURFACE)
    style.configure("Sidebar.TFrame",background=SIDEBAR)
    style.configure("Sidebar.TLabel",background=SIDEBAR,foreground=TEXT)
    style.configure("SidebarMuted.TLabel",background=SIDEBAR,foreground=MUTED)
    style.configure("Brand.TLabel",background=SIDEBAR,foreground=TEXT,font=("Segoe UI Semibold",12))
    style.configure("TLabel",background=BG,foreground=TEXT)
    style.configure("Muted.TLabel",foreground=MUTED)
    style.configure("Surface.TLabel",background=SURFACE)
    style.configure("SurfaceMuted.TLabel",background=SURFACE,foreground=MUTED)
    style.configure("Heading.TLabel",font=("Segoe UI Semibold",20))
    style.configure("Metric.TLabel",font=("Segoe UI Semibold",24))
    style.configure("SurfaceHeading.TLabel",background=SURFACE,foreground=TEXT,font=("Segoe UI Semibold",12))
    style.configure("Shortcut.TLabel",background=FIELD,foreground=TEXT,font=("Segoe UI Semibold",17),padding=(11,6))
    style.configure("Section.TLabel",font=("Segoe UI",11,"bold"))
    style.configure("Column.TLabel",font=("Segoe UI",9,"bold"),foreground=MUTED)
    style.configure("TSeparator",background=LINE)
    style.configure("TButton",background=FIELD,foreground=TEXT,bordercolor=FIELD,borderwidth=1,
                    lightcolor=FIELD,darkcolor=FIELD,padding=(12,7),relief="flat",font=("Segoe UI",10))
    style.map("TButton",background=[("disabled",SURFACE),("pressed",BG),("active",HOVER)],
              foreground=[("disabled",MUTED)],bordercolor=[("focus",FOCUS),("active",MUTED)])
    style.configure("Accent.TButton",background=ACCENT,foreground=ACCENT_TEXT,bordercolor=ACCENT,
                    lightcolor=ACCENT,darkcolor=ACCENT,padding=(12,7),font=("Segoe UI",10))
    style.map("Accent.TButton",background=[("disabled",SURFACE),("pressed",ACCENT_DOWN),("active",ACCENT_HOVER)],
              foreground=[("disabled",MUTED)],bordercolor=[("focus",FOCUS),("active",FOCUS)],
              lightcolor=[("active",ACCENT_HOVER)],darkcolor=[("active",ACCENT_HOVER)])
    style.configure("Picker.TButton",padding=(7,5),font=("Segoe UI",10))
    style.configure("Toolbar.TButton",padding=(12,7),font=("Segoe UI",10))
    style.configure("Nav.TButton",background=SIDEBAR,foreground=MUTED,bordercolor=SIDEBAR,borderwidth=1,
                    lightcolor=SIDEBAR,darkcolor=SIDEBAR,padding=(12,8),anchor="w",font=("Segoe UI",10))
    style.map("Nav.TButton",background=[("active",FIELD),("pressed",SURFACE)],
              foreground=[("active",TEXT)],bordercolor=[("focus",FOCUS),("active",FIELD)],
              lightcolor=[("active",FIELD)],darkcolor=[("active",FIELD)])
    style.configure("NavActive.TButton",background=NAV_ACTIVE,foreground=TEXT,bordercolor=NAV_ACTIVE,borderwidth=1,
                    lightcolor=NAV_ACTIVE,darkcolor=NAV_ACTIVE,padding=(12,8),anchor="w",font=("Segoe UI Semibold",10))
    style.map("NavActive.TButton",background=[("active",SELECTION)],bordercolor=[("focus",FOCUS)],
              lightcolor=[("active",SELECTION)],darkcolor=[("active",SELECTION)])
    style.configure("Tab.TButton",background=BG,foreground=MUTED,bordercolor=BG,lightcolor=BG,darkcolor=BG,padding=(12,7))
    style.map("Tab.TButton",background=[("active",FIELD)],foreground=[("active",TEXT)],bordercolor=[("focus",FOCUS)])
    style.configure("TabActive.TButton",background=FIELD,foreground=TEXT,bordercolor=FIELD,lightcolor=FIELD,darkcolor=FIELD,padding=(12,7),font=("Segoe UI Semibold",10))
    style.map("TabActive.TButton",bordercolor=[("focus",FOCUS)],background=[("active",FIELD)])
    style.configure("Settings.TNotebook",background=BG,borderwidth=0,tabmargins=(0,0,0,4))
    style.configure("Settings.TNotebook.Tab",background=BG,foreground=MUTED,padding=(12,7),
                    bordercolor=BG,lightcolor=BG,darkcolor=BG)
    style.map("Settings.TNotebook.Tab",background=[("selected",FIELD),("active",SURFACE)],
              foreground=[("selected",TEXT),("active",TEXT)])
    style.configure("Capture.Horizontal.TScale",background=ACCENT,troughcolor=FIELD,bordercolor=BG,
                    lightcolor=ACCENT,darkcolor=ACCENT)
    style.map("Capture.Horizontal.TScale",background=[("active",ACCENT_HOVER)])
    # The clam defaults include white field surfaces for some widget states.
    # Explicit state maps override those defaults in every page and child dialog.
    for name in ("TEntry","TSpinbox","TCombobox"):
        style.configure(name,fieldbackground=FIELD,background=FIELD,foreground=TEXT,
                        insertcolor=TEXT,selectbackground=SELECTION,selectforeground=TEXT,
                        arrowcolor=TEXT,padding=(8,5),bordercolor=BORDER,
                        lightcolor=FIELD,darkcolor=FIELD)
        style.map(name,
                  fieldbackground=[("disabled",SURFACE),("readonly",FIELD),("!disabled",FIELD)],
                  foreground=[("disabled",MUTED),("!disabled",TEXT)],
                  selectbackground=[("disabled",SURFACE),("!disabled",SELECTION)],
                  selectforeground=[("disabled",MUTED),("!disabled",TEXT)],
                  bordercolor=[("focus",FOCUS),("!focus",BORDER)],
                  background=[("disabled",SURFACE),("active",HOVER),("!disabled",FIELD)],
                  arrowcolor=[("disabled",MUTED),("!disabled",TEXT)],
                  lightcolor=[("disabled",SURFACE),("!disabled",FIELD)],
                  darkcolor=[("disabled",SURFACE),("!disabled",FIELD)])
    style.configure("TLabelframe",background=BG,bordercolor=BORDER,lightcolor=BORDER,darkcolor=BORDER)
    style.configure("TLabelframe.Label",background=BG,foreground=TEXT)
    style.configure("TNotebook",background=BG,bordercolor=BORDER)
    style.configure("TNotebook.Tab",background=BG,foreground=MUTED,padding=(12,7))
    style.map("TNotebook.Tab",background=[("selected",FIELD),("active",HOVER)],foreground=[("selected",TEXT),("active",TEXT)])
    style.configure("TRadiobutton",background=BG,foreground=TEXT,indicatorbackground=FIELD,indicatorforeground=TEXT)
    style.map("TRadiobutton",indicatorbackground=[("selected",ACCENT)],foreground=[("disabled",MUTED)])
    style.configure("TProgressbar",background=ACCENT,troughcolor=FIELD,bordercolor=BORDER,lightcolor=ACCENT,darkcolor=ACCENT)
    style.configure("Danger.TButton",background=MISSING_BG,foreground=MISSING_TEXT,bordercolor=MISSING_BORDER)
    style.map("Danger.TButton",background=[("disabled",SURFACE),("active","#52252C")],foreground=[("disabled",MUTED)])
    style.configure("TCheckbutton",background=BG,indicatorbackground=FIELD,
                    indicatorforeground=TEXT,indicatormargin=(0,0,6,0),padding=(0,4))
    style.map("TCheckbutton",background=[("active",BG)],indicatorbackground=[("selected",ACCENT)])
    style.configure("Filter.TCheckbutton",background=BG,indicatorbackground=FIELD,
                    indicatorforeground=TEXT,indicatormargin=(0,0,8,0),padding=(7,6),anchor="w")
    style.map("Filter.TCheckbutton",background=[("active",FIELD),("focus",FIELD)],
              indicatorbackground=[("selected",ACCENT)],indicatorforeground=[("selected",ACCENT_TEXT)])
    for name in ("Vertical.TScrollbar","Horizontal.TScrollbar"):
        style.configure(name,background="#54575F",troughcolor=BG,bordercolor=BG,
                        lightcolor="#54575F",darkcolor="#54575F",arrowcolor=MUTED)
        style.map(name,background=[("active","#777B85")])
    style.configure("Treeview",background=BG,fieldbackground=BG,foreground=TEXT,
                    rowheight=34,bordercolor=BG,lightcolor=BG,darkcolor=BG,borderwidth=0)
    style.configure("Treeview.Heading",background=SURFACE,foreground=MUTED,
                    font=("Segoe UI Semibold",9),padding=(8,8),bordercolor=SURFACE,borderwidth=0,
                    lightcolor=SURFACE,darkcolor=SURFACE)
    style.map("Treeview",background=[("selected",SELECTION)],foreground=[("selected",TEXT)])
    style.map("Treeview.Heading",background=[("active",FIELD)])
    dark_titlebar(root)
    return style

def entry_warning(entry, warning):
    background,border,foreground=WARNING.get(warning,(FIELD,BORDER,TEXT))
    entry.configure(background=background,foreground=foreground,insertbackground=foreground,
                    relief="flat",highlightthickness=2,
                    highlightbackground=border,highlightcolor=FOCUS)

def page_window(parent, title, size, minimum, embedded=False):
    """Use a native child frame in the workspace, a window for independent previews."""
    import tkinter as tk
    from tkinter import ttk
    if embedded:
        return ttk.Frame(parent)
    win=tk.Toplevel(parent)
    win.title(title);win.configure(bg=BG)
    win.geometry(f"{min(size[0],win.winfo_screenwidth()-40)}x{min(size[1],win.winfo_screenheight()-90)}")
    win.minsize(min(minimum[0],win.winfo_screenwidth()-60),min(minimum[1],win.winfo_screenheight()-100))
    dark_titlebar(win)
    return win
