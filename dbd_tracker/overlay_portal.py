"""Coalescing, thread-safe presentation boundary. No UI toolkit imports."""
from copy import deepcopy
from threading import Lock


class OverlayPortal:
    def __init__(self):
        self._lock = Lock()
        self._pending = {}
        self._ack = {}
        self._epochs = {}
        self._serial = 0

    def window(self, name):
        with self._lock:
            epoch = self._epochs.get(name, 0) + 1
            self._epochs[name] = epoch
            self._ack[name] = (epoch, 0, False)
        return PortalWindow(self, name, epoch)

    def publish(self, name, epoch, action, args=()):
        with self._lock:
            if self._epochs.get(name) != epoch:
                return
            self._serial += 1
            self._pending[name] = (epoch, self._serial, action, args)

    def take(self):
        with self._lock:
            pending, self._pending = self._pending, {}
            return pending

    def ack(self, name, epoch, count, error):
        with self._lock:
            if self._epochs.get(name) == epoch:
                self._ack[name] = (epoch, count, bool(error))

    def status(self, name, epoch):
        with self._lock:
            value = self._ack.get(name)
            return (value[1], value[2]) if value and value[0] == epoch else (0, False)

    def current(self, name, epoch):
        with self._lock:
            return self._epochs.get(name) == epoch


class PortalWindow:
    def __init__(self, portal, name, epoch):
        self.portal, self.name, self.epoch = portal, name, epoch
        self._map_key = None
        self._map_pixels = None

    @property
    def presented_count(self):
        return self.portal.status(self.name, self.epoch)[0]

    @property
    def last_error(self):
        return self.portal.status(self.name, self.epoch)[1]

    def show(self, *args):
        # Settings and player positions are mutable on the core owner.
        if self.name=="maps":
            # The core's presentation adapter prepares immutable decoded pixels.
            # No disk reads or Pillow decoding in the Qt event loop.
            from PIL import Image
            path,rect,cfg,*hint=args
            key=(path,path.stat().st_mtime_ns)
            if key!=self._map_key:
                with Image.open(path) as source:
                    image=source.convert("RGBA")
                    self._map_pixels=(key,image.width,image.height,image.tobytes())
                self._map_key=key
            args=(self._map_pixels,rect,cfg,*hint)
        self.portal.publish(self.name, self.epoch, "show", deepcopy(args))
        return self.presented_count

    def hide(self):
        self.portal.publish(self.name, self.epoch, "hide")

    def destroy(self):
        self.portal.publish(self.name, self.epoch, "destroy")
