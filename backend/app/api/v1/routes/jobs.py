from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import ProcessingJob
from app.schemas.dashboard import JobSummary
from app.services.jobs import job_runner

router = APIRouter(prefix="/jobs", tags=["jobs"])

# Jobs that save their progress as they go and can stop between batches.
PAUSABLE_JOB_TYPES = {"gmail_sync", "gmail_sync_continue", "gmail_full_sync", "ai_classification"}


@router.get("/{job_id}", response_model=JobSummary, summary="Read background job progress")
def get_job(job_id: int, db: Session = Depends(get_db)) -> JobSummary:
    job_runner.reconcile_orphaned_jobs(db)
    job = db.get(ProcessingJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return JobSummary.model_validate(job)


@router.post("/{job_id}/pause", response_model=JobSummary, summary="Pause an import or analysis job after its current batch")
def pause_job(job_id: int, db: Session = Depends(get_db)) -> JobSummary:
    job = db.get(ProcessingJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.job_type not in PAUSABLE_JOB_TYPES:
        raise HTTPException(status_code=409, detail="Only email import and analysis can be paused.")
    if job.status not in {"queued", "running"} or not job_runner.request_pause(job_id):
        raise HTTPException(status_code=409, detail="This job is not running.")
    db.refresh(job)
    return JobSummary.model_validate(job)
