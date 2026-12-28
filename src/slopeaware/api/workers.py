"""The worker processes that analyses share."""

import logging
import os
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from multiprocessing import get_context, parent_process


def end_with_server():
    """Runs first in a worker: makes it exit when the server is gone, whatever ended that.

    A pool tells its workers to stop from a thread of the server, which a signal can end first:
    uvicorn raises SIGTERM again as soon as the application has shut down.
    """

    def watch():
        parent_process().join()
        os._exit(1)

    threading.Thread(target=watch, name="end-with-server", daemon=True).start()


def _ready():
    """Runs in a worker: loads what the analysis stages need there."""
    from ..pipeline import model, surface  # noqa: F401


def load_model():
    """Load the frozen model and its training ranges, which the first estimate would wait for.

    A problem with either is reported by the request that needs it.
    """
    from ..ml import frozen

    try:
        frozen.release()
        frozen.domain()
    except (OSError, ValueError, RuntimeError):
        logging.getLogger(__name__).warning("The model could not be loaded", exc_info=True)


class Workers:
    """A process pool that starts ahead of the first analysis and replaces itself when a worker
    dies, so that only the analysis using it then is affected.

    Workers are always spawned. The server has threads with open connections and locks, and a
    forked copy of it, the default on Linux, can hang on one of them.
    """

    def __init__(self, count):
        self.count = count
        self.lock = threading.Lock()
        self.pool = self._new()

    def _new(self):
        return ProcessPoolExecutor(
            self.count, mp_context=get_context("spawn"), initializer=end_with_server
        )

    def submit(self, fn, *args):
        with self.lock:
            try:
                return self.pool.submit(fn, *args)
            except BrokenProcessPool:
                self.pool.shutdown(wait=False)
                self.pool = self._new()
                return self.pool.submit(fn, *args)

    def warm(self):
        """Start every worker; returns at once."""
        for _ in range(self.count):
            self.submit(_ready)

    def shutdown(self):
        with self.lock:
            self.pool.shutdown(wait=False, cancel_futures=True)
