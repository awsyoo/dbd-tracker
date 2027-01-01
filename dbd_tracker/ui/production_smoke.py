"""Real-profile interface smoke with synthetic isolated input, never a user's DB."""
import os
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace


def run_smoke():
    os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from PIL import Image
    from dbd_tracker import tracker as d
    from dbd_tracker.runtime import CoreRuntime
    from dbd_tracker.ui.production import ProductionShell, PAGES
    from dbd_tracker.ui.production_services import ProductionServices
    from dbd_tracker.hook_timers import TimerFace

    app=QApplication.instance() or QApplication(["DBD Tracker smoke"])
    def wait(predicate,description):
        deadline=time.monotonic()+15
        while not predicate() and time.monotonic()<deadline:
            app.processEvents()
            time.sleep(.005)
        if not predicate():
            raise RuntimeError("Qt smoke timed out: "+description)
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)
        store=d.Store(path/"dbd.sqlite")
        cfg={**d.DEFAULT_CONFIG,"my_nickname":"SmokeTest","auto_check_updates":False,
             "auto_check_catalog":False,"auto_sync_google":False,"timeline_enabled":False}
        store.add(d.demo_match("SmokeTest"),"SmokeTest")
        before=len(store.list_matches())
        for query in ("SmokeTest","1","unknown query","Steve"):
            expected=store.list_matches(query=query)
            count,result=store.page_matches(query=query,page_size=1)
            assert count==len(expected)
            assert [m.id for m in result]==[m.id for m in expected[:1]]
        runtime=CoreRuntime(cfg,store,path,path/"config.json",register_hotkeys=False)
        services=ProductionServices(runtime,language="en")
        window=ProductionShell(runtime,services,prefs=QSettings(str(path/"ui.ini"),QSettings.Format.IniFormat))
        window.show()
        try:
            wait(lambda:window.ready,"runtime ready")
            for key,_,_ in PAGES:
                window.navigate(key)
                page=window.pages[key]
                wait(lambda:page.loaded,key)
            # Actual mouse selection and persistence on the new calibration page.
            from PySide6.QtCore import Qt,QPoint
            from PySide6.QtTest import QTest
            import io
            window.navigate("calibration")
            page=window.pages["calibration"]
            screenshot=io.BytesIO();Image.new("RGB",(800,600),(28,30,32)).save(screenshot,format="PNG")
            page.load_frame(screenshot.getvalue());app.processEvents()
            page.group.setCurrentIndex(page.group.findData("map"));page.area.setCurrentIndex(page.area.findData("map.intro"))
            screen=page.editor.screen()
            left=QPoint(round(screen.left()+screen.width()*.10),round(screen.top()+screen.height()*.70))
            right=QPoint(round(screen.left()+screen.width()*.40),round(screen.top()+screen.height()*.86))
            QTest.mousePress(page.editor,Qt.MouseButton.LeftButton,pos=left)
            QTest.mouseMove(page.editor,right,20)
            QTest.mouseRelease(page.editor,Qt.MouseButton.LeftButton,pos=right)
            assert page.dirty and page.save.isEnabled()
            page.save.click()
            wait(lambda:runtime.calibration.box("map.intro",(800,600)) is not None,"calibration saved")
            assert runtime.calibration.box("map.intro",(1920,1080)) is None
            # Exercise each legacy analytical feature inside Qt, not just
            # module imports. Tables and visual canvases load from the same DB.
            from dbd_tracker.ui.advanced_dialog import ANALYSES
            for key,_,_ in ANALYSES:
                dialog=window.open_analysis(key)
                wait(lambda:dialog.loaded,"advanced "+key)
                if key=="heatmap":
                    assert dialog.heat.rowCount()==7 and dialog.heat.columnCount()==24
                else:
                    assert dialog.report.rows, key
                dialog.accept()
                app.processEvents()
            assert services.verify_storage()
            backup=path/"full-backup.sqlite"
            services.full_backup(backup)
            assert backup.is_file()
            archive=path/"transfer.zip"
            services.export_archive(archive,{"history","timeline","players","settings","layout"})
            assert archive.is_file()
            services.import_archive(archive)
            assert len(store.list_matches())==before
            window.navigate("matches")
            wait(lambda:window.pages["matches"].model.rowCount()==before,"history")
            draft=services.history_draft(store.list_matches()[0].id)
            assert len(draft.rows)==5
            # Verify actual edits and undo on the isolated profile, not just
            # demonstration controls. The original scoreboard remains valid.
            submitted=[{"character":row.character,"nickname":row.nickname,"score":row.score,
                        "status":row.status,"outcome":row.outcome,"perks":row.perks} for row in draft.rows]
            submitted[1]["nickname"]="CorrectedDemoScout"
            services.save_draft(draft,submitted,draft.map_id,False)
            assert services.history_draft(draft.key).rows[1].nickname=="CorrectedDemoScout"
            corrections=services.corrections(draft.key)
            assert corrections.total>0
            correction=next(row[0] for row in corrections.rows if row[1]=="row:2:nickname" or str(row[1]).endswith(":nickname"))
            services.undo_correction(draft.key,correction)
            assert services.history_draft(draft.key).rows[1].nickname==draft.rows[1].nickname
            # Verify history search preserves real nickname aliases and role.
            assert services.matches(role="survivor",query="DemoScout").total==1
            assert services.matches(role="killer",query="DemoScout").total==0
            window.open_draft(services.demo_draft)
            wait(lambda:window.review is not None,"demo review")
            window.review.commit()
            wait(lambda:window.review is None,"demo commit")
            assert len(store.list_matches())==before
            # Verify actual Qt presentation acknowledges real rendered widgets,
            # without a game or external profile. Images are test-generated.
            image=path/"map.png"
            Image.new("RGBA",(64,64),(80,40,120,255)).save(image)
            rect=(0,0,800,600)
            cfg=SimpleNamespace(size=25,opacity=80,x=.7,y=.1)
            # Use an independent portal to avoid racing the live manager.
            from dbd_tracker.overlay_portal import OverlayPortal
            from dbd_tracker.ui.native_overlays import QtOverlayPresenter
            portal=OverlayPortal()
            presenter=QtOverlayPresenter(portal,window)
            try:
                mapping=portal.window("maps")
                mapping.show(image,rect,cfg,"Ctrl+Alt+M · Show / hide")
                presenter.drain()
                app.processEvents()
                assert mapping.presented_count==1 and not mapping.last_error, (mapping.presented_count,mapping.last_error)
                # Paint exceptions are reported back to the overlay manager.
                def failed_paint(_):
                    raise RuntimeError("intentional render failure")
                surface=presenter.windows["maps"][1].surface
                surface.draw=failed_paint
                surface.repaint()
                app.processEvents()
                assert mapping.last_error
                mapping.show(image,rect,cfg,"Ctrl+Alt+M · Show / hide")
                presenter.drain();app.processEvents()
                assert not mapping.last_error
                timer=portal.window("timers")
                timer.show([(80,120,50)],[(TimerFace(20,1),TimerFace(6,1),None)],100,90,rect)
                presenter.drain()
                app.processEvents()
                assert timer.presented_count==2 and not timer.last_error, (timer.presented_count,timer.last_error)
                twitch=portal.window("streamers")
                twitch.show(rect,{"example":SimpleNamespace(box=(.1,.2,.3,.25))},
                            {"example":("offline","example")},True,{"example":2},
                            SimpleNamespace(badge_scale=100))
                presenter.drain()
                app.processEvents()
                assert twitch.presented_count==1 and not twitch.last_error, (twitch.presented_count,twitch.last_error)
                twitch.hide()
                presenter.drain()
                assert twitch.presented_count==0
            finally:
                presenter.close()
        finally:
            window.exit_program()
            app.processEvents()
            runtime.close()
    return 0
