"""Persistent capture/recognition queue. A successful offer commits PNG and job together."""
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import json
import threading
from uuid import UUID, uuid4
from .database import read, write


def now():
    return datetime.now(timezone.utc).isoformat()


def encode_image(image):
    out = BytesIO()
    image.convert("RGB").save(out, format="PNG", compress_level=3)
    return out.getvalue()


def decode_image(blob):
    from PIL import Image
    if not blob:
        raise ValueError("Original capture is no longer available")
    with Image.open(BytesIO(blob)) as image:
        return image.convert("RGB")


@dataclass(frozen=True)
class Job:
    id: str
    match_uuid: str
    session_id: str | None
    source: str
    captured_at: str
    map_id: str | None
    status: str
    attempts: int
    error: str | None
    verified: bool
    match_id: int | None
    has_image: bool

    @property
    def automatic(self):
        return self.source == "automatic"


SELECT = """SELECT c.id,c.match_uuid,c.session_id,c.source,c.captured_at,c.map_id,j.status,
 j.attempts,j.error,j.association_verified,c.match_id,c.image IS NOT NULL
 FROM recognition_jobs j JOIN match_captures c ON c.id=j.id"""


class RecognitionQueue:
    def __init__(self, path):
        self.path = path
        self.runtime_id = uuid4().hex

    def recover(self):
        with write(self.path) as db:
            db.execute("UPDATE recognition_jobs SET status='pending',updated_at=?,error=NULL WHERE status='processing'", (now(),))

    def enqueue(self, payload, *, automatic, session_id="", map_id="", verified=False, stamp=None, captured_at=None):
        """Raw PNG bytes are persisted in SQLite, not in an orphanable sidecar."""
        if not payload:
            raise ValueError("Empty capture")
        session_id = UUID(session_id).hex if session_id else None
        cid = uuid4().hex
        match_uuid = session_id or uuid4().hex
        with write(self.path) as db:
            if automatic and session_id and db.execute("SELECT 1 FROM match_captures WHERE session_id=? AND source='automatic'", (session_id,)).fetchone():
                return None
            db.execute("""INSERT INTO match_captures(id,match_uuid,session_id,source,captured_at,runtime_id,
                frame_id,frame_sequence,window_epoch,map_id,image,image_sha256) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (cid,match_uuid,session_id,"automatic" if automatic else "manual",captured_at or now(),
                 self.runtime_id,getattr(stamp,"frame_id",None),getattr(stamp,"sequence",None),
                 getattr(stamp,"window_epoch",None),map_id or None,payload,sha256(payload).hexdigest()))
            db.execute("INSERT INTO recognition_jobs(id,status,updated_at,association_verified) VALUES(?,'pending',?,?)",
                       (cid,now(),int(bool(session_id and verified))))
        return cid

    def list(self, limit=200, offset=0):
        with read(self.path) as db:
            return [Job(*r) for r in db.execute(SELECT + " ORDER BY c.captured_at DESC,c.id LIMIT ? OFFSET ?", (limit,offset))]

    def get(self, job_id):
        with read(self.path) as db:
            row=db.execute(SELECT+" WHERE j.id=?",(job_id,)).fetchone()
        return Job(*row) if row else None

    def claim(self, automatic_enabled=True):
        with write(self.path) as db:
            row=db.execute(SELECT+""" WHERE j.status='pending' AND (? OR c.source='manual')
                ORDER BY CASE c.source WHEN 'manual' THEN 0 ELSE 1 END,c.captured_at,c.id LIMIT 1""",(int(automatic_enabled),)).fetchone()
            if row is None:return None
            db.execute("UPDATE recognition_jobs SET status='processing',attempts=attempts+1,updated_at=?,error=NULL WHERE id=?",(now(),row[0]))
            return Job(*db.execute(SELECT+" WHERE j.id=?",(row[0],)).fetchone())

    def image(self, job_id):
        with read(self.path) as db:
            row=db.execute("SELECT image,image_sha256 FROM match_captures WHERE id=?",(job_id,)).fetchone()
        if not row or not row[0] or sha256(row[0]).hexdigest()!=row[1]:
            raise ValueError("Capture is missing or damaged")
        return row[0]

    def record_result(self, job_id, rows_json, layout_verified, preview=None, *, auto_commit=False):
        # Auto-ready jobs stay processing until the repository commits them.
        # Recovery requeues them after a crash; review-only jobs stay in review.
        with write(self.path) as db:
            if db.execute("SELECT status FROM recognition_jobs WHERE id=?",(job_id,)).fetchone()!=("processing",):
                raise ValueError("Recognition job is no longer processing")
            db.execute("""INSERT INTO recognition_results VALUES(?,?,?,?,?) ON CONFLICT(job_id) DO UPDATE SET
                rows_json=excluded.rows_json,layout_verified=excluded.layout_verified,preview=excluded.preview,created_at=excluded.created_at""",
                (job_id,rows_json,int(layout_verified),preview,now()))
            db.execute("UPDATE recognition_jobs SET status=?,updated_at=?,error=NULL WHERE id=?",("processing" if auto_commit else "review",now(),job_id))

    def result(self, job_id):
        with read(self.path) as db:
            return db.execute("SELECT rows_json,layout_verified,preview FROM recognition_results WHERE job_id=?",(job_id,)).fetchone()

    def fail(self, job_id, error):
        with write(self.path) as db:
            db.execute("UPDATE recognition_jobs SET status='error',updated_at=?,error=? WHERE id=? AND status IN ('processing','review')",
                       (now(),str(error)[:500],job_id))

    def retry(self, job_id):
        with write(self.path) as db:
            return bool(db.execute("""UPDATE recognition_jobs SET status='pending',updated_at=?,error=NULL
                WHERE id=? AND status IN ('error','review') AND EXISTS(SELECT 1 FROM match_captures WHERE id=? AND image IS NOT NULL)""",
                (now(),job_id,job_id)).rowcount)

    def discard(self, job_id):
        with write(self.path) as db:
            # Explicit discard only; retain metadata but remove private pixels and OCR.
            changed=db.execute("UPDATE recognition_jobs SET status='discarded',updated_at=?,error=NULL WHERE id=? AND status IN ('pending','error','review')",(now(),job_id)).rowcount
            if changed:
                db.execute("UPDATE match_captures SET image=NULL WHERE id=?",(job_id,))
                db.execute("DELETE FROM recognition_results WHERE job_id=?",(job_id,))
            return bool(changed)

    def attach(self, job_id, match_id):
        """Only explicit user selection may associate an ambiguous capture."""
        with write(self.path) as db:
            row=db.execute("SELECT uuid FROM matches WHERE id=?",(match_id,)).fetchone()
            if not row:raise ValueError("Match not found")
            if db.execute("SELECT status FROM recognition_jobs WHERE id=?",(job_id,)).fetchone()!=("review",):
                raise ValueError("Job is not awaiting review")
            db.execute("UPDATE match_captures SET match_uuid=?,match_id=? WHERE id=?",(row[0],match_id,job_id))
            db.execute("UPDATE recognition_jobs SET association_verified=1 WHERE id=?",(job_id,))

    def fill_map(self, session_id, map_id):
        with write(self.path) as db:
            db.execute("UPDATE match_captures SET map_id=? WHERE session_id=? AND map_id IS NULL",(map_id,session_id))

    def prune(self, days=7, at=None):
        if not isinstance(days,int) or not 0<=days<=365:raise ValueError("Invalid capture retention")
        cutoff=((at or datetime.now(timezone.utc))-timedelta(days=days)).isoformat()
        with write(self.path) as db:
            ids=[r[0] for r in db.execute("SELECT id FROM recognition_jobs WHERE status='saved' AND updated_at<=?",(cutoff,))]
            db.executemany("UPDATE match_captures SET image=NULL WHERE id=?",[(i,) for i in ids])
            db.executemany("UPDATE recognition_results SET preview=NULL WHERE job_id=?",[(i,) for i in ids])
            return len(ids)

    def stats(self):
        with read(self.path) as db:
            counts=dict(db.execute("SELECT status,COUNT(*) FROM recognition_jobs GROUP BY status"))
            for source,count in db.execute("SELECT c.source,COUNT(*) FROM match_captures c JOIN recognition_jobs j ON j.id=c.id WHERE j.status='pending' GROUP BY c.source"):
                counts["pending_"+source]=count
        return counts


class PersistentInbox:
    """Capture-facing adapter; no image backlog in RAM. Repeated auto frames
    are suppressed only inside the same visible result screen/session."""
    def __init__(self, queue, verify_session=lambda snapshot:bool(snapshot.match_id)):
        self.queue=queue
        self.verify_session=verify_session
        self.lock=threading.Lock()
        self.active=None
        self.misses=0
        self.rejected_manual=0
        self.rejected_automatic=0

    def offer(self,snapshot):
        with self.lock:
            self.misses=0
            key=snapshot.match_id or "unbound"
            if self.active==key or self.active=="unbound":
                return False
            try:
                cid=self._persist(snapshot,True)
            except Exception:
                self.rejected_automatic+=1
                raise
            self.active=key
            return bool(cid)

    def offer_manual(self,snapshot):
        with self.lock:
            try:return bool(self._persist(snapshot,False))
            except Exception:
                self.rejected_manual+=1
                raise

    def _persist(self,snapshot,automatic):
        from datetime import timedelta
        import time
        captured_at=(datetime.now().astimezone()-timedelta(seconds=max(0,time.monotonic()-float(snapshot.at)))).isoformat()
        return self.queue.enqueue(encode_image(snapshot.image),automatic=automatic,session_id=snapshot.match_id,
                                  verified=self.verify_session(snapshot),map_id=snapshot.map_id,
                                  stamp=getattr(snapshot.at,"stamp",None),captured_at=captured_at)

    def absent(self):
        with self.lock:
            self.misses+=1
            if self.misses>=2:self.active=None

    def stats(self):
        return {**self.queue.stats(),"rejected_manual":self.rejected_manual,"rejected_automatic":self.rejected_automatic}

    def clear(self,include_manual=True):
        # Shutdown must never clear retained work.
        with self.lock:self.active=None

# These are only considered for the current process. Monotonic/frame IDs
# from a previous run can never be mapped to a new game session.
def bind_live(queue, resolve):
    with read(queue.path) as db:
        records=db.execute("""SELECT c.id,c.frame_id,c.frame_sequence,c.window_epoch,c.captured_at,c.session_id
            FROM match_captures c JOIN recognition_jobs j ON j.id=c.id
            WHERE runtime_id=? AND (c.session_id IS NULL OR c.map_id IS NULL) AND c.frame_id IS NOT NULL
            AND j.status IN ('pending','processing','review')""",(queue.runtime_id,)).fetchall()
    from dbd_tracker.game_state.observations import FrameStamp,FrameTime
    import time
    for cid,frame_id,sequence,epoch,wall,existing_session in records:
        elapsed=(datetime.now(timezone.utc)-datetime.fromisoformat(wall)).total_seconds()
        if not 0<=elapsed<=180:continue
        stamp=FrameStamp(frame_id,epoch,sequence,time.monotonic()-elapsed)
        related=resolve(FrameTime(stamp))
        if not related:continue
        session_id,map_id,verified=related
        if existing_session:
            # A map event may have been persisted before the capture INSERT,
            # or the session may have gained its map during recognition.
            if existing_session==session_id and map_id:
                queue.fill_map(session_id,map_id)
            continue
        with write(queue.path) as db:
            row=db.execute("SELECT source FROM match_captures WHERE id=? AND session_id IS NULL",(cid,)).fetchone()
            status=db.execute("SELECT status FROM recognition_jobs WHERE id=?",(cid,)).fetchone()
            if not row or not status or status[0] not in ("pending","processing","review"):continue
            # A second auto capture may still carry useful evidence. Keep it
            # as a draft rather than force a conflicting automatic association.
            if row[0]=="automatic" and db.execute("SELECT 1 FROM match_captures WHERE session_id=? AND source='automatic'",(session_id,)).fetchone():continue
            db.execute("UPDATE match_captures SET match_uuid=?,session_id=?,map_id=COALESCE(map_id,?) WHERE id=?",
                       (session_id,session_id,map_id or None,cid))
            db.execute("UPDATE recognition_jobs SET association_verified=? WHERE id=?",(int(verified),cid))
