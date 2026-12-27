import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from dbd_tracker.ui_controls import popup_bounds,CheckboxDropdown

class PopupLogicTests(unittest.TestCase):
    def test_bounds_below_or_above_inside_client(self):
        self.assertEqual(popup_bounds(800,600,100,80,100,30,320,300),(100,113,320,300))
        self.assertEqual(popup_bounds(800,600,700,520,100,30,320,300),(474,217,320,300))
        x,y,w,h=popup_bounds(480,300,450,120,100,30,600,420)
        self.assertGreaterEqual(x,0);self.assertGreaterEqual(y,0)
        self.assertLessEqual(x+w,480);self.assertLessEqual(y+h,300)

    def test_selection_stable_identity_and_single_notification(self):
        selected={"a"};notify=Mock()
        instance=SimpleNamespace(items={"a":"A","b":"B"},selected=selected,panel=None,variables={},_caption=Mock(),on_change=notify)
        CheckboxDropdown.set_selection(instance,{"b","invalid"})
        self.assertIs(instance.selected,selected);self.assertEqual(selected,{"b"})
        notify.assert_called_once()
        CheckboxDropdown.set_selection(instance,{"b"})
        notify.assert_called_once()
        CheckboxDropdown.set_selection(instance,{"a","b"},notify=False)
        self.assertEqual(selected,{"a","b"});notify.assert_called_once()

@unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires desktop")
class DropdownTests(unittest.TestCase):
    def test_visible_refresh_stops_and_resumes_with_ancestor(self):
        import tkinter as tk
        from tkinter import ttk
        from dbd_tracker.ui_controls import VisibleRefresh
        root=tk.Tk()
        try:
            parent=ttk.Frame(root);parent.pack()
            page=ttk.Frame(parent);page.pack()
            callback=Mock(return_value=1000)
            refresh=VisibleRefresh(page,callback)
            root.update()
            self.assertGreaterEqual(callback.call_count,1)
            self.assertIsNotNone(refresh.job)
            parent.pack_forget();root.update()
            self.assertIsNone(refresh.job)
            count=callback.call_count
            refresh.wake();root.update()
            self.assertEqual(callback.call_count,count)
            parent.pack();root.update()
            self.assertGreater(callback.call_count,count)
            page.destroy();root.update()
            self.assertTrue(refresh.closed);self.assertIsNone(refresh.job)
        finally:root.destroy()


    def test_checkbox_click_search_escape_outside_and_unmap(self):
        import tkinter as tk
        from tkinter import ttk
        from dbd_tracker import desktop_theme as theme
        from dbd_tracker.ui_controls import CheckboxDropdown
        root=tk.Tk()
        try:
            theme.apply_theme(root);root.geometry("720x520")
            page=ttk.Frame(root);page.pack(fill="both",expand=True)
            calls=[];items={str(i):f"Item {i}" for i in range(12)}
            selector=CheckboxDropdown(page,items,"Events",lambda:calls.append(set(selector.selected)),{"1"},False)
            selector.pack(anchor="w");outside=ttk.Button(page,text="Outside");outside.pack()
            root.update();root.focus_force();root.update()
            selector.invoke();root.update()
            panel=selector.panel;self.assertIsNotNone(panel)
            self.assertTrue(panel.winfo_ismapped())
            selector.checks["2"].invoke();root.update()
            self.assertIs(selector.panel,panel);self.assertEqual(selector.selected,{"1","2"})
            selector.query.set("Item 10");root.update()
            self.assertEqual(selector.visible,["10"])
            selector.checks["10"].invoke();root.update()
            self.assertEqual(selector.selected,{"1","2","10"})
            self.assertIs(selector.panel,panel)
            selector._escape();root.update()
            self.assertIsNone(selector.panel)
            selector.invoke();root.update();self.assertEqual(selector.selected,{"1","2","10"})
            selector.none_button.invoke();root.update()
            self.assertEqual(selector.selected,set());self.assertIsNotNone(selector.panel)
            selector.all_button.invoke();root.update()
            self.assertEqual(selector.selected,set(items))
            outside.event_generate("<ButtonPress-1>",x=3,y=3);root.update()
            self.assertIsNone(selector.panel)
            selector.invoke();root.update();page.pack_forget();root.update()
            self.assertIsNone(selector.panel)
            self.assertEqual(len(calls),4)
        finally:root.destroy()

    def test_search_clear_and_perk_popup_are_owned_by_window(self):
        import tkinter as tk
        from tkinter import ttk
        from dbd_tracker import desktop_theme as theme
        from dbd_tracker.ui_controls import search_field,AnchoredPanel
        from dbd_tracker.tracker import make_perk_picker
        root=tk.Tk()
        try:
            theme.apply_theme(root);root.geometry("700x450")
            value=tk.StringVar(master=root,value="abc")
            search,entry=search_field(root,value,"Clear");search.pack()
            root.update();root.focus_force();root.update()
            clear=next(w for w in search.winfo_children() if isinstance(w,ttk.Button))
            clear.invoke();root.update()
            self.assertEqual(value.get(),"");self.assertTrue(clear.instate(["disabled"]))
            var=tk.StringVar(master=root,value="One")
            picker,field=make_perk_picker(root,var,["One","Two"],18,tk,ttk);picker.pack()
            root.update()
            toggle=next(w for w in picker.winfo_children() if isinstance(w,ttk.Button))
            toggle.invoke();root.update()
            panel=next(w for w in root.winfo_children() if isinstance(w,AnchoredPanel))
            self.assertTrue(panel.winfo_ismapped())
            self.assertFalse(any(isinstance(w,tk.Toplevel) for w in root.winfo_children()))
            toggle.invoke();root.update()
            self.assertFalse(any(isinstance(w,AnchoredPanel) for w in root.winfo_children()))
        finally:root.destroy()
