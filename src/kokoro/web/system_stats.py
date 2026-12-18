"""One low-frequency sample for all local tabs. No subprocesses or remote calls."""

import os
import platform
import time
from collections import deque

import psutil


class SystemStats:
    def __init__(self, cwd):
        self.cwd = str(cwd)
        self.next_sample = 0
        self.samples = deque(maxlen=36)
        self.latest = None
        self.platform = (
            "macOS " + platform.mac_ver()[0] if platform.system() == "Darwin" else platform.system()
        )
        self.boot = psutil.boot_time()

    def sample(self):
        now = time.monotonic()
        if now < self.next_sample:
            return
        self.next_sample = now + 2
        cpu = psutil.cpu_percent(interval=None)
        if self.latest is not None:
            self.samples.append(cpu)
        mem = psutil.virtual_memory()
        try:
            disk = psutil.disk_usage(self.cwd)
            volume = dict(total=disk.total, free=disk.free, percent=disk.percent)
        except OSError:
            volume = None
        self.latest = dict(
            system=self.platform,
            cores=psutil.cpu_count(),
            boot=self.boot,
            time=time.time(),
            cpu=list(self.samples),
            memory=dict(total=mem.total, available=mem.available, percent=mem.percent),
            disk=volume,
            load=[round(v, 2) for v in os.getloadavg()],
        )
