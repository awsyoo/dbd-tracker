"""Command discovery and native single-window workspace regressions."""
import os
import faulthandler
import sys
import unittest
from unittest.mock import Mock, patch
from dbd_tracker.desktop_shell import Command, search_commands, Workspace, palette_bounds
from dbd_tracker import desktop_theme as theme


class WorkspaceSearchTests(unittest.TestCase):
    def test_palette_stays_on_secondary_monitor(self):
        for monitor,owner in (((-1920,0,0,1040),(-1800,100,1000,700)),((0,-1080,1920,0),(300,-1000,1000,700)),((0,0,800,600),(650,500,500,500))):
            x,y,w,h=palette_bounds(owner,monitor)
            self.assertGreaterEqual(x,monitor[0]);self.assertGreaterEqual(y,monitor[1])
            self.assertLessEqual(x+w,monitor[2]);self.assertLessEqual(y+h,monitor[3])


    def test_search_is_case_insensitive_and_accepts_aliases(self):
        commands = [
            Command("history", "История матчей", Mock(), ("Match history", "matches")),
            Command("perks", "Перки и билды", Mock(), ("Perks & builds",)),
        ]
        self.assertEqual(search_commands(commands, "MATCH hist"), commands[:1])
        self.assertEqual(search_commands(commands, "ПЕРКИ"), commands[1:])
        self.assertEqual(search_commands(commands, "nonexistent"), [])
        self.assertEqual(search_commands(commands, " "), commands)

    @unittest.skipUnless(sys.platform == "win32" or os.environ.get("DISPLAY"), "Requires desktop")
    def test_sidebar_switch_and_command_palette(self):
        import tkinter as tk
        from tkinter import ttk
        faulthandler.dump_traceback_later(45, exit=True)
        self.addCleanup(faulthandler.cancel_dump_traceback_later)
        root = tk.Tk()
        try:
            theme.apply_theme(root)
            root.geometry("1024x650")
            status = tk.StringVar(value="Ready")
            allowed = [True]
            ws = Workspace(root, lambda s: s, "", "0.5.0", status, tk.StringVar(), lambda: allowed[0])
            update=Mock()
            ws.install_updates(update)
            root.update()
            self.assertTrue(ws.update_button.winfo_ismapped())
            self.assertEqual(ws.update_button.cget("text"),"")
            self.assertEqual(ws.update_tip.text,"Проверить обновления")
            ws.update_button.invoke()
            update.assert_called_once()
            ws.set_update_checking(True)
            self.assertTrue(ws.update_button.instate(["disabled"]))
            ws.set_update_checking(False)
            first = ttk.Frame(ws.content)
            second = ttk.Frame(ws.content)
            value = tk.StringVar(value="persistent")
            ttk.Entry(first, textvariable=value).pack()
            ws.add_nav("overview", "Overview", lambda: ws.show("overview", first), shortcut="Ctrl+1")
            ws.add_nav("history", "History", lambda: ws.show("history", second), ("История",), "Ctrl+2")
            ws.nav["overview"][0].invoke()
            root.update()
            self.assertTrue(first.winfo_ismapped())
            ws.nav["history"][0].invoke()
            root.update()
            self.assertFalse(first.winfo_ismapped())
            self.assertTrue(second.winfo_ismapped())
            ws.nav["overview"][0].invoke()
            root.update()
            self.assertEqual(value.get(), "persistent")
            with patch.object(tk.Toplevel, "wait_visibility", side_effect=AssertionError("Blocking visibility wait")):
                ws.open_palette()
            pop = ws.palette
            root.update()
            frame = pop.winfo_children()[0]
            entry = next(w for w in frame.winfo_children() if isinstance(w, ttk.Entry))
            entry.insert(0, "История")
            root.update()
            tree = next(w for child in frame.winfo_children() for w in child.winfo_children() if isinstance(w, ttk.Treeview))
            self.assertEqual(len(tree.get_children()), 1)
            self.assertEqual(tree.item("0", "values")[0], "History")
            # Opening the palette must not put the native window into a
            # partially transparent/layered state, even with animations enabled.
            self.assertEqual(float(pop.attributes("-alpha")), 1.0)
            entry.focus_force()
            root.update()
            entry.event_generate("<Return>")
            root.update()
            self.assertEqual(ws.active, "history")
            self.assertIsNone(ws.palette)
            self.assertEqual(len([w for w in ws.pages.values() if w.winfo_ismapped()]), 1)
            # A hidden parent must not cause an indefinite visibility wait.
            root.withdraw()
            root.update()
            with patch.object(tk.Toplevel, "wait_visibility", side_effect=AssertionError("Blocking visibility wait")):
                ws.open_palette()
            self.assertIsNotNone(ws.palette)
            ws.palette.destroy()
            self.assertIsNone(ws.palette)
            allowed[0] = False
            ws.open_palette()
            self.assertIsNone(ws.palette)
        finally:
            root.destroy()
