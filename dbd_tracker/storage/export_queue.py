"""Durable, coalescing derived-export jobs. A newer revision cannot be lost."""
from .database import read, write
from .recognition_queue import now


def enqueue(db,kind):
    db.execute("""INSERT INTO export_jobs(kind,status,updated_at) VALUES(?,'pending',?)
       ON CONFLICT(kind) DO UPDATE SET revision=revision+1,status=CASE WHEN status='processing' THEN 'processing' ELSE 'pending' END,
       updated_at=excluded.updated_at,error=NULL""",(kind,now()))


class ExportQueue:
    def __init__(self,path):self.path=path
    def recover(self):
        with write(self.path) as db:
            db.execute("UPDATE export_jobs SET status='pending' WHERE status='processing'")
    def request(self,kind):
        with write(self.path) as db:enqueue(db,kind)
    def claim(self,kind):
        with write(self.path) as db:
            row=db.execute("SELECT revision FROM export_jobs WHERE kind=? AND status='pending'",(kind,)).fetchone()
            if not row:return None
            db.execute("UPDATE export_jobs SET status='processing',attempts=attempts+1,updated_at=? WHERE kind=?",(now(),kind))
            return row[0]
    def finish(self,kind,revision,error=None):
        with write(self.path) as db:
            db.execute("""UPDATE export_jobs SET status=CASE WHEN revision<>? THEN 'pending' ELSE ? END,
                error=?,updated_at=? WHERE kind=? AND status='processing'""",
                (revision,"error" if error else "saved",str(error)[:500] if error else None,now(),kind))
    def status(self):
        with read(self.path) as db:return dict(db.execute("SELECT kind,status FROM export_jobs"))
