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
