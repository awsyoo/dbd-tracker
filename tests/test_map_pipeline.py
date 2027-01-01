import unittest
from unittest.mock import patch,Mock
from PIL import Image

from dbd_tracker.auto_record import MapFrames
from dbd_tracker.game_state.engine import GameStateEngine
from dbd_tracker.game_state.models import GamePhase as P,CaptureHealth as C
from dbd_tracker.game_state.observations import FrameStamp,FrameTime,Kind,Observation
from dbd_tracker.map_overlay import read_map_banner_evidence
from dbd_tracker.recognition.detectors.maps import MapBannerDetector


class MapPipelineTests(unittest.TestCase):
    def setUp(self):
        self.now=100.;self.seq=0
        self.core=GameStateEngine(lambda:self.now);self.core.set_capture(C.RUNNING,1)

    def frame(self):
        self.now+=.25;self.seq+=1
        return FrameStamp(str(self.seq),1,self.seq,self.now)

    def phase(self,p,frame=None):
        f=frame or self.frame()
        return self.core.observe(Observation(Kind.PHASE,f,"phase",self.now,1.,phase=p))

    def vote(self,f,map_id="coaltower",verified=False):
        return self.core.observe(Observation(Kind.MAP,f,"map_watch",self.now,.95,map_id=map_id,verified=verified))

    def test_quality_order_two_distinct_frames(self):
        self.phase(P.LOADING);self.phase(P.LOADING)
        a,b=self.frame(),self.frame()
        self.assertFalse(self.vote(b))
        self.assertTrue(self.vote(a))
        self.assertEqual(self.core.snapshot().session.map_id,"coaltower")

    def test_banner_before_session_confirmation_binds_to_first_boundary(self):
        early=self.frame()
        self.phase(P.LOADING,early)
        self.assertFalse(self.vote(early))
        second=self.frame()
        self.assertFalse(self.vote(second))
        self.assertTrue(self.phase(P.LOADING,second))
        self.assertEqual(self.core.snapshot().session.map_id,"coaltower")

    def test_previous_lobby_frame_is_never_attached_to_new_match(self):
        self.phase(P.LOBBY);self.phase(P.LOBBY)
        self.vote(self.frame(),verified=True)
        self.phase(P.LOADING);self.phase(P.LOADING)
        self.assertFalse(self.core.snapshot().session.map_id)

    def test_conflicting_weak_candidates_do_not_confirm(self):
        self.phase(P.LOADING);self.phase(P.LOADING)
        self.vote(self.frame(),"coaltower")
        self.vote(self.frame(),"bloodlodge")
        self.vote(self.frame(),"coaltower")
        self.vote(self.frame(),"coaltower")
        self.assertFalse(self.core.snapshot().session.map_id)

    def test_identical_banner_retains_distinct_capture_identities(self):
        frames=MapFrames(limit=4)
        image=Image.new("RGB",(100,50))
        a,b=self.frame(),self.frame()
        with patch.object(frames,"quality",return_value=.8):
            frames.offer(image,FrameTime(a));frames.offer(image,FrameTime(a));frames.offer(image,FrameTime(b))
        first=frames.take(self.now);second=frames.take(self.now)
        self.assertEqual({first[1].stamp.frame_id,second[1].stamp.frame_id},{a.frame_id,b.frame_id})
        self.assertIsNone(frames.take(self.now))

    def test_conflicting_realm_rejects_map_even_if_exact(self):
        im=Image.new("RGB",(100,50))
        lines=[("Coal Tower",.98),("Autohaven Wreckers",.99)]
        self.assertEqual(read_map_banner_evidence(lambda _:lines,im),(None,False))

    def test_map_detector_shares_exact_crops_but_not_languages(self):
        detector=MapBannerDetector(max_entries=2);image=Image.new("RGB",(100,50))
        read=Mock(return_value=[("Coal Tower",.98)])
        self.assertEqual(detector.read(read,image,"en"),("coaltower",True))
        self.assertEqual(detector.read(read,image.copy(),"en"),("coaltower",True))
        self.assertEqual(read.call_count,2)
        detector.read(read,image,"ru")
        self.assertEqual(read.call_count,4)
        self.assertEqual(detector.stats()["hits"],1)

    def test_live_exact_title_uses_one_ocr_and_two_distinct_frames(self):
        im=Image.new("RGB",(100,50))
        detector=MapBannerDetector();read=Mock(return_value=[("Coal Tower",.98)])
        self.assertEqual(detector.read_live(read,im,"en"),("coaltower",False,True))
        read.assert_called_once()
        self.phase(P.LOBBY);self.phase(P.LOBBY)
        a,b=self.frame(),self.frame()
        def exact(f,map_id="coaltower"):
            return self.core.observe(Observation(Kind.MAP,f,"map_watch",self.now,.8,map_id=map_id,map_exact=True))
        self.assertFalse(exact(b));self.assertFalse(exact(b))
        self.assertEqual(self.core.snapshot().phase,P.LOBBY)
        self.assertTrue(exact(a))
        self.assertEqual(self.core.snapshot().phase,P.LOADING)
        self.assertEqual(self.core.snapshot().session.map_id,"coaltower")
        self.assertEqual(self.core.snapshot().session.start_sequence,a.sequence)

    def test_conflicting_exact_intro_does_not_start_match(self):
        self.phase(P.LOBBY);self.phase(P.LOBBY)
        for map_id in ("coaltower","bloodlodge"):
            f=self.frame()
            self.assertFalse(self.core.observe(Observation(Kind.MAP,f,"map_watch",self.now,.8,map_id=map_id,map_exact=True)))
        self.assertEqual(self.core.snapshot().phase,P.LOBBY)

    def test_two_retained_exact_titles_can_enrich_partial_match(self):
        self.phase(P.LOBBY);self.phase(P.LOBBY)
        a,b=self.frame(),self.frame()
        self.phase(P.MATCH);self.phase(P.MATCH)
        for f,wanted in ((b,False),(a,True)):
            self.assertEqual(self.core.observe(Observation(Kind.MAP,f,"map_watch",self.now,.8,map_id="coaltower",map_exact=True)),wanted)
        self.assertEqual(self.core.snapshot().session.map_id,"coaltower")

    def test_live_exact_title_conflicting_realm_is_rejected_without_retry(self):
        from dbd_tracker.recognition.detectors.maps import read_live_banner
        read=Mock(return_value=[("Coal Tower",.98),("Autohaven Wreckers",.98)])
        self.assertEqual(read_live_banner(read,Image.new("RGB",(100,50))),(None,False,False))
        read.assert_called_once()

    def test_weak_banner_is_not_a_loading_phase(self):
        from dbd_tracker.game_phase import probe
        from dbd_tracker.recognition_cache import ExactFeatures
        rect=(0,0,1920,1080)
        capture=lambda box:Image.new("RGB",(box[2]-box[0],box[3]-box[1]))
        detector=Mock();detector.read.return_value=("coaltower",False)
        with patch("dbd_tracker.game_phase.classify_state",return_value=(None,0.)):
            e=probe(rect,capture,Mock(return_value=[]),[],ExactFeatures(),
                    map_during_match=True,map_detector=detector)
            self.assertEqual((e.phase,e.map_id),("unknown","coaltower"))
            detector.read.return_value=("coaltower",True)
            e=probe(rect,capture,Mock(return_value=[]),[],ExactFeatures(),
                    map_during_match=True,map_detector=detector)
            self.assertEqual((e.phase,e.map_id),("loading","coaltower"))


if __name__=="__main__":unittest.main()
