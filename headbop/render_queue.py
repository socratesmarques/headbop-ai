"""Single render worker with bounded admission in main and aging priority."""
import threading
import time
from concurrent.futures import Future


class RenderQueue:
    def __init__(self, aging_seconds):
        self.aging_seconds = aging_seconds
        self.condition = threading.Condition()
        self.pending = []
        self.stopping = False
        self.worker = threading.Thread(target=self._run, name="headbop-render", daemon=True)
        self.worker.start()

    def submit(self, fn, *args, premium=False):
        future = Future()
        with self.condition:
            if self.stopping:
                raise RuntimeError("Render queue is stopping")
            self.pending.append((time.monotonic(), premium, future, fn, args))
            self.condition.notify()
        return future

    def _run(self):
        while True:
            with self.condition:
                self.condition.wait_for(lambda: self.pending or self.stopping)
                if not self.pending:
                    return
                now = time.monotonic()
                # Aged jobs precede premium jobs; FIFO breaks ties in each tier.
                index = min(range(len(self.pending)), key=lambda i: (
                    0 if now - self.pending[i][0] >= self.aging_seconds else
                    1 if self.pending[i][1] else 2, self.pending[i][0]))
                _, _, future, fn, args = self.pending.pop(index)
            if future.set_running_or_notify_cancel():
                try:
                    future.set_result(fn(*args))
                except BaseException as exc:
                    future.set_exception(exc)

    def shutdown(self, wait=True):
        with self.condition:
            self.stopping = True
            self.condition.notify_all()
        if wait:
            self.worker.join()
