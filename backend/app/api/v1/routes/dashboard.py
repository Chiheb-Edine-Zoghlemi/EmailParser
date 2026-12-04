from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import Category, Classification, CleanupProposal, Email, ProcessingJob, SyncState
from app.models.models import email_categories
from app.schemas.dashboard import (
    CategorySummary,
    DashboardResponse,
    DashboardStats,
    JobSummary,
)
from app.services.jobs import job_runner
from app.services.knowledge.labels import unassigned_label_count

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _count(db: Session, statement) -> int:
    return int(db.scalar(statement) or 0)


@router.get("", response_model=DashboardResponse, summary="Get dashboard data from the local archive")
def get_dashboard(db: Session = Depends(get_db)) -> DashboardResponse:
    job_runner.reconcile_orphaned_jobs(db)
    total = _count(db, select(func.count(Email.id)))

    latest_classification = (
        select(Classification.email_id, func.max(Classification.id).label("latest_id"))
        .group_by(Classification.email_id)
        .subquery()
    )
    latest_rows = (
        select(Classification)
        .join(latest_classification, Classification.id == latest_classification.c.latest_id)
        .subquery()
    )
    classified = _count(db, select(func.count(latest_rows.c.email_id)))
    important = _count(
        db,
        select(func.count()).select_from(latest_rows).where(latest_rows.c.importance_score >= 70),
    )
    requires_action = _count(
        db,
        select(func.count())
        .select_from(latest_rows)
        .where(latest_rows.c.requires_action.is_(True)),
    )
    documents = _count(
        db,
        select(func.count())
        .select_from(latest_rows)
        .join(Email, Email.id == latest_rows.c.email_id)
        .where(latest_rows.c.document_type.is_not(None), Email.has_attachments.is_(True)),
    )
    cleanup_count = _count(
        db,
        select(func.count(CleanupProposal.id)).where(
            CleanupProposal.status.in_(("proposed", "awaiting_review"))
        ),
    )

    category_rows = db.execute(
        select(
            Category.id,
            Category.name,
            func.count(Email.id).label("total_emails"),
            func.coalesce(func.sum(case((Email.is_read.is_(False), 1), else_=0)), 0).label("unread_emails"),
        )
        .outerjoin(email_categories, email_categories.c.category_id == Category.id)
        .outerjoin(Email, Email.id == email_categories.c.email_id)
        .where(Category.status == "active")
        .group_by(Category.id, Category.name)
        .order_by(func.count(Email.id).desc(), Category.name.asc())
    ).all()

    latest_job_row = db.scalar(select(ProcessingJob).order_by(ProcessingJob.created_at.desc()).limit(1))
    sync_row = db.scalar(
        select(SyncState)
        .where(SyncState.last_successful_sync_at.is_not(None))
        .order_by(SyncState.last_successful_sync_at.desc())
        .limit(1)
    )

    return DashboardResponse(
        stats=DashboardStats(
            total_emails=total,
            inbox_emails=_count(db, select(func.count(Email.id)).where(Email.is_in_inbox.is_(True))),
            unread_emails=_count(db, select(func.count(Email.id)).where(Email.is_read.is_(False))),
            important_emails=important,
            document_emails=documents,
            emails_requiring_action=requires_action,
            cleanup_proposals=cleanup_count,
            unclassified_emails=max(total - classified, 0),
            pending_knowledge_reviews=unassigned_label_count(db),
            classification_coverage=round((classified / total) * 100, 1) if total else 0,
        ),
        categories=[CategorySummary.model_validate(row._mapping) for row in category_rows],
        latest_job=JobSummary.model_validate(latest_job_row) if latest_job_row else None,
        last_successful_sync_at=sync_row.last_successful_sync_at if sync_row else None,
        generated_at=datetime.now(UTC),
    )
