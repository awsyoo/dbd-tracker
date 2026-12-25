import tempfile
from pathlib import Path
import unittest
import os
import sys
from unittest.mock import Mock, patch
from map_download import parse_classic_index, download_missing, safe_url
from PIL import Image
from map_catalog import MAPS, match_map, match_filename
from map_overlay import OverlaySettings,MapLibrary,DetectionState,detect_map,detect_end,fit_rect,region,OverlayController

class MapOverlayTests(unittest.TestCase):
    def test_catalog_and_ambiguous_maps(self):
        self.assertEqual(sum(not m.old for m in MAPS),45)
        self.assertEqual(len(MAPS),58)
        self.assertEqual(len({m.id for m in MAPS}),58)
        self.assertEqual(match_map("COAL TOWER II").id,"coaltowerii")
        self.assertEqual(match_map("Угольная башня").id,"coaltower")
        self.assertEqual(match_map("Raccoon City Police Station East Wing").id,"rpdeastwing")
        self.assertIsNone(match_map("MacMillan Estate"))
        self.assertIsNone(match_map("Coal Tower III"))
        self.assertEqual(match_filename("Coal Tower II - Classic").id,"coaltowerii")
        self.assertIsNone(match_filename("Coal Tower dark"))
        self.assertIsNone(detect_map([("Coal Tower",.99),("Blood Lodge",.98)]))
        self.assertIsNone(detect_map([("Coal Tower",.60)]))
        self.assertEqual(detect_map([("Coal Tower",.95)]),"coaltower")
        self.assertFalse(detect_end([("Continue",.5)]))
        self.assertTrue(detect_end([("CONTINUE",.99)]))
    def test_classic_index_uses_only_matching_public_images(self):
        html = """
        <a href="/callouts/coal-tower">
        <img data-style="dark" src="/_astro/coal-tower.dark.webp">
        <img data-style="classic" src="/_astro/coal-tower.classic.webp"></a>
        <a href="/callouts/badham-preschool-i">
        <img data-style="classic" src="/_astro/badham-preschool-i.classic.webp"></a>
        <a href="/callouts/blood-lodge">
        <img data-style="classic" src="https://other.example/_astro/blood-lodge.webp"></a>
        <a href="/callouts/coal-tower-ii">
        <img data-style="classic" src="/_astro/coal-tower.classic.webp"></a>
        """
        self.assertEqual(parse_classic_index(html),{
            "coaltower":"https://hens333.com/_astro/coal-tower.classic.webp",
            "badhampreschool":"https://hens333.com/_astro/badham-preschool-i.classic.webp"})
        self.assertIsNone(safe_url("https://hens333.com.evil.test/_astro/x.webp","/_astro/"))
    def test_download_is_local_and_skips_existing(self):
        from io import BytesIO
        from map_catalog import BY_ID
        with tempfile.TemporaryDirectory() as d:
            library=MapLibrary(Path(d)/"maps")
            buffer=BytesIO()
            Image.new("RGBA",(80,80),(30,50,90,128)).save(buffer,format="WEBP",lossless=True)
            image=buffer.getvalue()
            html=b'<a href="/callouts/coal-tower"><img data-style="classic" src="/_astro/coal-tower.a.webp"></a>'
            with patch("map_download.MAPS",[BY_ID["coaltower"]]), patch("map_download.fetch",side_effect=[html,image]) as fetch:
                self.assertEqual(download_missing(library),(["coaltower"],[]))
                self.assertTrue(library.available("coaltower"))
                self.assertEqual(download_missing(library),([],[]))
                self.assertEqual(fetch.call_count,2)

    def test_state_requires_agreement_and_resets(self):
        state=DetectionState()
        self.assertIsNone(state.observe("coaltower",False,0))
        self.assertIsNone(state.observe("bloodlodge",False,1))
        self.assertEqual(state.observe("bloodlodge",False,2),"bloodlodge")
        self.assertEqual(state.observe(None,True,3),"bloodlodge")
        self.assertIsNone(state.observe(None,True,4))
        self.assertIsNone(state.observe("coaltower",False,5))
        self.assertIsNone(state.observe("coaltower",False,10))
        self.assertEqual(state.observe("coaltower",False,11),"coaltower")
    def test_private_import_and_settings(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);library=MapLibrary(base/"private"/"maps")
            image=base/"Coal Tower - Classic.png"
            Image.new("RGBA",(80,100),(80,30,90,120)).save(image)
            added,skipped=library.import_folder(base)
            self.assertEqual(added,["coaltower"]);self.assertFalse(skipped)
            self.assertEqual(library.count(),1)
            with Image.open(library.image_path("coaltower")) as im:self.assertEqual(im.getpixel((0,0)),(80,30,90,120))
            with self.assertRaises(ValueError):library.image_path("../escape")
            path=base/"private"/"settings.json"
            self.assertFalse(OverlaySettings.load(path).enabled)
            config=OverlaySettings(enabled=True,size=30,x=.33,game_language="ru")
            config.save(path);self.assertEqual(OverlaySettings.load(path),config)
            path.write_text('{"opacity":1000,"size":-1,"enabled":"false","selected":"not a map"}')
            self.assertEqual(OverlaySettings.load(path),OverlaySettings())
    def test_position_negative_monitor_and_crop(self):
        rect=(-2560,0,0,1440)
        x,y,w,h=fit_rect(rect,(400,200),25,1,1)
        self.assertEqual((x,y,w,h),(-640,1120,640,320))
        for zone in ("map","end"):
            x,y,r,b=region(rect,zone)
            self.assertTrue(rect[0]<=x<r<=rect[2] and rect[1]<=y<b<=rect[3])
    def test_finish_and_toggle_invalidates_work(self):
        with tempfile.TemporaryDirectory() as d:
            c=OverlayController(Mock(),Path(d),lambda:None)
            self.assertFalse(c.settings.enabled);c.window=Mock()
            c.set_manual("coaltower");g=c.generation
            c.finish_match();self.assertGreater(c.generation,g)
            self.assertIsNone(c.state.current);c.window.hide.assert_called()
            c.toggle_visibility();self.assertTrue(c.suspended)
            c.close();self.assertTrue(c.closed)

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires desktop")
    def test_native_page_and_preview(self):
        import tkinter as tk
        from tkinter import ttk
        import desktop_theme as theme
        from overlay_view import open_overlay
        from overlay_window import OverlayWindow
        root=tk.Tk()
        try:
            theme.apply_theme(root);root.geometry("780x650")
            with tempfile.TemporaryDirectory() as d:
                c=OverlayController(root,Path(d),lambda:None)
                img=Path(d)/"sample.png"
                Image.new("RGBA",(200,180),(100,50,140,180)).save(img)
                c.library.import_image("coaltower",img)
                page=open_overlay(root,c,"ru");page.pack(fill="both",expand=True);root.update()
                def walk(w):
                    for ch in w.winfo_children():
                        yield ch;yield from walk(ch)
                tree=next(w for w in walk(page) if isinstance(w,ttk.Treeview))
                self.assertEqual(len(tree.get_children()),45)
                self.assertEqual(tree.item("coaltower","values")[1],"Готово")
                for label in ("Загрузить Classic","Выбрать для игры","Импорт карты","Импорт папки"):
                    btn=next(w for w in walk(page) if isinstance(w,ttk.Button) and w.cget("text")==label)
                    self.assertTrue(btn.winfo_ismapped(),label)
                win=OverlayWindow(root)
                win.show(c.library.image_path("coaltower"),(0,0,1000,650),c.settings);root.update()
                self.assertTrue(win.visible);win.hide();self.assertFalse(win.visible)
                win.destroy();page.destroy();c.close()
        finally:root.destroy()
