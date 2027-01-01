"""One owner-thread presentation scheduler for all native overlays."""
from dataclasses import asdict
import logging
import time

from dbd_tracker.overlays.models import Context, Decision, Lifecycle as L
from dbd_tracker.overlays.renderer import Renderer

LOG = logging.getLogger("dbd_tracker.runtime")


class OverlayManager:
    def __init__(self, root, engine, foreground_game, blocked=lambda: False, *, clock=time.monotonic):
        self.root, self.engine, self.foreground_game = root, engine, foreground_game
        self.blocked, self.clock = blocked, clock
        self.components = {}
        self.renderers = {}
        self.states = {}
        self.suspended = False
        self.closed = False
        self.timer = None
        self.geometry = None
        self.identity = None
        self.stale_match = None
        self.stale_lobby = None
        self.last_match_id = None
        self.last_lobby_epoch = None

    def register(self, name, component, factory):
        if name in self.components:
            raise ValueError("Overlay already registered: " + name)
        self.components[name] = component
        self.renderers[name] = Renderer(self.root, factory, self.clock)
        self.states[name] = Decision(L.WAITING, "startup")

    def start(self):
        if not self.closed and self.timer is None:
            self.timer = self.root.after(25 if self.renderers.get("timers") and self.renderers["timers"].shown else 50, self.tick)

    def toggle_visibility(self):
        self.suspended = not self.suspended
        if self.suspended:
            for component in self.components.values():
                try:component.cancel_preview()
                except Exception:pass
        self.refresh()

    def set_map_hotkeys(self, map_key, all_key):
        self.components["maps"].set_hotkeys(map_key, all_key)
        self.refresh()

    def toggle_map_visibility(self):
        # Do not change the in-game map when a shortcut is pressed in another app.
        if self.closed or self.blocked() or self.foreground_game() is None:
            return
        self.components["maps"].toggle_visibility()
        self.refresh()

    def handle_event(self, event):
        if self.closed:return
        for name, component in self.components.items():
            try:
                callback=getattr(component,"on_event",None)
                if callback is not None:callback(event)
            except Exception as exc:
                renderer=self.renderers[name]
                renderer.fail(exc)
                self.states[name]=Decision(L.ERROR,renderer.error)
                LOG.warning("Overlay event %s: %s", name, type(exc).__name__)

    def refresh(self):
        if self.closed:
            return
        now = self.clock()
        game = None
        try:
            if not self.blocked():
                game = self.foreground_game()
        except Exception as exc:
            LOG.warning("Overlay game geometry unavailable: %s", type(exc).__name__)
        snapshot=self.engine.snapshot()
        if game is not None:
            # The same HWND/PID can move across displays without resetting
            # any state. A different native game process must not inherit
            # overlays for a stale session or lobby.
            identity=(getattr(game,"hwnd",None),getattr(game,"pid",None))
            if self.identity is not None and identity!=self.identity:
                self.stale_match=self.last_match_id if snapshot.match_id==self.last_match_id else None
                self.stale_lobby=self.last_lobby_epoch if snapshot.phase.value=="lobby" and snapshot.lobby_epoch==self.last_lobby_epoch else None
            self.identity=identity
            self.last_match_id=snapshot.match_id
            self.last_lobby_epoch=snapshot.lobby_epoch if snapshot.phase.value=="lobby" else None
            if self.stale_match is not None and snapshot.match_id!=self.stale_match:self.stale_match=None
            if self.stale_lobby is not None and (snapshot.lobby_epoch!=self.stale_lobby or snapshot.phase.value!="lobby"):self.stale_lobby=None
            if self.stale_match is not None or self.stale_lobby is not None:game=None
        self.geometry = game.bbox if game is not None else None
        context = Context(snapshot, game, now, self.suspended)
        for name, component in self.components.items():
            renderer = self.renderers[name]
            try:
                decision = component.plan(context)
                if decision.frame is None:
                    renderer.hide()
                    component.presented(0, False)
                elif renderer.error and now < renderer.retry_at:
                    decision = Decision(L.RECOVERING, renderer.error)
                    component.presented(0, True)
                else:
                    count = renderer.render(decision.frame)
                    partial = getattr(renderer.window, "last_error", False) is True
                    if partial:
                        # Some independent badges may still be visible. Retry
                        # after a bounded backoff instead of spinning.
                        if now >= renderer.retry_at:
                            renderer.retry_at = now + .5
                    component.presented(count, partial)
                    if partial:
                        decision = Decision(L.ERROR, "partial_native_failure")
                self.states[name] = Decision(decision.state, decision.reason)
            except Exception as exc:
                renderer.fail(exc)
                self.states[name] = Decision(L.ERROR, renderer.error)
                LOG.warning("Overlay %s: %s", name, type(exc).__name__)
                try:
                    component.presented(0, True)
                except Exception:
                    pass

    def tick(self):
        self.timer = None
        if self.closed:
            return
        try:
            self.refresh()
        finally:
            self.start()

    def diagnostics(self):
        return {
            name: {**asdict(self.renderers[name].metrics),
                   "state": state.state.value, "reason": state.reason,
                   "error": self.renderers[name].error}
            for name, state in self.states.items()
        }

    def close(self):
        self.closed = True
        if self.timer is not None:
            try:
                self.root.after_cancel(self.timer)
            except Exception:
                pass
            self.timer = None
        for renderer in self.renderers.values():
            renderer.close()
