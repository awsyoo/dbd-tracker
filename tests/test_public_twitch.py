import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlsplit
from dbd_tracker.public_twitch import PublicResolver, Budget, Response, OFFLINE
from dbd_tracker.lobby_streamers import Settings
from dbd_tracker.twitch_api import TwitchError


class FakeTransport:
    def __init__(self, accounts=None, streams=None, games=None, heat=None):
        self.accounts=accounts or {}
        self.streams=streams or {}
        self.games=games or {}
        self.heat=heat
        self.calls=[]
        self.lock=threading.Lock()

    def __call__(self,url,params,**kwargs):
        with self.lock:self.calls.append((url,params))
        if "heatsync.org" in url:
            if isinstance(self.heat,int):return Response(self.heat,"denied",{})
            return Response(200,json.dumps(self.heat or {"live":[]}),{})
        endpoint,login=urlsplit(url).path.split("/")[-2:]
        if endpoint=="id":
            value=self.accounts.get(login)
            if isinstance(value,Response):return value
            return Response(200,str(value),{}) if value else Response(400,"Invalid Twitch username specified: "+login,{})
        if endpoint=="uptime":
            value=self.streams.get(login,False)
            if isinstance(value,Response):return value
            return Response(200,"2 hours, 3 minutes" if value else OFFLINE,{})
        if endpoint=="game":return Response(200,self.games.get(login,"Music"),{})
        raise AssertionError(url)


class PublicTwitchTests(unittest.TestCase):
    def resolver(self,fake,provider="decapi"):
        return PublicResolver(provider,get=fake,budget=Budget())

    def test_no_auth_decapi_live_offline_and_unknown(self):
        fake=FakeTransport({"frosty":123,"other":456},{"frosty":True},{"frosty":"Dead by Daylight"})
        r=self.resolver(fake)
        result=r.check(["Frosty TTV","Other","not_a_channel"],100)
        self.assertEqual(result,{"Frosty TTV":("live_dbd_cached","frosty"),"Other":("offline","other")})
        self.assertEqual(r.status,"public_decapi")
        self.assertFalse(any("heatsync" in url for url,_ in fake.calls))
        count=len(fake.calls)
        self.assertEqual(r.check(["Frosty TTV","Other"],110),{k:result[k] for k in ("Frosty TTV","Other")})
        self.assertEqual(len(fake.calls),count)
        fake.streams["frosty"]=False
        self.assertEqual(r.check(["Frosty TTV"],161),{"Frosty TTV":("offline","frosty")})

    def test_decorated_advertisement_is_checked_as_real_login(self):
        name="Palych/TTV ()"
        fake=FakeTransport({"palych":123},{"palych":True},{"palych":"Dead by Daylight"})
        r=self.resolver(fake)
        self.assertEqual(r.check(["ordinary",name],100),{name:("live_dbd_cached","palych")})
        self.assertEqual(r.diagnostics[name],("live_dbd_cached","palych"))
        self.assertFalse(any("/palychttv" in url for url,_ in fake.calls))
        self.assertTrue(any("/id/palych" in url for url,_ in fake.calls))

    def test_rejoin_forgets_only_requested_candidates(self):
        fake=FakeTransport({"one":1,"two":2})
        r=self.resolver(fake)
        r.check(["one","two"],100)
        fake.streams["one"]=True
        r.forget(["one"])
        before=len(fake.calls)
        self.assertEqual(r.check(["one"],101),{"one":("live_cached","one")})
        self.assertTrue(all("/two" not in url for url,_ in fake.calls[before:]))
        self.assertIn("two",r.accounts)

    def test_decapi_offline_for_nonexistent_not_misclassified(self):
        fake=FakeTransport()
        r=self.resolver(fake)
        self.assertEqual(r.check(["does_not_exist"],100),{})
        self.assertTrue(any("/id/" in url for url,_ in fake.calls))
        self.assertEqual(r.diagnostics,{"does_not_exist":("no_channel","")})

    def test_heat_live_batches_and_fallback_on_denial(self):
        fake=FakeTransport({"one":1,"two":2},{"one":True},heat={"live":["one"],"unknown":["two"]})
        r=self.resolver(fake,"heatsync")
        self.assertEqual(r.check(["one","two"],100),{"one":("live","one"),"two":("offline","two")})
        self.assertEqual(r.status,"public_heatsync")
        self.assertFalse(any("/uptime/one" in url for url,_ in fake.calls))
        fake=FakeTransport({"one":1},{"one":True},heat=403)
        r=self.resolver(fake,"heatsync")
        self.assertEqual(r.check(["one"],100),{"one":("live_cached","one")})
        self.assertEqual(r.status,"public_decapi")
        r.check(["one"],161)
        self.assertEqual(sum("heatsync" in url for url,_ in fake.calls),1)

    def test_ambiguous_and_partial_not_offline(self):
        fake=FakeTransport({"frosty":1,"frostyttv":2},{"frosty":True})
        self.assertEqual(self.resolver(fake).check(["frostyttv"],100),{"frostyttv":("ambiguous","")})
        fake=FakeTransport({"one":1},{"one":Response(200,"<html>Oops</html>",{})})
        r=self.resolver(fake)
        self.assertEqual(r.check(["one"],100),{"one":("channel_unknown","one")})
        self.assertEqual(r.status,"public_partial")
        fake=FakeTransport({"frosty":1,"frostyttv":Response(400,"unknown error",{})})
        self.assertEqual(self.resolver(fake).check(["frostyttv"],100),{"frostyttv":("ambiguous","")})

    def test_local_limit_and_rate_response(self):
        now=[0]
        budget=Budget(limit=2,clock=lambda:now[0])
        budget.take();budget.take()
        with self.assertRaises(TwitchError):budget.take()
        now[0]=60;budget.take()
        fake=FakeTransport({"one":Response(429,"rate limited",{"Retry-After":"90"})})
        r=self.resolver(fake)
        self.assertEqual(r.check(["one"],100),{})
        self.assertAlmostEqual(r.dec_until,190,places=7)
        r.check(["one"],110)
        self.assertLessEqual(len(fake.calls),2)

    def test_cancel_before_lookup(self):
        fake=FakeTransport({"one":1})
        self.assertEqual(self.resolver(fake).check(["one"],100,cancelled=lambda:True),{})
        self.assertEqual(fake.calls,[])

    def test_migration_privacy(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"settings.json"
            path.write_text(json.dumps({"enabled":True,"client_id":""}),encoding="utf-8")
            settings=Settings.load(path)
            self.assertEqual(settings.provider,"decapi")
            self.assertFalse(settings.enabled)
            path.write_text(json.dumps({"enabled":True,"client_id":"publicclient"}),encoding="utf-8")
            settings=Settings.load(path)
            self.assertEqual(settings.provider,"official")
            self.assertTrue(settings.enabled)
            settings.provider="heatsync";settings.save(path)
            self.assertEqual(Settings.load(path),settings)
