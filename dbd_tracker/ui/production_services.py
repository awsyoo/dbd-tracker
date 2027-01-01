"""Application services for the real profile.

All repository, image, statistics, update and configuration operations are
called using the background request executor, not from Qt widgets.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import datetime
import io
import json
from pathlib import Path
import shutil
import sys
import subprocess
import time

from dbd_tracker import tracker as d
from dbd_tracker.map_stats import map_label, map_choices
from dbd_tracker.player_directory import build_players, filter_players
from dbd_tracker.perk_analysis import build_analysis
from dbd_tracker.storage.recognition_queue import decode_image
from dbd_tracker.timeline import TimelineStore
from dbd_tracker.timeline_catalog import event_label
from dbd_tracker.storage.backup import daily


@dataclass(frozen=True)
class Table:
    headers: tuple
    rows: tuple
    keys: tuple = ()
    total: int = 0
    decorations: tuple = ()


@dataclass(frozen=True)
class Draft:
    kind: str
    key: object
    title: str
    map_id: str
    rows: tuple
    crops: tuple
    candidates: tuple
    warnings: tuple
    expected: object = None
    original: object = None
    choices: object = None


def _png(image):
    if image is None:
        return None
    buffer=io.BytesIO()
    image.save(buffer,format="PNG")
    return buffer.getvalue()


def _percent(n,d):
    return f"{100*n/d:.1f}%" if d else "—"


UI_EN={
    "Матч":"Match","Дата":"Date","Роль":"Role","Персонаж":"Character","Карта":"Map",
    "Исход":"Outcome","Очки":"Score","Статус":"Status","Ошибка":"Error","Попытки":"Attempts",
    "Поле":"Field","Раньше":"Before","Теперь":"After","Игрок":"Player","Матчи":"Matches",
    "Союзники":"Allies","Противники":"Opponents","Первая встреча":"First encounter",
    "Последняя встреча":"Last encounter","Отношение":"Relation","Перки":"Perks",
    "Использований":"Uses","С известным итогом":"Known outcome","Частота":"Usage",
    "Эффективность":"Effectiveness","Группа":"Group","Результат":"Result","Время":"Time",
    "Событие":"Event","Уверенность":"Confidence","Подробности":"Details",
    "Разница":"Difference","Источник":"Source","Авто":"Auto",
}


class ProductionServices:
    def __init__(self, runtime, *, language=None):
        self.version=d.VERSION
        self.runtime=runtime
        self.store=runtime.store
        self.jobs=runtime.jobs
        self.language=language or d.language_of(runtime.cfg)

    def L(self, text):
        return UI_EN.get(text,d.translate(self.language,text)) if self.language=="en" else text

    def set_language(self, language):
        self.language=language

    def _match(self,m):
        return (m.id,d.local_datetime(m.date),self.L(d.ROLES.get(m.role,"Не определена")),
                d.character_display_name(m.character,self.language),
                map_label(m.map_id,self.language),self.L(d.history_outcome(m)),
                "" if m.score<0 else m.score)

    def matches(self,role="",query="",page=0,page_size=100):
        total,rows=self.store.page_matches(role,query,page,page_size)
        from dbd_tracker.character_artwork import CharacterArtwork
        portraits=CharacterArtwork(self.runtime.data/"character-portraits",d.CHARACTERS,d.canonical_character)
        decorations=tuple((i,3,_png(portraits.image(m.role,m.character))) for i,m in enumerate(rows))
        return Table(tuple(self.L(x) for x in ("Матч","Дата","Роль","Персонаж","Карта","Исход","Очки")),
                     tuple(self._match(m) for m in rows),tuple(m.id for m in rows),total,decorations)

    def overview(self):
        matches=self.store.list_matches()
        known=[m for m in matches if m.role=="survivor" and m.my_outcome in ("escaped","dead","sacrificed")]
        today=datetime.now().astimezone().date()
        def is_today(m):
            try:
                return datetime.fromisoformat(m.date).astimezone().date()==today
            except (TypeError,ValueError):
                return False
        return {"total":len(matches),"escape":_percent(sum(m.my_outcome=="escaped" for m in known),len(known)),
                "today":sum(is_today(m) for m in matches),"review":self.jobs.stats().get("review",0),
                "recent":self.matches(page_size=10)}

    def queue(self,page=0):
        jobs=self.jobs.list(100,page*100)
        total=sum(v for k,v in self.jobs.stats().items() if not k.startswith("pending_"))
        return Table(tuple(self.L(x) for x in ("Матч","Дата","Источник","Статус","Карта","Ошибка","Попытки")),
                     tuple((j.match_id or j.match_uuid[:8],d.local_datetime(j.captured_at),"F9" if not j.automatic else self.L("Авто"),j.status,map_label(j.map_id or "",self.language),
                            j.error or "",j.attempts) for j in jobs),tuple(j.id for j in jobs),total)

    def queue_action(self,key,action):
        if action=="retry":
            self.jobs.retry(key)
        elif action=="discard":
            self.jobs.discard(key)
        else:
            raise ValueError("Invalid queue action")
        self.runtime.events.put(("storage_changed",))

    def attach_capture(self,key,match_id):
        self.jobs.attach(key,int(match_id))
        self.runtime.events.put(("storage_changed",))

    def _draft_choices(self):
        chars={role:tuple(sorted((d.character_display_name(k,self.language)
                  for k,v in d.CHARACTERS.items() if v.get("role")==role),key=str.casefold))
               for role in ("survivor","killer")}
        perks={}
        for role,names in d.PERK_NAMES.items():
            canonical=sorted({d.unified_perk_name(x) for x in names})
            labels={}
            for name in canonical:
                label=d.perk_display_name(name,self.language)
                aliases={name,label,d.perk_display_name(name,"ru")}
                for r,current,former in d.PERK_RENAMES:
                    if r==role and d.unified_perk_name(current)==name:
                        aliases.update((current,former,d.PERK_RUSSIAN.get(current,current),d.PERK_RUSSIAN.get(former,former)))
                labels[label]=tuple(a for a in aliases if a)
            perks[role]=labels
        return {"characters":chars,"character_labels":{k:d.character_display_name(k,self.language) for k in d.CHARACTERS},"perks":perks,"map":dict(map_choices(self.language)),
                "status":{k:self.L(v) for k,v in d.STATUS.items()},
                "outcome":{k:self.L(v) for k,v in d.OUTCOMES.items()},
                "unknown":self.L(d.PERK_UNKNOWN),"empty":self.L(d.PERK_EMPTY)}

    def _draft(self,kind,key,title,map_id,rows,image=None,expected=None):
        choices=self._draft_choices()
        rows=[replace(row,perks=tuple(row.perks[:4])+(None,)*max(0,4-len(row.perks))) for row in rows]
        crops=[];candidates=[];warnings=[]
        for row in rows:
            if image is None:
                tiles=[None]*4
            elif len(row.perk_boxes)==4:
                tiles=[image.crop(box) for box in row.perk_boxes]
            else:
                tiles=d.perk_crops(image,row.slot)
            crops.append(tuple(_png(tile) for tile in tiles))
            candidates.append(tuple(tuple((d.perk_display_name(name,self.language),float(score))
                for name,score in ranked[:4]) for ranked in row.perk_candidates) if len(row.perk_candidates)==4 else ((),)*4)
            warnings.append(d.review_field_warnings(row,row.character,row.nickname,row.score,
                                                     row.outcome,row.status))
        return Draft(kind,key,title,map_id,tuple(rows),tuple(crops),tuple(candidates),
                     tuple(warnings),expected,image,choices)

    def history_draft(self,match_id):
        m,rows=self.store.load_match(int(match_id),self.runtime.cfg["my_nickname"])
        return self._draft("history",m.id,f"#{m.id}",m.map_id,rows)

    def review_draft(self,job_id):
        job=self.jobs.get(job_id)
        result=self.jobs.result(job_id)
        if not job or job.status!="review" or not result:
            raise ValueError("Capture is not awaiting review")
        rows=[d.Row(**r) for r in json.loads(result[0])]
        image=decode_image(result[2]) if result[2] else None
        return self._draft("queue",job_id,d.local_datetime(job.captured_at),
                           job.map_id or "",rows,image,(job.match_uuid,result[0]))

    def demo_draft(self):
        return self._draft("demo",None,self.L("Тестовый матч"),"",d.demo_match(self.runtime.cfg["my_nickname"]))

    def save_draft(self,draft,submitted,map_id,map_changed):
        rows=[];learning=[]
        for base,value,tiles in zip(draft.rows,submitted,draft.crops):
            character=d.canonical_character(value["character"])
            nickname=value["nickname"].strip()
            status=d.review_status(character,nickname,value["status"],
                                   "" if draft.kind=="history" else self.runtime.cfg["my_nickname"])
            perks=d.normalize_perks(value["perks"],base.role)
            if draft.kind=="queue":
                from PIL import Image
                for new,old,tile in zip(perks,base.perks,tiles):
                    if new and new!=old and tile:
                        with Image.open(io.BytesIO(tile)) as image:
                            learning.append((base.role,new,d.scoreboard_feature(image)))
            rows.append(replace(base,character=character,nickname=nickname,
                score=d.optional_score(value["score"]),status=status,outcome=value["outcome"],
                perks=perks,notes="",uncertain=False))
        if draft.kind=="demo":
            d.normalize_submission(rows,self.runtime.cfg["my_nickname"])
            return None
        if draft.kind=="history":
            self.store.edit_match(draft.key,rows,self.runtime.cfg["my_nickname"],
                                  map_id=map_id if map_changed else None,baseline=list(draft.rows))
            self.runtime.events.put(("storage_changed",))
            return draft.key
        return self.runtime.save_capture(draft.key,rows,map_id=map_id,map_manual=map_changed,
                                         manual=True,expected=draft.expected,learning=learning)

    def delete_match(self,key):
        self.store.delete_match(int(key))
        if self.runtime.cfg.get("auto_sync_google"):
            self.runtime.exports.request("google")
        self.runtime.events.put(("storage_changed",))

    def corrections(self,key):
        rows=self.store.correction_history(int(key))
        return Table(("ID",self.L("Поле"),self.L("Раньше"),self.L("Теперь"),self.L("Дата")),
                     tuple((r["id"],r["field"],str(r["before"]),str(r["after"]),r["created_at"]) for r in rows),
                     tuple(r["id"] for r in rows),len(rows))

    def undo_correction(self,match_id,correction_id):
        self.store.undo_correction(int(match_id),int(correction_id),self.runtime.cfg["my_nickname"])
        self.runtime.events.put(("storage_changed",))

    def players(self,query="",relation=""):
        entries,_=self.store.player_history()
        players=filter_players(build_players(entries),query=query,relation=relation)
        return Table(tuple(self.L(x) for x in ("Игрок","Матчи","Союзники","Противники","Первая встреча","Последняя встреча")),
                     tuple((p.label,p.matches,p.ally_matches,p.opponent_matches,
                            d.local_datetime(p.first),d.local_datetime(p.last)) for p in players),
                     tuple(p.key for p in players),len(players))

    def player_details(self,key):
        entries,matches=self.store.player_history()
        player=next((p for p in build_players(entries) if p.key==key),None)
        if player is None:
            raise ValueError("Player not found")
        rows=tuple((e.match_id,d.local_datetime(e.date),d.character_display_name(e.character,self.language),
                    self.L(d.RELATIONS.get(e.relation,e.relation)),self.L(d.OUTCOMES.get(e.outcome,e.outcome)),
                    ", ".join(d.perk_display_name(p,self.language) if p else self.L(d.PERK_UNKNOWN if p is None else d.PERK_EMPTY)
                              for p in d.decode_perks(e.perks_json,e.role))) for e in player.encounters)
        channels=self.store.player_twitch(player.nick)
        return {"title":player.label,"channels":channels,"seats":tuple((e.match_id,e.slot,e.nick,getattr(e,"identity","")) for e in player.encounters),"table":Table(
            tuple(self.L(x) for x in ("Матч","Дата","Персонаж","Отношение","Исход","Перки")),rows,
            tuple(e.match_id for e in player.encounters),len(rows))}

    def set_identity(self,match_id,slot,nickname,label):
        self.store.set_player_identity(match_id,slot,nickname,label)
        self.runtime.events.put(("storage_changed",))

    def perks(self,role="survivor",source="self",days=None,query="",builds=False):
        a=build_analysis(self.store.perk_observations(),role=role,source=source,days=days)
        from dbd_tracker.perk_icons import PerkArtwork
        artwork=PerkArtwork(self.runtime.data/"perk-icons",d.canonical_perk,d.perk_icon_name)
        rows=[];decorations=[]
        for usage in {"builds":a.builds,"pairs":a.pairs,"triples":a.triples,True:a.builds}.get(builds,a.perks):
            names=tuple(d.perk_display_name(p,self.language) for p in usage.perks if p)
            if query and not any(d.perk_search_choices((name,),query,role) for name in names):
                continue
            first=next((p for p in usage.perks if p),None)
            if first:decorations.append((len(rows),0,_png(artwork.image(role,first))))
            rows.append((", ".join(names),usage.confirmed,usage.known,
                         _percent(usage.complete_picks,usage.complete_total),
                         _percent(usage.result_sum,usage.known),
                         "" if usage.difference is None else f"{100*usage.difference:+.1f} pp"))
        return Table(tuple(self.L(x) for x in ("Перки","Использований","С известным итогом","Частота","Эффективность","Разница")),
                     tuple(rows),(),len(rows),tuple(decorations))

    def statistics(self,days=None,role="",group="character"):
        matches=self.store.list_matches(role)
        if days:
            floor=datetime.now().timestamp()-days*86400
            matches=[m for m in matches if d.safe_date_order(m.date)>=floor]
        groups=defaultdict(list)
        for m in matches:
            label=(map_label(m.map_id,self.language) if group=="map" else
                   self.L(d.ROLES.get(m.role,m.role)) if group=="role" else
                   d.character_display_name(m.character,self.language))
            groups[(m.role,label)].append(m)
        rows=[]
        for (r,label),ms in sorted(groups.items(),key=lambda x:-len(x[1])):
            known=[m for m in ms if (m.complete if r=="killer" else m.my_outcome in ("escaped","dead","sacrificed"))]
            score=sum((m.dead or 0) if r=="killer" else m.my_outcome=="escaped" for m in known)
            rows.append((label,self.L(d.ROLES.get(r,r)),len(ms),len(known),
                         _percent(score,len(known)*(4 if r=="killer" else 1))))
        return Table(tuple(self.L(x) for x in ("Группа","Роль","Матчи","С известным итогом","Результат")),
                     tuple(rows),(),len(matches))

    def timeline(self,match_id=None):
        store=TimelineStore(self.store.path)
        if match_id is None:
            data=store.live(self.runtime.snapshot().get("timeline_session"))
        else:
            data=store.load(int(match_id))
        events=() if data is None else sorted(data["events"],key=lambda e:e["timestamp_ms"])
        def stamp(ms):
            seconds=(ms or 0)//1000
            return f"{seconds//60:02d}:{seconds%60:02d}"
        return Table(tuple(self.L(x) for x in ("Время","Событие","Игрок","Уверенность","Подробности")),
            tuple((stamp(e["timestamp_ms"]),event_label(e,self.language=="ru") or e["type"],e.get("participant_id") or "",
                   f"{(e.get('confidence') or 0):.2f}",json.dumps(e.get("payload",{}),ensure_ascii=False))
                   for e in events),
            tuple(e["id"] for e in events),len(events))

    def timeline_feedback(self,match_id,event_id,verdict,note):
        store=TimelineStore(self.store.path)
        if match_id is None:
            session=self.runtime.snapshot().get("timeline_session")
        else:
            session=store.session_id_for_match(int(match_id))
        if not session:raise ValueError("Timeline unavailable")
        store.add_feedback(session,0,verdict,note,event_id=event_id)

    def settings(self):
        result=self.runtime.settings()
        result["startup"]=self.startup_enabled()
        result["backup_keep"]=self.store.storage_setting("backup_keep",7)
        result["capture_days"]=self.store.storage_setting("capture_days",7)
        return result

    def startup_enabled(self):
        if sys.platform!="win32":return False
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
                return bool(winreg.QueryValueEx(key,"DBD Tracker")[0])
        except FileNotFoundError:
            return False

    def set_startup(self,enabled):
        if sys.platform!="win32":return
        import winreg
        path=r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,path,0,winreg.KEY_SET_VALUE) as key:
            if enabled:
                args=[sys.executable,"--qt-ui"] if d.FROZEN else [sys.executable,str(d.ROOT/"tracker.py"),"--qt-ui"]
                winreg.SetValueEx(key,"DBD Tracker",0,winreg.REG_SZ,subprocess.list2cmdline(args))
            else:
                try:winreg.DeleteValue(key,"DBD Tracker")
                except FileNotFoundError:pass

    def save_settings(self,changes,startup,backup_keep,capture_days):
        result=self.runtime.apply_config(changes)
        self.store.set_storage_setting("backup_keep",backup_keep)
        self.store.set_storage_setting("capture_days",capture_days)
        if self.startup_enabled()!=startup:self.set_startup(startup)
        return result

    def calibration_frame(self,source=None):
        from PIL import Image
        if source:
            with Image.open(source) as image:
                if image.width*image.height>16000000:raise ValueError("Image too large")
                return _png(image.convert("RGB"))
        self.runtime.scheduler.submit(lambda:setattr(self.runtime.timers,"calibrating",True)).result(8)
        try:
            if self.runtime.stop.wait(3):raise RuntimeError("Runtime stopped")
            target=self.runtime.captures.find_window(require_foreground=True)
            return _png(self.runtime.captures.calibration_image(target))
        finally:
            self.runtime.scheduler.submit(lambda:setattr(self.runtime.timers,"calibrating",False)).result(8)

    def last_calibration_frame(self):
        image=self.runtime.last_calibration_frame()
        if image is None:raise ValueError("No calibration frame. Press Ctrl+Alt+C in the game first.")
        return _png(image)

    def test_calibration_region(self,data,size,key,box):
        from PIL import Image
        from dbd_tracker.calibration import checked_box
        from dbd_tracker.map_overlay import Ocr
        from dbd_tracker.hook_timers import HudProfile,core_box
        from dbd_tracker.timeline_hud import classify_state
        with Image.open(io.BytesIO(data)) as source:
            if source.size!=tuple(size):raise ValueError("Capture dimensions changed")
            image=source.convert("RGB");box=checked_box(box,size);crop=image.crop(box)
            if key=="hud.portraits":
                profile=HudProfile.from_box(box,*size)
                return " | ".join(f"{i}: {state or '?'} ({confidence:.2f})" for i,c in enumerate(profile.centres((0,0,*size)),1) for state,confidence in [classify_state(image.crop(tuple(round(v) for v in core_box(c))))])
            if key in ("map.intro","map.tab"):
                from dbd_tracker.map_overlay import preview_map_ocr
                normalized=tuple(v/size[i%2] for i,v in enumerate(box))
                title,raw=preview_map_ocr(image,normalized,"intro_region" if key=="map.intro" else "tab_region",self.runtime.overlay.settings.game_language,self.runtime.data/"overlays"/"models",self.language)
                return f"{title or '?'} | {raw}"
            if key.startswith("scoreboard.perk."):
                role="killer" if key.split(".")[2]=="5" else "survivor"
                result,candidates=d.PerkReferences().suggest(crop,role)
                return str(result or candidates[:3] or "?")
            if key.startswith("scoreboard.outcome."):return d.detect_outcome(crop)
            read=Ocr(self.runtime.data/"overlays"/"models",self.runtime.overlay.settings.game_language).read
            return " | ".join(f"{word} ({confidence:.2f})" for word,confidence in read(crop)) or "No text"


    def map_options(self):
        return dict(map_choices(self.language))

    def test_map_region(self,data,bounds,source,language):
        """Preview local OCR on a calibration screenshot; never change a match."""
        from PIL import Image
        from dbd_tracker.map_overlay import preview_map_ocr
        with Image.open(io.BytesIO(data)) as image:
            return preview_map_ocr(image.convert("RGB"),bounds,source,language,self.runtime.data/"overlays"/"models",self.language)

    def import_map(self,source,map_id):
        from PIL import Image
        self.runtime.overlay.library.import_image(map_id,source)
        return True

    def full_backup(self,path):
        from dbd_tracker.storage.backup import backup
        return backup(self.store.path,path)

    def verify_storage(self):
        from dbd_tracker.storage.backup import validate_backup
        validate_backup(self.store.path)
        return True

    def stage_restore(self,path):
        from dbd_tracker.storage.backup import stage_restore
        return stage_restore(path,self.store.path)

    def export_archive(self,path,groups):
        from dbd_tracker.data_archive import snapshot,write_archive
        data=snapshot(self.store.path,groups,self.runtime.cfg,self.runtime.data/"overlays")
        write_archive(path,data)
        return tuple(data["groups"])

    def import_archive(self,path):
        from dbd_tracker.data_archive import read_archive,apply_archive
        data=read_archive(path)
        # Apply settings and layout on the core owner, before the next tick.
        def apply():
            counts,updated=apply_archive(self.store.path,data,self.runtime.cfg,
                self.runtime.config_path,self.runtime.data/"overlays")
            self.runtime.cfg.clear()
            self.runtime.cfg.update(updated)
            if "layout" in data["groups"]:
                for controller in (self.runtime.overlay,self.runtime.timers,self.runtime.streamers):
                    controller.settings=type(controller.settings).load(controller.path)
                    controller.finish_match()
            self.runtime.timeline.sync_enabled()
            self.runtime.recognition_reset.set()
            self.runtime.exports.request("csv")
            self.runtime.events.put(("storage_changed",))
            return counts,updated
        return self.runtime.scheduler.submit(apply).result()

    def import_references(self,path):
        refs=d.PerkReferences()
        added,unmapped=refs.import_pack(path)
        self.store.add_references(refs)
        self.runtime.recognition_reset.set()
        return added,unmapped

    def import_artwork(self,path):
        from dbd_tracker.perk_icons import PerkArtwork
        from dbd_tracker.character_artwork import CharacterArtwork
        from dbd_tracker.artwork_import import import_local
        return import_local(PerkArtwork(self.runtime.data/"perk-icons",d.canonical_perk,d.perk_icon_name),
                            CharacterArtwork(self.runtime.data/"character-portraits",d.CHARACTERS,d.canonical_character),path)

    def release_notes(self):
        from dbd_tracker.changelog import load_release_notes,SeenRelease
        notes=load_release_notes(d.ROOT,d.VERSION,self.language)
        SeenRelease(self.runtime.data/"changelog-seen.txt").mark_seen(d.VERSION)
        return tuple((n.version,n.body) for n in notes)

    def check_update(self):
        if d.FROZEN:
            from scripts.windows_update import latest_installer
            return latest_installer(d.VERSION)
        tag=d.latest_release(d.VERSION)
        if tag:
            d.validate_checkout(d.ROOT)
        return tag

    def download_update(self,release):
        if d.FROZEN:
            from scripts.windows_update import download_installer
            return download_installer(release)
        return release

    def notifications(self):
        return self.runtime.scheduler.submit(lambda: tuple(
            (n.id,n.text(self.language),n.date(),n.read) for n in self.runtime.notices.items)).result(8)

    def mark_notifications(self):
        return self.runtime.scheduler.submit(lambda:self.runtime.notices.mark_read()).result(8)
