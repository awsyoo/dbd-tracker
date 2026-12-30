import math
from dbd_tracker.game_state.observations import Kind
def validate(observation,now):
    o=observation; f=o.frame
    if not f.frame_id or f.sequence<=0 or f.window_epoch<=0:return "missing frame identity"
    if not all(math.isfinite(v) for v in (f.captured_at,o.processed_at,o.confidence,now)):return "invalid timestamp/confidence"
    if not 0<=o.confidence<=1 or o.confidence<.70:return "low confidence"
    if f.captured_at>o.processed_at+.05 or o.processed_at>now+.05:return "invalid clock order"
    limit=20 if o.kind in (Kind.MAP,Kind.SCOREBOARD) else 8
    if not -.05<=now-f.captured_at<=limit:return "expired observation"
    return None
