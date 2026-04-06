from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.audit import AuditLog


async def log_action(
    db: AsyncSession,
    user_id: int | None,
    action: str,
    entity_type: str,
    entity_id: int,
    details: dict | None = None,
):
    entry = AuditLog(
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details,
        created_at=datetime.utcnow(),
    )
    db.add(entry)
    await db.flush()


def log_action_sync(
    db: Session,
    user_id: int | None,
    action: str,
    entity_type: str,
    entity_id: int,
    details: dict | None = None,
):
    entry = AuditLog(
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details,
        created_at=datetime.utcnow(),
    )
    db.add(entry)
    db.flush()
