"""Map presentation: an explicit manual override never changes the match map."""
from dbd_tracker.overlay_window import output_rect
from dbd_tracker.game_state import events
from dbd_tracker.overlays.models import Decision, RenderFrame, Lifecycle as L
from dbd_tracker.overlays.visibility import visibility


class MapComponent:
    def __init__(self, controller):
        self.controller = controller
        self.match_id = None

    def on_event(self, event):
        if isinstance(event,(events.MatchStarted,events.MatchEnded)):
            self.controller.finish_match()

    def cancel_preview(self):
        self.controller.preview_until = 0.

    def presented(self, count, error):
        pass

    def plan(self, context):
        c = self.controller
        cfg = c.settings
        session = context.snapshot.session
        if self.match_id is not None and self.match_id != context.snapshot.match_id:
            c.manual = None
        self.match_id = context.snapshot.match_id
        actual = session.map_id if session and session.ended_at is None else ""
        if actual and (not c.last_verified_map or c.last_verified_map[0] != actual):
            c.last_verified_map = (actual, context.now)
        if not actual:
            c.last_verified_map = None
            c.automatic_map = None
        elif not c.automatic_map or c.automatic_map[0] != actual:
            c.automatic_map = (actual, context.now)
        map_id = c.manual or (actual if cfg.automatic else cfg.selected if session and session.ended_at is None else None)
        if c.state.current != map_id:
            c.state.current = map_id
            c.notify()
        preview = context.now < c.preview_until
        decision = visibility("maps", context, enabled=cfg.enabled, preview=preview)
        if decision.state not in (L.VISIBLE, L.PREVIEW):
            return decision
        if preview:
            rect = (0, 0, c.root.winfo_screenwidth(), c.root.winfo_screenheight())
            map_id = cfg.selected
        else:
            rect = output_rect(context.game.bbox, cfg.monitor)
        if not map_id:
            return Decision(L.WAITING, "map_not_confirmed")
        if not c.library.available(map_id):
            return Decision(L.WAITING, "map_image_missing")
        path = c.library.image_path(map_id)
        key = (map_id, path.stat().st_mtime_ns, rect, cfg.size, cfg.opacity, cfg.x, cfg.y)
        return Decision(decision.state, decision.reason, RenderFrame((path, rect, cfg), key, preview=preview))
