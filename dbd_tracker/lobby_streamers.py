"""Opt-in, pre-match Twitch badges from visible floating survivor labels only."""
from dbd_tracker.capture_broker import CaptureCancelled
from contextlib import nullcontext
from dataclasses import dataclass, asdict
from pathlib import Path
from difflib import SequenceMatcher
from dbd_tracker.performance_monitor import measured_scan
import json
import queue
import re
import sys
import threading
import time
from dbd_tracker.capture_rates import poll_delay
import unicodedata

from dbd_tracker.map_overlay import atomic_bytes
from dbd_tracker.streamer_journal import LobbyJournal, Observation, LobbyMembership
from dbd_tracker.twitch_api import DEFAULT_CLIENT_ID, TwitchClient, Resolver, AuthRequired, TwitchError, CLIENT, candidates


def key(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text).casefold()
                   if c.isalnum() and not unicodedata.combining(c))


class Characters:
    def __init__(self, catalog):
        self.names = {}
        self.killers = set()
        for base, data in catalog.items():
            if data["role"] == "survivor":
                for name in (base, data.get("en", base), data.get("ru", ""), *data.get("aliases", [])):
                    if name:
                        self.names[key(name)] = base
            elif data["role"]=="killer":
                self.killers.update(key(name) for name in (base,data.get("en",base),data.get("ru",""),*data.get("aliases",[])) if name)

    def match(self, text):
        normalized = key(text)
        if normalized in self.names:
            return self.names[normalized]
        if len(normalized) < 7:
            return None
        matches = sorted(((SequenceMatcher(None, normalized, alias).ratio(), base)
                          for alias, base in self.names.items()), reverse=True)
        if matches and matches[0][0] >= .91:
            score, base = matches[0]
            if not any(s >= score-.035 and b != base for s, b in matches[1:]):
                return base
        return None

    def anonymous(self, nickname, character):
        # Custom/private lobbies append _01 etc. Hidden-name formats also
        # include normal or legendary outfit names without a suffix.
        name = re.sub(r"(?:[\s_#-]+[0-9oOlI]{1,3}|\d{1,3})$", "", nickname.strip())
        return self.match(name) is not None or bool(re.fullmatch(r"(?:anonymous|аноним)(?:[\s_#-]*\d+)?", nickname, re.I))


@dataclass(frozen=True)
class Line:
    text: str
    confidence: float
    box: tuple  # coordinates normalized to game client

    @property
    def center(self):
        return (self.box[0]+self.box[2])/2


@dataclass(frozen=True)
class Player:
    character: str
    nickname: str
    box: tuple


def pair_labels(lines, catalog, my_nick="", audit=None, survivor=False):
    """Recognize known character headers and the smaller line immediately below."""
    headers = [(line, catalog.match(line.text)) for line in lines if line.confidence >= .72]
    headers = [(line, char) for line, char in headers if char]
    found = []
    observations=[]
    for head, char in headers:
        h = head.box[3]-head.box[1]
        if not .005 <= h <= .034 or not .12 <= head.center <= (.92 if survivor else .82):
            continue
        choices = []
        for nick in lines:
            if nick is head or nick.confidence < .69:
                continue
            gap = nick.box[1]-head.box[3]
            delta = abs(nick.center-head.center)
            nh = nick.box[3]-nick.box[1]
            if (-.003 <= gap <= max(.009, h*.9) and delta <= max(.018, (head.box[2]-head.box[0])*.40)
                    and .004 <= nh <= h*1.45 and 1 < len(nick.text.strip()) <= 64):
                choices.append((delta+abs(gap)*.8, nick))
        if not choices:
            continue
        choices.sort(key=lambda item:item[0])
        # Adjacent players can overlap; don't invent an identity if placement is ambiguous.
        if len(choices)>1 and choices[1][0]-choices[0][0] < .002:
            continue
        nick = choices[0][1]
        name = nick.text.strip()
        if name.casefold() == my_nick.strip().casefold():state="self"
        elif catalog.anonymous(name, char):state="anonymous"
        elif not candidates(name):state="unsupported"
        else:state="candidate"
        observations.append(Observation(name,char,state,min(head.confidence,nick.confidence),nick.box))
        if state=="candidate":found.append(Player(char,name,nick.box))
    # Same OCR line cannot belong to two characters. Keep no ambiguous duplicates.
    unique=[p for p in found if sum(q.nickname.casefold()==p.nickname.casefold() for q in found)==1][:4]
    if audit is not None:
        seen=set()
        for item in observations:
            ident=(item.nickname,item.character)
            if ident in seen:continue
            seen.add(ident)
            if item.state=="candidate" and not any(p.nickname==item.nickname and p.character==item.character for p in unique):
                item=Observation(item.nickname,item.character,"ambiguous_ocr",item.confidence,item.box)
            audit.append(item)
            if len(audit)>=4:break
    return unique


def lobby_controls(lines):
    keys = {key(s) for s in lines}
    if keys & {"play","играть","поискигры","searchingformatch"}:return False
    ready = any(x in {"ready","unready","cancel","notready","готов","готово","неготов","отмена","отменить"} for x in keys)
    back = any(x in {"back","backesc","назад","назадesc","esc"} for x in keys)
    return ready and back


def killer_button(image):
    """Conservative visual gate for the red killer emblem at bottom right.

    No game internals. The shape gate intentionally fails closed on unsupported HUDs.
    """
    import numpy as np
    w,h=image.size
    a=np.asarray(image.crop((round(.91*w),round(.89*h),round(.95*w),round(.96*h))).convert("RGB")).astype("int16")
    red=(a[:,:,0]>105)&(a[:,:,0]>a[:,:,1]*1.6)&(a[:,:,0]>a[:,:,2]*1.5)
    if not .045 <= red.mean() <= .38:
        return False
    # Several long narrow vertical strokes, not a flat red button.
    col=red.mean(axis=0)>.20
    groups=int((col & ~np.r_[False,col[:-1]]).sum())
    return groups>=3 and red.mean(axis=0).max()>.35


def preprocess(image):
    """Suppress colorful scenery while preserving small grey/white text."""
    import numpy as np
    a=np.asarray(image.convert("RGB")).astype("int16")
    low=a.min(axis=2)
    m=np.clip((low-85)*2.5,0,255).astype("uint8")
    m[a.max(axis=2)-low>55]=0
    from PIL import Image
    return Image.fromarray(255-m).convert("RGB")


class LobbyOCR:
    def __init__(self, model_folder, language, pool=None):
        from dbd_tracker.map_overlay import Ocr
        self.reader = (Ocr(model_folder,language,pool) if pool is not None else Ocr(model_folder,language)).engine

    def read_zone(self, image, zone, mask=False, scale=2):
        import cv2
        import numpy as np
        w,h=image.size
        l,t,r,b=(round(v*s) for v,s in zip(zone,(w,h,w,h)))
        crop=image.crop((l,t,r,b))
        if mask=="local":
            from dbd_tracker.ocr_filters import local_text_contrast
            crop=local_text_contrast(crop)
        elif mask:
            crop=preprocess(crop)
        arr=cv2.cvtColor(np.asarray(crop.convert("RGB")),cv2.COLOR_RGB2BGR)
        arr=cv2.resize(arr,None,fx=scale,fy=scale,interpolation=cv2.INTER_CUBIC)
        result,_=self.reader(arr,use_cls=False,text_score=.55)
        lines=[]
        for points,txt,conf in result or []:
            xs=[p[0]/scale+l for p in points]
            ys=[p[1]/scale+t for p in points]
            lines.append(Line(str(txt).strip(),float(conf),(min(xs)/w,min(ys)/h,max(xs)/w,max(ys)/h)))
        return lines

    def read_control(self,image,zone):
        import cv2
        import numpy as np
        w,h=image.size
        crop=image.crop(tuple(round(v*s) for v,s in zip(zone,(w,h,w,h))))
        arr=cv2.cvtColor(np.asarray(crop.convert("RGB")),cv2.COLOR_RGB2BGR)
        result,_=self.reader(arr,use_det=False,use_cls=False)
        return str(result[0][0]) if result and float(result[0][1])>=.65 else ""

    def scan(self, image, catalog, my_nick, audit=None):
        self.gate_reason="killer_emblem"
        ready=self.read_control(image,(.74,.88,.91,.97))
        if key(ready) in {"play","играть","поискигры","searchingformatch"}:
            self.gate_reason="main_menu";return False,[]
        killer=killer_button(image)
        if not killer:
            # Public matchmaking uses a gray emblem when the countdown is
            # active. The visible killer name under Ready is an independent,
            # stronger role signal than the colour of the emblem.
            role=self.read_control(image,(.75,.95,.865,.99))
            killer=key(role) in catalog.killers
        # Controls are independently sampled. No search outside an identified lobby.
        quick=[self.read_control(image,(.045,.928,.115,.965)),ready]
        if any(key(x) in {"play","играть","поискигры","searchingformatch"} for x in quick):
            self.gate_reason="main_menu";return False,[]
        if not lobby_controls(quick):
            controls=self.read_zone(image,(.0,.90,.17,.99),scale=1.5)+self.read_zone(image,(.74,.88,.91,.97),scale=1.5)
            control_text=[line.text for line in controls if line.confidence>=.65]
            if any(key(x) in {"play","играть","поискигры","searchingformatch"} for x in control_text):
                self.gate_reason="main_menu";return False,[]
            if not lobby_controls(control_text):
                self.gate_reason="lobby_controls"
                return False,[]
        if not killer:
            # Survivor names are above the characters, not in the killer's
            # distant campsite. Require our own visible name before sending
            # any other player's nickname.
            lines=self.read_zone(image,(.29,.09,.94,.32),mask=True,scale=1.7)
            observed=[]
            players=pair_labels(lines,catalog,my_nick,observed,survivor=True)
            if not my_nick or not any(o.state=="self" for o in observed):
                self.gate_reason="survivor_identity"
                return False,[]
            if audit is not None:audit.extend(observed)
            self.gate_reason="lobby"
            return True,players
        self.gate_reason="lobby"
        zone=(.24,.28,.65,.67)
        lines=self.read_zone(image,zone,mask=True,scale=1.7)
        if sum(bool(catalog.match(line.text)) for line in lines if line.confidence>=.72)<4:
            expanded=self.read_zone(image,(.14,.20,.80,.75),mask=True,scale=1.7)
            # Prefer the narrow pass when both passes detect the same line.
            for line in expanded:
                if not any(abs(line.center-old.center)<.008 and abs(line.box[1]-old.box[1])<.006 for old in lines):
                    lines.append(line)
        if lines and sum(bool(catalog.match(line.text)) for line in lines if line.confidence>=.72)<4:
            contrast=self.read_zone(image,zone,mask="local",scale=1.7)
            for line in contrast:
                if line.confidence>=.88 and not any(abs(line.center-old.center)<.008 and abs(line.box[1]-old.box[1])<.006 for old in lines):
                    lines.append(line)
        return True,pair_labels(lines,catalog,my_nick,audit)


class Presence:
    """Two matching reads before lookup; disappear immediately on a missed frame."""
    def __init__(self):
        self.previous={}
        self.visible={}

    def update(self, lobby, players):
        current={p.nickname:p for p in players} if lobby else {}
        self.visible={n:p for n,p in current.items() if n in self.previous and self.previous[n].character==p.character}
        self.previous=current
        return self.visible


@dataclass
class Settings:
    enabled: bool=False
    client_id: str=DEFAULT_CLIENT_ID
    show_offline: bool=True
    language: str="en"
    provider: str="decapi"
    badge_x: float=0.0
    badge_y: float=0.0
    badge_scale: int=100

    @classmethod
    def load(cls,path):
        try:
            raw=json.loads(path.read_text(encoding="utf-8"))
            client=raw["client_id"] if CLIENT.fullmatch(str(raw.get("client_id",""))) else DEFAULT_CLIENT_ID
            provider=raw.get("provider")
            legacy=provider not in ("decapi","heatsync","official")
            if legacy:provider="official" if client else "decapi"
            # Existing users only opted into official Twitch, not third-party
            # lookups; require a new enable action if the provider changes.
            enabled=raw.get("enabled") is True and not (legacy and not client)
            def bounded(key,low,high,default):
                v=raw.get(key)
                return v if type(v) in (int,float) and low<=v<=high else default
            return cls(enabled,client,raw.get("show_offline") is not False,
                       raw.get("language") if raw.get("language") in ("en","ru") else "en",provider,bounded("badge_x",-.15,.15,0.),bounded("badge_y",-.15,.15,0.),int(bounded("badge_scale",70,150,100)))
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            return cls()

    def save(self,path):
        path.parent.mkdir(parents=True,exist_ok=True)
        atomic_bytes(path,json.dumps(asdict(self)).encode())


class StreamerController:
    def __init__(self, root, home, find_window, blocked, catalog, my_nick, encounter_counts=lambda names:{}, remember_twitch=lambda values:None,capture_broker=None,confirmed_gameplay=lambda:False,ocr_pool=None):
        self.root=root
        self.home=Path(home)/"overlays"
        self.path=self.home/"streamers.json"
        self.settings=Settings.load(self.path)
        self.catalog=Characters(catalog)
        self.my_nick=my_nick
        self.find_window=find_window
        self.blocked=blocked
        self.capture_broker=capture_broker;self.confirmed_gameplay=confirmed_gameplay;self.ocr_pool=ocr_pool;self.phase=lambda:"unknown";self.capture_interval=lambda:1.
        self.presence=Presence()
        self.journal=LobbyJournal()
        self.members=LobbyMembership()
        self.encounter_counts=encounter_counts
        self.remember_twitch=remember_twitch
        self._recent_candidates={}
        self._candidate_lock=threading.Lock()
        self.gate_misses=0
        self.positions={}
        self.generation=0
        self.messages=queue.Queue()
        self.ocr=None
        self.ocr_language=None
        self.scan_worker=None
        self.network_worker=None
        self.auth_worker=None
        self.client=None
        self.resolver=None
        self.public_resolvers={}
        self.cancel=threading.Event()
        self.timer=None
        self.closed=False
        self.suspended=False
        self.last_scan=0
        self.last_frame=0
        self.retry_at=0
        self.game=None
        self.status="disabled"
        self.window=None
        self.listeners=[]
        self.lobby=False

    def recent_candidates(self):
        # Only a short-lived lookup buffer; durable entries require saved matches.
        with self._candidate_lock:
            now=time.time()
            return {n:v for n,v in self._recent_candidates.items() if now-v[1]<7200}

    def remember_lookup(self,batch,diagnostics):
        accepted={n:(diagnostics[n][1],time.time()) for n,t in batch.items()
                  if self.members.visits.get(n)==t and self.members.inflight.get(n)==t
                  and n in diagnostics and diagnostics[n][0] in
                  ("live","live_dbd","live_cached","live_dbd_cached","offline","channel_unknown")
                  and diagnostics[n][1]}
        if not accepted:return
        with self._candidate_lock:
            now=time.time()
            self._recent_candidates={n:v for n,v in self._recent_candidates.items() if now-v[1]<7200}
            self._recent_candidates.update(accepted)
        try:self.remember_twitch(accepted)
        except Exception:pass  # Metadata storage must not break lobby scanning.

    def notify(self):
        for listener in list(self.listeners):
            try:listener()
            except Exception:self.listeners.remove(listener)

    def clear(self,reason="paused",preserve=False):
        self.journal.freeze(reason)
        self.positions={}
        self.generation+=1
        self.presence=Presence()
        if preserve:self.members.interrupt()
        else:self.members.reset();self.gate_misses=0
        self.last_frame=0
        self.lobby=False
        if self.window:self.window.hide()

    def changed(self):
        self.settings.save(self.path)
        if self.settings.provider!="official":self.cancel.set()
        if self.client and self.client.client_id!=self.settings.client_id:
            self.cancel.set()
            self.client=None
            self.resolver=None
        self.clear()
        self.retry_at=0
        self.status="waiting" if self.settings.enabled else "disabled"
        self.notify()

    def _client(self):
        if self.client is None:
            self.client=TwitchClient(self.settings.client_id)
            self.resolver=Resolver(self.client)
        return self.client

    def _selected_resolver(self):
        if self.settings.provider=="official":
            self._client()
            return self.resolver
        from dbd_tracker.public_twitch import PublicResolver
        provider=self.settings.provider
        if provider not in self.public_resolvers:
            self.public_resolvers[provider]=PublicResolver(provider)
        return self.public_resolvers[provider]

    def probe(self):
        """Explicit test on a known public Twitch account, not a lobby nickname."""
        if self.network_worker and self.network_worker.is_alive():return
        if self.auth_worker and self.auth_worker.is_alive():return
        try:resolver=self._selected_resolver()
        except AuthRequired:
            self.status="client_id";self.notify();return
        generation=self.generation
        self.status="testing";self.notify()
        def worker():
            try:
                from dbd_tracker.public_twitch import PublicResolver
                args={"cancelled":lambda:self.closed or generation!=self.generation} if isinstance(resolver,PublicResolver) else {}
                result=resolver.check(["twitchdev"],time.monotonic(),**args)
                status=getattr(resolver,"status","connected")
                self.messages.put(("probe",generation,status if "twitchdev" in result else "network_error"))
            except AuthRequired:self.messages.put(("probe",generation,"connect"))
            except Exception:self.messages.put(("probe",generation,"network_error"))
        self.network_worker=threading.Thread(target=worker,daemon=True)
        self.network_worker.start()

    def connect(self, browser):
        if self.auth_worker and self.auth_worker.is_alive():
            return
        try:client=self._client()
        except AuthRequired:
            self.status="client_id";self.notify();return
        self.clear()
        self.cancel=threading.Event()
        cancel=self.cancel
        self.status="authorizing";self.notify()
        def worker():
            try:
                client.authorize(browser,cancel)
                if not cancel.is_set():self.messages.put(("auth",client,"connected"))
            except AuthRequired:self.messages.put(("auth",client,"connect"))
            except Exception:self.messages.put(("auth",client,"network_error"))
        self.auth_worker=threading.Thread(target=worker,daemon=True)
        self.auth_worker.start()

    def disconnect(self):
        self.cancel.set()
        client=self.client
        if client is None and CLIENT.fullmatch(self.settings.client_id):
            try:client=self._client()
            except Exception:pass
        self.client=None;self.resolver=None
        self.clear()
        if client:
            def revoke_local():
                try:client.disconnect()
                except Exception:pass
            threading.Thread(target=revoke_local,daemon=True).start()
        self.status="connect";self.notify()

    def scan_interval(self):
        interval=self.capture_interval()
        return interval if self.lobby or self.phase()=="lobby" else max(3.,interval)
    def start(self):
        if not self.closed and self.timer is None:
            delay=poll_delay(100,self.last_scan,self.scan_interval(),time.monotonic()) if self.game else 250
            self.timer=self.root.after(delay,self.tick)

    def finish_match(self):
        self.clear()

    def toggle_visibility(self):
        self.suspended=not self.suspended
        self.clear(preserve=True)

    def close(self):
        self.closed=True;self.cancel.set()
        if self.timer is not None:
            try:self.root.after_cancel(self.timer)
            except Exception:pass
        self.timer=None
        self.clear()
        if self.window:self.window.destroy();self.window=None
        if self.scan_worker is None or not self.scan_worker.is_alive():self.ocr=None;self.ocr_language=None
        self.listeners.clear()

    @measured_scan("streamers","capture_broker")
    def _scan(self,generation,game,language):
        try:
            from PIL import ImageGrab
            def active():return not self.closed and generation==self.generation and not self.blocked() and self.find_window()==game and (self.capture_broker is None or (self.settings.enabled and not self.suspended and self.phase() in ("unknown","lobby") and not self.confirmed_gameplay()))
            if not active():return
            if self.ocr is None or self.ocr_language!=language:
                self.ocr=LobbyOCR(self.home/"models",language,self.ocr_pool) if self.ocr_pool is not None else LobbyOCR(self.home/"models",language);self.ocr_language=language
            if not active():return
            image=(self.capture_broker.capture(game,"streamers",game.bbox,active)[0] if self.capture_broker is not None
                   else ImageGrab.grab(bbox=game.bbox,all_screens=True))
            if not active():return
            audit=[]
            with (self.ocr_pool.guard(active) if self.ocr_pool is not None else nullcontext()):
                lobby,players=self.ocr.scan(image,self.catalog,self.my_nick(),audit)
            if active():self.messages.put(("scan",generation,lobby,players,audit,self.ocr.gate_reason))
        except CaptureCancelled:return
        except Exception:self.messages.put(("scan_error",generation))
        finally:
            if self.closed:self.ocr=None;self.ocr_language=None

    def _lookup(self,generation,batch,resolver):
        names=tuple(batch)
        try:
            from dbd_tracker.public_twitch import PublicResolver
            args={"cancelled":lambda:self.closed or generation!=self.generation or self.blocked()} if isinstance(resolver,PublicResolver) else {}
            if self.closed or generation!=self.generation or not self.lobby or self.blocked() or self.find_window()!=self.game:
                self.messages.put(("aborted",generation,batch));return
            resolver.forget(names)
            result=resolver.check(names,time.monotonic(),**args)
            diagnostics=dict(getattr(resolver,"diagnostics",{}))
            self.messages.put(("lookup",generation,batch,result,getattr(resolver,"status","connected"),diagnostics))
        except AuthRequired:self.messages.put(("error",generation,batch,"connect",30))
        except TwitchError as exc:self.messages.put(("error",generation,batch,"network_error",exc.retry))
        except Exception:self.messages.put(("error",generation,batch,"network_error",15))

    def tick(self):
        self.timer=None
        if self.closed:return
        now=time.monotonic()
        try:
            while True:
                try:msg=self.messages.get_nowait()
                except queue.Empty:break
                kind,*args=msg
                if kind=="auth":
                    client,status=args
                    if client is self.client and not self.cancel.is_set():
                        self.status=status;self.retry_at=0;self.notify()
                    continue
                if args[0]!=self.generation:continue
                if kind=="scan":
                    _,lobby,players,audit,reason=args
                    self.last_frame=now
                    self.lobby=lobby
                    self.presence.update(lobby,players)
                    if lobby:
                        self.gate_misses=0
                        self.members.update((p.nickname for p in players),self.presence.visible)
                        self.journal.scan(audit,self.presence.visible)
                        count_names={o.nickname for o in audit if o.state in ("candidate","unsupported")
                                     and o.nickname not in self.members.meetings}
                        if count_names:
                            try:self.members.meetings.update(self.encounter_counts(count_names))
                            except Exception:pass
                        self.members.apply(self.journal)
                        self.positions={o.nickname:Player(o.character,o.nickname,o.box) for o in audit if o.box}
                        # A first, isolated visual match must not issue network calls.
                        if self.status in ("waiting","ocr_error","disabled"):self.status="lobby"
                    else:
                        self.gate_misses+=1
                        if reason=="main_menu" or self.gate_misses>=3:
                            self.clear(reason)
                            self.last_frame=now
                        self.journal.freeze(reason,observed=True);self.positions={}
                        self.status="waiting"
                elif kind=="scan_error":
                    self.presence.update(False,[]);self.lobby=False
                    self.journal.freeze("ocr_error",observed=True);self.positions={}
                    self.status="ocr_error"
                elif kind=="lookup":
                    _,batch,result,status,diagnostics=args
                    self.remember_lookup(batch,diagnostics)
                    self.members.finished(batch,diagnostics)
                    if self.journal.active:self.members.apply(self.journal)
                    self.status=status
                elif kind=="aborted":
                    _,batch=args
                    for n,t in batch.items():
                        if self.members.inflight.get(n)==t:self.members.inflight.pop(n,None)
                    if self.journal.active:self.members.apply(self.journal)
                elif kind=="probe":
                    _,self.status=args
                elif kind=="error":
                    _,batch,status,retry=args
                    self.status=status;self.retry_at=now+retry
                    self.members.finished(batch,{n:("error","") for n in batch})
                    if self.journal.active:self.members.apply(self.journal)
                self.notify()
            active=self.settings.enabled and not self.suspended and not self.blocked() and sys.platform=="win32" and self.phase() in ("unknown","lobby") and not self.confirmed_gameplay()
            if not self.settings.enabled and (self.scan_worker is None or not self.scan_worker.is_alive()):
                self.ocr=None;self.ocr_language=None
            game=self.find_window() if active else None
            if game!=self.game:
                self.clear("paused" if not game else "waiting",preserve=True);self.game=game;self.notify()
            if game:
                if now-self.last_frame>max(6.,2.5*self.capture_interval()):
                    if self.lobby:self.clear("stale",preserve=True);self.notify()
                if now-self.last_scan>=self.scan_interval() and (self.scan_worker is None or not self.scan_worker.is_alive()):
                    self.last_scan=now
                    self.scan_worker=threading.Thread(target=self._scan,args=(self.generation,game,self.settings.language),daemon=True)
                    self.scan_worker.start()
                batch=self.members.pending(self.presence.visible) if self.lobby else {}
                auth_busy=self.auth_worker and self.auth_worker.is_alive()
                if batch and not auth_busy and now>=self.retry_at and (self.network_worker is None or not self.network_worker.is_alive()):
                    self.members.started(batch)
                    self.journal.request_count+=1
                    self.members.apply(self.journal);self.notify()
                    try:
                        resolver=self._selected_resolver()
                        self.network_worker=threading.Thread(target=self._lookup,args=(self.generation,batch,resolver),daemon=True)
                        self.network_worker.start()
                    except AuthRequired:
                        self.status="client_id";self.retry_at=now+30
                        self.members.finished(batch,{n:("error","") for n in batch})
                        self.members.apply(self.journal);self.notify()
                if self.journal.active and self.positions:
                    from dbd_tracker.streamer_window import StreamerWindow
                    if self.window is None:self.window=StreamerWindow(self.root)
                    indicators={row.nickname:(row.state,row.channel) for row in self.journal.rows}
                    try:
                        count=self.window.show(game.bbox,self.positions,indicators,self.settings.show_offline,
                                         {r.nickname:r.meetings for r in self.journal.rows},self.settings)
                        if self.journal.overlay_error or count!=self.journal.overlay_count:
                            self.journal.overlay_error=False;self.journal.overlay_count=count;self.notify()
                    except (OSError,RuntimeError):
                        self.window.hide()
                        if not self.journal.overlay_error:
                            self.journal.overlay_error=True;self.journal.overlay_count=0;self.notify()
                elif self.window:self.window.hide()
            elif self.window:self.window.hide()
        except Exception:
            self.status="ocr_error";self.clear();self.notify()
        finally:
            self.start()
