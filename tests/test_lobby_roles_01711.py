"""Regression coverage for lobby controls, role and phase ownership."""
import json
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from PIL import Image
from dbd_tracker.game_phase import probe_managed_controls
from dbd_tracker.game_state.engine import GameStateEngine
from dbd_tracker.game_state.models import CaptureHealth as C, GamePhase as P
from dbd_tracker.game_state.observations import Observation as CoreObservation,FrameStamp,Kind
from dbd_tracker.lobby_streamers import LobbyOCR,Characters,Line,lobby_controls
from dbd_tracker.streamer_journal import LobbyJournal,Observation

CAT=Characters(json.loads((Path(__file__).resolve().parents[1]/"assets"/"characters.json").read_text(encoding="utf-8")))
def labels(character,nick,x,y):
    return [Line(character,.99,(x-.035,y,x+.035,y+.011)),
            Line(nick,.99,(x-.03,y+.014,x+.03,y+.027))]

class LobbyRoles(unittest.TestCase):
    def test_tight_control_crops_recover_survivor_lobby(self):
        rect=(0,0,2560,1440)
        seen=[]
        def capture(box):
            seen.append(box)
            return box
        def control(box):
            if box==(round(.758*2560),round(.902*1440),round(.84*2560),round(.934*1440)):
                return [("READY",.99)]
            if box==(round(.052*2560),round(.925*1440),round(.084*2560),round(.960*1440)):
                return [("BACK",.98)]
            return [("READY =",.79)] if box[0]>1280 else [("BACKIES",.86)]
        self.assertEqual(probe_managed_controls(rect,capture,control).phase,"lobby")
        self.assertEqual(len(seen),2)

    def test_unknown_from_phase_does_not_consume_independent_lobby_observation(self):
        now=10.
        e=GameStateEngine(lambda:now);e.set_capture(C.RUNNING,1)
        f=FrameStamp("a",1,1,now)
        def o(frame,phase,source):return CoreObservation(Kind.PHASE,frame,source,now,1.,phase=phase)
        e.observe(o(f,P.UNKNOWN,"phase"))
        e.observe(o(f,P.LOBBY,"lobby_controls"))
        self.assertEqual(e.snapshot().pending,P.LOBBY)
        e.observe(o(f,P.LOBBY,"phase"))
        self.assertEqual(e.snapshot().phase,P.UNKNOWN)
        now+=.2;g=FrameStamp("b",1,2,now)
        e.observe(o(g,P.LOBBY,"phase"))
        self.assertEqual(e.snapshot().phase,P.LOBBY)

    def test_cancel_search_is_not_lobby(self):
        self.assertFalse(lobby_controls(["CANCEL","BACK"]))
        self.assertFalse(lobby_controls(["READY","BACK","PLAY"]))
        self.assertFalse(lobby_controls(["READY"]))
        self.assertFalse(lobby_controls(["READY","BACK","LOADING"]))
        self.assertTrue(lobby_controls(["UNREADY","BACK [ESC]"]))

    def test_distinct_role_and_profile_identity(self):
        c=LobbyOCR.__new__(LobbyOCR)
        c.read_control=Mock(side_effect=["READY","","BACK","OwnProfile"])
        c.read_zone=Mock(return_value=labels("STEVE HARRINGTON","OwnProfile",.82,.15)+
                         labels("JANE ROMERO","OtherPlayer",.53,.20))
        audit=[]
        with patch("dbd_tracker.lobby_streamers.killer_button",return_value=False):
            lobby,players=c.scan(Image.new("RGB",(1280,720)),CAT,"",audit)
        self.assertTrue(lobby)
        self.assertEqual(c.lobby_role,"survivor")
        self.assertEqual({p.nickname for p in players},{"OtherPlayer"})
        self.assertEqual([o.nickname for o in audit if o.state=="self"],["OwnProfile"])

    def test_known_survivor_does_not_query_new_name_when_self_unreadable(self):
        c=LobbyOCR.__new__(LobbyOCR)
        c.known_survivor=True
        c.known_self_name="OwnProfile"
        c.known_peer_names={"KnownPeer"}
        c.read_control=Mock(side_effect=["READY","BACK"])
        c.read_zone=Mock(return_value=labels("STEVE HARRINGTON","OwnProfil",.82,.15)+
                         labels("JANE ROMERO","KnownPeer",.53,.20))
        previews=[]
        c.preview=previews.append
        a=[]
        with patch("dbd_tracker.lobby_streamers.killer_button",return_value=True):
            lobby,players=c.scan(Image.new("RGB",(1280,720)),CAT,"",a)
        self.assertTrue(lobby)
        self.assertEqual(c.lobby_role,"survivor")
        self.assertEqual({p.nickname for p in players},{"KnownPeer"})
        self.assertEqual({o.nickname for o in a if o.state=="candidate"},{"KnownPeer"})
        self.assertTrue(previews)
        self.assertTrue(all(o.nickname!="OwnProfil" for o in previews[0]))

    def test_qt_label_distinguishes_role_and_unknown_phase(self):
        try:
            from dbd_tracker.ui.production import ProductionShell
        except ModuleNotFoundError:
            self.skipTest("Install requirements-qt.txt")
        shell=Mock()
        shell.tr=lambda ru,en:ru
        label=lambda **s:ProductionShell.twitch_lobby_status(shell,s)
        self.assertEqual(label(phase="lobby",twitch_lobby_role="survivor"),"Обнаружено лобби за выжившего")
        self.assertEqual(label(phase="lobby",twitch_lobby_role="killer"),"Обнаружено лобби за убийцу")
        self.assertNotIn("Вне лобби",label(phase="unknown"))
        self.assertEqual(label(phase="match"),"Вне лобби")

    def test_role_not_retained_on_frozen_journal(self):
        from dbd_tracker.streamer_journal import lobby_status_text
        j=LobbyJournal()
        j.scan([Observation("Self","STEVE HARRINGTON","self",.98)],{},role="survivor")
        self.assertEqual(j.role,"survivor")
        self.assertEqual(lobby_status_text(j.role,lambda ru,en:ru),"Обнаружено лобби за выжившего")
        j.freeze("phase_wait")
        self.assertEqual(j.role,"")
        self.assertEqual(lobby_status_text("killer",lambda ru,en:ru),"Обнаружено лобби за убийцу")

if __name__=="__main__":unittest.main()
