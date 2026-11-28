from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AppSetting


def get_ai_batch_size(db: Session) -> int:
    saved = db.get(AppSetting, "ai_batch_size")
    value = saved.value if saved is not None else get_settings().ai_batch_size
    return min(max(int(value), 1), 20)
