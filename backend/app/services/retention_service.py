"""
Automatische Löschfristen (Löschkonzept, docs/datenschutz/loeschkonzept.md).

- Reisepass-Kopien: Löschung N Monate (Standard 12) nach dem Hochladen.
  Gesteuert über GlobalSettings:
    passport_retention_enabled (bool, Standard AUS – bewusst per Admin einschalten)
    passport_retention_months  (int, Standard 12, erlaubt 6–36)
  Gelöscht werden DB-Eintrag, Verknüpfungen (geteilte Bewerbungsdokumente) und
  die Datei im Storage (R2). Nicht umkehrbar.
- Dokument-Zugriffsprotokoll: Einträge älter als 12 Monate (immer aktiv).

Jeder Lauf wird als Setting passport_retention_last_run festgehalten und per
Telegram gemeldet (nur Anzahlen, keine Namen).
"""
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models.document import Document, DocumentType
from app.services.settings_service import get_setting, set_setting

logger = logging.getLogger(__name__)

ENABLED_KEY = "passport_retention_enabled"
MONTHS_KEY = "passport_retention_months"
LAST_RUN_KEY = "passport_retention_last_run"
DEFAULT_MONTHS = 12
ACCESS_LOG_MONTHS = 12
MAX_PER_RUN = 500  # Schutz: nie unbegrenzt in einem Lauf


def _months_to_days(months: int) -> int:
    return round(months * 365 / 12)


def policy(db: Session) -> dict:
    months = int(get_setting(db, MONTHS_KEY, DEFAULT_MONTHS) or DEFAULT_MONTHS)
    months = min(36, max(6, months))
    return {
        "enabled": bool(get_setting(db, ENABLED_KEY, False)),
        "months": months,
        "last_run": get_setting(db, LAST_RUN_KEY, None),
    }


def _cutoff(months: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=_months_to_days(months))


def due_passports_query(db: Session, months: int):
    return db.query(Document).filter(
        Document.document_type == DocumentType.PASSPORT,
        Document.uploaded_at < _cutoff(months),
    )


def preview(db: Session) -> dict:
    p = policy(db)
    q = due_passports_query(db, p["months"])
    total_passports = db.query(Document).filter(Document.document_type == DocumentType.PASSPORT).count()
    oldest = q.order_by(Document.uploaded_at.asc()).first()
    return {
        **p,
        "due_count": q.count(),
        "total_passports": total_passports,
        "oldest_due_uploaded_at": oldest.uploaded_at.isoformat() if oldest and oldest.uploaded_at else None,
        "cutoff": _cutoff(p["months"]).date().isoformat(),
    }


async def run(db: Session, triggered_by: str = "zeitplan", force: bool = False) -> dict:
    """Führt die Löschung aus. Ohne force nur, wenn die Löschfrist eingeschaltet ist."""
    from app.services.document_service import DocumentService

    p = policy(db)
    result = {"passports_deleted": 0, "passports_failed": 0, "access_log_deleted": 0,
              "skipped": False, "triggered_by": triggered_by}

    # Zugriffsprotokoll: immer nach 12 Monaten bereinigen
    try:
        from app.models.security import DocumentAccessLog
        n = db.query(DocumentAccessLog).filter(
            DocumentAccessLog.created_at < _cutoff(ACCESS_LOG_MONTHS)
        ).delete(synchronize_session=False)
        db.commit()
        result["access_log_deleted"] = int(n or 0)
    except Exception as exc:
        db.rollback()
        logger.warning(f"Zugriffsprotokoll-Bereinigung fehlgeschlagen: {exc}")

    if not p["enabled"] and not force:
        result["skipped"] = True
        return result

    docs = due_passports_query(db, p["months"]).order_by(Document.uploaded_at.asc()).limit(MAX_PER_RUN).all()
    for doc in docs:
        try:
            await DocumentService.delete_file(doc, db)
            result["passports_deleted"] += 1
        except Exception as exc:
            db.rollback()
            result["passports_failed"] += 1
            logger.error(f"Pass-Löschung Dokument {doc.id} fehlgeschlagen: {exc}")

    result["at"] = datetime.now(timezone.utc).isoformat()
    result["months"] = p["months"]
    try:
        set_setting(db, LAST_RUN_KEY, result)
        db.commit()
    except Exception:
        db.rollback()

    if result["passports_deleted"] or result["passports_failed"]:
        try:
            from app.services.alert_service import notify_text
            notify_text(
                f"retention:{result['at'][:13]}",
                "\U0001F5D1 <b>Löschfrist Reisepässe</b>\n"
                f"{result['passports_deleted']} Pass-Kopie(n) gelöscht (älter als {p['months']} Monate)"
                + (f", {result['passports_failed']} fehlgeschlagen" if result["passports_failed"] else "")
                + f"\nAuslöser: {triggered_by}",
            )
        except Exception:
            pass
    logger.info(f"Löschfrist-Lauf: {result}")
    return result
