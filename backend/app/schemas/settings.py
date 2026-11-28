from pydantic import BaseModel, Field


class AISettingsUpdate(BaseModel):
    ai_batch_size: int = Field(ge=1, le=20)


class SettingsStatusResponse(BaseModel):
    gemini_configured: bool
    gemini_model: str | None = None
    gmail_modifications_enabled: bool
    email_batch_size: int
    ai_batch_size: int
    auto_create_entities: bool
    auto_create_keywords: bool
    auto_create_document_types: bool
    auto_create_confidence: float
    review_confidence: float
    pending_analysis_emails: int = 0
    sync_resume_available: bool = False
