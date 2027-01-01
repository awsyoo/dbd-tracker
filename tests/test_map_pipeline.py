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

    def test_calibrated_intro_and_tab_region_round_trip(self):
        from dbd_tracker.map_overlay import OverlaySettings,region,valid_map_region,DEFAULT_INTRO_REGION
        from tempfile import TemporaryDirectory
        from pathlib import Path
        settings=OverlaySettings(intro_region=(.02,.80,.35,.92),tab_region=(.6,.1,.93,.2))
        with TemporaryDirectory() as directory:
            path=Path(directory)/"map.json";settings.save(path)
            self.assertEqual(OverlaySettings.load(path),settings)
            self.assertEqual(region((-1920,0,0,1080),"tab",settings),(-768,108,-134,216))
            path.write_text('{"intro_region":[0.8,0.3,0.1,0.4]}')
            self.assertEqual(OverlaySettings.load(path).intro_region,DEFAULT_INTRO_REGION)
        self.assertFalse(valid_map_region((0,0,float('nan'),1)))

    def test_tab_reader_requires_exact_title_and_menu_context_if_uncalibrated(self):
        from dbd_tracker.recognition.detectors.maps import read_tab_banner
        im=Image.new("RGB",(1600,900))
        self.assertEqual(read_tab_banner(lambda _:[("Coal Tower",.99)],im,wide=True),(None,False,False))
        self.assertEqual(read_tab_banner(lambda _:[("Map: Coal Tower",.99)],im,wide=True),("coaltower",False,True))
        self.assertEqual(read_tab_banner(lambda _:[("Coal Tower",.99)],im),("coaltower",False,True))
        self.assertEqual(read_tab_banner(lambda _:[("Coal Towe",.99)],im),(None,False,False))
        self.assertEqual(read_tab_banner(lambda _:[("Coal Tower",.99),("Autohaven Wreckers",.99)],im),(None,False,False))

    def test_tab_does_not_create_a_match_and_confirms_existing_match(self):
        def tab(frame):
            return self.core.observe(Observation(Kind.MAP,frame,"map_tab",self.now,.95,map_id="coaltower",map_exact=True))
        self.phase(P.LOBBY);self.phase(P.LOBBY)
        self.assertFalse(tab(self.frame()));self.assertFalse(tab(self.frame()))
        self.assertEqual(self.core.snapshot().phase,P.LOBBY)
        self.phase(P.MATCH);self.phase(P.MATCH)
        self.assertFalse(tab(self.frame()));self.assertTrue(tab(self.frame()))
        self.assertEqual(self.core.snapshot().session.map_id,"coaltower")

    def test_two_exact_tab_reads_recover_from_an_unconfirmed_intro_guess(self):
        self.phase(P.LOADING);self.phase(P.LOADING)
        self.vote(self.frame(),"bloodlodge")
        self.phase(P.MATCH);self.phase(P.MATCH)
        def tab():
            f=self.frame()
            return self.core.observe(Observation(Kind.MAP,f,"map_tab",self.now,.95,map_id="coaltower",map_exact=True))
        self.assertFalse(tab());self.assertTrue(tab())
        self.assertEqual(self.core.snapshot().session.map_id,"coaltower")

    def test_tab_retry_is_passive_and_clears_when_not_eligible(self):
        from dbd_tracker.map_overlay import TabRetry
        key=Mock(return_value=True);retry=TabRetry(key)
        self.assertTrue(retry.active(10,True));key.return_value=False
        self.assertTrue(retry.active(11,True));self.assertFalse(retry.active(11.1,False))
        self.assertFalse(retry.active(11.2,True))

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
