import unittest
from uuid import UUID, uuid4
from dbd_tracker.game_state.engine import GameStateEngine
from dbd_tracker.game_state import events as E
from dbd_tracker.game_state.models import GamePhase as P, CaptureHealth as C, RecognitionStatus as R, SaveStatus as S, PlayerRole
from dbd_tracker.game_state.machine import allows, decision
from dbd_tracker.game_state.observations import FrameStamp, FrameTime, Kind, Observation
from dbd_tracker.auto_record import ScoreboardInbox, ScoreboardSnapshot
from PIL import Image

class GameStateTests(unittest.TestCase):
    def setUp(self):
        self.now=100.;self.seq=0;self.epoch=1
        self.e=GameStateEngine(lambda:self.now);self.e.set_capture(C.RUNNING,self.epoch)
        self.events=[];self.e.bus.subscribe(self.events.append)
    def frame(self):
        self.seq+=1;self.now+=.2
        return FrameStamp(str(self.seq),self.epoch,self.seq,self.now)
    def submit(self,phase=P.UNKNOWN,kind=Kind.PHASE,frame=None,**kwargs):
        f=frame or self.frame()
        return self.e.observe(Observation(kind,f,"test",self.now,1.,phase=phase,**kwargs))
    def phase(self,p):
        self.submit(p);self.submit(p)
        return self.e.snapshot().phase
    def scoreboard(self):
        return self.submit(kind=Kind.SCOREBOARD,verified=True)
    def test_sequence_and_independent_status(self):
        for p in (P.MENU,P.SEARCH,P.LOBBY,P.LOADING):
            self.assertEqual(self.phase(p),p)
        mid=self.e.snapshot().match_id;UUID(mid)
        self.assertEqual(self.phase(P.MATCH),P.MATCH_START)
        self.assertEqual(self.phase(P.MATCH),P.MATCH)
        self.e.update_session(mid,recognition=R.ERROR,save=S.REVIEW,role=PlayerRole.KILLER)
        self.e.set_capture(C.UNAVAILABLE)
        self.assertEqual(self.e.snapshot().phase,P.MATCH)
        self.assertEqual(self.e.snapshot().match_id,mid)
        self.assertEqual(self.e.snapshot().session.recognition,R.ERROR)
        self.epoch=2;self.e.set_capture(C.RUNNING,2)
        self.assertEqual(self.phase(P.MATCH),P.MATCH)
        self.assertEqual(self.e.snapshot().match_id,mid)
        self.assertTrue(self.scoreboard())
        self.assertEqual(self.e.snapshot().phase,P.RESULTS)
        self.assertEqual(self.phase(P.MATCH),P.RESULTS)
        self.assertEqual(self.phase(P.LOBBY),P.LOBBY)
        self.phase(P.LOADING);self.assertNotEqual(self.e.snapshot().match_id,mid)
        self.assertEqual(sum(isinstance(e,E.MatchEnded) for e in self.events),1)
        self.assertEqual(sum(isinstance(e,E.LobbyExited) for e in self.events),2)
    def test_start_anywhere_and_unknown(self):
        self.assertEqual(self.phase(P.MATCH),P.MATCH)
        mid=self.e.snapshot().match_id
        self.phase(P.UNKNOWN)
        self.assertEqual(self.e.snapshot().match_id,mid)
        self.assertTrue(self.scoreboard())
        self.assertEqual(self.e.snapshot().phase,P.RESULTS)
    def test_scoreboard_available_from_all_phases(self):
        for p in P:
            self.setUp();self.phase(p);self.scoreboard()
            self.assertEqual(self.e.snapshot().phase,P.RESULTS,p)
            self.assertIsNotNone(self.e.snapshot().match_id)
    def test_late_map_routes_to_archived_session_only(self):
        self.phase(P.LOADING);old=self.e.snapshot().match_id
        f=self.frame();self.phase(P.MATCH);self.scoreboard();self.phase(P.LOBBY);self.phase(P.LOADING)
        new=self.e.snapshot().match_id
        self.assertTrue(self.submit(kind=Kind.MAP,frame=f,verified=True,map_id="old",match_id=old))
        self.assertEqual(self.e.session(old).map_id,"old")
        self.assertEqual(self.e.session(new).map_id,"")
        self.assertFalse(self.submit(kind=Kind.MAP,frame=f,verified=True,map_id="wrong",match_id=new))
    def test_reject_late_phase_old_epoch_and_duplicate_frame(self):
        f=self.frame();self.submit(P.LOBBY,frame=f)
        self.assertFalse(self.submit(P.LOBBY,frame=f))
        self.assertEqual(self.e.snapshot().phase,P.UNKNOWN)
        self.phase(P.MATCH)
        self.assertFalse(self.submit(P.MENU,frame=f))
        old=self.frame();self.epoch=2;self.e.set_capture(C.RUNNING,2)
        self.assertFalse(self.submit(kind=Kind.SCOREBOARD,frame=old,verified=True))
        self.assertEqual(self.e.snapshot().phase,P.MATCH)
    def test_pending_and_low_confidence(self):
        f=self.frame()
        self.assertFalse(self.e.observe(Observation(Kind.PHASE,f,"weak",self.now,.3,phase=P.LOBBY)))
        self.assertEqual(self.e.snapshot().pending,P.UNKNOWN)
    def test_capture_contract(self):
        f=self.frame();at=FrameTime(f)
        self.assertEqual(float(at),f.captured_at)
        self.assertEqual(at.stamp,f)
    def test_retained_scoreboard_after_new_lobby(self):
        f=self.frame()
        self.phase(P.LOBBY)
        self.now+=30
        self.phase(P.LOADING)
        current=self.e.snapshot().match_id
        archived=self.e.resolve_scoreboard(FrameTime(f))
        self.assertNotEqual(archived.match_id,current)
        self.assertEqual(self.e.snapshot().match_id,current)
        self.assertEqual(self.e.snapshot().phase,P.LOADING)
        self.assertEqual(self.e.resolve_scoreboard(FrameTime(f)).match_id,archived.match_id)

    def test_retained_scoreboard_from_unknown(self):
        f=self.frame()
        s=self.e.resolve_scoreboard(FrameTime(f))
        self.assertEqual(s.match_id,self.e.snapshot().match_id)
        self.assertEqual(self.e.snapshot().phase,P.RESULTS)

    def test_policy_matrix(self):
        for p in P:
            self.assertEqual(allows(p,"streamers"),p==P.LOBBY)
            self.assertEqual(allows(p,"timers"),p in (P.MATCH_START,P.MATCH))
            self.assertTrue(allows(p,"f9"));self.assertTrue(allows(p,"scoreboard"))
            for observed in P:
                target,_=decision(p,observed)
                if observed==P.UNKNOWN:self.assertIsNone(target)
                if p==P.RESULTS and observed in (P.MATCH_START,P.MATCH):self.assertIsNone(target)
        self.assertTrue(allows(P.LOADING,"maps"))
        self.assertFalse(allows(P.RESULTS,"timeline"))
    def test_f9_gameplay_does_not_discard_distinct_scoreboard(self):
        from PIL import ImageDraw
        box=ScoreboardInbox();a=Image.new("RGB",(120,100))
        b=a.copy();ImageDraw.Draw(b).rectangle((15,25,35,65),fill="white")
        mid=uuid4().hex
        self.assertTrue(box.offer_manual(ScoreboardSnapshot(a,1,"",mid)))
        self.assertTrue(box.offer(ScoreboardSnapshot(b,2,"",mid)))
        self.assertEqual(box.claim_request()[0],False)
        self.assertEqual(box.claim_request()[0],True)

    def test_identical_scoreboards_distinct_sessions(self):
        box=ScoreboardInbox();im=Image.new("RGB",(120,100))
        a,b=uuid4().hex,uuid4().hex
        self.assertTrue(box.offer(ScoreboardSnapshot(im,1,"",a)))
        self.assertFalse(box.offer(ScoreboardSnapshot(im,2,"",a)))
        self.assertTrue(box.offer(ScoreboardSnapshot(im,3,"",b)))
        self.assertEqual(box.claim().match_id,a)
        self.assertEqual(box.claim().match_id,b)
if __name__=="__main__":unittest.main()
