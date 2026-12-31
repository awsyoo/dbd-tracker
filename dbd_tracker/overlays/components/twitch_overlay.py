"""Dynamic label-relative placement. No editable Twitch position."""
from types import SimpleNamespace
from dbd_tracker.game_state import events
from dbd_tracker.overlays.models import Decision, RenderFrame, Lifecycle as L
from dbd_tracker.overlays.visibility import visibility


class TwitchComponent:
    def __init__(self, controller):
        self.controller = controller

    def on_event(self,event):
        if isinstance(event,events.LobbyExited):
            self.controller.finish_match()

    def cancel_preview(self):
        pass

    def presented(self, count, error):
        c = self.controller
        if c.journal.overlay_count != count or c.journal.overlay_error != error:
            c.journal.overlay_count = count
            c.journal.overlay_error = error
            c.notify()

    def plan(self, context):
        c = self.controller
        decision = visibility("streamers", context, enabled=c.settings.enabled)
        if decision.state != L.VISIBLE:
            return decision
        if c.lobby_epoch != context.snapshot.lobby_epoch or not c.badges_visible():
            return Decision(L.WAITING, "no_confirmed_lobby_labels")
        rect = context.game.bbox
        positions = dict(c.positions)
        statuses = {row.nickname: (row.state, row.channel) for row in c.journal.rows}
        meetings = {row.nickname: row.meetings for row in c.journal.rows}
        key = (rect, tuple(sorted((n, p.box) for n, p in positions.items())),
               tuple(sorted(statuses.items())), tuple(sorted(meetings.items())), c.settings.show_offline,
               c.settings.badge_scale)
        # Preserve the old size preference, but ignore all legacy position
        # offsets; labels move with the players, not the screen editor.
        settings = SimpleNamespace(badge_scale=c.settings.badge_scale)
        return Decision(L.VISIBLE, "ready", RenderFrame((rect, positions, statuses, c.settings.show_offline,
                                                         meetings, settings), key, len(positions)))
