"""Ordered fan-out on the owning thread; subscriber errors never break the FSM."""
from collections import deque
import logging

class EventBus:
    def __init__(self):
        self._listeners=[]
        self.errors=deque(maxlen=32)
    def subscribe(self, callback):
        self._listeners.append(callback)
        def remove():
            if callback in self._listeners:self._listeners.remove(callback)
        return remove
    def publish(self, event):
        for callback in tuple(self._listeners):
            try:callback(event)
            except Exception as exc:
                self.errors.append(type(exc).__name__)
                logging.getLogger(__name__).exception("Game state subscriber failed")
