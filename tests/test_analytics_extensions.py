import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from dbd_tracker.game_phase import Evidence, PhaseState
from dbd_tracker.map_catalog import MAPS
from dbd_tracker.map_stats import MapVisit, analyze_maps
from dbd_tracker.performance_monitor import PerformanceMonitor, ProcessSampler, measured_scan
from dbd_tracker.perk_analysis import Observation, build_analysis
from dbd_tracker.setup_wizard import setup_values, PROFILES
from test_tracker import rows
from dbd_tracker.tracker import MatchData, Store

A,B=MAPS[0].id,MAPS[1].id
DATE="2026-12-25T13:00:00+00:00"
NOW=datetime(2026,12,26,tzinfo=timezone.utc)

class MapTests(unittest.TestCase):
    def test_migration_and_manual_correction(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"db.sqlite"
            store=Store(path)
            store.add(rows(1),"TestSelf",match_id="1"*32)
            with closing(sqlite3.connect(path)) as db,db:
                db.execute("ALTER TABLE matches DROP COLUMN map_id")
            store=Store(path)
            self.assertEqual(store.list_matches()[0].map_id,"")
            self.assertFalse(store.add(rows(1),"TestSelf",map_id=A,match_id="1"*32))
            self.assertEqual(store.list_matches()[0].map_id,A)
            self.assertFalse(store.add(rows(1),"TestSelf",map_id=B,match_id="1"*32))
            self.assertEqual(store.list_matches()[0].map_id,A)
            store.edit_match(1,rows(1),"TestSelf",map_id=B)
            self.assertEqual(store.list_matches()[0].map_id,B)
            store.edit_match(1,rows(1),"TestSelf")
            self.assertEqual(store.list_matches()[0].map_id,B)
            store.add(rows(2),"TestSelf",map_id="not a map")
            self.assertEqual(store.list_matches()[0].map_id,"")
            self.assertEqual(len(store.list_matches()),2)

    def test_roles_and_unknown_outcomes(self):
        def match(id,role,outcome,dead,escaped,known,map_id,date=DATE):
            return MatchData(id,date,role,"Character",100,outcome,dead,escaped,0,known,"[]",map_id)
        data=[match(1,"survivor","escaped",0,4,4,A),
              match(2,"survivor","left",0,0,0,A),
              match(3,"killer","unknown",3,1,4,A),
              match(4,"killer","unknown",1,0,1,A),
              match(5,"killer","unknown",4,0,4,""),
              match(6,"survivor","dead",4,0,4,B,"2026-11-01T00:00:00+00:00")]
        stats,total,mapped=analyze_maps(data,days=7,now=NOW)
        self.assertEqual((total,mapped),(5,4))
        by_key={(r.map_id,r.role):r for r in stats}
        self.assertEqual(by_key[A,"survivor"].rate,1)
        self.assertEqual(by_key[A,"survivor"].stats.known,1)
        self.assertEqual(by_key[A,"killer"].rate,.75)
        self.assertEqual(by_key[A,"killer"].secondary,3)
        self.assertIn(("","killer"),by_key)
        self.assertEqual(analyze_maps(data,role="killer",character="Other",now=NOW)[1],0)

    def test_map_session_and_stale_values(self):
        visit=MapVisit()
        visit.observe("loading",A,0)
        visit.observe("match","",2)
        self.assertEqual(visit.candidate(3),A)
        visit.observe("results","",4)
        self.assertEqual(visit.candidate(5),A)
        self.assertEqual(visit.candidate(35),"")
        visit.observe("lobby","",6)
        visit.observe("loading","",7)
        visit.observe("match","",8)
        self.assertEqual(visit.candidate(9),"")
        visit.observe("match",B,10)
        visit.observe("loading","",11)
        visit.observe("match","",12)
        self.assertEqual(visit.candidate(13),"")

    def test_map_survives_long_match_and_missing_banner_reads(self):
        visit=MapVisit()
        visit.observe("loading",A,1)
        visit.observe("match","",5)
        visit.observe("results","",900)
        self.assertEqual(visit.candidate(940,scoreboard=True),A)
        visit.observe("lobby","",941)
        self.assertEqual(visit.candidate(942,scoreboard=True),"")
        state=PhaseState()
        state.observe(Evidence("loading",A),1)
        state.observe(Evidence("match"),2)
        state.observe(Evidence("match",A),3)
        self.assertEqual(state.map_id,A)

    def test_scoreboard_uses_verified_overlay_snapshot_before_cleanup(self):
        visit=MapVisit()
        visit.observe("match",None,10)
        self.assertEqual(visit.scoreboard_map(30,(A,12)),A)
        visit.observe("results",None,31)
        self.assertEqual(visit.scoreboard_map(32),A)
        # Neither a stale overlay from a previous trial nor an unknown map
        # may be substituted for the next match.
        visit.observe("lobby",None,34);visit.observe("match",None,50)
        self.assertEqual(visit.scoreboard_map(51,(A,12)),"")
        self.assertEqual(visit.scoreboard_map(51,("not-a-map",50)),"")

    def test_two_matching_map_reads_across_phase_transition(self):
        state=PhaseState()
        state.observe(Evidence("loading",A),0)
        state.observe(Evidence("match",A),1)
        state.observe(Evidence("match"),2)
        self.assertEqual(state.current(2),"match")
        self.assertEqual(state.map_id,A)

class PerkTests(unittest.TestCase):
    def test_combinations_compare_only_complete_known_builds(self):
        def obs(i,perks,result):return Observation(i,DATE,"survivor","self",perks,result)
        data=[obs(i,("A","B","C","D"),1) for i in range(10)]
        data += [obs(i+10,("A","E","F","G"),0) for i in range(10)]
        data += [obs(20,("A","B",None,""),0),obs(21,("A","B","C","D"),None)]
        result=build_analysis(data,now=NOW)
        pair=next(x for x in result.pairs if x.perks==("A","B"))
        triple=next(x for x in result.triples if x.perks==("A","B","C"))
        self.assertEqual((pair.confirmed,pair.complete_picks,pair.complete_total),(12,11,21))
        self.assertEqual((pair.known,pair.complete_known,pair.comparison_known),(11,10,10))
        self.assertEqual(pair.difference,1)
        self.assertEqual(triple.difference,1)
        self.assertEqual(len(result.builds),2)
        self.assertIsNone(build_analysis(data[:8],now=NOW).pairs[0].difference)

class PerformanceTests(unittest.TestCase):
    def test_rolling_window_and_real_scan(self):
        now=[1];monitor=PerformanceMonitor(lambda:now[0])
        class Worker:
            capture_broker=SimpleNamespace(monitor=monitor)
            @measured_scan("timeline")
            def run(self,read):
                if read:monitor.capture("timeline",True,4)
        w=Worker();w.run(False);w.run(True)
        monitor.capture("timeline",False,1)
        monitor.scan("timeline",30)
        sample=monitor.snapshot()["timeline"]
        self.assertEqual((sample["capture_fps"],sample["native_fps"],sample["shared"]),(.2,.1,1))
        self.assertEqual(sample["scans"],2)
        self.assertEqual(sample["capture_ms"],2.5)
        self.assertGreaterEqual(sample["p95_ms"],30)
        now[0]=12
        self.assertEqual(monitor.snapshot()["timeline"]["requests"],0)
    def test_cpu_normalized(self):
        now=[1];cpu=[2]
        sampler=ProcessSampler(lambda:now[0],lambda:cpu[0],cores=4)
        self.assertIsNone(sampler.sample()["cpu_percent"])
        now[0]=2;cpu[0]=3
        self.assertEqual(sampler.sample()["cpu_percent"],25)

class SetupTests(unittest.TestCase):
    def test_profiles_preserve_existing_configuration(self):
        initial={"my_nickname":"old","spreadsheet_id":"existing","capture_fps":PROFILES["balanced"]}
        value=setup_values(initial," new ","ru","light",False,False)
        self.assertEqual(value["my_nickname"],"new")
        self.assertEqual(value["spreadsheet_id"],"existing")
        self.assertFalse(value["timeline_enabled"])
        self.assertFalse(value["map_tracking_enabled"])
        self.assertLess(value["capture_fps"]["timeline"],initial["capture_fps"]["timeline"])
        self.assertEqual(setup_values(initial,"old","en","keep",True,True)["capture_fps"],initial["capture_fps"])
        self.assertEqual(initial["my_nickname"],"old")
        with self.assertRaises(ValueError):setup_values(initial," ","en","keep",True,False)
