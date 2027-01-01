"""Bounded, opt-in display of existing capture/worker measurements."""
from collections import defaultdict,deque
from functools import wraps
import os
import threading
import time

MODULES=("phase","maps","timers","streamers","timeline","scoreboard","scoreboard_watch","map_watch","phase_visual","streamers_visual")

_cv_lock=threading.Lock()
_cv_configured=False

def configure_opencv():
    """Keep OpenCV lazy and cap its global native worker pool once."""
    global _cv_configured
    with _cv_lock:
        import cv2
        if not _cv_configured:
            cv2.setNumThreads(1)
            _cv_configured=True
        return cv2


class PerformanceMonitor:
    def __init__(self,clock=time.monotonic):
        self.clock=clock;self.lock=threading.Lock()
        self.captures=defaultdict(lambda:deque(maxlen=512))
        self.scans=defaultdict(lambda:deque(maxlen=256))
        self.counts=defaultdict(int)
    def capture(self,module,native,elapsed_ms):
        with self.lock:
            self.captures[module].append((self.clock(),bool(native),elapsed_ms))
            self.counts[module]+=1
    def count(self,module):
        with self.lock:return self.counts.get(module,0)
    def scan(self,module,elapsed_ms):
        with self.lock:self.scans[module].append((self.clock(),elapsed_ms))
    def snapshot(self,seconds=10):
        now=self.clock()
        with self.lock:
            captures={m:list(self.captures.get(m,())) for m in MODULES}
            scans={m:list(self.scans.get(m,())) for m in MODULES}
        result={}
        for m in MODULES:
            recent=[x for x in captures[m] if now-seconds<=x[0]<=now]
            durations=sorted(x[1] for x in scans[m] if now-seconds<=x[0]<=now)
            result[m]={"capture_fps":len(recent)/seconds,"native_fps":sum(x[1] for x in recent)/seconds,
                       "shared":sum(not x[1] for x in recent),"requests":len(recent),
                       "capture_ms":sum(x[2] for x in recent)/len(recent) if recent else None,
                       "scans":len(durations),"scan_ms":sum(durations)/len(durations) if durations else None,
                       "p95_ms":durations[(95*len(durations)+99)//100-1] if durations else None}
        return result

def measured_scan(module,broker_attr="capture_broker"):
    """Measure only workers that actually received a frame, not cancelled jobs."""
    def decorate(fn):
        @wraps(fn)
        def wrapper(self,*args,**kw):
            monitor=getattr(getattr(self,broker_attr,None),"monitor",None)
            if not isinstance(monitor,PerformanceMonitor):return fn(self,*args,**kw)
            count=monitor.count(module);start=time.perf_counter()
            try:return fn(self,*args,**kw)
            finally:
                if monitor.count(module)>count:monitor.scan(module,(time.perf_counter()-start)*1000)
        return wrapper
    return decorate

def memory_bytes():
    try:
        if os.name=="nt":
            import ctypes
            from ctypes import wintypes
            class Counters(ctypes.Structure):
                _fields_=[("cb",wintypes.DWORD),("PageFaultCount",wintypes.DWORD)]+[(n,ctypes.c_size_t) for n in ("PeakWorkingSetSize","WorkingSetSize","QuotaPeakPagedPoolUsage","QuotaPagedPoolUsage","QuotaPeakNonPagedPoolUsage","QuotaNonPagedPoolUsage","PagefileUsage","PeakPagefileUsage")]
            kernel=ctypes.windll.kernel32;kernel.GetCurrentProcess.restype=wintypes.HANDLE
            fn=ctypes.windll.psapi.GetProcessMemoryInfo
            fn.argtypes=[wintypes.HANDLE,ctypes.POINTER(Counters),wintypes.DWORD];fn.restype=wintypes.BOOL
            data=Counters();data.cb=ctypes.sizeof(data)
            return data.WorkingSetSize if fn(kernel.GetCurrentProcess(),ctypes.byref(data),data.cb) else None
        with open("/proc/self/statm",encoding="ascii") as f:return int(f.read().split()[1])*os.sysconf("SC_PAGE_SIZE")
    except (OSError,ValueError,IndexError,AttributeError):return None

class ProcessSampler:
    def __init__(self,clock=time.monotonic,cpu=time.process_time,cores=None):
        self.clock=clock;self.cpu=cpu;self.cores=cores or os.cpu_count() or 1;self.last=None
    def sample(self):
        now=self.clock();cpu=self.cpu();last=self.last;self.last=(now,cpu)
        cores=(cpu-last[1])/(now-last[0]) if last and now>last[0] else None
        return {"cpu_percent":100*cores/self.cores if cores is not None else None,
                "cpu_cores":cores,"rss_bytes":memory_bytes(),"logical_cpus":self.cores,"python_threads":threading.active_count()}
