"""Opt-in public Twitch lookups without credentials; no undocumented Twitch endpoints.

DecAPI is the tested default. Heatsync is optional, and a refusal is respected
without attempting to evade its protections. Cache results only in memory.
"""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import re
import json
from dataclasses import dataclass
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
import threading
import time

from dbd_tracker.twitch_api import LOGIN, TwitchError, candidates, advertises

DECAPI = "https://decapi.me/twitch"
HEATSYNC = "https://heatsync.org/api/platform/live-status"
OFFLINE = "DBDTRACKER_OFFLINE"
DURATION = re.compile(r"\d+\s+(?:years?|months?|weeks?|days?|hours?|minutes?|seconds?)(?:,\s*\d+\s+(?:years?|months?|weeks?|days?|hours?|minutes?|seconds?))*\Z", re.I)


class Budget:
    """Shared conservative sliding-window cap, below DecAPI's 100/min/IP."""
    def __init__(self, limit=70, clock=time.monotonic):
        self.limit=limit
        self.clock=clock
        self.calls=deque()
        self.lock=threading.Lock()
        self.until=0

    def take(self):
        with self.lock:
            now=self.clock()
            if now<self.until:
                raise TwitchError("Public API cooldown",self.until-now)
            while self.calls and now-self.calls[0]>=60:self.calls.popleft()
            if len(self.calls)>=self.limit:
                raise TwitchError("Local public API budget",max(1,60-(now-self.calls[0])))
            self.calls.append(now)

    def pause(self,seconds):
        with self.lock:self.until=max(self.until,self.clock()+seconds)


DEC_BUDGET=Budget()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


@dataclass
class Response:
    status_code: int
    text: str
    headers: object
    def json(self):return json.loads(self.text)


def http_get(url,params,timeout,allow_redirects=False):
    # Use the standard HTTPS stack, respecting system proxy and TLS settings.
    # No cookies, login, redirects, custom browser fingerprints or credentials.
    if params:url+="?"+urlencode(params)
    opener=build_opener(NoRedirect())
    try:response=opener.open(url,timeout=max(timeout))
    except HTTPError as exc:response=exc
    with response:
        data=response.read(8193)
        if len(data)>8192:raise TwitchError("Oversized public API response")
        return Response(response.code,data.decode("utf-8",errors="strict"),response.headers)


class PublicResolver:
    def __init__(self, provider="decapi", get=None, budget=None):
        if provider not in ("decapi","heatsync"):raise ValueError("Unknown public provider")
        self.get=get or http_get
        self.provider=provider
        self.budget=budget or DEC_BUDGET
        self.accounts={}
        self.streams={}
        self.games={}
        self.heat={}
        self.heat_until=0
        self.dec_until=0
        self.status="public_decapi"
        self.diagnostics={}

    def _dec(self, endpoint, login, cancelled, params=None):
        if cancelled():raise TwitchError("Cancelled",1)
        if not LOGIN.fullmatch(login):raise ValueError("Invalid login")
        self.budget.take()
        response=self.get(f"{DECAPI}/{endpoint}/{login}",params=params or {},timeout=(3,8),
                          allow_redirects=False)
        if response.status_code==429:
            try:seconds=max(2,min(300,int(response.headers.get("Retry-After","60"))))
            except (ValueError,TypeError):seconds=60
            self.budget.pause(seconds)
            raise TwitchError("DecAPI rate limit",seconds)
        if response.status_code>=500 or response.status_code in (401,403):
            self.budget.pause(20)
            raise TwitchError("DecAPI unavailable",20)
        # Do not interpret HTML, unknown errors or redirects as an offline channel.
        body=response.text.strip()
        if not body or len(body)>300:raise TwitchError("Unexpected DecAPI response")
        return response.status_code,body

    def _account(self,login,cancelled):
        code,body=self._dec("id",login,cancelled)
        if code==200 and re.fullmatch(r"[1-9]\d{0,19}",body):return True
        if code in (200,400,404) and body.casefold() in (
                f"invalid twitch username specified: {login}",f"user not found: {login}"):
            return False
        raise TwitchError("Unexpected DecAPI account response")

    def _stream(self,login,cancelled):
        code,body=self._dec("uptime",login,cancelled,{"offline_msg":OFFLINE,"lang":"en","precision":2})
        if code==200 and body==OFFLINE:return False
        if code==200 and DURATION.fullmatch(body):return True
        raise TwitchError("Unexpected DecAPI uptime response")

    def _game(self,login,cancelled):
        code,body=self._dec("game",login,cancelled,{"lang":"en"})
        if code==200 and not body.casefold().startswith(("user not found","invalid twitch","error")):
            return body.casefold()=="dead by daylight"
        raise TwitchError("Unexpected DecAPI category response")

    def _batch(self,logins,store,now,ttl,lookup,cancelled):
        pending=[login for login in logins if login not in store or now-store[login][0]>=ttl(store[login][1])]
        failed=False
        retry=0
        if not pending:return False,0

        def work(login):
            if cancelled():return login,None,1
            try:return login,lookup(login,cancelled),0
            except TwitchError as exc:return login,None,exc.retry
            except Exception:return login,None,15

        with ThreadPoolExecutor(max_workers=4) as pool:
            for login,value,delay in pool.map(work,pending):
                if delay:
                    failed=True;retry=max(retry,delay)
                    # An unsuccessful refresh is not evidence that a stream ended.
                    store.pop(login,None)
                else:store[login]=(now,value)
        return failed,retry

    def _heat_batch(self,logins,now,cancelled):
        if self.provider!="heatsync" or now<self.heat_until:return False
        missing=[login for login in logins if login not in self.heat or now-self.heat[login][0]>=10]
        if not missing:return True
        try:
            for i in range(0,len(missing),20):
                if cancelled():return False
                batch=missing[i:i+20]
                response=self.get(HEATSYNC,params={"channels":",".join(batch)},timeout=(3,8),allow_redirects=False)
                if response.status_code in (401,403,429):
                    # Respect access denial; no retries with different headers, identities or addresses.
                    self.heat_until=now+(3600 if response.status_code in (401,403) else 300)
                    self.heat.clear();return False
                if response.status_code!=200:raise TwitchError("Heatsync unavailable")
                data=response.json()
                if not isinstance(data,dict) or data.get("error") or not isinstance(data.get("live"),list):
                    raise TwitchError("Unexpected Heatsync response")
                live=data["live"];unknown=data.get("unknown",[])
                if not isinstance(unknown,list) or any(not isinstance(v,str) or v not in batch for v in live+unknown):
                    raise TwitchError("Unexpected Heatsync channel list")
                if set(live)&set(unknown):raise TwitchError("Conflicting Heatsync response")
                for login in batch:self.heat[login]=(now,None if login in unknown else login in live)
            return True
        except Exception:
            self.heat_until=now+300
            self.heat.clear()
            return False

    def forget(self,nicknames):
        for name in nicknames:
            for login in candidates(name):
                for cache in (self.accounts,self.streams,self.games,self.heat):
                    cache.pop(login,None)

    def check(self,nicknames,now,cancelled=lambda:False):
        self.diagnostics={}
        if cancelled():return {}
        variants={name:candidates(name) for name in sorted(nicknames,key=lambda name:not advertises(name))}
        logins=list(dict.fromkeys(login for values in variants.values() for login in values))
        heat_ok=self._heat_batch(logins,now,cancelled)
        heat_live={login for login in logins if heat_ok and self.heat.get(login,(0,None))[1] is True}
        # A positive status itself proves the channel exists. A negative status
        # does not: query DecAPI IDs before declaring a matched offline channel.
        for login in heat_live:self.accounts[login]=(now,True)
        failed=False;retry=0
        if now>=self.dec_until and not cancelled():
            # Small lobbies can verify channel existence and uptime concurrently.
            # An OFFLINE reply by itself never proves that a channel exists.
            # Do not prefetch more than four uncertain variants, to protect the rate budget.
            prefetch=[v for v in logins if v not in self.accounts and v not in heat_live] if not heat_ok and len(logins)<=4 else []
            if prefetch:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    ids_future=pool.submit(self._batch,logins,self.accounts,now,lambda exists:1800 if exists else 300,self._account,cancelled)
                    uptime_future=pool.submit(self._batch,prefetch,self.streams,now,lambda _:60,self._stream,cancelled)
                    error,delay=ids_future.result()
                    uptime_error,uptime_delay=uptime_future.result()
                    failed|=uptime_error;retry=max(retry,uptime_delay)
            else:
                error,delay=self._batch(logins,self.accounts,now,lambda exists:1800 if exists else 300,self._account,cancelled)
            failed|=error;retry=max(retry,delay)
            if not error or any(self.accounts.get(login,(0,False))[1] for login in logins):
                existing=[v for v in logins if self.accounts.get(v,(0,False))[1]]
                # An explicit false from Heatsync is fresh, an unknown is not.
                dec_needed=[v for v in existing if not heat_ok or self.heat.get(v,(0,None))[1] is None]
                error,delay=self._batch(dec_needed,self.streams,now,lambda _:60,self._stream,cancelled)
                failed|=error;retry=max(retry,delay)
                live=[v for v in existing if v in heat_live or (v in dec_needed and self.streams.get(v,(0,False))[1])]
                error,delay=self._batch(live,self.games,now,lambda _:180,self._game,cancelled)
                failed|=error;retry=max(retry,delay)
            if failed:self.dec_until=now+max(10,retry)
        else:failed=True
        if cancelled():return {}
        out={}
        for name,values in variants.items():
            # Positive Heatsync responses are valid without an ID; all other
            # channel candidates must be positively resolved before claiming a unique match.
            known=[v for v in values if v in self.accounts and now-self.accounts[v][0]<(1800 if self.accounts[v][1] else 300)]
            matches=[v for v in known if self.accounts[v][1]]
            if len(matches)>1:
                out[name]=("ambiguous","")
            elif len(matches)==1:
                login=matches[0]
                # If another possible identity hasn't been resolved, do not attribute it.
                if len(known)!=len(values):
                    out[name]=("ambiguous","");self.diagnostics[name]=("unknown","");continue
                fresh=self.heat.get(login,(0,None))[1] if heat_ok else None
                cached=self.streams.get(login,(0,None))
                game=self.games.get(login,(0,False))
                is_dbd=bool(game[1] and now-game[0]<180)
                if fresh is True:kind="live_dbd" if is_dbd else "live"
                elif fresh is False:kind="offline"
                elif now-cached[0]<60 and cached[1] is True:kind="live_dbd_cached" if is_dbd else "live_cached"
                elif now-cached[0]<60 and cached[1] is False:kind="offline"
                else:kind="channel_unknown"
                out[name]=(kind,login)
            if name in out:self.diagnostics[name]=out[name]
            else:self.diagnostics[name]=("no_channel" if len(known)==len(values) else "unknown","")
        self.status=("public_partial" if failed else "public_heatsync" if heat_ok else "public_decapi")
        # Prune expired values; no persistent lobby data.
        self.accounts={k:v for k,v in self.accounts.items() if now-v[0]<1800}
        self.streams={k:v for k,v in self.streams.items() if now-v[0]<60}
        self.games={k:v for k,v in self.games.items() if now-v[0]<180}
        self.heat={k:v for k,v in self.heat.items() if now-v[0]<10}
        return out
