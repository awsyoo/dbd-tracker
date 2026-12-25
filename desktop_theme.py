"""DBD Tracker desktop palette and standard Tk/ttk control styles."""
from __future__ import annotations

BG = "#121316"
SURFACE = "#1B1D21"
FIELD = "#24272C"
BORDER = "#53565D"
LINE = "#34363C"
TEXT = "#F1EBE3"
MUTED = "#B8B5B3"
ACCENT = "#B7242D"
ACCENT_HOVER = "#96212A"
ACCENT_DOWN = "#791B24"
FOCUS = "#DB9B91"
SELECTION = "#74404A"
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

def dark_titlebar(window):
    """Use the Windows dark title bar when supported; retain native chrome."""
    import ctypes
    import sys
    if sys.platform != "win32":
        return
    try:
        window.update_idletasks()
        from ctypes import wintypes
        get_parent = ctypes.windll.user32.GetParent
        get_parent.argtypes = [wintypes.HWND]
        get_parent.restype = wintypes.HWND
        hwnd = get_parent(window.winfo_id()) or window.winfo_id()
        enabled = ctypes.c_int(1)
        dwm = ctypes.windll.dwmapi
        if dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 20, ctypes.byref(enabled), ctypes.sizeof(enabled)):
            dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 19, ctypes.byref(enabled), ctypes.sizeof(enabled))
    except (AttributeError, OSError):
        pass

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
    style.configure("TLabel",background=BG,foreground=TEXT)
    style.configure("Muted.TLabel",foreground=MUTED)
    style.configure("Surface.TLabel",background=SURFACE)
    style.configure("SurfaceMuted.TLabel",background=SURFACE,foreground=MUTED)
    style.configure("Heading.TLabel",font=("Segoe UI",19,"bold"))
    style.configure("Section.TLabel",font=("Segoe UI",11,"bold"))
    style.configure("Column.TLabel",font=("Segoe UI",9,"bold"),foreground=MUTED)
    style.configure("TSeparator",background=LINE)
    style.configure("TButton",background=FIELD,foreground=TEXT,bordercolor=BORDER,
                    lightcolor=FIELD,darkcolor=FIELD,padding=(12,7),relief="flat")
    style.map("TButton",background=[("disabled",SURFACE),("pressed",BG),("active","#373A40")],
              foreground=[("disabled","#888B90")],bordercolor=[("focus",FOCUS),("active",MUTED)])
    style.configure("Accent.TButton",background=ACCENT,foreground="#FFFFFF",bordercolor=ACCENT,
                    lightcolor=ACCENT,darkcolor=ACCENT,padding=(17,9),font=("Segoe UI",10,"bold"))
    style.map("Accent.TButton",background=[("disabled",SURFACE),("pressed",ACCENT_DOWN),("active",ACCENT_HOVER)],
              foreground=[("disabled","#888B90")],bordercolor=[("focus",FOCUS),("active",FOCUS)],
              lightcolor=[("active",ACCENT_HOVER)],darkcolor=[("active",ACCENT_HOVER)])
    style.configure("Picker.TButton",padding=(5,2),font=("Segoe UI",10))
    style.configure("Toolbar.TButton",padding=(10,6),font=("Segoe UI",9))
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
    for name in ("Vertical.TScrollbar","Horizontal.TScrollbar"):
        style.configure(name,background="#54575F",troughcolor=BG,bordercolor=BG,
                        lightcolor="#54575F",darkcolor="#54575F",arrowcolor=MUTED)
        style.map(name,background=[("active","#777B85")])
    style.configure("Treeview",background=BG,fieldbackground=BG,foreground=TEXT,
                    rowheight=32,bordercolor=BORDER,lightcolor=BG,darkcolor=BG)
    style.configure("Treeview.Heading",background=SURFACE,foreground=MUTED,
                    font=("Segoe UI",10,"bold"),padding=(6,8),bordercolor=LINE,
                    lightcolor=SURFACE,darkcolor=SURFACE)
    style.map("Treeview",background=[("selected",SELECTION)],foreground=[("selected",TEXT)])
    style.map("Treeview.Heading",background=[("active",FIELD)])
    dark_titlebar(root)
    return style

def entry_warning(entry, warning):
    background,border,foreground=WARNING.get(warning,(FIELD,BORDER,TEXT))
    entry.configure(background=background,foreground=foreground,insertbackground=foreground,
                    relief="flat",highlightthickness=2 if warning else 1,
                    highlightbackground=border,highlightcolor=FOCUS)
