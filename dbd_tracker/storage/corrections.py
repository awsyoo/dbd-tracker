"""Per-field source priority and an auditable, reversible manual change journal."""
import json
from .recognition_queue import now

MANUAL = 100
CONFIRMED = 80
PRELIMINARY = 50
OBSERVATION = 20


def priority(db, mid, field):
    row=db.execute("SELECT priority FROM match_field_sources WHERE match_id=? AND field=?",(mid,field)).fetchone()
    return row[0] if row else 0


def set_priority(db,mid,field,value):
    if value:
        db.execute("""INSERT INTO match_field_sources VALUES(?,?,?) ON CONFLICT(match_id,field)
            DO UPDATE SET priority=excluded.priority""",(mid,field,value))
    else:
        db.execute("DELETE FROM match_field_sources WHERE match_id=? AND field=?",(mid,field))


def manual(db,mid,field,before,after,force=False):
    if before==after and not force:return
    old=priority(db,mid,field)
    db.execute("INSERT INTO match_corrections(match_id,field,before_json,after_json,previous_priority,created_at) VALUES(?,?,?,?,?,?)",
               (mid,field,json.dumps(before,ensure_ascii=False),json.dumps(after,ensure_ascii=False),old,now()))
    set_priority(db,mid,field,MANUAL)


def protected(db,mid,field):
    return priority(db,mid,field)>=MANUAL


def journal(db,mid):
    return [dict(id=r[0],field=r[1],before=json.loads(r[2]),after=json.loads(r[3]),created_at=r[4],undone_at=r[5])
            for r in db.execute("SELECT id,field,before_json,after_json,created_at,undone_at FROM match_corrections WHERE match_id=? ORDER BY id DESC",(mid,))]
