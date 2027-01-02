import tempfile
from pathlib import Path
import unittest
import os
import sys
from unittest.mock import Mock, patch
from dbd_tracker.map_download import parse_classic_index, download_missing, safe_url
from PIL import Image
from dbd_tracker.map_catalog import MAPS, match_map, match_filename
from dbd_tracker.map_overlay import OverlaySettings,MapLibrary,DetectionState,detect_map,detect_end,fit_rect,region,OverlayController,map_window_layout

class MapOverlayTests(unittest.TestCase):
    def test_transient_error_retries_after_backoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            game=Mock(bbox=(0,0,1920,1080))
            controller=OverlayController(Mock(),tmp,lambda:game)
            controller.settings.enabled=True;controller.settings.automatic=True
            controller.results.put((0,None,False,"transient"))
            with patch("dbd_tracker.map_overlay.sys.platform","win32"),patch("dbd_tracker.map_overlay.time.monotonic",return_value=100) as clock,patch("dbd_tracker.map_overlay.threading.Thread") as worker:
                controller.tick()
                self.assertEqual(controller.retry_at,103)
                worker.assert_not_called()
                clock.return_value=104
                controller.tick()
                worker.assert_called_once()
            controller.close()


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
        self.assertEqual(detect_map([("RACCOON CITY POLICE STATION",.96),("EAST WING",.93),("RACCOON CITY",.95)]),"rpdeastwing")
        self.assertEqual(detect_map([("RACCOON CITY POLICE STATION WEST WING",.96),("RACCOON CITY",.95)]),"rpdwestwing")
        self.assertIsNone(detect_map([("RACCOON CITY POLICE STATION",.98),("WING",.98)]))
        self.assertEqual(detect_map([("RACCOON CITY POLICE STATION EAST WIN",.95)]),"rpdeastwing")
        self.assertEqual(detect_map([("RACCOON CITY POLICE STATION WEST WLNG",.95)]),"rpdwestwing")
        self.assertIsNone(detect_map([("RACCOON CITY POLICE STATION EAS",.98)]))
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
        from dbd_tracker.map_catalog import BY_ID
        with tempfile.TemporaryDirectory() as d:
            library=MapLibrary(Path(d)/"maps")
            buffer=BytesIO()
            Image.new("RGBA",(80,80),(30,50,90,128)).save(buffer,format="WEBP",lossless=True)
            image=buffer.getvalue()
            html=b'<a href="/callouts/coal-tower"><img data-style="classic" src="/_astro/coal-tower.a.webp"></a>'
            with patch("dbd_tracker.map_download.MAPS",[BY_ID["coaltower"]]), patch("dbd_tracker.map_download.fetch",side_effect=[html,image]) as fetch:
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
    def test_manual_selection_does_not_lock_out_auto_detection(self):
        with tempfile.TemporaryDirectory() as d:
            game=Mock(bbox=(0,0,2048,1148))
            c=OverlayController(Mock(),Path(d),lambda:game)
            c.settings.enabled=True
            c.set_manual("gasheaven")
            self.assertEqual(c.state.current,"gasheaven")
            with patch("dbd_tracker.map_overlay.sys.platform","win32"), patch("dbd_tracker.map_overlay.threading.Thread") as thread:
                thread.return_value.is_alive.return_value=False
                c.tick()
                # The worker now reads the map banner, even after manual selection.
                thread.assert_called_once()
                self.assertEqual(thread.call_args.kwargs["args"][:3],(c.generation,game.bbox,"en"))
                self.assertEqual(len(thread.call_args.kwargs["args"]),4)
                # The first new observation does not replace a map prematurely.
                c.results.put((c.generation,"rpdeastwing",None,""))
                c.tick()
                self.assertEqual(c.state.current,"gasheaven")
                c.results.put((c.generation,"rpdeastwing",False,""))
                c.tick()
                self.assertEqual(c.state.current,"rpdeastwing")
                self.assertIsNone(c.manual)
                proof=c.last_verified_map
                self.assertEqual(proof[0],"rpdeastwing")
                c.finish_match()
                self.assertEqual(c.last_verified_map,proof)
                # Disabling automatic detection really does stop subsequent reads.
                c.settings.automatic=False
                c.last_scan=0
                thread.reset_mock()
                c.tick()
                thread.assert_not_called()
            c.close()

    def test_map_and_end_share_native_capture(self):
        with tempfile.TemporaryDirectory() as d:
            rect=(-2048,0,0,1152);game=Mock(bbox=rect)
            c=OverlayController(Mock(),Path(d),lambda:game,capture_broker=Mock())
            c.settings.enabled=c.settings.automatic=True
            c.ocr=Mock();c.ocr_language="en"
            c.ocr.read.side_effect=[[("Coal Tower",.99)],[("CONTINUE",.99)]]
            bounds=(region(rect,"map")[0],region(rect,"map")[1],region(rect,"end")[2],region(rect,"end")[3])
            image=Image.new("RGB",(bounds[2]-bounds[0],bounds[3]-bounds[1]))
            c.capture_broker.capture.return_value=(image,False,1.)
            c._scan(c.generation,rect,"en",True)
            c.capture_broker.capture.assert_called_once()
            self.assertEqual(c.capture_broker.capture.call_args.args[:3],(game,"maps",bounds))
            self.assertEqual(c.results.get_nowait()[:4],(c.generation,"coaltower",True,""))
            for call,box in zip(c.ocr.read.call_args_list,(region(rect,"map"),region(rect,"end"))):
                self.assertEqual(call.args[0].size,(box[2]-box[0],box[3]-box[1]))

    def test_end_screen_confirmation_ignores_unsampled_frames(self):
        state=DetectionState()
        state.current="gasheaven"
        state.observe(None,True,1)
        state.observe(None,None,2)
        self.assertEqual(state.end_hits,1)
        self.assertIsNone(state.observe(None,True,3))
        state.current="gasheaven"
        state.observe(None,True,10)
        state.observe(None,False,11)
        self.assertEqual(state.observe(None,True,12),"gasheaven")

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
        crop=region((0,0,2048,1148),"map")
        self.assertLess(crop[0],80);self.assertGreater(crop[2],945)
        self.assertLess(crop[1],958);self.assertGreater(crop[3],1030)
        rect=(-2560,0,0,1440)
        x,y,w,h=fit_rect(rect,(400,200),25,1,1)
        self.assertEqual((x,y,w,h),(-640,1120,640,320))
        for zone in ("map","end"):
            x,y,r,b=region(rect,zone)
            self.assertTrue(rect[0]<=x<r<=rect[2] and rect[1]<=y<b<=rect[3])
    def test_hotkey_caption_layout_stays_on_screen(self):
        from dbd_tracker.hotkeys import map_hint
        for rect in ((0,0,1920,1080),(-2560,0,0,1440),(0,0,800,600),(0,0,200,100)):
            for x in (0,.5,1):
                for y in (0,.5,1):
                    for size in (10,65):
                        for image in ((500,1000),(500,300)):
                            cfg=OverlaySettings(size=size,x=x,y=y)
                            surface,box,band,font=map_window_layout(rect,image,cfg,map_hint("ru"))
                            sx,sy,sw,sh=surface;ix,iy,iw,ih=box
                            self.assertTrue(rect[0]<=sx<=sx+sw<=rect[2],surface)
                            self.assertTrue(rect[1]<=sy<=sy+sh<=rect[3],surface)
                            self.assertTrue(0<=ix<=ix+iw<=sw,box)
                            self.assertTrue(0<band<iy<iy+ih<=sh,box)
                            self.assertLessEqual(font,18)
        cfg=OverlaySettings()
        rect=(0,0,1920,1080)
        self.assertEqual(map_window_layout(rect,(500,400),cfg)[0],
                         fit_rect(rect,(500,400),cfg.size,cfg.x,cfg.y))

    def test_independent_hotkey_registration_and_cleanup(self):
        from dbd_tracker.hotkeys import registered_hotkeys, map_hint, CAPTURE_ID, OVERLAYS_ID, MAP_ID
        user32=Mock()
        user32.RegisterHotKey.side_effect=[False,True,True]
        with registered_hotkeys(user32) as keys:
            self.assertEqual(keys,{OVERLAYS_ID,MAP_ID})
            self.assertNotIn(CAPTURE_ID,keys)
            user32.RegisterHotKey.assert_any_call(None,MAP_ID,0x4003,0x4D)
        self.assertEqual([call.args[1] for call in user32.UnregisterHotKey.call_args_list],[OVERLAYS_ID,MAP_ID])
        self.assertEqual(map_hint("ru"),"Ctrl+Alt+M · Скрыть / показать")
        self.assertEqual(map_hint("en"),"Ctrl+Alt+M · Show / hide")
        self.assertEqual(map_hint("ru",False,True),"F10 · Все оверлеи")
        self.assertEqual(map_hint("en",False,False),"")

    def test_map_shortcut_fallback_and_unavailable(self):
        from dbd_tracker.hotkeys import (registered_hotkeys, active_map_shortcut,
                                         map_hint, MAP_ID, MAP_FALLBACK_ID, OVERLAYS_ID)
        for fallback_ok in (True,False):
            with self.subTest(fallback_ok=fallback_ok):
                user32=Mock()
                user32.RegisterHotKey.side_effect=[True,True,False,fallback_ok]
                with registered_hotkeys(user32) as keys:
                    self.assertNotIn(MAP_ID,keys)
                    self.assertEqual(MAP_FALLBACK_ID in keys,fallback_ok)
                    self.assertIn(OVERLAYS_ID,keys)
                    key=active_map_shortcut(keys)
                    self.assertEqual(key,"Ctrl+Alt+F11" if fallback_ok else "")
                    hint=map_hint("en",key,True)
                    self.assertEqual(hint, ("Ctrl+Alt+F11 · Show / hide  |  " if fallback_ok else "")+
                                     "F10 · All overlays")
                user32.RegisterHotKey.assert_any_call(None,MAP_FALLBACK_ID,0x4003,0x7A)
                self.assertEqual(MAP_FALLBACK_ID in [c.args[1] for c in user32.UnregisterHotKey.call_args_list],
                                 fallback_ok)
        self.assertEqual(map_hint("ru",True,True),"Ctrl+Alt+M · Скрыть / показать  |  F10 · Все оверлеи")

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
        from dbd_tracker import desktop_theme as theme
        from dbd_tracker.overlay_view import open_overlay
        from dbd_tracker.overlay_window import OverlayWindow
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
                win.show(c.library.image_path("coaltower"),(0,0,1000,650),c.settings,"Ctrl+Alt+M · Скрыть / показать");root.update()
                self.assertTrue(win.header.winfo_ismapped())
                self.assertEqual(win.header.cget("text"),"Ctrl+Alt+M · Скрыть / показать")
                self.assertTrue(win.visible);win.hide();self.assertFalse(win.visible)
                win.destroy();page.destroy();c.close()
        finally:root.destroy()

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires desktop")
    def test_native_map_calibration_saves_each_region_independently(self):
        import tkinter as tk
        from tkinter import ttk
        from dbd_tracker.overlay_view import open_map_regions
        root=tk.Tk()
        try:
            with tempfile.TemporaryDirectory() as d:
                c=OverlayController(root,Path(d),lambda:None)
                top=open_map_regions(root,c,"en");root.update()
                def walk(widget):
                    for child in widget.winfo_children():
                        yield child;yield from walk(child)
                widgets=list(walk(top))
                canvas=next(w for w in widgets if isinstance(w,tk.Canvas))
                source=next(w for w in widgets if isinstance(w,ttk.Combobox))
                def select(x,y,r,b):
                    canvas.event_generate("<ButtonPress-1>",x=x,y=y)
                    canvas.event_generate("<B1-Motion>",x=r,y=b)
                    canvas.event_generate("<ButtonRelease-1>",x=r,y=b);root.update()
                w,h=canvas.winfo_width(),canvas.winfo_height()
                select(round(w*.08),round(h*.75),round(w*.40),round(h*.90))
                source.current(1);source.event_generate("<<ComboboxSelected>>");root.update()
                select(round(w*.60),round(h*.12),round(w*.90),round(h*.25))
                next(w for w in widgets if isinstance(w,ttk.Button) and w.cget("text")=="Save").invoke()
                saved=OverlaySettings.load(c.path)
                self.assertLess(saved.intro_region[0],.2)
                self.assertLess(saved.intro_region[2],.5)
                self.assertGreater(saved.tab_region[0],.5)
                self.assertGreater(saved.tab_region[2],.8)
                c.close()
        finally:root.destroy()
