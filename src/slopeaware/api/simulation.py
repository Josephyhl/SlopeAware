"""Background phys-exp2 route simulations (Phase 10C.6E, experimental) with progress."""

import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import CancelledError, ThreadPoolExecutor

from ..experimental import fallback
from ..experimental import route_simulation as rs
from .jobs import now_iso

KEEP_JOBS = 64
MAX_ACTIVE = 8  # queued or running jobs; more are refused until some finish
FINISHED = ("completed", "failed", "cancelled", "timeout")


class Busy(RuntimeError):
    """Too many simulations are queued."""


class SimJob:
    def __init__(self, id, analysis_id, request, key):
        self.id, self.analysis_id, self.request, self.key = id, analysis_id, request, key
        self.status, self.stage, self.progress, self.message = "queued", "queued", 0.0, None
        self.created = self.updated = now_iso()
        self.result = None
        self.windows = 0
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
            "runtime_s": self.runtime_s,
            "result": self.result,
        }


class SimulationStore:
    """One simulation at a time, in a thread of the server: a window takes milliseconds."""

    def __init__(self, timeout_s=900.0):
        self.timeout_s = timeout_s
        self.runner = ThreadPoolExecutor(1, thread_name_prefix="physics-sim")
        self.jobs, self.by_key = OrderedDict(), {}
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
        self.runner.shutdown(cancel_futures=True)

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
        except Exception as e:  # reported on the job, never as substitute values
            job.touch(status="failed", stage="failed", message=f"{type(e).__name__}: {e}")

    def _simulate(self, job, items, start):
        """(where, output) for (where, payload) pairs, in their order. A job may ask several times;
        each adds to its windows and progress. Checked between windows for its end."""
        before, done = job.windows, []
        job.touch(windows=before + len(items))
        for n, (where, payload) in enumerate(items, 1):
            if job.cancel.is_set():
                raise CancelledError
            if time.perf_counter() - start > self.timeout_s:
                raise TimeoutError
            done.append((where, None if payload is None else rs.run_safe(payload)))
            share = (before + n) / job.windows
            job.touch(progress=max(job.progress, 0.02 + 0.96 * share))
        return done
