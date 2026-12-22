"""
Admin → Datensicherheit: 2FA-Status der Admins, Dokument-Zugriffe der letzten Tage,
Löschfrist für Reisepässe (Vorschau, Ein/Aus, sofort ausführen).
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.security import AdminMFA, DocumentAccessLog
from app.models.user import User, UserRole
from app.services import retention_service
from app.services.settings_service import set_setting

router = APIRouter(prefix="/admin/security", tags=["Admin-Datensicherheit"])


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin-Rechte erforderlich")
    return current_user


@router.get("/overview")
def security_overview(current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    admins = db.query(User).filter(User.role == UserRole.ADMIN).order_by(User.email).all()
    mfa_rows = {r.user_id: r for r in db.query(AdminMFA).all()}
    since = datetime.now(timezone.utc) - timedelta(days=7)
    top = (
        db.query(
            DocumentAccessLog.actor, DocumentAccessLog.actor_label, DocumentAccessLog.actor_role,
            func.sum(DocumentAccessLog.file_count), func.count(func.distinct(DocumentAccessLog.applicant_id)),
            func.max(DocumentAccessLog.created_at),
        )
        .filter(DocumentAccessLog.created_at >= since)
        .group_by(DocumentAccessLog.actor, DocumentAccessLog.actor_label, DocumentAccessLog.actor_role)
        .order_by(func.sum(DocumentAccessLog.file_count).desc())
        .limit(15).all()
    )
    return {
        "mfa_required": settings.ADMIN_MFA_REQUIRED,
        "admin_session_hours": settings.ADMIN_SESSION_HOURS,
        "download_alert_per_hour": settings.DOC_DOWNLOAD_ALERT_PER_HOUR,
        "admins": [{
            "email": a.email,
            "is_active": a.is_active,
            "mfa_enabled": bool(mfa_rows.get(a.id) and mfa_rows[a.id].enabled),
            "backup_codes_left": len((mfa_rows[a.id].backup_codes_hashed or []) if mfa_rows.get(a.id) else []),
            "last_login_at": a.last_login_at,
        } for a in admins],
        "downloads_7d": [{
            "actor": r[0], "label": r[1], "role": r[2], "files": int(r[3] or 0),
            "applicants": int(r[4] or 0), "last_at": r[5],
        } for r in top],
        "passport_retention": retention_service.preview(db),
    }


class RetentionUpdate(BaseModel):
    enabled: bool
    months: Optional[int] = None


@router.put("/passport-retention")
def update_passport_retention(data: RetentionUpdate, current_user: User = Depends(require_admin),
                              db: Session = Depends(get_db)):
    set_setting(db, retention_service.ENABLED_KEY, bool(data.enabled), current_user.id)
    if data.months is not None:
        if not 6 <= data.months <= 36:
            raise HTTPException(status_code=400, detail="Löschfrist muss zwischen 6 und 36 Monaten liegen")
        set_setting(db, retention_service.MONTHS_KEY, int(data.months), current_user.id)
    db.commit()
    return retention_service.preview(db)


@router.post("/passport-retention/run")
async def run_passport_retention(current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Löschfrist sofort anwenden (nur wenn eingeschaltet). Nicht umkehrbar."""
    p = retention_service.policy(db)
    if not p["enabled"]:
        raise HTTPException(status_code=400, detail="Löschfrist ist ausgeschaltet – bitte zuerst einschalten.")
    result = await retention_service.run(db, triggered_by=f"manuell ({current_user.email})")
    return {"result": result, "preview": retention_service.preview(db)}
