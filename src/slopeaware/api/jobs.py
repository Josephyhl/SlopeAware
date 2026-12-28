"""Background analysis jobs with progress, cancellation, timeouts and results on disk."""

import hashlib
import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from ..files import prune, write_atomic
from ..pipeline import Cancelled, Context
from ..pipeline.segmented import analyze_route

FINISHED = ("completed", "partial", "failed", "cancelled", "timeout")


def now_iso():
    return datetime.now(UTC).isoformat(timespec="seconds")


class Job:
    def __init__(self, id, request, route, key):
        self.id, self.request, self.route, self.key = id, request, route, key
        self.status, self.stage, self.progress, self.message = "queued", None, 0.0, None
        self.created = self.updated = now_iso()
        self.started = None
        self.result = None
        self.model_inputs = (
            None  # kept in memory only; estimates need the analysis re-run after a restart
        )
        self.saved = self.released = False
        self.cancel = threading.Event()

    def status_dict(self):
        return {
            "id": self.id,
            "status": self.status,
            "stage": self.stage,
            "progress": round(self.progress, 3),
            "message": self.message,
            "created_utc": self.created,
            "updated_utc": self.updated,
        }

    def full(self):
        return self.status_dict() | {
            "request": self.request,
            "route": self.route,
            "result": self.result,
        }


class JobStore:
    def __init__(self, settings, client, pool=None):
        self.settings, self.client, self.pool = settings, client, pool
        self.dir = Path(settings.data_dir) / "analyses"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.jobs, self.by_key = {}, {}
        self.lock = threading.Lock()
        self.executor = ThreadPoolExecutor(settings.max_jobs, thread_name_prefix="analysis")
        self._prune_files()

    @staticmethod
    def key(request):
        """Same route, departure hour and events within the weather cache age: same job."""
        body = json.dumps(
            {
                k: request.get(k)
                for k in ("route_id", "departure_utc", "custom_events", "mode", "last_mile_km")
            },
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(body.encode()).hexdigest()[:24]

    def submit(self, request, route):
        key = self.key(request)
        with self.lock:
            old = self.jobs.get(self.by_key.get(key))
            fresh = old and time.time() - old.started_at < self.settings.weather_max_age_s
            if fresh and old.status in ("queued", "running", "completed", "partial"):
                return old, True
            job = Job(uuid.uuid4().hex[:16], request, route, key)
            job.started_at = time.time()
            self.jobs[job.id] = job
            self.by_key[key] = job.id
            self._prune()
        self.executor.submit(self._run, job)
        return job, False

    def get(self, id):
        job = self.jobs.get(id)
        if job is not None:
            full = job.full()
            if full["result"] is not None or not job.released:
                return full
        path = self.dir / f"{id}.json"
        if path.exists():
            return json.loads(path.read_text())
        return None

    def cancel(self, id):
        job = self.jobs.get(id)
        if job is None or job.status not in ("queued", "running"):
            return False
        job.cancel.set()
        return True

    def _update(self, job, **values):
        for k, v in values.items():
            setattr(job, k, v)
        job.updated = now_iso()

    def _run(self, job):
        # Long routes run in sections; the timeout scales with the distance analysed.
        km = job.route.get("geodesic_m", 0) / 1000
        mode = job.request.get("mode", "full")
        if mode == "last_mile":
            km = job.request.get("last_mile_km", 5)
        timeout = self.settings.job_timeout_s * max(1.0, km / 50)
        deadline = time.monotonic() + timeout
        if job.cancel.is_set():
            self._update(job, status="cancelled", message="Cancelled before it started")
            return self._save(job)
        self._update(job, status="running", stage="road_network")
        ctx = Context(
            client=self.client,
            dem_cache=self.settings.dem_cache,
            workers=self.settings.workers,
            weather_max_age_s=self.settings.weather_max_age_s,
            pool=self.pool,
            on_progress=lambda stage, f: self._update(job, stage=stage, progress=f),
            cancelled=lambda: job.cancel.is_set() or time.monotonic() > deadline,
        )
        events = None
        if job.request["custom_events"]:
            events = pd.DataFrame(job.request["custom_events"])
            events["time_utc"] = pd.to_datetime(events.time_utc, utc=True)
            events["source"] = "assumed"
            events = events.sort_values("time_utc").reset_index(drop=True)
        lat = [c[1] for c in job.route["coordinates"]]
        lon = [c[0] for c in job.route["coordinates"]]
        try:
            result = analyze_route(
                ctx,
                lat,
                lon,
                job.request["departure_utc"],
                job.route["duration_s"],
                events,
                mode=mode,
                last_km=job.request.get("last_mile_km", 5),
            )
        except Cancelled:
            timed_out = not job.cancel.is_set()
            self._update(
                job,
                status="timeout" if timed_out else "cancelled",
                message=f"Stopped after {timeout:.0f} s" if timed_out else "Cancelled",
            )
        except Exception as error:  # an unexpected failure must not kill the worker
            self._update(job, status="failed", message=f"{type(error).__name__}: {error}")
        else:
            failed = result["terrain"] is None
            job.model_inputs = result.pop("model_inputs", None)
            self._update(
                job,
                result=result,
                progress=1.0,
                stage="done",
                status="failed" if failed else ("partial" if result["errors"] else "completed"),
                message="; ".join(f"{k}: {v}" for k, v in result["errors"].items()) or None,
            )
        self._save(job)

    def _save(self, job):
        path = self.dir / f"{job.id}.json"
        write_atomic(path, json.dumps(job.full(), default=str, separators=(",", ":")))
        job.saved = True
        with self.lock:
            self._prune()
            idle = all(j.status in FINISHED for j in self.jobs.values())
        self._prune_files()
        if idle:
            self._prune_caches()

    def _prune_caches(self):
        """Keep the download caches within their limits. Only while no analysis runs, so that a
        file cannot disappear between being found and being read."""
        s = self.settings
        for folder, limit, kinds in (
            (s.cache_dir, s.cache_max_mb, (".json",)),
            (s.dem_cache, s.dem_cache_max_mb, (".tif", ".json")),
        ):
            if limit > 0:
                prune(folder, limit * 1e6, kinds)

    def _prune(self):
        """Bound memory (lock held): old finished jobs leave memory but stay readable on disk,
        and only the newest finished analyses keep their result and model inputs. Older results
        are read from disk."""
        s = self.settings
        done = [j for j in self.jobs.values() if j.status in FINISHED]  # oldest first
        for job in done[: max(0, len(self.jobs) - s.keep_jobs)]:
            del self.jobs[job.id]
            if self.by_key.get(job.key) == job.id:
                del self.by_key[job.key]
        held = [j for j in self.jobs.values() if j.status in FINISHED and j.model_inputs]
        for job in held[: max(0, len(held) - s.keep_inputs)]:
            job.model_inputs = None
        kept = [j for j in self.jobs.values() if j.saved and j.result]
        for job in kept[: max(0, len(kept) - s.keep_inputs)]:
            job.released = True
            job.result = None

    def _prune_files(self):
        """Delete stored results beyond the newest `keep_results` or older than the age limit."""
        cutoff = time.time() - self.settings.keep_results_days * 86400
        files = []
        for path in self.dir.glob("*.json"):
            try:
                files.append((path.stat().st_mtime, path))
            except FileNotFoundError:
                continue
        files.sort(reverse=True)
        for i, (mtime, path) in enumerate(files):
            if i >= self.settings.keep_results or mtime < cutoff:
                path.unlink(missing_ok=True)
