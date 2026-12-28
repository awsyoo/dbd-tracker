"""DBD Tracker desktop palette and standard Tk/ttk control styles."""
from __future__ import annotations

BG = "#19191C"
SIDEBAR = "#131315"
SURFACE = "#202024"
FIELD = "#29292E"
BORDER = "#3B3B42"
LINE = "#2C2C31"
TEXT = "#F1EEEA"
MUTED = "#B3AFB3"
ACCENT = "#B62D38"
ACCENT_HOVER = "#A12832"
ACCENT_DOWN = "#791B24"
FOCUS = "#DB9B91"
SELECTION = "#523138"
MISSING_BG = "#401D24"
MISSING_TEXT = "#FFB5B8"
MISSING_BORDER = "#F1747E"
UNCERTAIN_BG = "#3B301D"
UNCERTAIN_TEXT = "#F9D592"
UNCERTAIN_BORDER = "#D9A34B"
OK = "#9CD5B4"
KILLER = "#EA969B"
SURVIVOR = "#C5D0D8"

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

# Radius values in logical pixels at 96 DPI; scale with Tk's font metrics.
CONTROL_RADIUS = 8
CARD_RADIUS = 13

def rounded_surface(radius, fill, outline=None, outline_width=1):
    """A tiny antialiased RGBA nine-slice with transparent outer corners."""
    from PIL import Image, ImageDraw
    size = radius * 2 + 5
    scale = 4
    image = Image.new("RGBA", (size * scale, size * scale))
    draw = ImageDraw.Draw(image)
    edge = size * scale - 1
    draw.rounded_rectangle((0, 0, edge, edge), radius=radius * scale,
                           fill=fill, outline=outline,
                           width=outline_width * scale)
    return image.resize((size, size), Image.Resampling.LANCZOS)

def _install_rounded_elements(root, style):
    """Keep native ttk controls; replace only their background drawing.

    Tk retains mouse/keyboard interaction and accessibility semantics. A fixed
    set of images is reused for every widget; no per-widget redraw or timer.
    """
    from PIL import ImageTk
    if getattr(root, "_dbd_rounded_images", None) is not None:
        return
    ratio = max(0.85, min(2.5, float(root.tk.call("tk", "scaling")) / (96 / 72)))
    radius = max(5, round(CONTROL_RADIUS * ratio))
    card_radius = max(8, round(CARD_RADIUS * ratio))
    images = {}

    def photo(r, fill, outline=None, width=1):
        key = (r, fill, outline, width)
        if key not in images:
            images[key] = ImageTk.PhotoImage(rounded_surface(r, fill, outline, width), master=root)
        return images[key]

    def element(name, normal, variants, r=radius):
        default = photo(r, *normal)
        states = [(*spec.split(), photo(r, *colors)) for spec, colors in variants]
        style.element_create(name, "image", default, *states,
                             border=r+2, sticky="nsew", padding=0)

    def button(name, normal, hover, pressed, disabled=SURFACE):
        key = "DBD." + name + ".border"
        element(key, (normal,), [
            ("disabled", (disabled,)),
            ("pressed focus", (pressed, FOCUS, 2)),
            ("active focus", (hover, FOCUS, 2)),
            ("focus", (normal, FOCUS, 2)),
            ("pressed", (pressed,)),
            ("active", (hover,)),
        ])
        style.layout(name, [(key, {"sticky": "nswe", "children": [
            ("Button.padding", {"sticky": "nswe", "children": [
                ("Button.label", {"sticky": "nswe"})]})]})])

    button("TButton", FIELD, "#373A40", "#242428")
    button("Accent.TButton", ACCENT, ACCENT_HOVER, ACCENT_DOWN)
    button("Nav.TButton", SIDEBAR, FIELD, SURFACE, SIDEBAR)
    button("NavActive.TButton", "#36252B", "#432B32", "#523138", SIDEBAR)
    button("Tab.TButton", BG, FIELD, SURFACE, BG)
    button("TabActive.TButton", FIELD, "#373A40", "#242428")
    # Toolbar and Picker intentionally inherit TButton (same element states).
    key = "DBD.Entry.field"
    element(key, (FIELD, BORDER), [
        ("disabled", (SURFACE, BORDER)),
        ("focus", (FIELD, FOCUS, 2)),
    ])
    style.layout("TEntry", [(key, {"sticky": "nswe", "children": [
        ("Entry.padding", {"sticky": "nswe", "children": [
            ("Entry.textarea", {"sticky": "nswe"})]})]})])
    key = "DBD.Card.border"
    element(key, (SURFACE,), [], r=card_radius)
    style.layout("Card.TFrame", [(key, {"sticky": "nswe"})])
    # Keep references live for this interpreter, including future dialogs.
    root._dbd_rounded_images = images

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
    style.map("TButton",background=[("disabled",SURFACE),("pressed",BG),("active","#373A40")],
              foreground=[("disabled","#888B90")],bordercolor=[("focus",FOCUS),("active",MUTED)])
    style.configure("Accent.TButton",background=ACCENT,foreground="#FFFFFF",bordercolor=ACCENT,
                    lightcolor=ACCENT,darkcolor=ACCENT,padding=(12,7),font=("Segoe UI",10))
    style.map("Accent.TButton",background=[("disabled",SURFACE),("pressed",ACCENT_DOWN),("active",ACCENT_HOVER)],
              foreground=[("disabled","#888B90")],bordercolor=[("focus",FOCUS),("active",FOCUS)],
              lightcolor=[("active",ACCENT_HOVER)],darkcolor=[("active",ACCENT_HOVER)])
    style.configure("Picker.TButton",padding=(7,5),font=("Segoe UI",10))
    style.configure("Toolbar.TButton",padding=(12,7),font=("Segoe UI",10))
    style.configure("Nav.TButton",background=SIDEBAR,foreground=MUTED,bordercolor=SIDEBAR,borderwidth=1,
                    lightcolor=SIDEBAR,darkcolor=SIDEBAR,padding=(12,8),anchor="w",font=("Segoe UI",10))
    style.map("Nav.TButton",background=[("active",FIELD),("pressed",SURFACE)],
              foreground=[("active",TEXT)],bordercolor=[("focus",FOCUS),("active",FIELD)],
              lightcolor=[("active",FIELD)],darkcolor=[("active",FIELD)])
    style.configure("NavActive.TButton",background="#36252B",foreground="#F1B6BB",bordercolor="#36252B",borderwidth=1,
                    lightcolor="#36252B",darkcolor="#36252B",padding=(12,8),anchor="w",font=("Segoe UI Semibold",10))
    style.map("NavActive.TButton",background=[("active","#432B32")],bordercolor=[("focus",FOCUS)],
              lightcolor=[("active","#432B32")],darkcolor=[("active","#432B32")])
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
    style.configure("TEntry",fieldbackground=FIELD,foreground=TEXT,insertcolor=TEXT,
                    padding=(8,5),bordercolor=BORDER,lightcolor=FIELD,darkcolor=FIELD)
    style.map("TEntry",bordercolor=[("focus",FOCUS)],fieldbackground=[("disabled",SURFACE)])
    style.configure("TCombobox",fieldbackground=FIELD,background=FIELD,foreground=TEXT,
                    arrowcolor=MUTED,padding=(5,3),bordercolor=BORDER,lightcolor=FIELD,darkcolor=FIELD)
    style.map("TCombobox",fieldbackground=[("readonly",FIELD),("disabled",SURFACE)],
              foreground=[("readonly",TEXT),("disabled",MUTED)],
              selectbackground=[("readonly",FIELD)],selectforeground=[("readonly",TEXT)],
              bordercolor=[("focus",FOCUS)],background=[("active","#373A40")])
    style.configure("TCheckbutton",background=BG,indicatorbackground=FIELD,
                    indicatorforeground=TEXT,indicatormargin=(0,0,6,0),padding=(0,4))
    style.map("TCheckbutton",background=[("active",BG)],indicatorbackground=[("selected",ACCENT)])
    style.configure("Filter.TCheckbutton",background=BG,indicatorbackground=FIELD,
                    indicatorforeground=TEXT,indicatormargin=(0,0,8,0),padding=(7,6),anchor="w")
    style.map("Filter.TCheckbutton",background=[("active",FIELD),("focus",FIELD)],
              indicatorbackground=[("selected",ACCENT)],indicatorforeground=[("selected","#FFFFFF")])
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
    _install_rounded_elements(root, style)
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
