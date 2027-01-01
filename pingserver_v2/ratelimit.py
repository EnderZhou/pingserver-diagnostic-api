from collections import OrderedDict
from threading import Lock, BoundedSemaphore
from time import monotonic

class Gate:
    def __init__(self, config):
        self.c = config
        self.entries = OrderedDict()
        self.lock = Lock()
        self.slots = BoundedSemaphore(config.concurrency)

    def charge(self, source, identity):
        with self.lock:
            now = monotonic()
            while self.entries and next(iter(self.entries.values()))[0] <= now - 60:
                self.entries.popitem(last=False)
            key = source, identity
            last, count = self.entries.pop(key, (now, 0))
            count = max(0, count - (now-last)*self.c.rate/60)
            self.entries[key] = now, min(self.c.rate, count+1)
            if len(self.entries) > self.c.capacity:
                self.entries.popitem(last=False)
            return count + 1 <= self.c.rate
