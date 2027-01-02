"""Real recognition on synthetic labels; no game artwork or player data."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from PIL import Image, ImageDraw, ImageFont
from dbd_tracker.lobby_streamers import Characters,LobbyOCR
from dbd_tracker.template_calibration import TemplateCalibration
from dbd_tracker.recognition.lobby_lines import line_regions,recognize_lines


class FastLobbyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from rapidocr_onnxruntime import RapidOCR
        from dbd_tracker.performance_monitor import configure_opencv
        configure_opencv()
        cls.engine=RapidOCR(intra_op_num_threads=1,inter_op_num_threads=1)
        cls.catalog=Characters(json.loads((Path(__file__).parents[1]/"assets"/"characters.json").read_text(encoding="utf-8")))

    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.size=(1280,720)
        self.cal=TemplateCalibration(Path(folder.name)/"cal.json")
        self.ocr=LobbyOCR.__new__(LobbyOCR)
        self.ocr.reader=self.engine;self.ocr.language="en";self.ocr.calibration=self.cal
        self.ocr.alternate_reader=lambda:None
        self.ocr.read_zone=Mock(side_effect=AssertionError("General detector must not run"))
        self.ocr.read_control=Mock(side_effect=AssertionError("No controls outside calibrated ROI"))

    def setup_role(self,role):
        regions={f"lobby.{role}.nick.{i}":(250*i-195,100 if role=="survivor" else 350,250*i+15,155 if role=="survivor" else 405) for i in range(1,5)}
        self.cal.save_lobby_rectangles("lobby-"+role,self.size,regions)
        return regions

    @staticmethod
    def render(size,regions,labels,bg=(41,58,77)):
        im=Image.new("RGB",size,bg)
        d=ImageDraw.Draw(im)
        header=ImageFont.load_default(size=18)
        nick=ImageFont.load_default(size=15)
        for (l,t,r,b),(title,name) in zip(regions.values(),labels):
            d.text(((l+r)//2,t+3),title,font=header,fill=(240,240,240),anchor="mt")
            d.text(((l+r)//2,t+26),name,font=nick,fill=(180,180,180),anchor="mt")
        return im

    def test_survivor_and_killer_with_one_batch_and_animated_background(self):
        survivor=self.setup_role("survivor")
        killer=self.setup_role("killer")
        labels=[("MEG THOMAS","LocalOwner"),("FENG MIN","TestPeerOne"),("DAVID KING","David King"),("ACE VISCONTI","TestPeerTwo")]
        for bg in [(41,58,77),(55,70,85)]:
            image=self.render(self.size,survivor,labels,bg)
            audit=[]
            ok,players=self.ocr.scan(image,self.catalog,"LocalOwner",audit)
            self.assertTrue(ok)
            self.assertEqual(self.ocr.lobby_role,"survivor")
            self.assertEqual({p.nickname for p in players},{"TestPeerOne","TestPeerTwo"})
        # Unknown/clipped nickname is not considered the character caption.
        image=self.render(self.size,killer,[("MEG THOMAS","TestPeerOne"),("FENG MIN",""),("DAVID KING",""),("ACE VISCONTI","TestPeerTwo")])
        audit=[]
        ok,players=self.ocr.scan(image,self.catalog,"LocalOwner",audit)
        self.assertTrue(ok)
        self.assertEqual(self.ocr.lobby_role,"killer")
        self.assertEqual({p.nickname for p in players},{"TestPeerOne","TestPeerTwo"})
        self.assertEqual(sum(o.state=="unreadable" for o in audit),2)
        self.ocr.read_zone.assert_not_called()
        self.ocr.read_control.assert_not_called()

    def test_missing_or_different_resolution_is_inactive(self):
        image=Image.new("RGB",self.size,"white")
        self.ocr.read_template_lines=Mock(side_effect=AssertionError("Uncalibrated pixels"))
        self.assertFalse(self.ocr.scan(image,self.catalog,"LocalOwner")[0])
        self.setup_role("survivor")
        self.assertFalse(self.ocr.scan(Image.new("RGB",(1920,1080)),self.catalog,"LocalOwner")[0])
        self.ocr.read_template_lines.assert_not_called()

    def test_crop_bounds_and_recognition_only(self):
        from dbd_tracker.recognition.ocr import LockedEngine
        from types import SimpleNamespace
        import numpy as np
        native=Mock()
        native.text_rec.return_value=([("Alpha",.99),("Beta",.98)],0.)
        # Explicitly exercise the native recognition-only helper instead of detector.
        from dbd_tracker.recognition.lobby_lines import recognize_packed
        del native.recognize_packed
        engine=LockedEngine(native,SimpleNamespace())
        arrays=[np.full((14,71,3),120,np.uint8),np.full((18,93,3),230,np.uint8)]
        self.assertEqual(recognize_lines(engine,arrays),[("Alpha",.99),("Beta",.98)])
        actual=native.text_rec.call_args.args[0]
        for a,b in zip(arrays,actual):np.testing.assert_array_equal(a,b)
        native.assert_not_called()

    def test_native_worker_batch_recognizes_two_independent_lines(self):
        """Exercise the actual spawned process and its shared-memory protocol."""
        from dbd_tracker.runtime_worker import IsolatedOCR
        import numpy as np
        native=IsolatedOCR(intra_op_num_threads=1,inter_op_num_threads=1)
        self.addCleanup(native.worker.close)
        crops=[]
        for nickname in ("AlphaTest","BetaTest"):
            im=Image.new("RGB",(160,36),(41,58,77))
            ImageDraw.Draw(im).text((80,5),nickname,font=ImageFont.load_default(size=20),fill="white",anchor="mt")
            crops.append(np.array(im)[:,:,::-1].copy())
        self.assertEqual([text for text,_ in recognize_lines(native,crops)],["AlphaTest","BetaTest"])
