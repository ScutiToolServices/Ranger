"""In-memory crawl jobs, owned by the token that made them.

`JobManager` keeps a fixed-size run queue (2 running, 20 waiting), runs crawl calls against a
swappable `Ranger`, expires jobs after one hour, supports cancellation, and cancels everything
on shutdown. All state changes happen under one lock; crawl execution is delegated to the
supplied `Ranger` so the manager stays testable.
"""

from __future__ import annotations

import asyncio
import secrets
import time
from dataclasses import dataclass, field
from typing import Any

from scuti_ranger.chain import AllFailed, PageMissing, Refused, Ranger

MAX_RUNNING = 2
MAX_WAITING = 20
TTL_SECONDS = 3600.0
DEFAULT_LIMIT = 20
MAX_LIMIT = 500
MAX_CRAWL_TIMEOUT = 300.0


class QueueFull(Exception):
    """The crawl queue is full (2 running and 20 waiting)."""


class JobNotFound(Exception):
    """No such job, or a job owned by another token."""


@dataclass
class Job:
    id: str
    owner: str                      # SHA-256 of the token that made the job
    url: str
    limit: int
    timeout: float = 300.0          # crawl time limit in seconds (0 < timeout <= 300)
    status: str = "queued"          # queued, running, done, failed, cancelled
    engine: str = ""
    complete: bool = False
    pages: list[dict] = field(default_factory=list)
    error: str = ""
    tried: list[dict] = field(default_factory=list)
    task: asyncio.Task | None = None
    created: float = field(default_factory=time.time)

    def to_reply(self) -> dict:
        return {"id": self.id, "status": self.status, "engine": self.engine, "complete": self.complete,
                "pages": self.pages, "error": self.error, "tried": self.tried}


class JobManager:
    def __init__(self, store, clock=time.time) -> None:
        self._store = store
        self._clock = clock
        self._lock = asyncio.Lock()
        self._jobs: dict[str, Job] = {}
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._tasks: set[asyncio.Task] = set()
        self._shutting_down = False
        self._ranger: Ranger | None = None

    # --- lifecycle ------------------------------------------------------------

    async def start(self, ranger: Ranger) -> None:
        """Run the two crawl workers against `ranger` (swappable later via `set_ranger`)."""
        self._ranger = ranger
        for _ in range(MAX_RUNNING):
            task = asyncio.create_task(self._worker())
            task.add_done_callback(self._tasks.discard)
            self._tasks.add(task)

    def set_ranger(self, ranger: Ranger) -> None:
        """Point new crawls at a freshly built `Ranger` after settings change."""
        self._ranger = ranger

    async def stop(self) -> None:
        """Cancel running and queued crawls, wait for workers, and drop everything in memory."""
        async with self._lock:
            self._shutting_down = True
            self._jobs = {}
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = set()

    # --- API surface ----------------------------------------------------------

    async def create(self, owner: str, url: str, limit: int = DEFAULT_LIMIT, timeout: float = 300.0) -> str:
        """Queue a crawl for `owner` and return the job id. Raises QueueFull when the queue is full."""
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not 0 < timeout <= MAX_CRAWL_TIMEOUT:
            raise ValueError("timeout must be a positive number of at most 300.")
        if not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
            raise ValueError("limit must be a whole number from 1 to 500.")
        async with self._lock:
            self._sweep_expired()
            if self._shutting_down:
                raise QueueFull()
            active = sum(1 for j in self._jobs.values() if j.status in ("queued", "running"))
            if active >= MAX_RUNNING + MAX_WAITING:
                raise QueueFull()
            job = Job(id=secrets.token_hex(16), owner=owner, url=url, limit=limit, timeout=timeout)
            self._jobs[job.id] = job
            self._queue.put_nowait(job.id)
        return job.id

    async def get(self, job_id: str, owner: str) -> dict:
        """The job's reply, or raise JobNotFound when it is missing or owned by another token."""
        async with self._lock:
            self._sweep_expired()
            job = self._jobs.get(job_id)
            if job is None or job.owner != owner:
                raise JobNotFound()
            return job.to_reply()

    async def cancel(self, job_id: str, owner: str) -> None:
        """Cancel a job. JobNotFound when missing or owned by another token."""
        async with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.owner != owner:
                raise JobNotFound()
            if job.status == "queued":
                job.status = "cancelled"
            elif job.status == "running" and job.task is not None:
                job.task.cancel()

    async def counts(self) -> dict[str, int]:
        async with self._lock:
            self._sweep_expired()
            running = sum(1 for j in self._jobs.values() if j.status == "running")
            queued = sum(1 for j in self._jobs.values() if j.status == "queued")
            return {"running": running, "queued": queued}

    # --- workers --------------------------------------------------------------

    async def _worker(self) -> None:
        while True:
            job_id = await self._queue.get()
            try:
                await self._run(job_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                pass  # a bad crawl must not kill the worker
            finally:
                self._queue.task_done()

    async def _run(self, job_id: str) -> None:
        async with self._lock:
            self._sweep_expired()
            job = self._jobs.get(job_id)
            if job is None or job.status != "queued":
                return
            job.status = "running"
            job.task = asyncio.create_task(self._ranger.crawl(job.url, limit=job.limit, timeout=job.timeout))
        task = job.task
        try:
            await asyncio.wait({task})  # a cancelled job must not cancel this worker
        except asyncio.CancelledError:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            raise
        if task.cancelled():
            await self._finish(job_id, "cancelled")
            return
        try:
            result = task.result()
        except Refused:
            await self._finish(job_id, "failed", error="That address is not allowed.")
            return
        except PageMissing:
            await self._finish(job_id, "failed", error="The page was not found.")
            return
        except AllFailed as exc:
            await self._finish(job_id, "failed", error=_safe_error(exc),
                               tried=[{"engine": a.engine, "reason": a.reason} for a in exc.tried])
            return
        except Exception:
            await self._finish(job_id, "failed", error="The crawl failed.")
            return
        else:
            pages = [{"url": p.url, "title": p.title, "status": p.status, "markdown": p.markdown}
                    for p in result.pages]
            await self._finish(job_id, "done", engine=result.engine, complete=result.complete,
                               pages=pages, tried=[{"engine": a.engine, "reason": a.reason} for a in result.tried])

    async def _finish(self, job_id: str, status: str, **fields: Any) -> None:
        async with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            job.status = status
            job.engine = fields.get("engine", job.engine)
            job.complete = fields.get("complete", job.complete)
            if fields.get("pages") is not None:
                job.pages = fields["pages"]
            if fields.get("error"):
                job.error = fields["error"]
            if fields.get("tried") is not None:
                job.tried = fields["tried"]

    def _sweep_expired(self) -> None:
        now = self._clock()
        for job_id, job in list(self._jobs.items()):
            if now - job.created > TTL_SECONDS:
                del self._jobs[job_id]


def _safe_error(exc: AllFailed) -> str:
    return "Every engine failed: " + ", ".join(f"{a.engine} ({a.reason})" for a in exc.tried)
