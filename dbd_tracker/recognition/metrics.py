"""Bounded aggregate counters only. No snapshots, OCR text or player names."""
from collections import Counter
import threading


class Counters:
    def __init__(self):
        self._values = Counter()
        self._lock = threading.Lock()

    def add(self, name, amount=1):
        with self._lock:
            self._values[name] += amount

    def snapshot(self):
        with self._lock:
            return dict(self._values)

def latency_summary(values):
    """Percentiles from measured elapsed milliseconds, with no fabricated data."""
    import math
    values=sorted(values)
    if not values:return {"count":0,"p50":None,"p95":None,"max":None}
    def percentile(q):return round(values[max(0,math.ceil(len(values)*q)-1)],3)
    return {"count":len(values),"p50":percentile(.5),"p95":percentile(.95),"max":round(values[-1],3)}


class Evaluation:
    def __init__(self):
        self.count=0;self.exact=0;self.accepted=0;self.correct=0
        self.tp=0;self.fp=0;self.fn=0;self.binary=False

    @staticmethod
    def normalize(value):
        return None if value in ("unknown",None) else value

    def observe(self,expected,actual):
        expected=self.normalize(expected);actual=self.normalize(actual)
        self.count+=1
        self.exact+=expected==actual
        if actual is not None:
            self.accepted+=1;self.correct+=expected==actual
        if isinstance(expected,bool):
            self.binary=True
            self.tp+=expected is True and actual is True
            self.fp+=expected is False and actual is True
            self.fn+=expected is True and actual is not True

    def report(self):
        def ratio(a,b):return a/b if b else None
        report={"count":self.count,"accepted":self.accepted,"accuracy":ratio(self.exact,self.count),
                "coverage":ratio(self.accepted,self.count),"accepted_precision":ratio(self.correct,self.accepted)}
        if self.binary:report.update(positive_precision=ratio(self.tp,self.tp+self.fp),positive_recall=ratio(self.tp,self.tp+self.fn))
        return report
