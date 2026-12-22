"""
Protokoll + Alarm für Downloads von Bewerber-Dokumenten (Pässe, CVs, …).

Jeder Download wird in document_access_log festgehalten (wer, welcher Bewerber,
wie viele Dateien, IP). Lädt ein Zugang (Nutzer, Partner-Link, Betrieb-Portal)
innerhalb einer Stunde mehr als DOC_DOWNLOAD_ALERT_PER_HOUR Dateien, geht ein
Telegram-Alarm raus – typisches Muster bei Datenabfluss über ein gekapertes Konto.

Best effort: Fehler hier dürfen einen Download NIE verhindern.
"""
import html
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Request

from app.core.config import settings

logger = logging.getLogger(__name__)


def _ip(request: Optional[Request]) -> Optional[str]:
    if request is None:
        return None
    try:
        from app.core.rate_limiter import get_client_ip
        return get_client_ip(request)[:64]
    except Exception:
        return None


def actor_for_user(user) -> tuple:
    role = getattr(getattr(user, "role", None), "value", None) or str(getattr(user, "role", ""))
    return f"user:{user.id}", (user.email or "")[:255], role


def record(
    actor: str,
    actor_label: Optional[str],
    actor_role: Optional[str],
    *,
    applicant_id: Optional[int] = None,
    document_id: Optional[int] = None,
    kind: str = "single",
    file_count: int = 1,
    request: Optional[Request] = None,
) -> None:
    if file_count <= 0:
        return
    from app.core.database import SessionLocal
    from app.models.security import DocumentAccessLog

    db = SessionLocal()  # eigene Session: berührt die Transaktion des Aufrufers nicht
    try:
        db.add(DocumentAccessLog(
            actor=actor[:64], actor_label=(actor_label or "")[:255] or None, actor_role=(actor_role or "")[:32] or None,
            applicant_id=applicant_id, document_id=document_id, kind=kind, file_count=file_count,
            ip=_ip(request),
        ))
        db.commit()

        threshold = int(getattr(settings, "DOC_DOWNLOAD_ALERT_PER_HOUR", 30) or 30)
        since = datetime.now(timezone.utc) - timedelta(hours=1)
        from sqlalchemy import func
        total, applicants = db.query(
            func.coalesce(func.sum(DocumentAccessLog.file_count), 0),
            func.count(func.distinct(DocumentAccessLog.applicant_id)),
        ).filter(DocumentAccessLog.actor == actor[:64], DocumentAccessLog.created_at >= since).one()
        total = int(total or 0)
        if total > threshold:
            _alert(actor, actor_label, actor_role, total, int(applicants or 0), threshold, _ip(request))
    except Exception as exc:
        logger.warning(f"Download-Protokoll fehlgeschlagen: {exc}")
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()


def _alert(actor, label, role, total, applicants, threshold, ip) -> None:
    from app.services.alert_service import notify_text
    hour = datetime.now(timezone.utc).strftime("%Y%m%d%H")
    notify_text(
        f"docdl:{actor}:{hour}",
        "\U0001F6A8 <b>Auffällig viele Dokument-Downloads</b>\n"
        f"Zugang: {html.escape(label or actor)} ({html.escape(role or '?')})\n"
        f"{total} Dateien von {applicants} Bewerber(n) in der letzten Stunde (Schwelle {threshold})\n"
        f"IP: <code>{html.escape(ip or '?')}</code>\n\n"
        "Warst du/dein Team das nicht? Zugang sofort sperren (Konto deaktivieren bzw. "
        "Partner-/Betrieb-Link deaktivieren) und Passwörter ändern.",
    )
