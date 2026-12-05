import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Lock

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import SessionLocal
from app.models import ProcessingJob

logger = logging.getLogger(__name__)
JobHandler = Callable[[int], None]


class JobAlreadyRunning(RuntimeError):
    pass


class JobPaused(Exception):
    """Raised inside a job at a safe point after the user asked it to pause."""


class JobRunner:
    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mailpilot-job")
        self._lock = Lock()
        self._handlers: dict[int, JobHandler] = {}
        self._pause_requests: set[int] = set()

    def request_pause(self, job_id: int) -> bool:
        """Ask a running job to stop after its current batch. False if it is not running."""
        with self._lock:
            if job_id not in self._handlers:
                return False
            self._pause_requests.add(job_id)
        self.set_progress(job_id, message="Pausing after the current batch…")
        return True

    def check_pause(self, job_id: int) -> None:
        """Call between batches, after progress is saved. Raises JobPaused when asked to pause."""
        if job_id in self._pause_requests:
            raise JobPaused()

    def reconcile_orphaned_jobs(self, db: Session) -> int:
        """Fail persisted jobs that no longer have a worker in this process."""
        with self._lock:
            active_jobs = db.scalars(
                select(ProcessingJob).where(ProcessingJob.status.in_(("queued", "running")))
            ).all()
            orphaned = [job for job in active_jobs if job.id not in self._handlers]
            for job in orphaned:
                job.status = "failed"
                job.message = "The backend restarted before this job finished. Start it again."
                job.finished_at = datetime.now(UTC)
            if orphaned:
                db.commit()
            return len(orphaned)

    def start(self, job_type: str, handler: JobHandler) -> ProcessingJob:
        with self._lock, SessionLocal() as db:
            active = db.scalar(
                select(ProcessingJob)
                .where(ProcessingJob.status.in_(("queued", "running")))
                .order_by(ProcessingJob.created_at.desc())
                .limit(1)
            )
            if active:
                raise JobAlreadyRunning(f"Job {active.id} is already {active.status}.")
            job = ProcessingJob(job_type=job_type, status="queued", message="Queued")
            db.add(job)
            db.commit()
            db.refresh(job)
            self._handlers[job.id] = handler
            self._executor.submit(self._execute, job.id, handler)
            return job

    def _execute(self, job_id: int, handler: JobHandler) -> None:
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            if not job:
                return
            job.status = "running"
            job.message = "Working"
            job.started_at = datetime.now(UTC)
            db.commit()
        try:
            handler(job_id)
        except JobPaused:
            with SessionLocal() as db:
                job = db.get(ProcessingJob, job_id)
                if job:
                    job.status = "paused"
                    job.message = "Paused. Continue to resume from where it stopped."
                    job.finished_at = datetime.now(UTC)
                    db.commit()
        except Exception as exc:
            logger.exception("Background job %s failed", job_id)
            with SessionLocal() as db:
                job = db.get(ProcessingJob, job_id)
                if job:
                    job.status = "failed"
                    job.message = str(exc)[:1000]
                    job.finished_at = datetime.now(UTC)
                    db.commit()
        else:
            with SessionLocal() as db:
                job = db.get(ProcessingJob, job_id)
                if job:
                    job.status = "completed"
                    job.message = job.message or "Completed"
                    job.finished_at = datetime.now(UTC)
                    db.commit()
        finally:
            with self._lock:
                self._handlers.pop(job_id, None)
                self._pause_requests.discard(job_id)

    def set_progress(
        self,
        job_id: int,
        *,
        total_items: int | None = None,
        total_delta: int = 0,
        message: str | None = None,
        completed_delta: int = 0,
        failed_delta: int = 0,
    ) -> None:
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            if not job:
                return
            if total_items is not None:
                job.total_items = max(total_items, job.completed_items + job.failed_items)
            job.total_items += total_delta
            job.completed_items += completed_delta
            job.failed_items += failed_delta
            if message:
                job.message = message[:1000]
            db.commit()


job_runner = JobRunner()
