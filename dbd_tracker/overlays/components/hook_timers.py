"""Render confirmed per-slot countdowns, without inference from pixels."""
from dbd_tracker.hook_timers import suggested_profile, TimerFace, timer_face, FADE_SECONDS
from dbd_tracker.game_state import events
from dbd_tracker.hook_stage import HookFace
from dbd_tracker.overlays.models import Decision, RenderFrame, Lifecycle as L
from dbd_tracker.overlays.visibility import visibility


class TimerComponent:
    def __init__(self, controller):
        self.controller = controller

    def on_event(self,event):
        if isinstance(event,(events.MatchStarted,events.MatchEnded)):
            self.controller.finish_match()
        elif isinstance(event,events.PortraitsConfirmed):
            self.controller.apply_portraits(event)

    def cancel_preview(self):
        self.controller.preview_until = 0.

    def presented(self, count, error):
        pass

    def plan(self, context):
        c = self.controller
        cfg = c.settings
        now = context.now
        preview = bool(c.preview_slot and c.preview_until > 0 and now < c.preview_until + FADE_SECONDS)
        decision = visibility("timers", context, enabled=cfg.enabled, preview=preview)
        if decision.state not in (L.VISIBLE, L.PREVIEW):
            return decision
        if c.calibrating and not preview:
            return Decision(L.HIDDEN, "calibration")
        profiles = c._profiles(now)
        if preview:
            index, role = c.preview_slot
            profile = profiles.get(role) or cfg.profiles.get(role) or suggested_profile()
            rect = (0, 0, c.root.winfo_screenwidth(), c.root.winfo_screenheight())
            elapsed = 8 - (c.preview_until - now)
            values = [(None, None, None)] * 4
            if c.preview_hook and elapsed < 8:
                values[index] = (None, None, HookFace(1, 36 - min(elapsed, 4), elapsed >= 4,
                                                     elapsed < 4, (36 - min(elapsed, 4)) / 70))
            elif not c.preview_hook:
                values[index] = (timer_face(8 - elapsed + 40) if elapsed < 8 else TimerFace(40., max(0., 1+(8-elapsed)/FADE_SECONDS)),
                                 timer_face(8 - elapsed), None)
        else:
            if c.match_id != context.snapshot.match_id:
                return Decision(L.WAITING, "no_match_timer_data")
            profile = profiles.get(c.active)
            if profile is None or c.active not in c.slots:
                return Decision(L.WAITING, "hud_not_calibrated")
            rect = context.game.bbox
            values = [(*slot.visual_values(now, cfg),
                       (slot.hook_clock.face(now, max(1.5, 2*c.capture_interval())) or HookFace(0, None))
                       if cfg.hook_stage and slot.stable == "hooked" else None)
                      for slot in c.slots[c.active]]
        count = sum(value is not None for row in values for value in row)
        if not count:
            return Decision(L.WAITING, "no_active_timer")
        centres = profile.centres(rect)
        frame = RenderFrame((centres, values, cfg.scale, cfg.opacity, rect),
                            (now, rect, profile), count, preview)
        return Decision(decision.state, decision.reason, frame)
