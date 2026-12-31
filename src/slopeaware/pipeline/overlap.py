"""Waiting for several data services at once, without outliving a cancelled analysis."""

import threading
from concurrent.futures import ThreadPoolExecutor, wait

# Requests handed to the client at once. The client has the last word: it spaces them and sends one
# at a time to every service that is not allowed more.
OVERLAP = 4
POLL_S = 0.1


class Cancelled(Exception):
    """The analysis was cancelled or ran out of time."""


class Tasks:
    """Threads for one analysis. Leaving the block never waits for a request in progress:
    such a thread ends by itself at its next `ctx.check()`."""

    def __init__(self, ctx, threads=5):
        self.ctx = ctx
        self.pool = ThreadPoolExecutor(threads, thread_name_prefix="analysis-io")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.pool.shutdown(wait=False, cancel_futures=True)

    def start(self, fn, *args):
        return self.pool.submit(fn, *args)

    def result(self, future):
        """The task's result or error, or Cancelled as soon as the analysis is."""
        while not wait([future], timeout=POLL_S).done:
            self.ctx.check()
        return future.result()


def overlapping(fn, items, at_once=OVERLAP):
    """`fn` of every item, in order. The first item that fails stops the ones not yet started."""
    items = list(items)
    if len(items) < 2:
        return [fn(x) for x in items]
    failed = threading.Event()

    def step(item):
        if failed.is_set():
            return None  # never seen: an earlier item raises first
        try:
            return fn(item)
        except BaseException:
            failed.set()
            raise

    pool = ThreadPoolExecutor(min(at_once, len(items)), thread_name_prefix="analysis-io")
    try:
        return list(pool.map(step, items))
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def requests(fn, items):
    """`overlapping` for requests to one service: the first runs alone.

    A service that is down is then asked for one item and not for several. The pause between
    requests is mostly longer than an answer takes, so this costs little.
    """
    items = list(items)
    return [fn(x) for x in items[:1]] + overlapping(fn, items[1:])
