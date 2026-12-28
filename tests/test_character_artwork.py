import io
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image

from dbd_tracker import tracker
from dbd_tracker.character_artwork import CharacterArtwork, portrait_tile, favorite_characters
from dbd_tracker.ui_motion import Motion, ease_out


class CharacterArtworkTests(unittest.TestCase):
    def test_import_aliases_roles_and_fallbacks(self):
        raw=io.BytesIO()
        Image.new("RGBA",(150,200),"#808040").save(raw,format="PNG")
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            a=CharacterArtwork(root/"local",tracker.CHARACTERS,tracker.canonical_character)
            before=portrait_tile(a,"killer","THE GOOD GUY").tobytes()
            with zipfile.ZipFile(root/"test.zip","w") as z:
                for name in ("K34_TheYerkes","K37_TheDracula","S12_DetectiveDavidTapp","S01_DwightFairfield","S99_TheSpirit"):
                    z.writestr(f"CharPortraits/T_UI_{name}_Portrait.png",raw.getvalue())
            self.assertEqual(a.import_pack(root/"test.zip"),(4,1))
            self.assertIsNotNone(a.image("killer","THE GOOD GUY"))
            self.assertIsNotNone(a.image("survivor","DAVID TAPP"))
            self.assertIsNone(a.image("survivor","THE SPIRIT"))
            self.assertNotEqual(before,portrait_tile(a,"killer","THE GOOD GUY").tobytes())
            self.assertEqual(a.path("killer","Henry Creel"),a.path("killer","THE FIRST"))
            self.assertEqual(portrait_tile(a,"survivor","DWIGHT FAIRFIELD").size,(38,40))
            self.assertEqual(portrait_tile(a,"unknown","?").size,(38,40))
            self.assertEqual(favorite_characters([SimpleNamespace(role="killer",character="Henry Creel"),SimpleNamespace(role="killer",character="THE FIRST"),SimpleNamespace(role="survivor",character="bad")],a._canonical),{"killer":("THE FIRST",2)})

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires desktop")
    def test_tk_ownership(self):
        import tkinter as tk
        from tkinter import ttk
        from dbd_tracker.portrait_view import PortraitRows,PortraitLabel
        for _ in range(2):
            root=tk.Tk()
            try:
                tree=ttk.Treeview(root,columns=("name",));tree.pack()
                icons=PortraitRows(tree,None)
                tree.insert("","end",image=icons.image("killer","THE SPIRIT"),values=("Spirit",))
                tile=PortraitLabel(root,None);tile.show("survivor","MEG THOMAS");tile.pack()
                root.update_idletasks()
                self.assertTrue(tree.item(tree.get_children()[0],"image"))
            finally:root.destroy()


class FakeOwner:
    def __init__(self):self.jobs={};self.serial=0
    def bind(self,*args,**kw):pass
    def winfo_viewable(self):return True
    def focus_displayof(self):return self
    def after(self,ms,fn):
        self.serial+=1;self.jobs[self.serial]=fn;return self.serial
    def after_cancel(self,job):self.jobs.pop(job,None)
    def tick(self):
        for job in list(self.jobs):self.jobs.pop(job)()


class MotionTests(unittest.TestCase):
    def test_minor_version_update(self):
        from scripts.update_app import version_tuple
        self.assertGreater(version_tuple("v0.10.0"),version_tuple("v0.9.41"))

    @patch("dbd_tracker.ui_motion.system_motion_allowed",return_value=True)
    def test_bounded_animation_and_replacement(self,_):
        owner=FakeOwner();clock=[0];draw=[];enabled=[True]
        m=Motion(owner,lambda:enabled[0],lambda:clock[0])
        m.animate("nav",draw.append)
        self.assertEqual(draw,[0.0]);self.assertEqual(len(owner.jobs),1)
        m.animate("nav",draw.append);self.assertEqual(len(owner.jobs),1)
        clock[0]=.07;owner.tick();self.assertAlmostEqual(draw[-1],ease_out(.5))
        clock[0]=.2;owner.tick();self.assertEqual(draw[-1],1);self.assertFalse(owner.jobs)
        m.animate("nav",draw.append);enabled[0]=False;owner.tick()
        self.assertEqual(draw[-1],1);self.assertFalse(owner.jobs)
        m.animate("nav",draw.append);self.assertFalse(owner.jobs)
        enabled[0]=True;m.animate("nav",draw.append);m.cancel_all();self.assertFalse(owner.jobs)
