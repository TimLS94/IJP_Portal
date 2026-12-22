"""
Zwei-Faktor-Anmeldung (TOTP) für Admins.

Ablauf:
1. POST /auth/login (Passwort ok, Rolle admin) -> {mfa_required, mfa_setup, mfa_token}
   mfa_token ist ein 10-Minuten-Token, der NUR für diese Endpunkte gilt.
2a. Noch keine 2FA: POST /auth/mfa/setup -> Geheimnis + otpauth-URI (QR),
    POST /auth/mfa/enable {code} -> Admin-Sitzung + 10 Notfall-Codes (einmalig angezeigt)
2b. 2FA aktiv: POST /auth/mfa/verify {code | Notfall-Code} -> Admin-Sitzung

Admin-Sitzungen tragen "mfa": true und laufen nach ADMIN_SESSION_HOURS ab.
Admin-Tokens ohne dieses Merkmal werden in get_current_user abgelehnt.
Falsche Codes liefern 400 (nicht 401), damit das Frontend nicht ausloggt.
"""
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limiter import check_rate_limit, get_client_ip
from app.core.security import create_access_token, decode_token, get_current_user
from app.models.security import AdminMFA
from app.models.user import User, UserRole
from app.schemas.user import UserResponse
from app.services import mfa_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth/mfa", tags=["Admin-2FA"])

MFA_TOKEN_MINUTES = 10


# ── Hilfsfunktionen (auch von auth.login genutzt) ─────────────────────────────

def create_admin_session_token(user: User) -> str:
    return create_access_token(
        data={"sub": str(user.id), "mfa": True},
        expires_delta=timedelta(hours=settings.ADMIN_SESSION_HOURS),
    )


def login_challenge(user: User, db: Session) -> dict:
    """Antwort des Passwort-Logins für Admins: noch KEINE Sitzung, nur Challenge."""
    row = db.query(AdminMFA).filter(AdminMFA.user_id == user.id).first()
    token = create_access_token(
        data={"sub": f"mfa:{user.id}", "scope": "mfa_pending"},
        expires_delta=timedelta(minutes=MFA_TOKEN_MINUTES),
    )
    return {
        "mfa_required": True,
        "mfa_setup": not (row and row.enabled),
        "mfa_token": token,
        "email": user.email,
    }


def _user_from_mfa_token(token: str, db: Session) -> User:
    payload = decode_token(token or "")
    if not payload or payload.get("scope") != "mfa_pending":
        raise HTTPException(status_code=400, detail="Anmeldung abgelaufen – bitte erneut mit Passwort anmelden.")
    sub = str(payload.get("sub") or "")
    if not sub.startswith("mfa:"):
        raise HTTPException(status_code=400, detail="Ungültige Anmeldung")
    try:
        user_id = int(sub[4:])
    except ValueError:
        raise HTTPException(status_code=400, detail="Ungültige Anmeldung")
    user = db.query(User).filter(User.id == user_id).first()
    if not user or not user.is_active or user.role != UserRole.ADMIN:
        raise HTTPException(status_code=400, detail="Ungültige Anmeldung")
    return user


async def _limit(request: Request, user: User):
    await check_rate_limit(f"mfa-user:{user.id}", "mfa", max_requests=5, window_seconds=300)
    await check_rate_limit(f"ip:{get_client_ip(request)}", "mfa", max_requests=10, window_seconds=300)


def _session_response(user: User, db: Session, request: Request, extra: dict = None) -> dict:
    user.last_login_at = datetime.utcnow()
    db.commit()
    _notify_admin_login(user, request)
    out = {
        "access_token": create_admin_session_token(user),
        "token_type": "bearer",
        "user": UserResponse.model_validate(user).model_dump(mode="json"),
    }
    if extra:
        out.update(extra)
    return out


def _notify_admin_login(user: User, request: Request) -> None:
    """Telegram-Hinweis bei jeder Admin-Anmeldung – fremde Logins fallen sofort auf."""
    try:
        import html
        import time
        from app.services.alert_service import notify_text
        from app.api.client_errors import _short_browser
        ip = get_client_ip(request)
        ua = _short_browser(request.headers.get("user-agent", ""))
        notify_text(
            f"adminlogin:{user.id}:{int(time.time())}",
            "\U0001F510 <b>Admin-Anmeldung</b>\n"
            f"{html.escape(user.email)}\nIP: <code>{html.escape(ip)}</code> · {html.escape(ua)}\n"
            "Warst du das nicht? Sofort Passwort ändern und 2FA zurücksetzen.",
        )
    except Exception:
        pass


def _notify_failed(user: User, row: AdminMFA, request: Request) -> None:
    if row.failed_attempts not in (3, 10, 25):
        return
    try:
        import html
        from app.services.alert_service import notify_text
        notify_text(
            f"mfafail:{user.id}:{row.failed_attempts}",
            "⚠️ <b>Falsche 2FA-Codes</b>\n"
            f"{html.escape(user.email)}: {row.failed_attempts} Fehlversuche in Folge\n"
            f"IP: <code>{html.escape(get_client_ip(request))}</code>\n"
            "Das Passwort war korrekt – falls du das nicht warst, ist es vermutlich bekannt. Bitte ändern.",
        )
    except Exception:
        pass


# ── Endpunkte ────────────────────────────────────────────────────────────────

class MfaTokenBody(BaseModel):
    mfa_token: str


class MfaCodeBody(BaseModel):
    mfa_token: str
    code: str


@router.post("/setup")
def mfa_setup(data: MfaTokenBody, db: Session = Depends(get_db)):
    user = _user_from_mfa_token(data.mfa_token, db)
    row = db.query(AdminMFA).filter(AdminMFA.user_id == user.id).first()
    if row and row.enabled:
        raise HTTPException(status_code=400, detail="2FA ist bereits eingerichtet.")
    secret = mfa_service.new_secret()
    if row:
        row.secret_encrypted = mfa_service.encrypt_secret(secret)
        row.failed_attempts = 0
    else:
        db.add(AdminMFA(user_id=user.id, secret_encrypted=mfa_service.encrypt_secret(secret), enabled=False))
    db.commit()
    return {
        "secret": secret,
        "otpauth_uri": mfa_service.otpauth_uri(secret, user.email),
        "account": user.email,
        "issuer": mfa_service.ISSUER,
    }


@router.post("/enable")
async def mfa_enable(data: MfaCodeBody, request: Request, db: Session = Depends(get_db)):
    user = _user_from_mfa_token(data.mfa_token, db)
    await _limit(request, user)
    row = db.query(AdminMFA).filter(AdminMFA.user_id == user.id).first()
    if not row or row.enabled:
        raise HTTPException(status_code=400, detail="Bitte die Einrichtung neu starten.")
    secret = mfa_service.decrypt_secret(row.secret_encrypted)
    step = mfa_service.verify_totp(secret, data.code, None) if secret else None
    if step is None:
        raise HTTPException(status_code=400, detail="Code ist falsch. Bitte den aktuellen 6-stelligen Code aus der App eingeben (Uhrzeit des Handys prüfen).")
    plain, hashed = mfa_service.new_backup_codes()
    row.enabled = True
    row.confirmed_at = datetime.now(timezone.utc)
    row.last_used_step = step
    row.backup_codes_hashed = hashed
    row.failed_attempts = 0
    db.commit()
    logger.info(f"Admin-2FA eingerichtet für User {user.id}")
    return _session_response(user, db, request, {"backup_codes": plain})


@router.post("/verify")
async def mfa_verify(data: MfaCodeBody, request: Request, db: Session = Depends(get_db)):
    user = _user_from_mfa_token(data.mfa_token, db)
    await _limit(request, user)
    row = db.query(AdminMFA).filter(AdminMFA.user_id == user.id).first()
    if not row or not row.enabled:
        raise HTTPException(status_code=400, detail="2FA ist noch nicht eingerichtet – bitte erneut anmelden.")
    secret = mfa_service.decrypt_secret(row.secret_encrypted)
    step = mfa_service.verify_totp(secret, data.code, row.last_used_step) if secret else None
    used_backup = False
    if step is None:
        remaining = mfa_service.consume_backup_code(row.backup_codes_hashed, data.code)
        if remaining is not None:
            row.backup_codes_hashed = remaining
            used_backup = True
    if step is None and not used_backup:
        row.failed_attempts = (row.failed_attempts or 0) + 1
        db.commit()
        _notify_failed(user, row, request)
        raise HTTPException(status_code=400, detail="Code ist falsch oder bereits verwendet.")
    if step is not None:
        row.last_used_step = step
    row.failed_attempts = 0
    db.commit()
    return _session_response(user, db, request, {
        "used_backup_code": used_backup,
        "backup_codes_left": len(row.backup_codes_hashed or []),
    })


@router.get("/status")
def mfa_status(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Nur für Admins")
    row = db.query(AdminMFA).filter(AdminMFA.user_id == current_user.id).first()
    return {
        "enabled": bool(row and row.enabled),
        "confirmed_at": row.confirmed_at if row else None,
        "backup_codes_left": len((row.backup_codes_hashed or []) if row else []),
        "required": settings.ADMIN_MFA_REQUIRED,
        "session_hours": settings.ADMIN_SESSION_HOURS,
    }


class RegenerateBody(BaseModel):
    code: str


@router.post("/backup-codes")
async def mfa_regenerate_backup_codes(data: RegenerateBody, request: Request,
                                      current_user: User = Depends(get_current_user),
                                      db: Session = Depends(get_db)):
    """Neue Notfall-Codes (alte werden ungültig). Erfordert einen aktuellen App-Code."""
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Nur für Admins")
    await _limit(request, current_user)
    row = db.query(AdminMFA).filter(AdminMFA.user_id == current_user.id).first()
    if not row or not row.enabled:
        raise HTTPException(status_code=400, detail="2FA ist nicht eingerichtet")
    secret = mfa_service.decrypt_secret(row.secret_encrypted)
    step = mfa_service.verify_totp(secret, data.code, row.last_used_step) if secret else None
    if step is None:
        raise HTTPException(status_code=400, detail="Code ist falsch oder bereits verwendet.")
    plain, hashed = mfa_service.new_backup_codes()
    row.last_used_step = step
    row.backup_codes_hashed = hashed
    db.commit()
    return {"backup_codes": plain}
