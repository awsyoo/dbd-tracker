from uuid import uuid4
from dbd_tracker.game_state.models import Session

def new_session(frame,partial):
    return Session(uuid4().hex,frame.captured_at,frame.sequence,frame.window_epoch,partial)

def contains(session,frame):
    return (frame.sequence>=session.start_sequence and frame.window_epoch>=session.window_epoch and
            (session.closed_sequence is None or frame.sequence<session.closed_sequence))
