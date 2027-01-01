"""Per-player visual continuity, visit tokens and OCR identity votes."""
import tempfile
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock,patch
from PIL import Image
from dbd_tracker.lobby_streamers import StreamerController,Player,LobbyRoster,Settings
from dbd_tracker.streamer_journal import LobbyMembership,Observation

def obs(nick,x=.40,state="candidate",char="YUI KIMURA"):
    return Observation(nick,char,state,.99,(x,.40,x+.06,.42),(x,.38,x+.06,.395))

class ControllerStability(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.game=SimpleNamespace(bbox=(0,0,1280,720))
        self.c=StreamerController(Mock(),folder.name,lambda:self.game,lambda:False,{},lambda:"Self")
        c=self.c;c.settings.enabled=True;c.game=self.game;c.phase=lambda:"lobby";c.last_phase="lobby"
        c.window=Mock();c.window.show.return_value=2
        c.scan_worker=Mock();c.visual_worker=Mock();c.network_worker=Mock()
        self.im=Image.new("RGB",(1280,720))
        self.a=obs("PlayerTTV");self.b=obs("Self",.65,"self")
    def tick(self,t):
        with patch("dbd_tracker.lobby_streamers.sys.platform","win32"),patch("dbd_tracker.lobby_streamers.time.monotonic",return_value=t):
            self.c.tick()
    def scan(self,t,rows,*,original=None,real=True):
        c=self.c
        players=[Player(o.character,o.nickname,o.box) for o in rows if o.state=="candidate"]
        c.messages.put(("scan",c.generation,True,players,rows,"lobby",t,t if original is None else original,set(),self.im,"survivor",real))
        self.tick(t)
    def visual(self,t,rows,vacant=()):
        c=self.c
        c.messages.put(("visual",c.generation,t,c.visual_reference[0],"lobby",rows,set(vacant),self.im))
        self.tick(t)
    def lock(self):
        self.scan(100.,[self.a,self.b]);self.scan(101.,[self.a,self.b])
        c=self.c;batch=c.members.pending(["PlayerTTV"]);c.members.started(batch)
        c.members.finished(batch,{"PlayerTTV":("live","playerttv")},1.)
        c.members.apply(c.journal)
        return batch
    def test_first_read_and_reuse_cannot_authorize_network(self):
        self.scan(100.,[self.a,self.b])
        self.assertEqual(self.c.members.pending(["PlayerTTV"]),{})
        self.scan(101.,[self.a,self.b],original=100.)
        self.assertEqual(self.c.members.pending(["PlayerTTV"]),{})
        self.scan(102.,[self.a,self.b],real=False)
        self.assertEqual(self.c.members.pending(["PlayerTTV"]),{})
        self.scan(103.,[replace(self.a,character="MEG THOMAS"),self.b])
        self.assertIn("PlayerTTV",self.c.members.pending(["PlayerTTV"]))
    def test_missing_visual_track_keeps_cached_badge_and_window(self):
        self.lock()
        moved=replace(self.b,box=(.66,.40,.72,.42))
        for t in (101.2,101.4,101.6):
            self.visual(t,[moved])
            self.assertEqual(set(self.c.positions),{"PlayerTTV","Self"})
            self.assertEqual(self.c.journal.rows[0].state,"live")
            self.assertEqual(self.c.members.pending(self.c.presence.visible,now=10000),{})
        self.assertEqual(self.c.positions["Self"].box,moved.box)
    def test_partial_ocr_preserves_other_reference_and_newer_coordinates(self):
        self.lock()
        moved=replace(self.a,box=(.41,.40,.47,.42))
        self.visual(101.5,[moved,self.b])
        self.scan(101.4,[self.b])
        self.assertEqual(self.c.positions["PlayerTTV"].box,moved.box)
        self.assertEqual(set(self.c.visual_anchors),{"PlayerTTV","Self"})
    def test_replacement_requests_only_new_visit_after_distinct_reads(self):
        self.lock()
        c=self.c
        new=obs("NewPlayer")
        self.scan(102.,[new,self.b])
        self.assertIn("PlayerTTV",c.positions)
        self.assertNotIn("NewPlayer",c.members.visits)
        self.scan(102.1,[new,self.b],original=102.)
        self.assertIn("PlayerTTV",c.positions)
        self.scan(103.,[new,self.b])
        self.assertEqual(set(c.positions),{"NewPlayer","Self"})
        self.assertEqual(set(c.members.pending(c.presence.visible)),{"NewPlayer"})
        self.assertNotIn("PlayerTTV",c.members.results)
    def test_all_other_players_can_leave_with_only_controls_remaining(self):
        self.lock()
        c=self.c
        for t in (101.2,101.5,102.1):
            c.messages.put(("visual",c.generation,t,c.visual_reference[0],"unknown",[],{"PlayerTTV"},self.im))
            self.tick(t)
        self.assertNotIn("PlayerTTV",c.positions)
        self.assertNotIn("PlayerTTV",c.members.results)
        self.assertIn("Self",c.positions)
    def test_preview_never_promotes_even_if_repeated(self):
        for t in (100.,101.,102.):
            self.c.messages.put(("preview",self.c.generation,t,[self.a,self.b],self.im,"survivor",t))
            self.tick(t)
        self.assertEqual(self.c.members.visits,{})
        self.assertIn("PlayerTTV",self.c.positions)
    def test_confirmed_vacancy_and_rejoin_reject_late_result(self):
        old=self.lock()
        for t in (101.2,101.5):
            self.visual(t,[self.b],{"PlayerTTV"})
            self.assertIn("PlayerTTV",self.c.positions)
        self.visual(102.1,[self.b],{"PlayerTTV"})
        self.assertNotIn("PlayerTTV",self.c.positions)
        self.assertNotIn("PlayerTTV",self.c.members.results)
        self.assertNotIn("PlayerTTV",self.c.roster.rows)
        self.scan(102.2,[self.a,self.b],original=100.9)
        self.assertNotIn("PlayerTTV",self.c.positions)
        self.scan(103.,[self.a,self.b]);self.scan(104.,[self.a,self.b])
        new=self.c.members.pending(["PlayerTTV"])
        self.assertNotEqual(old,new)
        self.c.members.started(new)
        self.c.members.finished(old,{"PlayerTTV":("live","stale")})
        self.assertNotIn("PlayerTTV",self.c.members.results)
        self.c.members.finished(new,{"PlayerTTV":("offline","playerttv")})
        self.assertEqual(self.c.members.results["PlayerTTV"][:2],("offline","playerttv"))

class StableIdentity(unittest.TestCase):
    def test_typo_tolerated_but_repeated_near_replacement_allowed(self):
        r=LobbyRoster();a=obs("PlayerTTV");b=obs("PlayerTTX",char="MEG THOMAS")
        r.update([a],[],0)
        for t in (1,2,3):
            self.assertEqual(r.update([b],[],t,locked={"PlayerTTV"},tolerance=1,matched={"PlayerTTV"}),[a])
        for t in (4,5):
            self.assertEqual(r.update([b],[],t,locked={"PlayerTTV"},tolerance=1,changed={"PlayerTTV"}),[a])
        self.assertEqual(r.update([b],[],6,locked={"PlayerTTV"},tolerance=1,changed={"PlayerTTV"}),[b])
    def test_case_and_character_change_do_not_replace_player(self):
        r=LobbyRoster();a=obs("PlayerTTV");b=obs("playerttv",char="MEG THOMAS")
        r.update([a],[],0)
        self.assertEqual(r.update([b],[],1)[0].nickname,"PlayerTTV")
    def test_successful_lookup_cached_for_entire_visit(self):
        m=LobbyMembership();m.update(["one"],["one"])
        batch=m.pending(["one"],1);m.started(batch);m.finished(batch,{"one":("live","one")},1)
        self.assertEqual(m.pending(["one"],10000),{})
        m.departed(["one"]);m.update(["one"],["one"])
        self.assertNotEqual(batch,m.pending(["one"],10001))
    def test_nickname_visual_match_does_not_depend_on_character_header(self):
        from PIL import ImageDraw,ImageFont
        from dbd_tracker.lobby_streamers import track_slot
        font=ImageFont.load_default(size=16)
        a=Image.new("RGB",(1280,720),"#303438")
        b=a.copy()
        for im,header in ((a,"YUI KIMURA"),(b,"MEG THOMAS")):
            d=ImageDraw.Draw(im)
            d.text((520,270),header,font=font,fill="white")
            d.text((520,292),"PlayerTTV",font=font,fill="#c0c0c0")
        o=Observation("PlayerTTV","YUI KIMURA","candidate",.99,(517/1280,290/720,614/1280,310/720),(517/1280,268/720,630/1280,288/720))
        self.assertIsNone(track_slot(a,b,o,strict=True))
        self.assertIsNotNone(track_slot(a,b,o,strict=True,nickname_only=True))
        changed=Image.new("RGB",(1280,720),"#303438")
        d=ImageDraw.Draw(changed)
        d.text((520,270),"MEG THOMAS",font=font,fill="white")
        d.text((520,292),"PlayerTTX",font=font,fill="#c0c0c0")
        self.assertIsNone(track_slot(a,changed,o,strict=True,nickname_only=True))
    def test_settings_default_and_roundtrip(self):
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"settings.json"
            self.assertEqual(Settings.load(p).nickname_tolerance,1)
            s=Settings(nickname_tolerance=3);s.save(p)
            self.assertEqual(Settings.load(p).nickname_tolerance,3)
            p.write_text('{"nickname_tolerance":9}',encoding="utf-8")
            self.assertEqual(Settings.load(p).nickname_tolerance,1)

if __name__=="__main__":unittest.main()
