"""Tracker process-tree sampling for developer diagnostics (never the game)."""
import os
import time


class ResourceSampler:
    """Bounded state, CPU as percent of one logical core.

    Child CPU is a sampled lower bound when a child exits between observations.
    Working sets may include shared pages; their sum is not private allocation.
    """
    def __init__(self, clock=time.perf_counter):
        import psutil
        self.psutil = psutil
        self.root = psutil.Process(os.getpid())
        self.clock = clock
        self.started = clock()
        self.previous = {}
        self.cpu_seconds = 0.
        self.peak_rss_bytes = 0
        self.peak_children = 0
        self.samples = 0

    def sample(self):
        p = self.psutil
        try:
            children = self.root.children(recursive=True)
        except p.Error:
            children = []
        current = {}
        rss = 0
        for process in [self.root, *children]:
            try:
                with process.oneshot():
                    key = (process.pid, process.create_time())
                    times = process.cpu_times()
                    total = times.user + times.system
                    rss += process.memory_info().rss
                if key in self.previous:
                    self.cpu_seconds += max(0., total - self.previous[key])
                elif self.samples and process.pid != self.root.pid:
                    # A newly observed child may have consumed CPU since it started.
                    self.cpu_seconds += total
                current[key] = total
            except p.Error:
                continue
        self.previous = current
        self.samples += 1
        self.peak_rss_bytes = max(self.peak_rss_bytes, rss)
        self.peak_children = max(self.peak_children, len(children))
        elapsed = self.clock() - self.started
        return {
            "tree_rss_bytes": rss,
            "peak_tree_rss_bytes": self.peak_rss_bytes,
            "child_processes": len(children),
            "peak_child_processes": self.peak_children,
            "sampled_cpu_seconds": round(self.cpu_seconds, 3),
            "mean_cpu_one_core_percent": round(100 * self.cpu_seconds / elapsed, 2) if elapsed > 0 else None,
            "resource_samples": self.samples,
        }
