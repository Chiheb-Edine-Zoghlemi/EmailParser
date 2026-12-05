from fastapi import APIRouter

from app.api.v1.routes import accounts, ai, cleanup, dashboard, emails, entities, explorers, feedback, gmail, health, jobs, knowledge, settings

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(dashboard.router)
api_router.include_router(emails.router)
api_router.include_router(entities.router)
api_router.include_router(explorers.router)
api_router.include_router(cleanup.router)
api_router.include_router(gmail.router)
api_router.include_router(accounts.router)
api_router.include_router(jobs.router)
api_router.include_router(settings.router)
api_router.include_router(ai.router)
api_router.include_router(knowledge.router)
api_router.include_router(feedback.router)
