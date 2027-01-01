"""Match repository. SQL stays out of UI callbacks and recognition workers."""
from __future__ import annotations

import collections
import csv
import copy
import threading
import json
import os
from dataclasses import replace
from datetime import datetime
from pathlib import Path
import numpy as np
from dbd_tracker.storage.database import read as storage_read, write as storage_write
from dbd_tracker.storage import corrections as field_sources
from dbd_tracker.storage.export_queue import enqueue as enqueue_export

class Store:
    def __init__(self, path):
        from dbd_tracker.storage.migrations import migrate
        self.path=Path(path)
        migrate(self.path)
        self._cache_lock=threading.Lock()
        self._tables_cache={}

    def capture_queue(self):
        from dbd_tracker.storage.recognition_queue import RecognitionQueue
        return RecognitionQueue(self.path)

    def storage_setting(self,key,default):
        with storage_read(self.path) as db:
            row=db.execute("SELECT value FROM storage_settings WHERE key=?",(key,)).fetchone()
        return row[0] if row else default

    def set_storage_setting(self,key,value):
        if key not in ("backup_keep","capture_days") or type(value) is not int or not (1 if key=="backup_keep" else 0)<=value<=365:
            raise ValueError("Invalid storage policy")
        with storage_write(self.path) as db:
            db.execute("INSERT INTO storage_settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(key,value))

    def encounter_counts(self,names):
        keys={name:text_key(name) for name in names if text_key(name)}
        if not keys:return {}
        values=list(set(keys.values()))
        marks=",".join("?" for _ in values)
        with storage_read(self.path) as db:
            counts=dict(db.execute(f"""SELECT e.nickname_key,COUNT(DISTINCT e.match_id)
                FROM encounters e JOIN matches m ON m.id=e.match_id
                WHERE e.status='player' AND e.nickname_key IN ({marks})
                GROUP BY e.nickname_key""",values).fetchall())
            ambiguous={r[0] for r in db.execute(f"""SELECT nickname_key FROM encounters
                WHERE status='player' AND nickname_key IN ({marks})
                GROUP BY nickname_key,match_id HAVING COUNT(*)>1
                UNION SELECT nickname_key FROM player_identity_labels WHERE nickname_key IN ({marks})""",values+values)}
        return {name:None if key in ambiguous else counts.get(key,0) for name,key in keys.items()}

    @staticmethod
    def _row_fields(row):
        return {"character":row.character,"nickname":row.nickname if row.status=="player" else "",
                "score":optional_score(row.score),"status":row.status,"outcome":row.outcome,
                **{f"perk:{i}":v for i,v in enumerate(normalize_perks(row.perks,row.role))}}

    @staticmethod
    def _change_row(row,field,value):
        if field.startswith("perk:"):
            values=list(row.perks)
            values[int(field.split(":")[1])]=value
            return replace(row,perks=tuple(values))
        return replace(row,**{field:value})

    def _record_changes(self,db,mid,before,after,old_map,new_map,map_manual=False):
        for old,new in zip(before,after):
            before_fields=self._row_fields(old);after_fields=self._row_fields(new)
            for field,value in after_fields.items():
                field_sources.manual(db,mid,f"slot:{new.slot}:{field}",before_fields[field],value)
        if map_manual:
            field_sources.manual(db,mid,"map_id",old_map,new_map,force=True)

    def _write_rows(self,db,mid,rows,own,result,map_id):
        db.execute("""UPDATE matches SET my_role=?,my_character=?,my_score=?,anonymous_count=?,bot_count=?,skipped_count=?,
                   my_outcome=?,dead_count=?,escape_count=?,left_count=?,outcome_count=?,my_perks=?,my_slot=?,map_id=? WHERE id=?""",
                   (*match_values(rows,own,result),canonical_map_id(map_id) or None,mid))
        db.execute("DELETE FROM encounters WHERE match_id=?",(mid,))
        db.executemany(ENCOUNTER_INSERT,[encounter_values(mid,r,own) for r in rows if r.status!="self"])
        self._prune_player_metadata(db)

    def _upsert(self,db,rows,my_nick,timeline_id,played_at,map_id,match_id,review_base=None,map_manual=False,review_map=""):
        from uuid import UUID,uuid4
        rows,own=normalize_submission(sorted(rows,key=lambda r:r.slot),my_nick)
        result_data=match_result(rows,own)
        # UUID is identity; row content is never a deduplication key.
        identity=UUID(match_id).hex if match_id else uuid4().hex
        fingerprint=session_fingerprint(identity)
        found=db.execute("SELECT id,manually_edited FROM matches WHERE uuid=? OR fingerprint=?",(identity,fingerprint)).fetchone()
        if found is None:
            if db.execute("SELECT 1 FROM deleted_match_uuids WHERE uuid=?",(identity,)).fetchone():
                raise ValueError("Match has been explicitly deleted")
            mid=db.execute("SELECT MAX(value)+1 FROM (SELECT COALESCE(MAX(id),0) AS value FROM matches UNION ALL SELECT COALESCE(MAX(id),0) FROM deleted_matches)").fetchone()[0]
            db.execute("""INSERT INTO matches(id,fingerprint,played_at,my_role,my_character,my_score,anonymous_count,bot_count,skipped_count,my_outcome,
                dead_count,escape_count,left_count,outcome_count,my_perks,my_slot,map_id,uuid) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (mid,fingerprint,played_at or datetime.now().astimezone().isoformat(timespec="seconds"),*match_values(rows,own,result_data),canonical_map_id(map_id) or None,identity))
            db.executemany(ENCOUNTER_INSERT,[encounter_values(mid,r,own) for r in rows if r.status!="self"])
            for row in rows:
                for field,value in self._row_fields(row).items():
                    if value not in (None,"","unknown","skip",-1) or field.startswith("perk:") and value=="":
                        field_sources.set_priority(db,mid,f"slot:{row.slot}:{field}",field_sources.CONFIRMED)
            if canonical_map_id(map_id):field_sources.set_priority(db,mid,"map_id",field_sources.CONFIRMED)
            if review_base is not None:
                base,_=normalize_submission(sorted(review_base,key=lambda r:r.slot),my_nick)
                self._record_changes(db,mid,base,rows,canonical_map_id(review_map),canonical_map_id(map_id),map_manual)
            added=True
        else:
            mid,legacy_edited=found
            old,old_rows=self._load_match(db,mid,my_nick)
            legacy_locked=legacy_edited and not db.execute("SELECT 1 FROM match_corrections WHERE match_id=?",(mid,)).fetchone()
            incoming={r.slot:r for r in rows}
            base={r.slot:r for r in normalize_submission(review_base,my_nick)[0]} if review_base is not None else {}
            merged=[]
            unknown={"character":"","nickname":"","score":-1,"status":"skip","outcome":"unknown"}
            for saved in old_rows:
                r=incoming.get(saved.slot)
                if r is None:merged.append(saved);continue
                previous=self._row_fields(saved);fresh=self._row_fields(r)
                baseline=self._row_fields(base[r.slot]) if r.slot in base else {}
                current=saved
                # Preserve manual identity even if OCR subsequently disagrees.
                # All other fields in that exact seat remain eligible for enrichment.
                for field,value in fresh.items():
                    key=f"slot:{r.slot}:{field}"
                    explicit=field in baseline and baseline[field]!=value
                    if explicit:
                        field_sources.manual(db,mid,key,previous[field],value,force=True)
                    elif legacy_locked or field_sources.protected(db,mid,key):
                        continue
                    elif previous[field]!=(None if field.startswith("perk:") else unknown[field]) and not (
                        field=="status" and value=="self" and old.role=="unknown" and saved.status=="player"
                        and text_key(saved.nickname)==text_key(my_nick)):
                        continue
                    elif value==(None if field.startswith("perk:") else unknown[field]):
                        continue
                    if field=="nickname" and saved.status in ("anonymous","bot") and not explicit:continue
                    if field.startswith("perk:") and value and not explicit and value in current.perks:
                        continue
                    current=self._change_row(current,field,value)
                    if not explicit:field_sources.set_priority(db,mid,key,field_sources.CONFIRMED)
                # Retain actual nickname on the self seat for normalization.
                if current.status=="self":current=replace(current,nickname=my_nick)
                merged.append(current)
            rows,own=normalize_submission(merged,"")
            result_data=match_result(rows,own)
            if old.role==own.role and all(a.outcome==b.outcome for a,b in zip(old_rows,rows)):
                result_data=(result_data[0],old.dead,old.escaped,old.left,old.known)
            chosen=old.map_id
            if map_manual:
                chosen=canonical_map_id(map_id)
                field_sources.manual(db,mid,"map_id",old.map_id,chosen,force=True)
            elif not legacy_locked and not chosen and not field_sources.protected(db,mid,"map_id"):
                chosen=canonical_map_id(map_id)
            if merged!=old_rows or chosen!=old.map_id:
                self._write_rows(db,mid,rows,own,result_data,chosen)
            added=False
        if timeline_id:
            from dbd_tracker.timeline import TimelineStore
            # Timeline tables are initialized on runtime startup; direct API
            # calls may have no timeline enabled at all.
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='timeline_sessions'").fetchone():
                TimelineStore.link(db,timeline_id,mid,rows)
        enqueue_export(db,"csv")
        return mid,added

    def add(self, rows, my_nick, timeline_id=None, *, played_at=None,map_id="",match_id=""):
        with storage_write(self.path) as db:
            from uuid import UUID
            if not match_id and timeline_id:
                try:match_id=UUID(timeline_id).hex
                except ValueError:pass
            return self._upsert(db,rows,my_nick,timeline_id,played_at,map_id,match_id)[1]

    def save_capture(self,job_id,rows,my_nick,*,map_id=None,manual=False,map_manual=False,google=False,learning=(),expected=None):
        """Atomically commit history, result linkage, job completion and export intent."""
        from dbd_tracker.storage.recognition_queue import now
        with storage_write(self.path) as db:
            info=db.execute("""SELECT c.match_uuid,c.session_id,c.captured_at,c.map_id,j.status,j.association_verified,r.rows_json
                FROM match_captures c JOIN recognition_jobs j ON j.id=c.id
                JOIN recognition_results r ON r.job_id=c.id WHERE c.id=?""",(job_id,)).fetchone()
            if not info or (info[4]!="review" and (manual or info[4]!="processing")):
                raise ValueError("Capture is not awaiting commit")
            identity,session,played_at,detected,status,verified,baseline=info
            if expected is not None and expected!=(identity,baseline):
                raise ValueError("Capture changed while review was open; reopen the result")
            if not manual and not verified:raise ValueError("Ambiguous capture requires review")
            base=[Row(**r) for r in json.loads(baseline)] if manual else None
            if not map_manual:map_id=detected or map_id
            mid,added=self._upsert(db,rows,my_nick,session,played_at,map_id,identity,base,map_manual,detected)
            db.execute("UPDATE match_captures SET match_id=? WHERE id=?",(mid,job_id))
            db.execute("UPDATE recognition_jobs SET status='saved',updated_at=?,error=NULL WHERE id=?",(now(),job_id))
            if google:enqueue_export(db,"google")
            for role,label,feature in learning:
                if label and feature is not None:
                    vector=np.asarray(feature,dtype=np.float32)
                    if vector.shape==(PERK_FEATURE_SIZE**2,) and np.isfinite(vector).all():
                        db.execute("INSERT OR IGNORE INTO recognition_references(role,label,feature,created_at) VALUES(?,?,?,?)",(role,label,vector.tobytes(),now()))
            return mid,added

    def add_references(self,references):
        from dbd_tracker.storage.recognition_queue import now
        with storage_write(self.path) as db:
            db.executemany("INSERT OR IGNORE INTO recognition_references(role,label,feature,created_at) VALUES(?,?,?,?)",
                [(role,label,np.asarray(v,dtype=np.float32).tobytes(),now()) for (role,label),vectors in references.items.items() for v in vectors])

    def load_references(self,references):
        with storage_read(self.path) as db:
            records=db.execute("SELECT role,label,feature FROM recognition_references").fetchall()
        for role,label,feature in records:
            references.add(role,label,np.frombuffer(feature,dtype=np.float32))
        return references

    def fill_detected_map(self,fingerprint,map_id):
        map_id=canonical_map_id(map_id)
        if not map_id:return False,False
        with storage_write(self.path) as db:
            db.execute("UPDATE match_captures SET map_id=? WHERE session_id=? AND map_id IS NULL",(map_id,fingerprint.removeprefix("session:")))
            row=db.execute("SELECT id,map_id,manually_edited FROM matches WHERE fingerprint=? OR uuid=?",(fingerprint,fingerprint.removeprefix("session:"))).fetchone()
            if row is None:
                row=db.execute("""SELECT id,map_id,manually_edited FROM matches WHERE id=
                   (SELECT match_id FROM match_capture_aliases WHERE fingerprint=?)""",(fingerprint,)).fetchone()
            if row is None:return False,False
            mid,old,legacy=row
            if old or field_sources.protected(db,mid,"map_id") or (legacy and not db.execute("SELECT 1 FROM match_corrections WHERE match_id=?",(mid,)).fetchone()):
                return True,False
            db.execute("UPDATE matches SET map_id=? WHERE id=?",(map_id,mid))
            field_sources.set_priority(db,mid,"map_id",field_sources.CONFIRMED)
            enqueue_export(db,"csv")
            return True,True

    def list_matches(self, role="", query=""):
        """Return list metadata without calculating the entire statistics report."""
        q=text_key(query)
        with storage_read(self.path) as db:
            matches=[MatchData(*r) for r in db.execute(f"SELECT {MATCH_COLUMNS} FROM matches ORDER BY id DESC")]
            matches.sort(key=lambda m:(safe_date_order(m.date),m.id),reverse=True)
            if role:matches=[m for m in matches if m.role==role]
            if not q:return matches
            terms=collections.defaultdict(list)
            for mid,nick,char in db.execute("SELECT match_id,nickname,character FROM encounters"):
                terms[mid].extend([nick,*history_search_terms(char)])
        return [m for m in matches if any(q in text_key(str(v)) for v in (str(m.id),local_datetime(m.date),*history_search_terms(m.character),map_label(m.map_id,"ru"),map_label(m.map_id,"en"),*terms[m.id]))]

    def link_finished_timelines(self,my_nick):
        from dbd_tracker.timeline import TimelineStore
        with storage_read(self.path) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='timeline_sessions'").fetchone():return
            candidates=db.execute("""SELECT t.id,m.id FROM timeline_sessions t JOIN matches m ON m.uuid=t.id
                 WHERE t.match_id IS NULL AND t.status<>'recording'""").fetchall()
        if candidates:
            with storage_write(self.path) as db:
                for sid,mid in candidates:
                    try:_,rows=self._load_match(db,mid,my_nick)
                    except ValueError:continue
                    TimelineStore.link(db,sid,mid,rows)

    def page_matches(self,role="",query="",page=0,page_size=100):
        """Page at the repository boundary, including alias and nickname searches."""
        q=text_key(query)
        conditions=[]
        args=[]
        if role:
            conditions.append("m.my_role=?")
            args.append(role)
        def contains(value):
            return int(q in text_key(str(value)))
        with storage_read(self.path) as db:
            if q:
                db.create_function("ui_text_has",1,contains,deterministic=True)
                db.create_function("ui_date_has",1,lambda v:contains(local_datetime(v)),deterministic=True)
                db.create_function("ui_char_has",1,lambda v:int(any(contains(x) for x in history_search_terms(v or ""))),deterministic=True)
                db.create_function("ui_map_has",1,lambda v:int(any(contains(map_label(v or "",l)) for l in ("ru","en"))),deterministic=True)
                db.create_function("ui_date_order",1,safe_date_order,deterministic=True)
                conditions.append("""(ui_text_has(m.id) OR ui_date_has(m.played_at)
                    OR ui_char_has(m.my_character) OR ui_map_has(m.map_id)
                    OR EXISTS(SELECT 1 FROM encounters e WHERE e.match_id=m.id
                    AND (ui_text_has(e.nickname) OR ui_char_has(e.character))))""")
            where=" WHERE "+" AND ".join(conditions) if conditions else ""
            order="ui_date_order(played_at)" if q else "julianday(played_at)"
            total=db.execute("SELECT COUNT(*) FROM matches m"+where,args).fetchone()[0]
            rows=db.execute(f"SELECT {MATCH_COLUMNS} FROM matches m"+where+
                f" ORDER BY {order} DESC,id DESC LIMIT ? OFFSET ?",(*args,page_size,page*page_size)).fetchall()
        return total,[MatchData(*r) for r in rows]

    def match_page(self,mid,page_size=100):
        with storage_read(self.path) as db:
            row=db.execute("SELECT julianday(played_at) FROM matches WHERE id=?",(mid,)).fetchone()
            if row is None:return 0
            return db.execute("SELECT COUNT(*) FROM matches WHERE julianday(played_at)>? OR (julianday(played_at)=? AND id>?)",(row[0],row[0],mid)).fetchone()[0]//page_size

    def matchup_history(self):
        """Consistent snapshot of survivor matches and opposing killer seats, without nicknames."""
        with storage_read(self.path) as db:
            matches=[MatchData(*r) for r in db.execute(f"SELECT {MATCH_COLUMNS} FROM matches WHERE my_role='survivor' ORDER BY id DESC")]
            seats=[]
            for mid,character in db.execute("""SELECT e.match_id,e.character FROM encounters e
                JOIN matches m ON m.id=e.match_id WHERE m.my_role='survivor' AND e.role='killer'"""):
                base=canonical_character(character)
                seats.append((mid,base if CHARACTERS.get(base,{}).get("role")=="killer" else ""))
        return matches,seats

    def player_history(self):
        """One consistent read snapshot containing only named encounters."""
        with storage_read(self.path) as db:
            entries=[Encounter(*r) for r in db.execute("""SELECT m.played_at,e.nickname,e.character,e.role,e.relation,m.my_role,m.my_character,e.score,m.id,e.outcome,e.status,e.slot,e.perks,COALESCE(i.label,'')
                FROM encounters e JOIN matches m ON m.id=e.match_id
                LEFT JOIN player_identity_labels i ON i.match_id=e.match_id AND i.slot=e.slot AND i.nickname_key=e.nickname_key
                WHERE e.status='player' AND trim(e.nickname)<>'' ORDER BY m.id DESC,e.slot""")]
            matches={m.id:m for m in (MatchData(*r) for r in db.execute(f"SELECT {MATCH_COLUMNS} FROM matches"))}
        return entries,matches

    def set_player_identity(self, match_id, slot, nickname, label):
        """Assign an explicit local label to one encounter; no account ID guessing."""
        label=" ".join(label.split())[:80]
        key=text_key(nickname)
        with storage_write(self.path) as db:
            if not db.execute("SELECT 1 FROM encounters WHERE match_id=? AND slot=? AND nickname_key=? AND status='player'",(match_id,slot,key)).fetchone():
                raise ValueError("Встреча больше не существует.")
            if label:
                others=db.execute("SELECT label FROM player_identity_labels WHERE match_id=? AND nickname_key=? AND slot<>?",(match_id,key,slot))
                if any(text_key(x[0])==text_key(label) for x in others):
                    raise ValueError("Два участника одного матча не могут быть одним игроком.")
                db.execute("INSERT OR REPLACE INTO player_identity_labels VALUES(?,?,?,?)",(match_id,slot,key,label))
            else:
                db.execute("DELETE FROM player_identity_labels WHERE match_id=? AND slot=?",(match_id,slot))

    def remember_twitch(self, values):
        """Keep only positive nickname candidates for actually recorded players."""
        from dbd_tracker.twitch_api import LOGIN,candidates
        with storage_write(self.path) as db:
            for name,(login,checked) in values.items():
                if not LOGIN.fullmatch(login) or login not in candidates(name):continue
                key=text_key(name)
                db.execute("""INSERT INTO player_twitch_candidates(nickname_key,login,checked_at)
                    SELECT ?,?,? WHERE EXISTS(SELECT 1 FROM encounters WHERE nickname_key=? AND status='player')
                    ON CONFLICT(nickname_key,login) DO UPDATE SET checked_at=MAX(checked_at,excluded.checked_at)""",
                    (key,login,checked,key))

    def player_twitch(self, nickname):
        with storage_read(self.path) as db:
            return db.execute("SELECT login,checked_at FROM player_twitch_candidates WHERE nickname_key=? ORDER BY checked_at DESC,login",(text_key(nickname),)).fetchall()

    @staticmethod
    def _prune_player_metadata(db):
        db.execute("""DELETE FROM player_identity_labels WHERE NOT EXISTS(
            SELECT 1 FROM encounters e WHERE e.match_id=player_identity_labels.match_id
            AND e.slot=player_identity_labels.slot AND e.nickname_key=player_identity_labels.nickname_key
            AND e.status='player')""")
        db.execute("""DELETE FROM player_twitch_candidates WHERE NOT EXISTS(
            SELECT 1 FROM encounters e WHERE e.nickname_key=player_twitch_candidates.nickname_key AND e.status='player')""")

    def perk_observations(self):
        """Read all participant builds in a single snapshot, including anonymous seats."""
        from dbd_tracker.perk_analysis import Observation
        with storage_read(self.path) as db:
            matches=[MatchData(*r) for r in db.execute(f"SELECT {MATCH_COLUMNS} FROM matches")]
            history=collections.defaultdict(list)
            for r in db.execute("""SELECT m.played_at,e.nickname,e.character,e.role,e.relation,m.my_role,m.my_character,e.score,m.id,e.outcome,e.status,e.slot,e.perks
                FROM encounters e JOIN matches m ON m.id=e.match_id ORDER BY m.id,e.slot"""):
                e=Encounter(*r);history[e.match_id].append(e)
        result=[]
        for m in matches:
            killer_result=(m.dead or 0)/4 if m.complete else None
            def outcome(role,value):
                if role=="survivor":
                    return 1.0 if value=="escaped" else 0.0 if value in ("dead","sacrificed") else None
                return killer_result if role=="killer" else None
            def outcome_label(role,value):
                return ("partial" if m.known and not m.complete else "unknown") if role=="killer" else value
            result.append(Observation(m.id,m.date,m.role,"self",decode_perks(m.my_perks_json,m.role),
                                      outcome(m.role,m.my_outcome),canonical_character(m.character),m.score,outcome_label(m.role,m.my_outcome)))
            for e in fill_legacy_participants(m,history[m.id]):
                result.append(Observation(m.id,e.date,e.role,e.relation,decode_perks(e.perks_json,e.role),
                                          outcome(e.role,e.outcome),canonical_character(e.character),e.score,outcome_label(e.role,e.outcome)))
        return result

    @staticmethod
    def _load_match(db, match_id, my_nick):
        item=db.execute(f"SELECT {MATCH_COLUMNS},my_slot FROM matches WHERE id=?",(match_id,)).fetchone()
        if item is None:raise ValueError("Матч не найден.")
        m=MatchData(*item[:-1]); own_slot=item[-1]
        entries=[Encounter(*r) for r in db.execute("""SELECT m.played_at,e.nickname,e.character,e.role,e.relation,m.my_role,m.my_character,e.score,m.id,e.outcome,e.status,e.slot,e.perks
             FROM encounters e JOIN matches m ON m.id=e.match_id WHERE m.id=? ORDER BY e.slot""",(match_id,))]
        occupied={e.slot:e for e in entries}
        if any(slot not in range(1,6) or e.role!=("killer" if slot==5 else "survivor") for slot,e in occupied.items()):
            raise ValueError("Не удалось безопасно открыть старые строки матча.")
        if m.role in ("survivor","killer"):
            choices=[i for i in (range(1,5) if m.role=="survivor" else (5,)) if i not in occupied]
            if not choices:raise ValueError("Не удалось безопасно открыть старые строки матча.")
            if own_slot not in choices:own_slot=choices[0]
        else:own_slot=0
        legacy=fill_legacy_participants(m,entries)
        implied=next((e.outcome for e in legacy if e.slot==0 and e.role=="survivor"),"unknown")
        rows=[]
        for slot in range(1,6):
            role="killer" if slot==5 else "survivor"
            if slot==own_slot:
                rows.append(Row(slot,m.character,my_nick,role,m.score,"self",1.,False,outcome=m.my_outcome,perks=normalize_perks(decode_perks(m.my_perks_json,role),role)))
            elif slot in occupied:
                e=occupied[slot]
                status=e.status if e.status in ("player","anonymous","skip","bot") else "skip"
                rows.append(Row(slot,e.character,e.nick if e.named else "",role,e.score,status,1.,False,outcome=e.outcome,perks=normalize_perks(decode_perks(e.perks_json,role),role)))
            else:
                rows.append(Row(slot,"","",role,-1,"skip",0.,False,outcome=implied if role=="survivor" else "unknown"))
        return m,rows

    def load_match(self, match_id, my_nick):
        with storage_read(self.path) as db:
            return self._load_match(db, match_id, my_nick)

    def edit_match(self, match_id, rows, my_nick, *, map_id=None, baseline=None):
        if sorted(r.slot for r in rows)!=[1,2,3,4,5] or any(r.role!=("killer" if r.slot==5 else "survivor") for r in rows):
            raise ValueError("Ожидается пять участников матча.")
        if sum(r.status=="self" for r in rows)>1:raise ValueError("Выбери только одну собственную строку.")
        rows,own=normalize_submission(sorted(rows,key=lambda r:r.slot),"")
        with storage_write(self.path) as db:
            old,old_rows=self._load_match(db,match_id,my_nick)
            if baseline is not None:
                # A review may be open while OCR adds knowledge. Only fields
                # explicitly changed relative to the displayed snapshot count.
                original={r.slot:r for r in normalize_submission(baseline,"")[0]}
                if set(original)!={1,2,3,4,5}:raise ValueError("Invalid history snapshot")
                submitted={r.slot:r for r in rows}
                merged=[]
                for saved in old_rows:
                    before=self._row_fields(original[saved.slot])
                    after=self._row_fields(submitted[saved.slot])
                    current=saved
                    for field,value in after.items():
                        if before[field]!=value:
                            current=self._change_row(current,field,value)
                    if current.status=="self":current=replace(current,nickname=my_nick)
                    merged.append(current)
                rows,own=normalize_submission(merged,"")
            result=match_result(rows,own)
            if old.role==own.role and all(a.outcome==b.outcome for a,b in zip(old_rows,rows)):
                result=(result[0],old.dead,old.escaped,old.left,old.known)
            chosen=old.map_id if map_id is None else canonical_map_id(map_id)
            self._record_changes(db,match_id,old_rows,rows,old.map_id,chosen,map_id is not None)
            self._write_rows(db,match_id,rows,own,result,chosen)
            enqueue_export(db,"csv")

    def correction_history(self,match_id):
        with storage_read(self.path) as db:return field_sources.journal(db,match_id)

    def undo_correction(self,match_id,correction_id,my_nick):
        from dbd_tracker.storage.recognition_queue import now
        with storage_write(self.path) as db:
            item=db.execute("SELECT field,before_json,previous_priority FROM match_corrections WHERE id=? AND match_id=? AND undone_at IS NULL",(correction_id,match_id)).fetchone()
            if not item:raise ValueError("Correction does not exist")
            field,before,previous=item
            if db.execute("SELECT 1 FROM match_corrections WHERE match_id=? AND field=? AND id>? AND undone_at IS NULL",(match_id,field,correction_id)).fetchone():
                raise ValueError("Undo newer changes to this field first")
            value=json.loads(before)
            if field=="map_id":
                db.execute("UPDATE matches SET map_id=? WHERE id=?",(value or None,match_id))
            else:
                _,slot,attribute=field.split(":",2)
                old,rows=self._load_match(db,match_id,my_nick)
                rows=[self._change_row(r,attribute,value) if r.slot==int(slot) else r for r in rows]
                rows,own=normalize_submission(rows,"")
                result=match_result(rows,own)
                if attribute!="outcome" and old.role==own.role:
                    result=(result[0],old.dead,old.escaped,old.left,old.known)
                self._write_rows(db,match_id,rows,own,result,old.map_id)
            db.execute("UPDATE match_corrections SET undone_at=? WHERE id=?",(now(),correction_id))
            field_sources.set_priority(db,match_id,field,previous)
            enqueue_export(db,"csv")

    def delete_match(self, match_id):
        with storage_write(self.path) as db:
            db.execute("PRAGMA foreign_keys=ON")
            played=db.execute("SELECT played_at,uuid FROM matches WHERE id=?",(match_id,)).fetchone()
            if played is None:raise ValueError("Матч не найден.")
            # Only minimal identity evidence is retained: never reuse IDs or
            # mistake an explicitly deleted row for an unknown remote record.
            db.execute("INSERT INTO deleted_matches(id,played_at) VALUES(?,?)",(match_id,played[0]))
            db.execute("INSERT OR IGNORE INTO deleted_match_uuids VALUES(?)",(played[1],))
            db.execute("UPDATE recognition_jobs SET status='discarded' WHERE id IN (SELECT id FROM match_captures WHERE match_uuid=?)",(played[1],))
            db.execute("DELETE FROM recognition_results WHERE job_id IN (SELECT id FROM match_captures WHERE match_uuid=?)",(played[1],))
            db.execute("UPDATE match_captures SET image=NULL WHERE match_uuid=?",(played[1],))
            db.execute("DELETE FROM match_capture_aliases WHERE match_id=?",(match_id,))
            db.execute("DELETE FROM encounters WHERE match_id=?",(match_id,))
            self._prune_player_metadata(db)
            db.execute("DELETE FROM matches WHERE id=?",(match_id,))
            enqueue_export(db,"csv")

    def deleted_match_dates(self):
        with storage_read(self.path) as db:
            return {str(i):local_datetime(date) for i,date in db.execute("SELECT id,played_at FROM deleted_matches")}

    def tables(self, language="en"):
        with storage_read(self.path) as db:
            revision=db.execute("SELECT revision FROM history_revision WHERE id=1").fetchone()[0]
            with self._cache_lock:
                cached=self._tables_cache.get(language)
                if cached and cached[0]==revision:return copy.deepcopy(cached[1])
            history=[Encounter(*r) for r in db.execute("""SELECT m.played_at,e.nickname,e.character,e.role,e.relation,m.my_role,m.my_character,e.score,m.id,e.outcome,e.status,e.slot,e.perks
             FROM encounters e JOIN matches m ON m.id=e.match_id ORDER BY m.id DESC,e.slot""")]
            matches=[MatchData(*r) for r in db.execute("""SELECT id,played_at,my_role,my_character,my_score,my_outcome,dead_count,escape_count,left_count,outcome_count,my_perks,map_id FROM matches ORDER BY id DESC""")]
        groups={}
        by_match=collections.defaultdict(list)
        for e in history:
            by_match[e.match_id].append(e)
            if not e.named:continue
            key=text_key(e.nick)
            g=groups.setdefault(key,[e.nick,set(),set(),e.date,e.date])
            g[1].add(e.match_id)
            if e.relation in ("ally","opponent"):g[2].add(e.relation)
            if safe_date_order(e.date)<safe_date_order(g[3]):g[3]=e.date
            if safe_date_order(e.date)>safe_date_order(g[4]):g[4]=e.date
        players=[[g[0],len(g[1]),", ".join(RELATIONS[x] for x in ("ally","opponent") if x in g[2]) or "Не определено",local_datetime(g[3]),local_datetime(g[4])] for g in groups.values()]
        players.sort(key=lambda p:(-p[1],p[0].casefold()))
        match_rows=[];encounter_rows=[];perk_observations=[]
        for m in matches:
            entries=fill_legacy_participants(m,by_match[m.id])
            named=sum(e.named for e in entries)
            outcome=OUTCOMES.get(m.my_outcome,"Не определён") if m.role=="survivor" else (f"{m.dead}K" if m.role=="killer" and m.complete else "Частичный итог" if m.known else "Не определён")
            nickname_coverage=f"{named}/4" if m.role in ("survivor","killer") and len(entries)==4 else ""
            own_perks=decode_perks(m.my_perks_json,m.role)
            killer_result=(m.dead/4 if m.complete else None)
            own_result=(1 if m.my_outcome=="escaped" else 0 if m.my_outcome in ("dead","sacrificed") else None) if m.role=="survivor" else killer_result
            perk_observations.append((m.role,"self",own_perks,m.date,own_result))
            match_rows.append([m.id,local_datetime(m.date),ROLES.get(m.role,"Не определена"),character_display_name(m.character,language),m.score if m.score>=0 else "",outcome,m.dead if m.known else "",m.escaped if m.known else "",f"{m.known}/4" if m.known else "",nickname_coverage,*perk_display(own_perks)])
            for e in entries:
                perks=decode_perks(e.perks_json,e.role)
                result=(1 if e.outcome=="escaped" else 0 if e.outcome in ("dead","sacrificed") else None) if e.role=="survivor" else killer_result
                perk_observations.append((e.role,e.relation,perks,e.date,result))
                encounter_rows.append([local_datetime(e.date),e.display_nick,character_display_name(e.character,language),ROLES.get(e.role,"Не определена"),RELATIONS.get(e.relation,"Не определено"),ROLES.get(e.my_role,"Не определена"),character_display_name(e.my_character,language),e.score if e.score>=0 else "",e.match_id,OUTCOMES.get(e.outcome,"Не определён") if e.role=="survivor" else "",*perk_display(perks)])
        match_header=["Матч","Дата","Моя роль","Мой персонаж","Мои очки","Мой итог","Погибло","Сбежало","Исходы выживших","Ники других игроков","Мой перк 1","Мой перк 2","Мой перк 3","Мой перк 4","Перки прочитаны"]
        role_tables={name:[match_header.copy()]+[row for row in match_rows if row[2]==ROLES[role]] for name,role in ROLE_MATCH_TABS.items()}
        tables = {
            "Моя статистика":build_dashboard(matches,language=language),
            "Игроки":[["Ник","Матчей","Отношение","Первая встреча","Последняя встреча"]]+players,
            "Встречи":[["Дата","Ник","Персонаж","Роль игрока","Отношение","Моя роль","Мой персонаж","Очки","Матч","Исход игрока","Перк 1","Перк 2","Перк 3","Перк 4","Перки прочитаны"]]+encounter_rows,
            "Матчи":[match_header]+match_rows,
            **role_tables,
            "Мои перки":perk_stats(perk_observations,True),
            "Перки":perk_stats(perk_observations,False),
            "Билды":build_stats(perk_observations)
        }

        # Translate only output cells, after aggregating canonical identities.
        if language == "ru":
            columns = {"Встречи":range(10,14), "Матчи":range(10,14),
                       **{name:range(10,14) for name in ROLE_MATCH_TABS},
                       "Мои перки":(2,), "Перки":(2,), "Билды":range(2,6)}
            # Role-specific match tabs share row objects with the master tab.
            # Localizing a name twice is idempotent.
            for name, indexes in columns.items():
                for row in tables[name][1:]:
                    for i in indexes:
                        row[i] = perk_display_name(row[i], language)
        with self._cache_lock:self._tables_cache[language]=(revision,copy.deepcopy(tables))
        return tables

    def export(self, directory, language="en"):
        directory=Path(directory)
        directory.mkdir(parents=True,exist_ok=True)
        for name,rows in self.tables(language).items():
            p=directory/(name+".csv")
            tmp=p.with_suffix(".tmp")
            with tmp.open("w",encoding="utf-8-sig",newline="") as f:
                def csv_value(v,r,c):
                    if isinstance(v,(int,float)) and ((name=="Моя статистика" and dashboard_percentage(r,c)) or (name in ("Мои перки","Перки") and r>0 and c in (7,8,9,11)) or (name=="Билды" and r>0 and c in (8,10))):
                        v=f"{v:.1%}"
                    elif isinstance(v,float): v=round(v,2)
                    # Never execute an arbitrary nickname as a spreadsheet formula.
                    return "'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v
                csv.writer(f,delimiter=";").writerows([[csv_value(v,r,c) for c,v in enumerate(row)] for r,row in enumerate(rows)])
            os.replace(tmp,p)


# These established domain/presentation adapters remain in tracker during the
# 0.15 migration. Import after the class declaration to permit either import
# order; tracker registers the repository at the corresponding boundary.
from dbd_tracker.tracker import (
    CHARACTERS, ENCOUNTER_INSERT, Encounter, MATCH_COLUMNS, MatchData,
    OUTCOMES, PERK_FEATURE_SIZE, RELATIONS, ROLES, ROLE_MATCH_TABS, Row,
    build_dashboard, build_stats, canonical_character, canonical_map_id,
    character_display_name, dashboard_percentage, decode_perks,
    encounter_values, fill_legacy_participants, history_search_terms,
    local_datetime, map_label, match_result, match_values, normalize_perks,
    normalize_submission, optional_score, perk_display, perk_display_name,
    perk_stats, safe_date_order, session_fingerprint, text_key,
)
