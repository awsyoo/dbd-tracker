"""Palette contrast and native Tk smoke checks for the Windows release workflow."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import desktop_theme as theme
import tracker
from localization import translate

def luminance(color):
    rgb=[int(color[i:i+2],16)/255 for i in (1,3,5)]
    linear=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in rgb]
    return sum(v*c for v,c in zip(linear,(.2126,.7152,.0722)))

def contrast(a,b):
    return (max(luminance(a),luminance(b))+.05)/(min(luminance(a),luminance(b))+.05)

class ThemeTests(unittest.TestCase):
    def test_important_text_contrast(self):
        pairs=[(theme.TEXT,theme.BG),(theme.MUTED,theme.BG),
               (theme.TEXT,theme.FIELD),(theme.MUTED,theme.SURFACE),
               ("#FFFFFF",theme.ACCENT),("#FFFFFF",theme.ACCENT_HOVER),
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
                    button=next(w for w in walk(root) if isinstance(w,ttk.Button) and w.cget("text")==L("Тестовый матч"))
                    button.invoke()
                    root.update()
                    review=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
                    controls=list(walk(review))
                    self.assertEqual(len([w for w in controls if type(w) is tk.Entry]),35)
                    self.assertEqual(len([w for w in controls if isinstance(w,ttk.Combobox)]),9)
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
