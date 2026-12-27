from datetime import date
from dataclasses import replace
import math
import os
import sys
import time
import unittest

from dbd_tracker.encounter_graph import GraphIndex, Viewport, bounded_view, edge_width, layout_graph, pair, period_bounds
from test_players import encounter
from dbd_tracker.tracker import MatchData


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.entries=[encounter(1,"Alice",slot=1,date="2026-12-17T12:00:00"),
                      encounter(1,"Bob",slot=2,date="2026-12-17T12:00:00"),
                      encounter(1,"Hidden",slot=3,status="anonymous"),
                      encounter(2,"ALICE",slot=1,date="2026-12-24T12:00:00"),
                      encounter(2,"Bob",slot=2,date="2026-12-24T12:00:00"),
                      encounter(2,"Carol",slot=3,date="2026-12-24T12:00:00"),
                      encounter(2,"Me",slot=4,status="self"),
                      encounter(3,"Solo",date="2026-12-25T12:00:00")]
        self.matches={e.match_id:MatchData(e.match_id,e.date,"killer","THE SPIRIT",0,"",4,0,0,4)
                      for e in self.entries if e.status=="player"}
        self.index=GraphIndex(self.entries,self.matches)

    def test_pair_counts_and_details(self):
        g=self.index.filter()
        self.assertEqual(set(g.players),{"alice","bob","carol","solo"})
        self.assertEqual(g.edges,{("alice","bob"):(2,1),("alice","carol"):(2,),("bob","carol"):(2,)})
        self.assertEqual(g.neighbors["alice"],[("bob",2),("carol",1)])
        self.assertEqual(g.neighbors["solo"],[])
        self.assertEqual(g.matches[1].id,1)
        self.assertGreater(edge_width(2),edge_width(1))

    def test_filters_are_inclusive_and_preserve_exact_match_ids(self):
        a,b=period_bounds("7",date(2026,12,25))
        self.assertEqual((a,b),(date(2026,12,19),date(2026,12,25)))
        g=self.index.filter(a,b)
        self.assertEqual(g.edges["alice","bob"],(2,))
        self.assertEqual(self.index.filter(a,b,2).edges,{})
        self.assertEqual(self.index.filter(a,b,2).players,{})
        self.assertEqual(set(self.index.filter(minimum=2).players),{"alice","bob"})
        a,b=period_bounds("custom",start="24.12.2026",end="2026-12-24")
        self.assertEqual(set(self.index.filter(a,b).players),{"alice","bob","carol"})
        with self.assertRaises(ValueError):period_bounds("custom",start="25.12.2026",end="24.12.2026")
        with self.assertRaises(ValueError):period_bounds("custom",start="31.02.2026")
        with self.assertRaises(ValueError):self.index.filter(minimum=0)

    def test_identity_collision_is_not_resolved_by_date_filter(self):
        rows=[encounter(1,"Same",slot=1,date="2026-12-17T12:00:00"),
              encounter(1,"Same",slot=2,date="2026-12-17T12:00:00"),
              encounter(2,"Same",slot=1,date="2026-12-24T12:00:00"),
              encounter(2,"Other",slot=2,date="2026-12-24T12:00:00")]
        index=GraphIndex(rows,{})
        full=index.filter();filtered=index.filter(date(2026,12,24),date(2026,12,24))
        self.assertEqual(len(full.search("same")),3)
        self.assertEqual(len(filtered.search("same")),1)
        k=filtered.search("same")[0]
        self.assertTrue(filtered.players[k].ambiguous)
        self.assertIn(k,full.players)
        self.assertEqual(filtered.edges[pair(k,"other")],(2,))
        rows[0]=replace(rows[0],identity="A");rows[2]=replace(rows[2],identity="A")
        self.assertEqual(len(GraphIndex(rows,{}).filter().search("same")),2)

    def test_bounded_view_search_pinned_and_viewport(self):
        rows=[]
        for mid in range(1,2501):
            rows.extend(encounter(mid,n,slot=j) for j,n in enumerate(
                ("Hub",f"Guest {mid}",f"Other {mid}",f"Fourth {mid}"),1))
        g=GraphIndex(rows,{}).filter()
        self.assertEqual(len(g.players),7501)
        self.assertEqual(len(g.edges),15000)
        v=bounded_view(g)
        self.assertLessEqual(len(v.nodes),110)
        self.assertLessEqual(len(v.edges),400)
        hidden=next(k for k in g.search("guest") if k not in v.nodes)
        focused=bounded_view(g,"hub",("hub",hidden))
        self.assertIn(pair("hub",hidden),focused.edges)
        self.assertEqual(len(g.neighbors["hub"]),7500)
        self.assertIn(hidden,g.search(g.players[hidden].nick))
        positions=layout_graph(v,g)
        self.assertEqual(set(positions),set(v.nodes))
        self.assertTrue(all(math.isfinite(x) for p in positions.values() for x in p))
        vp=Viewport();vp.fit(positions,800,500)
        before=vp.unproject(200,100);vp.zoom(200,100,2)
        for a,b in zip(before,vp.unproject(200,100)):self.assertAlmostEqual(a,b)
        x,y=vp.project(*before);vp.pan(10,20)
        self.assertAlmostEqual(vp.project(*before)[0],x+10)
        self.assertAlmostEqual(vp.project(*before)[1],y+20)

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires a desktop display")
    def test_desktop_graph_search_navigation_and_refresh(self):
        import tkinter as tk
        from tkinter import ttk
        from dbd_tracker import desktop_theme as theme
        from dbd_tracker.encounter_graph_view import open_graph
        for lang in ("ru","en"):
            root=tk.Tk();root.geometry("1080x680")
            errors=[];root.report_callback_exception=lambda *exc:errors.append(exc)
            opened=[];history=[]
            try:
                theme.apply_theme(root)
                page=open_graph(root,lambda:(self.entries,self.matches),lang,lambda d:d[:10],opened.append,history.append)
                page.pack(fill="both",expand=True)
                def wait_for(pred):
                    deadline=time.monotonic()+4
                    while not pred() and time.monotonic()<deadline:root.update();time.sleep(.02)
                    root.update();self.assertTrue(pred());self.assertFalse(errors,errors)
                wait_for(lambda:page.graph_state["graph"] is not None and not page.graph_state["loading"])
                page.graph_query.set("Alice")
                wait_for(lambda:len(page.graph_state["rows"])==1)
                def click(*labels):
                    def buttons(w):
                        for child in w.winfo_children():
                            if isinstance(child,ttk.Button):yield child
                            yield from buttons(child)
                    next(w for w in buttons(page) if w.cget("text") in labels).invoke()
                    root.update()
                click("Показать игрока","Show player")
                self.assertEqual(page.graph_state["node"],"alice")
                self.assertEqual(page.graph_state["focus"],"alice")
                click("Общие матчи связи","Shared matches")
                self.assertEqual(page.graph_state["edge"],("alice","bob"))
                self.assertEqual(len(page.graph_state["rows"]),2)
                click("Открыть матч","Open match")
                click("Карточка игрока","Player card")
                self.assertEqual(history,[2]);self.assertEqual(opened,["alice"])
                z=page.graph_viewport.scale
                page.graph_canvas.event_generate("<MouseWheel>",x=200,y=150,delta=120)
                root.update();self.assertGreater(page.graph_viewport.scale,z)
                page.graph_minimum.set("3")
                wait_for(lambda:not page.graph_state["graph"].edges and not page.graph_state["loading"])
                page.focus_player("alice")
                wait_for(lambda:page.graph_state["node"]=="alice" and not page.graph_state["loading"])
                self.assertEqual(page.graph_minimum.get(),"1")
                page.destroy();root.update();self.assertFalse(errors,errors)
            finally:root.destroy()


if __name__=="__main__":unittest.main()
