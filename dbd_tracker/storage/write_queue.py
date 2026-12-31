"""FIFO write admission, with reentrancy for migrations and restores."""
from threading import Condition, get_ident


class WriteQueue:
    def __init__(self):
        self.condition=Condition()
        self.owner=None
        self.depth=0
        self.next_ticket=0
        self.serving=0

    def __enter__(self):
        ident=get_ident()
        with self.condition:
            if self.owner==ident:
                self.depth+=1
                return self
            ticket=self.next_ticket
            self.next_ticket+=1
            self.condition.wait_for(lambda:self.owner is None and self.serving==ticket)
            self.owner=ident
            self.depth=1
        return self

    def __exit__(self,*_):
        with self.condition:
            if self.owner!=get_ident():raise RuntimeError("Write queue released by another thread")
            self.depth-=1
            if not self.depth:
                self.owner=None
                self.serving+=1
                self.condition.notify_all()
