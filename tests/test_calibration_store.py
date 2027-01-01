import tempfile
import unittest
from pathlib import Path
from dbd_tracker.calibration import CalibrationStore


class CalibrationStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"calibration.json"
        self.store=CalibrationStore(self.path);self.size=(1920,1080)

    def test_exact_resolution_and_missing_regions(self):
        self.assertIsNone(self.store.box("map.intro",self.size))
        self.store.save(self.size,{"map.intro":{"box":[20,800,450,1010],"expected":""}})
        self.assertEqual(self.store.box("map.intro",self.size),(20,800,450,1010))
        self.assertIsNone(self.store.box("map.intro",(1280,720)))
        self.assertIsNone(self.store.box("map.tab",self.size))
        self.assertEqual(self.store.absolute("map.intro",(-1920,50,0,1130)),(-1900,850,-1470,1060))
        self.assertEqual(CalibrationStore(self.path).snapshot(),self.store.snapshot())

    def test_invalid_transaction_does_not_replace_profile(self):
        self.store.save(self.size,{"map.intro":{"box":[3,4,100,40],"expected":""}})
        before=self.store.snapshot()
        with self.assertRaises(ValueError):self.store.save(self.size,{"map.tab":{"box":[0,0,1921,10]}})
        self.assertEqual(self.store.snapshot(),before)
        self.assertEqual(CalibrationStore(self.path).snapshot(),before)

    def test_repeat_is_preview_and_preserves_confirmed_anchors(self):
        boxes={"scoreboard.row.1":[10,100,600,180],"scoreboard.row.5":[10,500,600,580],"scoreboard.identity.1":[20,110,250,125],"scoreboard.score.1":[400,140,470,165],"scoreboard.outcome.1":[20,126,38,147]}
        boxes.update({f"scoreboard.perk.1.{i}":[50+i*35,135,80+i*35,165] for i in range(1,5)})
        self.store.save(self.size,{key:{"box":box} for key,box in boxes.items()})
        preview=self.store.repeat_scoreboard(self.size)
        self.assertIsNone(self.store.box("scoreboard.identity.2",self.size))
        self.assertEqual(preview["scoreboard.identity.5"]["box"],[20,510,250,525])
        self.assertNotIn("scoreboard.outcome.5",preview)
        self.store.save(self.size,preview)
        self.assertEqual(self.store.box("scoreboard.row.5",self.size),(10,500,600,580))

    def test_malformed_profile_disables_instead_of_guessing(self):
        self.path.write_text('{"version":1,"profiles":{"1920x1080":{"map.intro":{"box":[0,0,5000,20]}}}}')
        store=CalibrationStore(self.path)
        self.assertTrue(store.error);self.assertIsNone(store.box("map.intro",self.size))

    def test_strict_controls_do_not_expand(self):
        from dbd_tracker.game_phase import probe_managed_controls
        calls=[]
        capture=lambda rect:calls.append(rect) or rect
        control=lambda rect:[("Ready",.99)] if rect==(30,40,110,70) else [("Back",.99)]
        rect=(0,0,*self.size)
        self.assertEqual(probe_managed_controls(rect,capture,control,self.store).phase,"unknown")
        self.assertEqual(calls,[])
        self.store.save(self.size,{"lobby.ready":{"box":[30,40,110,70]},"lobby.back":{"box":[1,2,20,30]}})
        self.assertEqual(probe_managed_controls(rect,capture,control,self.store).phase,"lobby")
        self.assertEqual(calls,[(30,40,110,70),(1,2,20,30)])
