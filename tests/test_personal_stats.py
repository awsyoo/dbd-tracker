from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

from dbd_tracker import tracker
from dbd_tracker.personal_stats import build_stats

NOW=datetime(2026,12,25,12,0,tzinfo=timezone(timedelta(hours=5)))

def match(i,role="survivor",days=0,outcome="unknown",score=-1,dead=None,escaped=None,left=None,known=0):
    return tracker.MatchData(i,(NOW-timedelta(days=days)).isoformat(),role,"Test",score,outcome,dead,escaped,left,known)

class PersonalStatsTests(unittest.TestCase):
    def test_rates_and_denominators_match_existing_dashboard(self):
        matches=[
            match(1,outcome="escaped",score=10000),
            match(2,outcome="dead",score=20000),
            match(3,outcome="left"),
            match(4),
            match(5,"killer",dead=4,escaped=0,left=0,known=4,score=30000),
            match(6,"killer",dead=2,escaped=2,left=0,known=4,score=25000),
            match(7,"killer",dead=2,escaped=1,left=1,known=4),
            match(8,"killer",dead=1,escaped=0,left=0,known=1),
            match(9,"unknown"),
        ]
        d=build_stats(matches,None,NOW);s=d.summary.survivor;k=d.summary.killer
        self.assertEqual((d.summary.total,d.summary.unknown,s.matches,k.matches),(9,1,4,4))
        self.assertEqual((s.known,s.wins,s.deaths,s.disconnects),(2,1,1,1))
        self.assertEqual(s.escape_rate,.5)
        self.assertEqual(s.avg_score,15000)
        self.assertEqual((k.known,k.kills,k.distribution),(2,6,(0,0,1,0,1)))
        self.assertEqual(k.kills_per_match,3)
        self.assertEqual(k.kill_rate,.75)
        self.assertEqual(k.three_four_rate,.5)
        self.assertEqual(k.avg_score,27500)
        old=tracker.build_dashboard(matches,NOW)
        self.assertEqual(d.summary.survivor.escape_rate,old[8][1])
        self.assertEqual(d.summary.killer.kill_rate,old[8][8])
        self.assertEqual(d.summary.killer.kills_per_match,old[7][8])

    def test_period_boundaries_and_no_data_are_not_zero_rates(self):
        matches=[match(1,days=0,outcome="escaped"),match(2,days=7,outcome="dead"),
                 match(3,days=7.00001),match(4,"killer",days=30,dead=0,escaped=4,left=0,known=4),
                 match(5,days=90),match(6,days=91),match(7,days=-1),replace(match(8),date="invalid")]
        d=build_stats(matches,7,NOW)
        self.assertEqual([v.total for v in d.activity],[8,2,4])
        self.assertEqual(d.summary.total,2)
        self.assertEqual(d.summary.survivor.escape_rate,.5)
        self.assertIsNone(d.summary.killer.kill_rate)
        self.assertEqual(sum(b.summary.total for b in d.trend),2)
        self.assertTrue(any(b.summary.total==0 for b in d.trend))
        self.assertEqual(build_stats(matches,90,NOW).summary.total,5)
        all_time=build_stats(matches,None,NOW)
        self.assertEqual(all_time.undated,2)
        self.assertEqual(all_time.summary.killer.kill_rate,0)
        self.assertIsNone(build_stats([],None,NOW).summary.survivor.escape_rate)
        self.assertIsNone(build_stats([],None,NOW).summary.killer.avg_score)

    def test_best_streaks_in_role_order_and_filtered_period(self):
        matches=[match(1,days=12,outcome="escaped"),match(2,days=10,outcome="escaped"),
                 match(3,"killer",days=9,dead=3,known=3),match(4,days=8,outcome="escaped"),
                 match(5,"killer",days=6,dead=4,escaped=0,known=4),
                 match(6,days=5,outcome="unknown"),match(7,days=4,outcome="escaped"),
                 match(8,"killer",days=3,dead=2,known=3),
                 match(9,"killer",days=2,dead=3,known=4),
                 match(10,days=1,outcome="escaped")]
        all_time=build_stats(reversed(matches),None,NOW)
        self.assertEqual((all_time.best_escape_streak,all_time.best_kill_streak),(3,2))
        recent=build_stats(matches,7,NOW)
        self.assertEqual((recent.best_escape_streak,recent.best_kill_streak),(2,1))
        # Unknown role breaks both; tied timestamps use the saved match ID.
        items=[match(1,outcome="escaped"),match(2,"unknown"),match(3,outcome="escaped")]
        self.assertEqual(build_stats(reversed(items),None,NOW).best_escape_streak,1)
        self.assertEqual(build_stats([],None,NOW).best_kill_streak,0)

    def test_dates_are_grouped_in_viewers_local_timezone_and_bins_bounded(self):
        # UTC timestamp falls on the next calendar day in UTC+5.
        m=replace(match(1),date="2026-12-24T22:00:00+00:00")
        d=build_stats([m],7,NOW)
        self.assertEqual(d.trend[-1].start,NOW.date())
        self.assertEqual(d.trend[-1].summary.total,1)
        huge=build_stats([replace(m,date="2000-01-01T12:00:00+00:00"),m],None,NOW)
        self.assertLessEqual(len(huge.trend),32)
        self.assertEqual(sum(b.summary.total for b in huge.trend),2)

    def test_local_edits_and_deletions_recalculate_without_remote_data(self):
        with tempfile.TemporaryDirectory() as d:
            store=tracker.Store(Path(d)/"db.sqlite")
            rows=tracker.demo_match("TestUser")
            store.add(rows,"TestUser")
            self.assertEqual(build_stats(store.list_matches()).summary.survivor.escape_rate,1)
            _,edited=store.load_match(1,"TestUser")
            edited[0]=replace(edited[0],outcome="dead")
            store.edit_match(1,edited,"TestUser")
            self.assertEqual(build_stats(store.list_matches()).summary.survivor.escape_rate,0)
            store.delete_match(1)
            self.assertEqual(build_stats(store.list_matches()).summary.total,0)

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires a desktop display")
    def test_native_dashboard_filters_charts_and_live_history_updates(self):
        import tkinter as tk
        from tkinter import ttk,messagebox
        from dbd_tracker.statistics_view import TrendChart
        from dbd_tracker.localization import translate
        for language in ("ru","en"):
            with self.subTest(language=language),tempfile.TemporaryDirectory() as d:
                home=Path(d);store=tracker.Store(home/"db.sqlite")
                rows=tracker.demo_match("TestUser")
                store.add(rows,"TestUser")
                store.add([replace(r,score=1000+r.slot) for r in rows],"TestUser")
                with closing(sqlite3.connect(store.path)) as db, db:
                    db.execute("UPDATE matches SET played_at='2000-01-01T10:00:00+00:00' WHERE id=1")
                cfg={**tracker.DEFAULT_CONFIG,"my_nickname":"TestUser","language":language}
                L=lambda t:translate(language,t)
                def walk(widget):
                    for child in widget.winfo_children():
                        yield child
                        yield from walk(child)
                def driver(root,open_demo,edit_settings):
                    errors=[];root.report_callback_exception=lambda *exc:errors.append(exc)
                    root.update()
                    next(w for w in walk(root) if isinstance(w,ttk.Button) and w.cget("text")==L("Моя статистика")).invoke()
                    root.update()
                    dashboard=root._workspace.pages["statistics"]
                    self.assertEqual(dashboard._statistics.summary.total,2)
                    charts=[w for w in walk(dashboard) if isinstance(w,TrendChart)]
                    self.assertEqual(len(charts),2)
                    selector=next(w for w in walk(dashboard) if isinstance(w,ttk.Combobox))
                    selector.set(L("Последние 7 дней"));selector.event_generate("<<ComboboxSelected>>")
                    root.update()
                    self.assertEqual(dashboard._statistics.summary.total,1)
                    self.assertTrue(charts[0].canvas.find_all())
                    self.assertTrue(charts[1].canvas.find_all())
                    next(w for w in walk(dashboard) if isinstance(w,ttk.Button) and w.cget("text")==L("Тепловая карта")).invoke()
                    root.update()
                    heatmap=root._workspace.pages["heatmap"]
                    self.assertEqual(root._workspace.active,"heatmap")
                    self.assertEqual(heatmap.heatmap_state["data"].total.total,2)
                    back_label="‹ Статистика" if language=="ru" else "‹ Statistics"
                    next(w for w in walk(heatmap) if isinstance(w,ttk.Button) and w.cget("text")==back_label).invoke()
                    root.update()
                    self.assertEqual(root._workspace.active,"statistics")
                    next(w for w in walk(root) if isinstance(w,ttk.Button) and w.cget("text")==L("История матчей")).invoke()
                    root.update()
                    history=root._workspace.pages["history"]
                    tree=next(w for w in walk(history) if isinstance(w,ttk.Treeview))
                    tree.selection_set("2");root.update()
                    next(w for w in walk(history) if isinstance(w,ttk.Button) and w.cget("text")==L("Удалить матч")).invoke()
                    root.update()
                    self.assertEqual(dashboard._statistics.summary.total,0)
                    self.assertEqual(heatmap.heatmap_state["data"].total.total,1)
                    root._workspace.nav["statistics"][0].invoke()
                    selector.set(L("За всё время"));selector.event_generate("<<ComboboxSelected>>")
                    root.update()
                    self.assertEqual(dashboard._statistics.summary.total,1)
                    root._workspace.nav["overview"][0].invoke()
                    root.update()
                    self.assertFalse(errors,errors)
                with patch.object(tracker,"APP_HOME",home),patch.object(tracker,"DATA",home/"csv"),patch.object(tracker,"sync_google") as sync,patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"showerror") as show_error:
                    tracker.run_gui(cfg,store,preview_driver=driver)
                    sync.assert_not_called()
                    show_error.assert_not_called()

if __name__=="__main__":
    unittest.main()
