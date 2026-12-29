"""Background phys-exp2 route simulations (Phase 10C.6E, experimental) with progress and caching."""

import json
import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import (
    FIRST_COMPLETED,
    CancelledError,
    ProcessPoolExecutor,
    ThreadPoolExecutor,
    wait,
)
from concurrent.futures.process import BrokenProcessPool
from multiprocessing import get_context

from ..experimental import fallback
from ..experimental import route_simulation as rs
from .jobs import now_iso
from .workers import end_with_server

KEEP_JOBS = 64
KEEP_WINDOWS = 20000
MAX_ACTIVE = 8  # queued or running jobs; more are refused until some finish
FINISHED = ("completed", "failed", "cancelled", "timeout")


class Busy(RuntimeError):
    """Too many simulations are queued."""


class WorkerCrashed(RuntimeError):
    """A simulation worker process stopped unexpectedly."""


class SimJob:
    def __init__(self, id, analysis_id, request, key):
        self.id, self.analysis_id, self.request, self.key = id, analysis_id, request, key
        self.status, self.stage, self.progress, self.message = "queued", "queued", 0.0, None
        self.created = self.updated = now_iso()
        self.result = None
        self.windows = self.cached = 0
        self.runtime_s = None
        self.cancel = threading.Event()

    def touch(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self.updated = now_iso()

    def as_dict(self):
        return {
            "id": self.id,
            "analysis_id": self.analysis_id,
            "status": self.status,
            "stage": self.stage,
            "progress": round(self.progress, 3),
            "message": self.message,
            "created_utc": self.created,
            "updated_utc": self.updated,
            "request": self.request,
            "windows": self.windows,
            "cached_windows": self.cached,
            "runtime_s": self.runtime_s,
            "result": self.result,
        }


class SimulationStore:
    """One simulation at a time; its windows run in a spawn process pool, or inline."""

    def __init__(self, workers=4, timeout_s=900.0):
        self.workers, self.timeout_s = workers, timeout_s
        self.runner = ThreadPoolExecutor(1, thread_name_prefix="physics-sim")
        self.pool = None
        self.jobs, self.by_key = OrderedDict(), {}
        self.cache = OrderedDict()
        self.lock = threading.Lock()

    def submit(self, analysis_id, parts, total, basic, request):
        key = rs.request_key(analysis_id, request)
        with self.lock:
            old = self.jobs.get(self.by_key.get(key))
            if old and old.status in ("queued", "running", "completed"):
                return old
            if sum(j.status not in FINISHED for j in self.jobs.values()) >= MAX_ACTIVE:
                raise Busy("Too many simulations are waiting; try again shortly")
            job = SimJob(uuid.uuid4().hex[:16], analysis_id, request, key)
            self.jobs[job.id], self.by_key[key] = job, job.id
            self._evict()
        self.runner.submit(self._run, job, parts, total, basic)
        return job

    def _evict(self):
        """Drop the oldest finished jobs beyond KEEP_JOBS (lock held); unfinished jobs stay."""
        done = [j for j in self.jobs.values() if j.status in FINISHED]
        for job in done[: max(0, len(self.jobs) - KEEP_JOBS)]:
            del self.jobs[job.id]
            if self.by_key.get(job.key) == job.id:  # a newer job may own the key
                del self.by_key[job.key]

    def get(self, id):
        return self.jobs.get(id)

    def cancel(self, id):
        job = self.jobs.get(id)
        if job is None or job.status not in ("queued", "running"):
            return False
        job.cancel.set()
        if job.status == "queued":
            job.touch(status="cancelled", stage="cancelled", message="Cancelled")
        return True

    def shutdown(self):
        for job in list(self.jobs.values()):
            job.cancel.set()
        # in-process runs patch module state while a window runs: let the current one finish
        self.runner.shutdown(wait=self.workers <= 1, cancel_futures=True)
        self._discard_pool(kill=True)

    def _new_pool(self):
        return ProcessPoolExecutor(
            self.workers, mp_context=get_context("spawn"), initializer=end_with_server
        )

    def _executor(self):
        if self.workers > 1 and self.pool is None:
            self.pool = self._new_pool()
        return self.pool

    def _discard_pool(self, kill=False):
        """Forget the pool so the next job starts a fresh one; `kill` stops running windows,
        which `Future.cancel` cannot."""
        pool, self.pool = self.pool, None
        if pool is None:
            return
        processes = list((getattr(pool, "_processes", None) or {}).values()) if kill else []
        pool.shutdown(wait=False, cancel_futures=True)
        for process in processes:
            process.terminate()

    def _run(self, job, parts, total, basic):
        if job.cancel.is_set():
            return
        start = time.perf_counter()
        job.touch(status="running", stage="preparing")
        try:
            work = fallback.run if job.request.get("scope") == "without_estimate" else rs.run
            job.touch(stage="simulating")
            result = work(
                parts, total, basic, job.request, lambda items: self._simulate(job, items, start)
            )
            job.touch(
                status="completed", stage="done", progress=1.0, result=result,
                runtime_s=round(time.perf_counter() - start, 2),
            )  # fmt: skip
        except CancelledError:
            job.touch(status="cancelled", stage="cancelled", message="Cancelled")
        except TimeoutError:
            job.touch(status="timeout", stage="timeout", message="Simulation took too long")
        except WorkerCrashed as e:
            job.touch(status="failed", stage="failed", message=str(e))
        except Exception as e:  # reported on the job, never as substitute values
            job.touch(status="failed", stage="failed", message=f"{type(e).__name__}: {e}")

    def _simulate(self, job, items, start):
        """(where, output) for (where, payload) pairs, in their order, from the cache or the
        workers. A job may ask several times; each adds to its windows and progress."""
        done, todo = {}, []
        for n, (where, payload) in enumerate(items):
            key = rs.task_key(job.analysis_id, where, _cache_spec(job.request, where))
            hit = self.cache.get(key) if payload is not None else None
            if payload is None or hit is not None:
                done[n] = hit
            else:
                todo.append((n, payload, key))
        before = job.windows
        job.touch(
            windows=before + len(items),
            cached=job.cached + sum(o is not None for o in done.values()),
        )

        for n, key, out in self._outputs(job, todo, start):
            if "error" not in out:
                self.cache[key] = out
                while len(self.cache) > KEEP_WINDOWS:
                    self.cache.popitem(last=False)
            done[n] = out
            share = (before + len(done)) / job.windows
            job.touch(progress=max(job.progress, 0.02 + 0.96 * share))
        if job.cancel.is_set():
            raise CancelledError
        return [(where, done[n]) for n, (where, _) in enumerate(items)]

    def _outputs(self, job, todo, start):
        """Yield (n, key, output) as windows finish; stops on cancellation and timeout."""
        pool = self._executor()
        if pool is None:
            # In-process: checked between windows; a window that is running is not interrupted.
            for n, payload, key in todo:
                if job.cancel.is_set():
                    raise CancelledError
                if time.perf_counter() - start > self.timeout_s:
                    raise TimeoutError
                yield n, key, rs.run_safe(payload)
            return
        try:
            pending = {pool.submit(rs.run_safe, p): (n, k) for n, p, k in todo}
            while pending:
                if job.cancel.is_set():
                    for f in pending:
                        f.cancel()
                    raise CancelledError
                if time.perf_counter() - start > self.timeout_s:
                    self._discard_pool(kill=True)  # stuck windows would block later jobs
                    raise TimeoutError
                finished, _ = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
                for f in finished:
                    yield *pending.pop(f), f.result()
        except BrokenProcessPool as e:
            self._discard_pool(kill=True)
            raise WorkerCrashed("A simulation worker stopped unexpectedly; try again") from e


def _cache_spec(request, where):
    v = request["vehicles"][where["vehicle"]] if "vehicle" in where else None
    assumptions = request.get("assumptions")
    return json.dumps([v, request["surface"], request["trials"], assumptions], sort_keys=True)
