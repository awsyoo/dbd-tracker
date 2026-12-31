from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import os
import sys
import tempfile
import unittest

from dbd_tracker import tracker
from dbd_tracker.activity_heatmap import prepare_matches, build_heatmap, MetricValue, color_for, scale_max, METRICS

TZ=timezone(timedelta(hours=5))
NOW=datetime(2027,1,1,12,tzinfo=TZ)


def match(i,role="survivor",outcome="unknown",score=-1,dead=None,escaped=None,known=0,
          stamp="2026-12-20T23:30:00+00:00",character="STEVE HARRINGTON"):
    return tracker.MatchData(i,stamp,role,character,score,outcome,dead,escaped,0,known)


class HeatmapTests(unittest.TestCase):
    def test_metrics_and_sample_sizes(self):
        rows=[match(1,outcome="escaped",score=10000),match(2,outcome="dead",score=20000),
              match(3,outcome="left"),match(4),
              match(5,"killer",dead=4,escaped=0,known=4,score=30000),
              match(6,"killer",dead=2,escaped=2,known=4,score=40000),
              match(7,"killer",dead=1,escaped=0,known=1),
              match(8,"killer",dead=3,escaped=1,known=4),
              match(9,"unknown")]
        d=build_heatmap(prepare_matches(rows,tz=TZ),now=NOW)
        c=d.cells[0][4]  # UTC Sunday -> local Monday 04:30.
        self.assertEqual((c.total,c.survivor,c.killer),(9,4,4))
        self.assertEqual(c.metric("win_rate"),MetricValue(3/5,5))
        self.assertEqual(c.metric("escape_rate"),MetricValue(.5,2))
        self.assertEqual(c.metric("kills_per_match"),MetricValue(3,3))
        self.assertEqual(c.metric("kill_rate"),MetricValue(.75,3))
        self.assertEqual(c.metric("four_k_rate"),MetricValue(1/3,3))
        self.assertEqual(c.metric("score"),MetricValue(25000,4))
        self.assertEqual(d.cells[6][23].total,0)
        self.assertEqual(sum(c.total for row in d.cells for c in row),9)
        self.assertEqual(len(d.cells),7);self.assertTrue(all(len(r)==24 for r in d.cells))
        self.assertNotIn("duration",METRICS)

    def test_date_role_character_filter_and_unknown(self):
        rows=[match(1,outcome="escaped",character="STEVE HARRINGTON"),
              match(2,character="Steve Harrington",outcome="dead"),
              match(3,"killer",dead=0,escaped=4,known=4,character="THE SPIRIT"),
              match(4,stamp="2026-12-21T19:00:00+00:00"),
              match(5,stamp="invalid"),
              match(6,stamp="2027-01-02T01:00:00+05:00")]
        saved=prepare_matches(rows,tracker.canonical_character,TZ)
        d=build_heatmap(saved,start=date(2026,12,21),end=date(2026,12,21),
                        role="survivor",character="STEVE HARRINGTON",now=NOW)
        self.assertEqual(d.total.total,2)
        self.assertEqual(d.total.metric("escape_rate"),MetricValue(.5,2))
        self.assertEqual(d.undated,2)
        k=build_heatmap(saved,role="killer",now=NOW)
        self.assertEqual(k.total.metric("kills_per_match"),MetricValue(0,1))
        self.assertEqual(k.total.metric("escape_rate"),MetricValue(None,0))
        self.assertNotEqual(color_for("kills_per_match",MetricValue(0,1),4),color_for("kills_per_match",MetricValue(None,0),4))
        self.assertNotEqual(color_for("win_rate",MetricValue(1,1),1),color_for("win_rate",MetricValue(1,5),1))
        self.assertEqual(scale_max(k,"win_rate"),1);self.assertEqual(scale_max(k,"kills_per_match"),4)
        self.assertTrue(MetricValue(1,4).small);self.assertFalse(MetricValue(1,5).small)

    def test_save_timestamp_duplicate_and_edit_preserve_original(self):
        with tempfile.TemporaryDirectory() as d:
            store=tracker.Store(Path(d)/"db.sqlite");rows=tracker.demo_match("TestUser")
            stamp="2026-12-21T05:15:12+05:00"
            self.assertTrue(store.add(rows,"TestUser",played_at=stamp,match_id="1"*32))
            self.assertFalse(store.add(rows,"TestUser",played_at="2026-12-22T10:00:00+05:00",match_id="1"*32))
            _,edited=store.load_match(1,"TestUser")
            store.edit_match(1,edited,"TestUser")
            self.assertEqual(store.list_matches()[0].date,stamp)
            h=build_heatmap(prepare_matches(store.list_matches(),tz=TZ),now=NOW)
            self.assertEqual(h.cells[0][5].total,1)
            store.delete_match(1)
            self.assertEqual(build_heatmap(prepare_matches(store.list_matches(),tz=TZ),now=NOW).total.total,0)

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires a desktop display")
    def test_native_heatmap_filters_and_hover(self):
        import tkinter as tk
        from dbd_tracker import desktop_theme as theme
        from dbd_tracker.activity_heatmap_view import open_heatmap
        stamp=(datetime.now().astimezone()-timedelta(days=1)).isoformat()
        rows=[match(1,outcome="escaped",stamp=stamp),match(2,"killer",dead=4,escaped=0,known=4,character="THE SPIRIT",stamp=stamp)]
        for lang in ("ru","en"):
            root=tk.Tk();root.geometry("920x600");errors=[];root.report_callback_exception=lambda *exc:errors.append(exc)
            try:
                theme.apply_theme(root)
                page=open_heatmap(root,lambda:rows,lang,tracker.canonical_character,lambda c:tracker.character_display_name(c,lang),lambda:None)
                page.pack(fill="both",expand=True);root.update()
                self.assertEqual(page.heatmap_state["data"].total.total,2)
                self.assertTrue(page.heatmap_canvas.find_all())
                box=page.heatmap_role;box.current(1);box.event_generate("<<ComboboxSelected>>");root.update()
                self.assertEqual(page.heatmap_state["data"].total.total,1)
                metric=page.heatmap_metric;metric.current(1);metric.event_generate("<<ComboboxSelected>>");root.update()
                grid=page.heatmap_state["grid"];self.assertIsNotNone(grid)
                r=page.heatmap_state["rows"][0].timestamp
                x,y,cw,ch=grid
                page.heatmap_canvas.event_generate("<Motion>",x=int(x+(r.hour+.5)*cw),y=int(y+(r.weekday()+.5)*ch));root.update()
                self.assertIn("n=1",page.heatmap_detail.get())
                self.assertIn("5",page.heatmap_warning.get())
                self.assertFalse(errors,errors)
            finally:root.destroy()


if __name__=="__main__":unittest.main()
