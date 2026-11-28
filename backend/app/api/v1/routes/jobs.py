from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import ProcessingJob
from app.schemas.dashboard import JobSummary
from app.services.jobs import job_runner

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}", response_model=JobSummary, summary="Read background job progress")
def get_job(job_id: int, db: Session = Depends(get_db)) -> JobSummary:
    job_runner.reconcile_orphaned_jobs(db)
    job = db.get(ProcessingJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return JobSummary.model_validate(job)
