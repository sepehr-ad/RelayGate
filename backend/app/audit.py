from fastapi import Request
from sqlalchemy.orm import Session

from .models import AuditLog, User
from .security import request_ip


def add_audit(
    db: Session,
    request: Request,
    user: User,
    action: str,
    entity_type: str,
    entity_id: str | int,
    details: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            actor=user.username,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            details=details or {},
            source_ip=request_ip(request),
        )
    )
