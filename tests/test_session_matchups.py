import os
import sys
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dbd_tracker.killer_matchups import analyze_matchups
from dbd_tracker.session_stats import build_sessions
from dbd_tracker.tracker import MatchData, Store, character_display_name
from test_tracker import rows

NOW=datetime(2026,12,26,15,tzinfo=timezone.utc)
BASE=datetime(2026,12,25,22,tzinfo=timezone.utc)

def match(i,minutes=0,role="survivor",outcome="escaped",dead=0,escaped=4,known=4,character="STEVE HARRINGTON",date=None):
    return MatchData(i,date if date is not None else (BASE+timedelta(minutes=minutes)).isoformat(),role,character,20000,outcome,dead,escaped,0,known)

class SessionTests(unittest.TestCase):
    def test_midnight_and_gap_boundary_and_unsorted_matches(self):
        data=[match(5,245),match(1,90),match(2,120),match(3,180),match(4,241)]
        result=build_sessions(data,60,now=NOW)
        self.assertEqual([[m.id for m in s.matches] for s in result.sessions],[[4,5],[1,2,3]])
        self.assertEqual(result.total_matches,5)
        self.assertNotEqual(result.sessions[1].start.date(),result.sessions[1].end.date())
        self.assertEqual(len(build_sessions(data,90,now=NOW).sessions),1)
    def test_period_includes_entire_session_and_invalid_timestamps(self):
        boundary=NOW-timedelta(days=7)
        data=[match(1,date=(boundary-timedelta(minutes=30)).isoformat()),
              match(2,date=boundary.isoformat()),match(3,date="invalid"),
              match(4,date=(NOW+timedelta(days=1)).isoformat()),
              match(5,date=(boundary-timedelta(days=1)).isoformat())]
        result=build_sessions(data,60,7,NOW)
        self.assertEqual(result.total_matches,2)
        self.assertEqual(result.undated,2)
    def test_role_specific_streaks_and_unknown_outcomes(self):
        data=[match(1,0),match(2,10,"killer",dead=3,escaped=1),
              match(3,20),match(4,30,"killer",dead=3,escaped=0,known=3),
              match(5,40,outcome="left"),match(6,50,outcome="dead"),
              match(7,60,outcome="dead"),match(8,70,"killer",dead=2,escaped=2),
              match(9,80,"killer",dead=1,escaped=3),
              match(10,90,"killer",dead=1,escaped=0,known=1)]
        s=build_sessions(data,60,now=NOW).sessions[0]
        self.assertEqual((s.survivor_streak.best_positive,s.survivor_streak.best_negative),(2,2))
        self.assertEqual((s.killer_streak.best_positive,s.killer_streak.best_negative),(2,2))
        self.assertEqual(s.killer_streak.current_negative,0)
        self.assertEqual(s.summary.survivor.known,4)
        self.assertEqual(s.summary.killer.known,3)
    def test_invalid_filter(self):
        with self.assertRaises(ValueError):build_sessions([],42,now=NOW)

class MatchupTests(unittest.TestCase):
    def test_personal_and_team_denominators_and_unknown_killers(self):
        data=[match(1,dead=2,escaped=2),match(2,outcome="dead",dead=4,escaped=0),
              match(3,outcome="left",dead=1,escaped=1,known=2),
              match(4,role="killer"),match(5,outcome="dead",dead=4,escaped=0),
              match(6,character="MEG THOMAS"),match(7)]
        seats=[(1,"THE SPIRIT"),(2,"THE SPIRIT"),(3,"THE SPIRIT"),(4,"THE SPIRIT"),(6,"THE HUNTRESS"),(7,"THE SPIRIT"),(7,"THE HUNTRESS")]
        r=analyze_matchups(data,seats,now=NOW)
        self.assertEqual((r.total,r.identified),(6,4))
        by={a.character:a for a in r.rows}
        spirit=by["THE SPIRIT"]
        self.assertEqual((spirit.personal.matches,spirit.personal.known,spirit.personal.escape_rate),(3,2,.5))
        self.assertEqual(spirit.team.known,2)
        self.assertEqual(spirit.team_escape_rate,.25)
        self.assertEqual(by[""].personal.matches,2)
        self.assertEqual(analyze_matchups(data,seats,survivor="MEG THOMAS",now=NOW).total,1)
    def test_store_includes_anonymous_and_legacy_alias_and_refresh_after_edit(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"db.sqlite";store=Store(p)
            rr=rows(1)
            rr[4].character="Henry Creel";rr[4].nickname="";rr[4].status="anonymous"
            store.add(rr,"TestSelf",played_at=BASE.isoformat())
            # Legacy alias is normalized on read as well as when saving.
            with closing(sqlite3.connect(p)) as db,db:
                db.execute("UPDATE encounters SET character='Henry Creel' WHERE role='killer'")
            matches,seats=store.matchup_history()
            self.assertEqual(seats,[(1,"THE FIRST")])
            self.assertEqual(analyze_matchups(matches,seats,now=NOW).identified,1)
            rr[4].character="THE HUNTRESS";store.edit_match(1,rr,"TestSelf")
            self.assertEqual(store.matchup_history()[1],[(1,"THE HUNTRESS")])
            store.delete_match(1)
            self.assertEqual(store.matchup_history(),([],[]))
    def test_invalid_character_and_missing_seat(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"db.sqlite";store=Store(p)
            rr=rows(1);rr[4].character="not a killer"
            store.add(rr,"TestSelf",played_at=BASE.isoformat())
            self.assertEqual(store.matchup_history()[1],[(1,"")])
            with closing(sqlite3.connect(p)) as db,db:db.execute("DELETE FROM encounters WHERE role='killer'")
            matches,seats=store.matchup_history()
            self.assertEqual(seats,[])
            self.assertEqual(analyze_matchups(matches,seats,now=NOW).rows[0].character,"")

@unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires desktop")
class AnalyticsUITests(unittest.TestCase):
    def test_both_pages_render_refresh_and_open_match(self):
        import tkinter as tk
        from tkinter import ttk
        from dbd_tracker import desktop_theme as theme
        from dbd_tracker.match_analytics_view import open_sessions,open_matchups
        root=tk.Tk()
        try:
            theme.apply_theme(root)
            data=[match(1,date="2025-12-01T12:00:00+00:00")]
            def deep(w):
                for c in w.winfo_children():
                    yield c
                    yield from deep(c)
            for lang in ("ru","en"):
                for page in (open_sessions(root,lambda:data,lang,lambda c:character_display_name(c,lang),lambda *_:None,lambda:None),
                             open_matchups(root,lambda:(data,[(1,"THE SPIRIT")]),lang,lambda c:character_display_name(c,lang),lambda *_:None,lambda:None)):
                    page.pack(fill="both",expand=True);root.update()
                    tables=[w for w in deep(page) if isinstance(w,ttk.Treeview)]
                    self.assertEqual(len(tables),2)
                    self.assertEqual(len(tables[0].get_children()),1)
                    self.assertEqual(tables[1].get_children(),("1",))
                    page.refresh_analytics();root.update()
                    self.assertEqual(tables[1].get_children(),("1",))
                    page.destroy()
        finally:root.destroy()
