import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from dbd_tracker import tracker
from dbd_tracker.localization import translate
from scripts import update_app

class LocalizationTests(unittest.TestCase):
    def test_new_and_legacy_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"config.json"
            self.assertEqual(tracker.config(path,require_nick=False)["language"],"en")
            path.write_text(json.dumps({"my_nickname":"TestPlayer"}))
            self.assertEqual(tracker.config(path)["language"],"ru")
            self.assertFalse(tracker.config(path)["auto_sync_google"])
            self.assertTrue(tracker.config(path)["auto_record_matches"])
            current=tracker.validate_settings({"my_nickname":"TestPlayer","language":"en","auto_check_updates":False,"auto_sync_google":True,"auto_record_matches":False})
            tracker.save_config(current,path)
            self.assertEqual(tracker.config(path)["language"],"en")
            self.assertIs(tracker.config(path)["auto_check_updates"],False)
            self.assertIs(tracker.config(path)["auto_sync_google"],True)
            self.assertIs(tracker.config(path)["auto_record_matches"],False)

    def test_ui_labels_preserve_internal_perk_values(self):
        self.assertEqual(translate("en","Не распознан"),"Unrecognized")
        self.assertEqual(translate("ru","Не распознан"),"Не распознан")
        for language in ("en","ru"):
            self.assertIsNone(tracker.canonical_perk(translate(language,tracker.PERK_UNKNOWN),"survivor"))
            self.assertEqual(tracker.canonical_perk(translate(language,tracker.PERK_EMPTY),"survivor"),"")
            self.assertEqual(tracker.canonical_perk("Bond","survivor"),"Bond")
        self.assertEqual(len({translate("en",s) for s in tracker.STATUS.values()}),len(tracker.STATUS))
        self.assertEqual(len({translate("en",s) for s in tracker.OUTCOMES.values()}),len(tracker.OUTCOMES))

class DemoMatchTests(unittest.TestCase):
    def test_demo_has_real_choices_and_warning_examples(self):
        for my_nick in ("TestUser","DemoScout","Nea Karlsson"):
            rows=tracker.demo_match(my_nick)
            self.assertEqual([r.slot for r in rows],[1,2,3,4,5])
            self.assertEqual([r.role for r in rows],["survivor"]*4+["killer"])
            self.assertEqual(sum(r.status=="self" for r in rows),1)
            self.assertEqual(rows[0].nickname,my_nick)
            self.assertEqual(tracker.normalize_submission(rows,my_nick)[1].slot,1)
            self.assertEqual(sum(len(r.perks) for r in rows),20)
            self.assertTrue(any(p is None for r in rows for p in r.perks))
            self.assertTrue(any(p=="" for r in rows for p in r.perks))
            self.assertTrue(any(r.score is None for r in rows))
            self.assertTrue(any(r.status=="anonymous" for r in rows))
            self.assertTrue(any(r.uncertain for r in rows))
            self.assertIsNot(rows[0],tracker.demo_match(my_nick)[0])
        for key in ("Тестовый матч","Пробное сохранение (Ctrl+Enter)","Тест завершён. Данные не сохранены."):
            self.assertNotEqual(translate("en",key),key)
            self.assertEqual(translate("ru",key),key)

    def test_demo_submission_cannot_call_persistent_save(self):
        rows=tracker.demo_match("TestUser")
        save=Mock();finish_demo=Mock()
        with patch.object(tracker.Store,"add") as add, patch.object(tracker.PerkReferences,"add") as learn:
            tracker.dispatch_review(rows, [], "TestUser", True, save, finish_demo)
            save.assert_not_called()
            add.assert_not_called()
            learn.assert_not_called()
            finish_demo.assert_called_once_with()
            finish_demo.reset_mock()
            tracker.dispatch_review(rows, [], "TestUser", False, save, finish_demo)
            save.assert_called_once_with(rows,[])
            finish_demo.assert_not_called()


class UpdateTests(unittest.TestCase):
    def response(self, tag="v0.4.1", status=200, **kwargs):
        response=Mock(status_code=status)
        response.json.return_value={"tag_name":tag,**kwargs}
        return Mock(return_value=response)

    def test_gui_teardown_closes_overlays_before_destroy(self):
        import threading
        import tkinter as tk
        root=Mock();stop=threading.Event()
        trace=[]
        root.destroy.side_effect=lambda:trace.append("destroy")
        def close_first():
            self.assertTrue(stop.is_set())
            trace.append("close first")
        def close_gone():
            trace.append("close gone")
            raise tk.TclError("application has been destroyed")
        first=Mock();first.close.side_effect=close_first
        gone=Mock();gone.close.side_effect=close_gone
        last=Mock();last.close.side_effect=lambda:trace.append("close last")
        tracker.shutdown_gui(root,stop,(first,gone,last))
        self.assertEqual(trace,["close first","close gone","close last","destroy"])

    def test_stable_newer_versions_only(self):
        for tag,expected in [("v0.4.1","v0.4.1"),("v0.10.0","v0.10.0"),("v0.4.0",None),("v0.3.9",None)]:
            get=self.response(tag)
            self.assertEqual(update_app.latest_release("0.4.0",get),expected)
            self.assertEqual(get.call_args.args[0],update_app.RELEASE_API)
        self.assertIsNone(update_app.latest_release("0.4.0",self.response(status=404)))
        self.assertIsNone(update_app.latest_release("0.4.0",self.response("v0.5.0-beta",prerelease=True)))
        with self.assertRaises(ValueError):
            update_app.latest_release("0.4.0",self.response("v0.5.0; bad"))
        with self.assertRaises(ValueError):
            update_app.version_tuple("v0.4.0\n")

    def test_rate_limited_api_checks_only_official_stable_redirect(self):
        for location in (update_app.RELEASE_PAGE+"/tag/v0.5.0","https://example.com/tag/v0.5.0",
                         update_app.RELEASE_PAGE+"/tag/v0.5.0-beta"):
            redirect=Mock(status_code=302,headers={"Location":location})
            get=Mock(side_effect=[Mock(status_code=403),redirect])
            if location==update_app.RELEASE_PAGE+"/tag/v0.5.0":
                self.assertEqual(update_app.latest_release("0.4.0",get),"v0.5.0")
            else:
                with self.assertRaises(update_app.UpdateRateLimited):update_app.latest_release("0.4.0",get)
            self.assertEqual(get.call_args.kwargs["allow_redirects"],False)

    def test_package_layout_preserves_legacy_entry_point_and_paths(self):
        import sys
        import importlib
        from dbd_tracker import hook_timers, digit_counter, timeline_hud
        self.assertIs(importlib.import_module("tracker"), tracker)
        root=Path(__file__).resolve().parents[1]
        self.assertEqual(root, tracker.ROOT)
        self.assertEqual(root, update_app.ROOT)
        self.assertTrue(hook_timers.PRESET_PATH.is_file())
        self.assertTrue((root/"assets"/"counter-digit-templates.json").is_file())
        self.assertTrue((root/"assets"/"timeline-hud-features.json").is_file())
        with tempfile.TemporaryDirectory() as directory:
            result=subprocess.run([sys.executable,str(root/"tracker.py"),"--version"],
                                  cwd=directory,check=True,capture_output=True,text=True)
            self.assertEqual(result.stdout.strip(),tracker.VERSION)

    def test_checkout_guard_and_data_preservation(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            remote=root/"upstream"; remote.mkdir()
            def g(path,*args):
                return subprocess.run(["git","-C",str(path),*args],check=True,capture_output=True,text=True)
            g(remote,"init","-b","main")
            g(remote,"config","user.name","Test")
            g(remote,"config","user.email","test@example.invalid")
            (remote/"tracker.py").write_text("VERSION='0.4.0'\n")
            (remote/".gitignore").write_text("data/\n")
            (remote/"requirements.txt").write_text("")
            g(remote,"add",".");g(remote,"commit","-m","initial")
            clone=root/"clone"
            subprocess.run(["git","clone",str(remote),str(clone)],check=True,capture_output=True)
            (clone/"data").mkdir();(clone/"data"/"history.txt").write_text("keep")
            (clone/"tracker.py").write_text("dirty")
            with self.assertRaisesRegex(ValueError,"Local source changes"):
                update_app.validate_checkout(clone)
            g(clone,"restore","tracker.py")
            (remote/"dbd_tracker").mkdir()
            (remote/"dbd_tracker"/"tracker.py").write_text("VERSION='0.4.1'\n")
            (remote/"tracker.py").write_text("from dbd_tracker.tracker import VERSION\n")
            g(remote,"add",".");g(remote,"commit","-m","new layout");g(remote,"tag","v0.4.1")
            original=subprocess.run
            def run(command,**kwargs):
                if command[1:3]==["-m","pip"]:
                    return Mock(returncode=0)
                return original(command,**kwargs)
            with patch.object(update_app,"UPSTREAM",str(remote)),patch.object(update_app.subprocess,"run",side_effect=run):
                update_app.update(clone,"v0.4.1")
            self.assertIn("0.4.1",(clone/"dbd_tracker"/"tracker.py").read_text())
            self.assertIn("from dbd_tracker.tracker",(clone/"tracker.py").read_text())
            self.assertEqual((clone/"data"/"history.txt").read_text(),"keep")
            g(clone,"switch","-c","local-work")
            with self.assertRaisesRegex(ValueError,"main branch"):
                update_app.validate_checkout(clone)

if __name__=="__main__":
    unittest.main()
