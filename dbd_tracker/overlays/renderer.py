"""Own, reuse and independently recover native overlay windows."""
from dataclasses import dataclass
import time


@dataclass
class RenderMetrics:
    renders: int = 0
    errors: int = 0
    recoveries: int = 0
    render_ms: float = 0.
    active: int = 0
    last_render: float = 0.
    fps: float = 0.


class Renderer:
    def __init__(self, root, factory, clock=time.monotonic):
        self.root, self.factory, self.clock = root, factory, clock
        self.window = None
        self.key = None
        self.shown = False
        self.metrics = RenderMetrics()
        self.error = ""
        self.retry_at = 0.
        self.partial_error = False

    def render(self, frame):
        if self.shown and self.key == frame.key:
            if not (getattr(self.window, "last_error", False) is True and self.clock() >= self.retry_at):
                # A deferred native presenter reports only acknowledged windows.
                count=getattr(self.window, "presented_count", None)
                if type(count) is int:self.metrics.active=count
                return self.metrics.active
        started = self.clock()
        if self.window is None:
            self.window = self.factory(self.root)
        actual = self.window.show(*frame.arguments)
        finished = self.clock()
        m = self.metrics
        if self.shown and m.renders and finished > m.last_render:
            rate = 1. / (finished - m.last_render)
            m.fps = rate if not m.fps else .25 * rate + .75 * m.fps
        m.renders += 1
        m.render_ms = (finished - started) * 1000
        m.last_render = finished
        m.active = actual if type(actual) is int else frame.count
        self.shown = True
        self.key = frame.key
        partial=getattr(self.window, "last_error", False) is True
        if partial:m.errors+=1
        elif self.partial_error or self.error:m.recoveries+=1
        self.partial_error=partial
        self.error = ""
        return m.active

    def hide(self):
        if self.window is not None and self.shown:
            self.window.hide()
        self.shown = False
        self.key = None
        self.metrics.active = 0
        self.metrics.fps = 0.

    def fail(self, exc):
        self.metrics.errors += 1
        self.error = str(exc)[:180] or type(exc).__name__
        self.retry_at = self.clock() + 1.
        self.close()

    def close(self):
        window, self.window = self.window, None
        self.key = None
        self.shown = False
        self.metrics.active = 0
        self.metrics.fps = 0.
        if window is not None:
            try:
                window.hide()
            except Exception:
                pass
            try:
                window.destroy()
            except Exception:
                pass
