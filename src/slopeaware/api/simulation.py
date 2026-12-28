"""Background phys-exp2 route simulations (Phase 10C.6E, experimental) with progress and caching."""

import json
import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
from multiprocessing import get_context

from ..experimental import route_simulation as rs
from .jobs import now_iso

KEEP_JOBS = 64
KEEP_WINDOWS = 20000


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
            job = SimJob(uuid.uuid4().hex[:16], analysis_id, request, key)
            self.jobs[job.id], self.by_key[key] = job, job.id
            while len(self.jobs) > KEEP_JOBS:
                self.by_key.pop(self.jobs.popitem(last=False)[1].key, None)
        self.runner.submit(self._run, job, parts, total, basic)
        return job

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
        if self.pool:
            self.pool.shutdown(wait=False, cancel_futures=True)

    def _executor(self):
        if self.workers > 1 and self.pool is None:
            self.pool = ProcessPoolExecutor(self.workers, mp_context=get_context("spawn"))
        return self.pool

    def _run(self, job, parts, total, basic):
        if job.cancel.is_set():
            return
        start = time.perf_counter()
        job.touch(status="running", stage="preparing")
        try:
            items = rs.tasks(parts, total, job.request)
            done, todo = [], []
            for where, payload in items:
                key = rs.task_key(job.analysis_id, where, _cache_spec(job.request, where))
                hit = self.cache.get(key) if payload is not None else None
                if payload is None or hit is not None:
                    done.append((where, hit))
                else:
                    todo.append((where, payload, key))
            job.touch(
                windows=len(items), cached=sum(o is not None for _, o in done), stage="simulating"
            )
            self._simulate(job, todo, done, len(items), start)
            if job.cancel.is_set():
                job.touch(status="cancelled", stage="cancelled", message="Cancelled")
                return
            job.touch(stage="summarizing", progress=0.99)
            result = rs.combine(done, job.request, total, basic)
            job.touch(
                status="completed", stage="done", progress=1.0, result=result,
                runtime_s=round(time.perf_counter() - start, 2),
            )  # fmt: skip
        except TimeoutError:
            job.touch(status="timeout", stage="timeout", message="Simulation took too long")
        except Exception as e:  # reported on the job, never as substitute values
            job.touch(status="failed", stage="failed", message=f"{type(e).__name__}: {e}")

    def _simulate(self, job, todo, done, total, start):
        def record(where, payload_key, out):
            if "error" not in out:
                self.cache[payload_key] = out
                while len(self.cache) > KEEP_WINDOWS:
                    self.cache.popitem(last=False)
            done.append((where, out))
            job.touch(progress=0.02 + 0.96 * len(done) / max(1, total))

        pool = self._executor()
        if pool is None:
            for where, payload, key in todo:
                if job.cancel.is_set():
                    return
                record(where, key, rs.run_safe(payload))
            return
        pending = {pool.submit(rs.run_safe, p): (w, k) for w, p, k in todo}
        while pending:
            if job.cancel.is_set() or time.perf_counter() - start > self.timeout_s:
                for f in pending:
                    f.cancel()
                if not job.cancel.is_set():
                    raise TimeoutError
                return
            finished, _ = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
            for f in finished:
                where, key = pending.pop(f)
                record(where, key, f.result())


def _cache_spec(request, where):
    v = request["vehicles"][where["vehicle"]] if "vehicle" in where else None
    return json.dumps([v, request["surface"], request["trials"]], sort_keys=True)
