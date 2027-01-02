"""Palette contrast and native Tk smoke checks for the Windows release workflow."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from dbd_tracker import desktop_theme as theme
from dbd_tracker import tracker
from dbd_tracker.localization import translate

def luminance(color):
    rgb=[int(color[i:i+2],16)/255 for i in (1,3,5)]
    linear=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in rgb]
    return sum(v*c for v,c in zip(linear,(.2126,.7152,.0722)))

def contrast(a,b):
    return (max(luminance(a),luminance(b))+.05)/(min(luminance(a),luminance(b))+.05)

class ThemeTests(unittest.TestCase):
    def test_taskbar_identity_and_icon(self):
        import ctypes
        from types import SimpleNamespace
        set_id=Mock(return_value=0)
        with patch.object(sys,"platform","win32"), patch.object(ctypes,"windll",SimpleNamespace(shell32=SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=set_id)),create=True):
            theme.set_app_identity()
        set_id.assert_called_once_with(theme.APP_USER_MODEL_ID)
        window=Mock();icon=object()
        theme.set_app_icon(window,icon,"logo.ico")
        window.iconphoto.assert_called_once_with(True,icon)
        from unittest.mock import call
        self.assertEqual(window.iconbitmap.call_args_list,[call(default="logo.ico"),call("logo.ico")])

    def test_native_frame_rounding_and_caption(self):
        import ctypes
        from types import SimpleNamespace
        calls=[]
        def set_attribute(hwnd,key,data,size):
            calls.append((hwnd,key,ctypes.cast(data,ctypes.POINTER(ctypes.c_uint32)).contents.value))
            return 0
        user32=SimpleNamespace(GetAncestor=Mock(return_value=100))
        dll=SimpleNamespace(user32=user32,dwmapi=SimpleNamespace(DwmSetWindowAttribute=Mock(side_effect=set_attribute)))
        window=Mock();window.winfo_id.return_value=5
        with patch.object(sys,"platform","win32"),patch.object(ctypes,"windll",dll,create=True),patch.object(theme,"_high_contrast",return_value=False):
            theme.dark_titlebar(window,hide_caption=True)
        self.assertEqual(calls,[(100,20,1),(100,33,2),(100,35,theme._colorref(theme.BG)),(100,36,theme._colorref(theme.BG))])
        calls.clear()
        with patch.object(sys,"platform","win32"),patch.object(ctypes,"windll",dll,create=True),patch.object(theme,"_high_contrast",return_value=True):
            theme.dark_titlebar(window,hide_caption=True)
        self.assertEqual(calls,[(100,20,1),(100,33,2)])

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires a desktop display")
    def test_native_controls_and_theme_reentry(self):
        import tkinter as tk
        from tkinter import ttk
        root=tk.Tk()
        try:
            style=theme.apply_theme(root)
            # Tiny nine-slice photo elements tile pixel-by-pixel on Tk 8.6,
            # causing pathological GDI load on Windows. Do not reintroduce
            # custom image-backed surfaces for any frequently drawn control.
            native=ttk.Style(root)
            def names(layout):
                for name,options in layout:
                    yield name
                    yield from names(options.get("children",[]))
            for control in ("TButton","Accent.TButton","Nav.TButton","NavActive.TButton",
                            "Tab.TButton","TabActive.TButton","TEntry","Card.TFrame"):
                with self.subTest(control=control):
                    self.assertFalse(any(name.startswith("DBD.") for name in names(style.layout(control))))
            card=ttk.Frame(root,style="Card.TFrame",padding=12)
            card.pack(fill="both",expand=True)
            clicks=[]
            button=ttk.Button(card,text="Save",command=lambda:clicks.append(1))
            button.pack()
            entry=ttk.Entry(card)
            entry.pack()
            root.geometry("1000x600")
            root.update()
            button.invoke()
            entry.insert(0,"Test")
            self.assertEqual(clicks,[1])
            self.assertEqual(entry.get(),"Test")
            theme.apply_theme(root)
            self.assertEqual(native.theme_use(),"clam")
            self.assertFalse(any(name.startswith("DBD.") for name in names(style.layout("Card.TFrame"))))
        finally:
            root.destroy()

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires a desktop display")
    def test_input_colors_all_widget_states_and_dialogs(self):
        import tkinter as tk
        from tkinter import ttk
        root=tk.Tk()
        try:
            style=theme.apply_theme(root)
            dialog=tk.Toplevel(root)
            for parent in (root,dialog):
                for kind in (ttk.Entry,ttk.Spinbox,ttk.Combobox):
                    widget=kind(parent)
                    widget.pack()
                    widget.insert(0,"123")
                    for states,field,text in (
                        ((),theme.FIELD,theme.TEXT),
                        (("focus",),theme.FIELD,theme.TEXT),
                        (("readonly","focus"),theme.FIELD,theme.TEXT),
                        (("disabled",),theme.SURFACE,theme.MUTED),
                    ):
                        with self.subTest(kind=kind.__name__,states=states):
                            self.assertEqual(style.lookup(widget.winfo_class(),"fieldbackground",states),field)
                            self.assertEqual(style.lookup(widget.winfo_class(),"foreground",states),text)
                            self.assertGreaterEqual(contrast(text,field),4.5)
                    self.assertEqual(widget.get(),"123")
                    self.assertEqual(style.lookup(widget.winfo_class(),"selectforeground",("focus",)),theme.TEXT)
                    self.assertEqual(style.lookup(widget.winfo_class(),"selectbackground",("focus",)),theme.SELECTION)
                for kind in (tk.Entry,tk.Spinbox,tk.Text,tk.Listbox):
                    widget=kind(parent)
                    self.assertEqual(widget.cget("background"),theme.FIELD)
                    self.assertEqual(widget.cget("foreground"),theme.TEXT)
                    self.assertEqual(widget.cget("selectforeground"),theme.TEXT)
                combo=ttk.Combobox(parent,values=("Choice",))
                popdown=root.tk.call("ttk::combobox::PopdownWindow",str(combo))
                listbox=popdown+".f.l"
                self.assertEqual(root.tk.call(listbox,"cget","-background"),theme.FIELD)
                self.assertEqual(root.tk.call(listbox,"cget","-foreground"),theme.TEXT)
            root.update_idletasks()
        finally:
            root.destroy()

    def test_important_text_contrast(self):
        pairs=[(theme.TEXT,theme.BG),(theme.MUTED,theme.BG),
               (theme.TEXT,theme.FIELD),(theme.MUTED,theme.SURFACE),
               (theme.ACCENT_TEXT,theme.ACCENT),(theme.ACCENT_TEXT,theme.ACCENT_HOVER),
               (theme.OK,theme.BG),(theme.KILLER,theme.BG),
               (theme.TEXT,theme.SELECTION)]
        pairs.extend((fg,bg) for bg,_,fg in theme.WARNING.values())
        for fg,bg in pairs:
            with self.subTest(fg=fg,bg=bg):
                self.assertGreaterEqual(contrast(fg,bg),4.5)
        for bg,border,_ in theme.WARNING.values():
            self.assertGreaterEqual(contrast(border,bg),3)

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires a desktop display")
    def test_native_review_and_settings_both_languages(self):
        import tkinter as tk
        from tkinter import ttk
        def walk(w):
            for child in w.winfo_children():
                yield child
                yield from walk(child)
        for lang in ("ru","en"):
            with self.subTest(language=lang), tempfile.TemporaryDirectory() as d:
                cfg={**tracker.DEFAULT_CONFIG,"my_nickname":"TestUser","language":lang}
                real_store=tracker.Store(Path(d)/"db.sqlite")
                store=Mock(wraps=real_store);store.path=real_store.path;store.list_matches.return_value=[]
                L=lambda t:translate(lang,t)
                def driver(root,open_demo,edit_settings):
                    errors=[]
                    root.report_callback_exception=lambda *exc:errors.append(exc)
                    root.update()
                    self.assertEqual(root.cget("bg"),theme.BG)
                    self.assertEqual(root.title(),"DBD Tracker")
                    button=next(w for w in walk(root) if isinstance(w,ttk.Button) and w.cget("text")==L("Тестовый матч"))
                    button.invoke()
                    root.update()
                    review=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
                    controls=list(walk(review))
                    self.assertEqual(len([w for w in controls if type(w) is tk.Entry]),35)
                    self.assertEqual(len([w for w in controls if isinstance(w,ttk.Combobox)]),10)
                    self.assertTrue(any(type(w) is tk.Entry and w.cget("background")==theme.MISSING_BG for w in controls))
                    selectors=[w for w in controls if isinstance(w,ttk.Button) and w.cget("style")=="Picker.TButton"]
                    self.assertEqual(len(selectors),20)
                    selectors[0].invoke()
                    root.update()
                    self.assertTrue(any(isinstance(w,tk.Listbox) for w in walk(review)))
                    selectors[0].invoke()
                    save=next(w for w in controls if isinstance(w,ttk.Button) and w.cget("text")==L("Пробное сохранение (Ctrl+Enter)"))
                    self.assertTrue(save.winfo_ismapped())
                    save.invoke()
                    root.update()
                    self.assertFalse(any(isinstance(w,tk.Toplevel) for w in root.winfo_children()))
                    # Open the actual modal settings dialog, then cancel it.
                    observed=[]
                    def cancel_settings():
                        dialogs=[w for w in root.winfo_children() if isinstance(w,tk.Toplevel)]
                        if not dialogs:return
                        dialog=dialogs[0]
                        observed.append(dialog.cget("bg"))
                        dialog.destroy()
                    root.after(250,cancel_settings)
                    edit_settings()
                    self.assertEqual(observed,[theme.BG])
                    self.assertFalse(errors,errors)
                with patch.object(tracker,"APP_HOME",Path(d)),patch.object(tracker,"DATA",Path(d)/"data"),patch.object(tracker,"CONFIG",Path(d)/"config.json"),patch.object(tracker,"sync_google") as sync:
                    tracker.run_gui(cfg,store,preview_driver=driver)
                    store.add.assert_not_called()
                    store.export.assert_not_called()
                    sync.assert_not_called()

if __name__=="__main__":
    unittest.main()
