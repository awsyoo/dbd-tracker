import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from dbd_tracker.auto_record import AutoRecordGate
from dbd_tracker.game_phase import PhaseState, phase_from_controls, Evidence
from dbd_tracker import tracker


class AutoRecordTests(unittest.TestCase):
    def test_once_per_scoreboard_and_retry_is_bounded(self):
        g=AutoRecordGate()
        claim=lambda now,**kw:g.claim(now,**{"enabled":True,"scoreboard":True,"busy":False,**kw})
        self.assertFalse(claim(1,busy=True))
        self.assertFalse(claim(1,enabled=False))
        self.assertFalse(claim(1,scoreboard=False))
        self.assertTrue(claim(1))
        self.assertFalse(claim(2))
        self.assertTrue(claim(4))
        self.assertFalse(claim(10))
        g.observe("unknown")
        self.assertFalse(claim(12))
        self.assertTrue(claim(16))
        g.observe("lobby")
        self.assertTrue(claim(17))
        g.recognized()
        for phase in ("unknown","results","unknown"):
            g.observe(phase)
            self.assertFalse(claim(20))
        g.observe("match")  # Spectating after an early escape.
        self.assertFalse(claim(21))
        g.observe("loading")
        self.assertTrue(claim(22))

    def test_manual_recognition_prevents_automatic_duplicate(self):
        g=AutoRecordGate()
        g.recognized()
        self.assertFalse(g.claim(1,enabled=True,scoreboard=True,busy=False))
        g.observe("loading")
        self.assertTrue(g.claim(2,enabled=True,scoreboard=True,busy=False))

    def test_only_exact_visible_final_scoreboard_confirmed(self):
        lines=lambda *words:[(w,.99) for w in words]
        screen=phase_from_controls(lines("CONTINUE"),heading=lines("MATCH","SCOREBOARD"))
        general=phase_from_controls(lines("CONTINUE"),heading=lines("MATCH RESULTS"))
        self.assertTrue(screen.scoreboard)
        self.assertFalse(general.scoreboard)
        self.assertTrue(phase_from_controls(lines("ПРОДОЛЖИТЬ"),heading=lines("ТАБЛИЦА РЕЗУЛЬТАТОВ")).scoreboard)
        self.assertFalse(phase_from_controls(lines("CONTINUE"),heading=lines("SETTINGS","MATCH SCOREBOARD")).scoreboard)
        s=PhaseState()
        s.observe(general,1);s.observe(screen,2)
        self.assertTrue(s.scoreboard_visible(2))  # Exact heading and independent Continue button.
        s.observe(screen,3)
        self.assertTrue(s.scoreboard_visible(3))
        s.observe(Evidence(),4)
        self.assertFalse(s.scoreboard_visible(4))

    def test_exact_title_without_continue_and_slow_ocr(self):
        screen=phase_from_controls([],heading=[("MATCH SCOREBOARD",.80)])
        self.assertTrue(screen.scoreboard)
        state=PhaseState()
        state.observe(screen,1);state.observe(screen,7)
        self.assertTrue(state.scoreboard_visible(7))
        self.assertFalse(state.scoreboard_visible(16))
        self.assertFalse(phase_from_controls([],heading=[("MATCH DETAILS",.99),("SCOREBOARD",.99)]).scoreboard)

    def rows(self):
        return [replace(r,score=10000+r.slot,nickname=r.nickname or "OtherPlayer",
                        status="player" if r.status=="skip" else r.status,
                        outcome="dead" if r.role=="survivor" else "unknown",
                        confidence=.99,uncertain=False,notes="",perks=tuple(p if p is not None else "" for p in r.perks)) for r in tracker.demo_match("Tester")]

    def test_safe_auto_save_and_database_deduplication(self):
        rows=self.rows()
        self.assertTrue(tracker.auto_record_ready(rows,"Tester"))
        self.assertFalse(tracker.auto_record_ready(rows,"Tester",False))
        for changed in (
            replace(rows[0],nickname="Wrong"),replace(rows[0],uncertain=True),
            replace(rows[0],score=None),replace(rows[0],outcome="unknown"),
            replace(rows[0],confidence=.65),replace(rows[0],perks=(None,"","","")),replace(rows[0],character="THE SPIRIT"),
        ):
            self.assertFalse(tracker.auto_record_ready([changed,*rows[1:]],"Tester"))
        with tempfile.TemporaryDirectory() as d:
            store=tracker.Store(Path(d)/"db.sqlite")
            self.assertTrue(store.add(rows,"Tester"))
            self.assertFalse(store.add(rows,"Tester"))
            self.assertEqual(len(store.list_matches()),1)


class IndependentScoreboardTests(unittest.TestCase):
    def image(self,other=False):
        from PIL import Image,ImageDraw
        im=Image.new("RGB",(1280,720),"#202020")
        d=ImageDraw.Draw(im)
        for i in range(5):
            y=180+i*70
            name=("DIFFERENT NAME" if other else "PLAYER NAME")+str(i)
            d.text((185,y),name,fill="white")
            d.text((470,y+25),("99999" if other else "12345"),fill="white")
        return im

    def test_header_detected_without_phase_continue_or_hud(self):
        from dbd_tracker.auto_record import detect_scoreboard
        from unittest.mock import Mock
        for title in ("MATCH SCOREBOARD","ТАБЛИЦА РЕЗУЛЬТАТОВ","MATCH SCOREBOARD 1"):
            read=Mock(return_value=[(title,.96)])
            self.assertTrue(detect_scoreboard(self.image(),read))
            read.assert_called_once()
        self.assertFalse(detect_scoreboard(self.image(),Mock(return_value=[("MATCH RESULTS",.99)])))
        self.assertFalse(detect_scoreboard(self.image(),Mock(return_value=[("MATCH DETAILS",.99),("SCOREBOARD",.99)])))

    def test_retains_original_frame_distinguishes_matches_and_manual_dedup(self):
        from dbd_tracker.auto_record import ScoreboardInbox,ScoreboardSnapshot
        q=ScoreboardInbox()
        image=self.image()
        first=ScoreboardSnapshot(image,10,"coaltower")
        self.assertTrue(q.offer(first))
        self.assertFalse(q.offer(ScoreboardSnapshot(image.copy(),11)))
        self.assertFalse(q.offer(ScoreboardSnapshot(self.image(True),12,"bloodlodge")))
        q.absent();q.absent()
        self.assertTrue(q.offer(ScoreboardSnapshot(self.image(True),20,"bloodlodge")))
        # UI stays busy until later; the actual original frame/map survive.
        self.assertIs(q.claim(),first)
        self.assertIs(first.image,image)
        self.assertEqual(q.claim().map_id,"bloodlodge")
        self.assertIsNone(q.claim())
        q.retry(first,30)
        q.absent();q.absent()
        self.assertFalse(q.offer(ScoreboardSnapshot(image,31)))
        self.assertTrue(q.offer(ScoreboardSnapshot(image,34)))
        q.remember_manual(image)
        self.assertIsNone(q.claim())
        self.assertFalse(q.offer(ScoreboardSnapshot(image,35)))

    def test_map_snapshot_uses_capture_time_not_processing_time(self):
        from dbd_tracker.map_stats import MapVisit
        v=MapVisit()
        v.observe("lobby",None,1)
        self.assertTrue(v.note_map("coaltower",2,confirmed=True))
        v.observe("match",None,4)
        v.observe("results",None,40)
        # Later HUD and even a new lobby cannot erase the map of an earlier image.
        self.assertEqual(v.scoreboard_map(39),"coaltower")
        v.observe("lobby",None,50)
        v.observe("lobby",None,51)
        self.assertTrue(v.note_map("bloodlodge",60,confirmed=True))
        self.assertEqual(v.scoreboard_map(39),"coaltower")
        self.assertEqual(v.scoreboard_map(55),"")
        self.assertEqual(v.scoreboard_map(61),"bloodlodge")

    def test_watcher_keeps_detected_frame_before_ui_claim(self):
        from dbd_tracker.auto_record import MatchScreenMonitor
        from unittest.mock import Mock
        stop=Mock()
        stop.is_set.side_effect=[False,False,True]
        source=self.image()
        monitor=MatchScreenMonitor(Mock(return_value=source),Path("."),lambda:"en",
            lambda:True,lambda:False,Mock(),lambda at:"coaltower",stop)
        monitor._reader=Mock(return_value=Mock(return_value=[("MATCH SCOREBOARD",.98)]))
        monitor._run()
        snapshot=monitor.inbox.claim()
        self.assertIs(snapshot.image,source)
        self.assertEqual(snapshot.map_id,"coaltower")
        monitor.capture.assert_called_once()
