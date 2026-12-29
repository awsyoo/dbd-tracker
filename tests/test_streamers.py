import json
import unittest
from pathlib import Path
from unittest.mock import Mock
from dbd_tracker.lobby_streamers import Characters, Line, Player, Presence, pair_labels, lobby_controls, Settings
from dbd_tracker.twitch_api import candidates, Resolver, TwitchError, TwitchClient, AuthRequired, advertises, unverified_advertisement

CAT=Characters(json.loads((Path(__file__).resolve().parents[1]/"assets"/"characters.json").read_text(encoding="utf-8")))

def lines(character, nickname, x=.4, y=.42):
    return [Line(character,.97,(x-.04,y,x+.04,y+.010)),
            Line(nickname,.95,(x-.038,y+.014,x+.038,y+.024))]

class StreamersTests(unittest.TestCase):
    def test_name_normalization(self):
        for name in ["Frosty TTV","TTV_Frosty","Frosty.TV","FrostyTTV","TTVFrosty","twitch.tv/Frosty"]:
            self.assertIn("frosty",candidates(name),name)
        self.assertEqual(candidates("no_marker"),("no_marker",))
        self.assertEqual(candidates("кириллица"),())
        self.assertEqual(candidates("twitch.tv/frosty"),("frosty",))

    def test_decorated_twitch_marker_and_original_nickname(self):
        for name in ("Palych/TTV ()","Palych / TTV ()","Palych (TTV)","[TTV] Palych",
                     "Palych/Twitch.TV ★","twitch.tv/Palych ()"):
            self.assertEqual(candidates(name),("palych",),name)
            self.assertTrue(advertises(name),name)
        audit=[]
        name="Palych/TTV ()"
        result=pair_labels(lines("VITTORIO TOSCANO",name),CAT,audit=audit)
        self.assertEqual(result[0].nickname,name)
        self.assertEqual(audit[0].state,"candidate")
        self.assertTrue(unverified_advertisement(name,"unknown"))
        self.assertTrue(unverified_advertisement(name,"no_channel"))
        self.assertFalse(unverified_advertisement(name,"live"))
        self.assertFalse(unverified_advertisement("ordinary","unknown"))
        self.assertFalse(unverified_advertisement(name,"anonymous"))

    def test_floating_positions_and_privacy(self):
        a=lines("STEVE HARRINGTON","Steve Harrington_01",.48,.38)
        b=lines("YUI KIMURA","FrostyTTV",.39,.40)
        c=lines("ALAN WAKE","OtherName",.35,.45)
        d=lines("JANE ROMERO","self",.44,.47)
        result=pair_labels(a+b+c+d,CAT,"self")
        self.assertEqual({r.nickname for r in result},{"FrostyTTV","OtherName"})
        self.assertTrue(CAT.anonymous("Alucard_03","TREVOR BELMONT"))
        self.assertFalse(CAT.anonymous("Gamer_03","STEVE HARRINGTON"))
        self.assertTrue(CAT.anonymous("Steve Harrington_O1","STEVE HARRINGTON"))
        self.assertAlmostEqual(next(r for r in result if r.nickname=="FrostyTTV").box[0],.352)

    def test_no_unpaired_or_uncertain(self):
        self.assertEqual(pair_labels(lines("nobody","SomeNick"),CAT),[])
        self.assertEqual(pair_labels([lines("ALAN WAKE","x")[0]],CAT),[])
        self.assertEqual(pair_labels(lines("ALAN WAKE","Alan Wake"),CAT),[])
        self.assertTrue(lobby_controls(["READY","BACK [ESC]"]))
        self.assertFalse(lobby_controls(["CONTINUE","BACK [ESC]"]))
        self.assertFalse(lobby_controls(["READY"]))

    def test_presence_moves_and_removes(self):
        p=Player("ALAN WAKE","player",(0,0,.1,.1))
        moved=Player("ALAN WAKE","player",(.1,.1,.2,.2))
        q=Player("JANE ROMERO","other",(.5,.5,.6,.6))
        state=Presence()
        self.assertEqual(state.update(True,[p]),{})
        self.assertEqual(state.update(True,[moved]),{"player":moved})
        self.assertEqual(state.update(True,[q]),{})
        self.assertEqual(state.update(True,[q]),{"other":q})
        self.assertEqual(state.update(False,[q]),{})

    def test_batch_lookup_live_and_cache(self):
        client=Mock()
        client.get.side_effect=[
            [{"id":"1","login":"frosty"},{"id":"2","login":"other"}],
            [{"user_id":"1","game_name":"Dead by Daylight"}],[]]
        r=Resolver(client)
        self.assertEqual(r.check(["Frosty TTV","Other"],100),{"Frosty TTV":("live_dbd","frosty"),"Other":("offline","other")})
        self.assertEqual(r.check(["Frosty TTV"],105),{"Frosty TTV":("live_dbd","frosty")})
        self.assertEqual(client.get.call_count,2)
        self.assertEqual(r.check(["Frosty TTV"],111),{"Frosty TTV":("offline","frosty")})
        self.assertEqual(client.get.call_count,3)

    def test_ambiguous_never_declared_live(self):
        client=Mock()
        client.get.side_effect=[[{"id":"1","login":"frosty"},{"id":"2","login":"frostyttv"}],
                                [{"user_id":"2","game_name":"Dead by Daylight"}]]
        self.assertEqual(Resolver(client).check(["frostyttv"],100),{"frostyttv":("ambiguous","")})

    def test_backoff(self):
        client=Mock();client.get.side_effect=TwitchError("rate",42)
        r=Resolver(client)
        for now in [100,120]:
            with self.assertRaises(TwitchError):r.check(["other"],now)
        self.assertEqual(client.get.call_count,1)

    def test_auth_validation_and_refresh(self):
        vault=Mock();vault.load.return_value={"access_token":"old","refresh_token":"refresh"}
        session=Mock()
        failed=Mock(status_code=401)
        valid=Mock(status_code=200);valid.json.return_value={"client_id":"publicclient"}
        refreshed=Mock(status_code=200);refreshed.json.return_value={"access_token":"new","refresh_token":"new_refresh"}
        result=Mock(status_code=200);result.json.return_value={"data":[]}
        session.get.side_effect=[valid,failed,valid,result];session.post.return_value=refreshed
        client=TwitchClient("publicclient",vault,session)
        self.assertEqual(client.get("users",[("login","test")]),[])
        vault.save.assert_called_once()
        self.assertEqual(session.get.call_args.kwargs["headers"]["Authorization"],"Bearer new")

    def test_not_enabled_default(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"streamers.json"
            cfg=Settings.load(path)
            self.assertFalse(cfg.enabled)
            cfg.enabled=True;cfg.client_id="publicclient";cfg.save(path)
            self.assertEqual(Settings.load(path),cfg)
