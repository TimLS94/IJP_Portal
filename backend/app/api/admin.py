from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import List, Optional
from datetime import datetime, timedelta, timezone
from pydantic import BaseModel, EmailStr
from zoneinfo import ZoneInfo

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User, UserRole
from app.models.applicant import Applicant, PositionType
from app.models.company import Company
from app.models.job_posting import JobPosting
from app.models.application import Application, ApplicationStatus, APPLICATION_STATUS_LABELS, APPLICATION_STATUS_COLORS
from app.models.document import Document
from app.models.password_reset import PasswordResetToken

router = APIRouter(prefix="/admin", tags=["Admin"])


def _csv_safe(value: str) -> str:
    """
    Verhindert CSV-Formula-Injection (Excel/LibreOffice).
    Felder die mit =, +, -, @, Tab oder CR beginnen, werden mit Apostroph geprefixed,
    damit sie als Text und nicht als Formel interpretiert werden.
    """
    if value and str(value)[0] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + str(value)
    return str(value) if value is not None else ''


def require_admin(current_user: User = Depends(get_current_user)):
    """Prüft ob der Benutzer Admin ist"""
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin-Rechte erforderlich"
        )
    return current_user


@router.post("/_test-alert")
async def trigger_test_alert(current_user: User = Depends(require_admin)):
    """Loest absichtlich einen 500er aus, um den Fehler-Alert (Telegram) zu testen.
    Der globale Exception-Handler schickt dann die Alert-Nachricht."""
    raise RuntimeError("Test-Alert: absichtlich ausgeloeste Ausnahme zum Pruefen der Fehler-Benachrichtigung (ausgeloest von Admin).")


@router.get("/promotions")
async def list_promotions(
    kind: Optional[str] = Query(None, description="'boost' oder 'feature'"),
    days: int = Query(30, ge=1, le=365),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Listet von Firmen ausgelöste Booster/Hervorhebungen – für manuelles Posten in Gruppen."""
    from app.models.job_promotion import JobPromotion
    from app.models.job_posting import JobPosting

    cutoff = datetime.utcnow() - timedelta(days=days)
    query = db.query(JobPromotion).filter(JobPromotion.created_at >= cutoff)
    if kind in ("boost", "feature"):
        query = query.filter(JobPromotion.kind == kind)
    promos = query.order_by(JobPromotion.created_at.desc()).limit(200).all()

    result = []
    for p in promos:
        job = db.query(JobPosting).filter(JobPosting.id == p.job_id).first()
        company = db.query(Company).filter(Company.id == p.company_id).first()
        result.append({
            "id": p.id,
            "kind": p.kind,
            "created_at": p.created_at,
            "job_id": p.job_id,
            "job_title": job.title if job else "(gelöscht)",
            "job_slug": f"{job.slug}-{job.id}" if job and job.slug else None,
            "company_name": company.company_name if company else "(unbekannt)",
        })
    return {"promotions": result}


@router.get("/featured-jobs")
async def list_featured_jobs(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Alle aktuell hervorgehobenen Stellen (von Firma oder IJP/Admin)."""
    from app.models.job_posting import JobPosting
    now = datetime.utcnow()
    jobs = db.query(JobPosting).filter(
        JobPosting.is_featured == True,
        (JobPosting.featured_until == None) | (JobPosting.featured_until > now)
    ).order_by(JobPosting.featured_until.desc().nullslast()).all()

    result = []
    for job in jobs:
        company = db.query(Company).filter(Company.id == job.company_id).first()
        result.append({
            "job_id": job.id,
            "job_title": job.title,
            "job_slug": f"{job.slug}-{job.id}" if job.slug else None,
            "company_name": company.company_name if company else "(unbekannt)",
            "by_admin": bool(job.featured_by_admin),
            "featured_until": job.featured_until,
        })
    return {"featured": result}


@router.get("/document-requirements")
async def get_document_requirements_config(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Liefert pro Stellenart die relevanten Dokumente mit aktuellem Pflicht-Status."""
    from app.services.document_requirements_service import get_effective_requirements
    from app.schemas.document import DOCUMENT_TYPE_LABELS, POSITION_TYPE_LABELS

    effective = get_effective_requirements(db)
    result = []
    for pos, conf in effective.items():
        required_vals = {dt.value for dt in conf["required"]}
        docs = []
        for dt in conf["required"] + conf["optional"]:
            docs.append({
                "document_type": dt.value,
                "label": DOCUMENT_TYPE_LABELS.get(dt, dt.value),
                "required": dt.value in required_vals,
            })
        result.append({
            "position_type": pos,
            "position_label": POSITION_TYPE_LABELS.get(pos, pos),
            "documents": docs,
        })
    return {"position_types": result}


class DocumentRequirementsUpdate(BaseModel):
    # { position_type: [doc_type_value, ...] }  -> diese Dokumente sind Pflicht
    overrides: dict


@router.put("/document-requirements")
async def update_document_requirements_config(
    data: DocumentRequirementsUpdate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Speichert pro Stellenart, welche Dokumente Pflicht sind."""
    from app.services.settings_service import set_setting
    from app.services.document_requirements_service import SETTING_KEY

    clean = {}
    for pos, vals in (data.overrides or {}).items():
        if isinstance(vals, list):
            clean[pos] = [str(v) for v in vals]
    set_setting(db, SETTING_KEY, clean)
    db.commit()
    return {"message": "Dokumentenanforderungen gespeichert"}


CANCELLATION_FEEDBACK_LABELS = {
    "customer_service": "Kundenservice",
    "low_quality": "Qualität zu niedrig",
    "missing_features": "Funktionen fehlen",
    "other": "Sonstiges",
    "switched_service": "Zu anderem Anbieter gewechselt",
    "too_complex": "Zu kompliziert",
    "too_expensive": "Zu teuer",
    "unused": "Nicht genutzt",
}


@router.get("/subscription-stats")
async def get_subscription_stats(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Abo-Kennzahlen für das Admin-Dashboard."""
    from app.models.company import Company
    from app.models.premium_cancellation import PremiumCancellation

    # Echte (nicht gescrapte) Firmen
    real = Company.is_scraped.isnot(True)

    total_companies = db.query(Company).filter(real).count()
    premium_total = db.query(Company).filter(real, Company.is_premium == True).count()
    active = db.query(Company).filter(Company.premium_status == "active").count()
    trialing = db.query(Company).filter(Company.premium_status == "trialing").count()
    trial_canceled = db.query(Company).filter(
        Company.premium_status == "trialing",
        Company.premium_cancel_at_period_end == True
    ).count()
    cancellations_total = db.query(PremiumCancellation).count()

    return {
        "total_companies": total_companies,
        "premium_total": premium_total,
        "active": active,
        "trialing": trialing,
        "trial_canceled": trial_canceled,
        "cancellations_total": cancellations_total,
    }


@router.get("/premium-cancellations")
async def get_premium_cancellations(
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Liste der Premium-Kündigungen inkl. Stripe-Kündigungsgrund."""
    from app.models.premium_cancellation import PremiumCancellation
    rows = (
        db.query(PremiumCancellation)
        .order_by(PremiumCancellation.updated_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "cancellations": [
            {
                "id": r.id,
                "company_id": r.company_id,
                "company_name": r.company_name,
                "feedback": r.feedback,
                "feedback_label": CANCELLATION_FEEDBACK_LABELS.get(r.feedback, r.feedback),
                "comment": r.comment,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


@router.get("/ai-usage")
async def get_ai_usage(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """KI-Nutzung des Stellengenerators: Anzahl, Tokens und geschätzte Kosten.
    Hinweis: Anthropic stellt kein Rest-Guthaben per API bereit – dies ist der
    selbst gezählte Verbrauch. Das echte Guthaben steht in der Anthropic Console."""
    from app.services.settings_service import get_setting

    count = int(get_setting(db, "ai_job_gen_count", 0) or 0)
    in_tok = int(get_setting(db, "ai_job_gen_input_tokens", 0) or 0)
    out_tok = int(get_setting(db, "ai_job_gen_output_tokens", 0) or 0)

    # Geschätzte Kosten (Claude Haiku 4.5: ~$1 / 1M Input, ~$5 / 1M Output)
    est_cost_usd = round(in_tok / 1_000_000 * 1.0 + out_tok / 1_000_000 * 5.0, 4)

    return {
        "generations": count,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "total_tokens": in_tok + out_tok,
        "estimated_cost_usd": est_cost_usd,
        "console_url": "https://console.anthropic.com/settings/billing",
    }


@router.get("/stats")
async def get_dashboard_stats(
    days: int = Query(7, ge=1, le=365, description="Zeitraum in Tagen"),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Holt Statistiken für das Admin-Dashboard mit wählbarem Zeitraum"""
    
    # Deutsche Zeitzone für korrekte Tagesberechnung
    berlin_tz = ZoneInfo("Europe/Berlin")
    now_berlin = datetime.now(berlin_tz)
    
    # "Heute" in deutscher Zeit = 0:00 Uhr Berlin, konvertiert zu UTC für DB-Abfrage
    today_start_berlin = now_berlin.replace(hour=0, minute=0, second=0, microsecond=0)
    today_start_utc = today_start_berlin.astimezone(timezone.utc).replace(tzinfo=None)
    
    # Wochenstart (7 Tage zurück, 0:00 Uhr Berlin)
    week_start_berlin = (now_berlin - timedelta(days=7)).replace(hour=0, minute=0, second=0, microsecond=0)
    week_start_utc = week_start_berlin.astimezone(timezone.utc).replace(tzinfo=None)
    
    # Monatsstart (30 Tage zurück, 0:00 Uhr Berlin)
    month_start_berlin = (now_berlin - timedelta(days=30)).replace(hour=0, minute=0, second=0, microsecond=0)
    month_start_utc = month_start_berlin.astimezone(timezone.utc).replace(tzinfo=None)
    
    # Zeitraum für gewählte Periode
    # Bei days=1 ("Heute") soll ab heute 0:00 Uhr gezählt werden, nicht ab gestern
    # Daher: days-1 Tage zurück, damit days=1 = heute, days=7 = letzte 7 Tage inkl. heute
    if days == 1:
        # "Heute" = ab heute 0:00 Uhr
        period_start_berlin = now_berlin.replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        # "Letzte X Tage" = ab vor (days-1) Tagen 0:00 Uhr (inkl. heute)
        period_start_berlin = (now_berlin - timedelta(days=days-1)).replace(hour=0, minute=0, second=0, microsecond=0)
    period_start_utc = period_start_berlin.astimezone(timezone.utc).replace(tzinfo=None)
    
    now = datetime.utcnow()

    # IJP-Studenten (Unterportal) komplett aus den JobOn-Benutzerzahlen ausschließen –
    # sie erscheinen ausschließlich im separaten stats["ijp"]-Block.
    ijp_user_ids = db.query(Applicant.user_id).filter(Applicant.portal == "ijp")
    not_ijp = ~User.id.in_(ijp_user_ids)

    # Basis-Statistiken
    stats = {
        "period_days": days,
        "users": {
            "total": db.query(User).filter(not_ijp).count(),
            "applicants": db.query(User).filter(
                User.role == UserRole.APPLICANT,
                not_ijp
            ).count(),
            "companies": db.query(User).filter(User.role == UserRole.COMPANY).count(),
            "active": db.query(User).filter(User.is_active == True, not_ijp).count(),
            "inactive": db.query(User).filter(User.is_active == False, not_ijp).count(),
            "new_in_period": db.query(User).filter(User.created_at >= period_start_utc, not_ijp).count(),
            "logins_in_period": db.query(User).filter(
                User.last_login_at >= period_start_utc,
                User.last_login_at != None,
                not_ijp
            ).count(),
            "logins_today": db.query(User).filter(
                User.last_login_at >= today_start_utc,
                not_ijp
            ).count(),
            "logins_this_week": db.query(User).filter(
                User.last_login_at >= week_start_utc,
                not_ijp
            ).count(),
            "logins_this_month": db.query(User).filter(
                User.last_login_at >= month_start_utc,
                not_ijp
            ).count()
        },
        "jobs": {
            "total": db.query(JobPosting).count(),
            "active": db.query(JobPosting).filter(JobPosting.is_active == True, JobPosting.is_draft == False).count(),
            "drafts": db.query(JobPosting).filter(JobPosting.is_draft == True).count(),
            "archived": db.query(JobPosting).filter(JobPosting.is_active == False, JobPosting.archived_at != None).count(),
            "expired": db.query(JobPosting).filter(
                JobPosting.deadline != None,
                JobPosting.deadline < now.date(),
                JobPosting.is_active == True
            ).count(),
            "new_in_period": db.query(JobPosting).filter(JobPosting.created_at >= period_start_utc).count(),
            "archived_in_period": db.query(JobPosting).filter(JobPosting.archived_at >= period_start_utc).count()
        },
        "applications": {
            "total": db.query(Application).count(),
            "pending": db.query(Application).filter(Application.status == ApplicationStatus.PENDING).count(),
            "accepted": db.query(Application).filter(Application.status == ApplicationStatus.ACCEPTED).count(),
            "rejected": db.query(Application).filter(Application.status == ApplicationStatus.REJECTED).count(),
            "in_review": db.query(Application).filter(Application.status == ApplicationStatus.COMPANY_REVIEW).count(),
            "interview": db.query(Application).filter(Application.status == ApplicationStatus.INTERVIEW_SCHEDULED).count(),
            "new_in_period": db.query(Application).filter(Application.applied_at >= period_start_utc).count(),
            "new_this_week": db.query(Application).filter(
                Application.applied_at >= week_start_utc
            ).count(),
            "accepted_in_period": db.query(Application).filter(
                Application.status == ApplicationStatus.ACCEPTED,
                Application.updated_at >= period_start_utc
            ).count()
        },
        "position_types": {}
    }
    
    # Stellen nach Typ - robuste Abfrage, die nur existierende DB-Werte zählt
    position_counts = db.query(
        JobPosting.position_type,
        func.count(JobPosting.id)
    ).group_by(JobPosting.position_type).all()
    
    # Initialisiere alle bekannten Positionstypen mit 0
    for pos_type in PositionType:
        stats["position_types"][pos_type.value] = 0
    
    # Überschreibe mit tatsächlichen Werten aus der DB
    for pos_type, count in position_counts:
        if pos_type:
            stats["position_types"][pos_type.value] = count
    
    # Löschgründe / Erfolgsstatistik
    from app.models.job_posting import JobDeletionReason, DELETION_REASON_LABELS
    
    deletion_counts = db.query(
        JobPosting.deletion_reason,
        func.count(JobPosting.id)
    ).filter(
        JobPosting.deletion_reason != None
    ).group_by(JobPosting.deletion_reason).all()
    
    deletion_stats = {
        "total_deleted": 0,
        "filled_via_jobon": 0,  # ERFOLGE!
        "filled_via_other": 0,
        "position_cancelled": 0,
        "company_closed": 0,
        "seasonal_end": 0,
        "budget_reasons": 0,
        "expired": 0,  # Deadline abgelaufen
        "other": 0,
        "in_period": {
            "total": 0,
            "filled_via_jobon": 0,
            "expired": 0
        }
    }
    
    for reason, count in deletion_counts:
        if reason:
            deletion_stats["total_deleted"] += count
            deletion_stats[reason.value] = count
    
    # Erfolge im Zeitraum
    period_deletions = db.query(
        JobPosting.deletion_reason,
        func.count(JobPosting.id)
    ).filter(
        JobPosting.deleted_at.isnot(None),
        JobPosting.deleted_at >= period_start_utc,
        JobPosting.deletion_reason.isnot(None)
    ).group_by(JobPosting.deletion_reason).all()
    
    for reason, count in period_deletions:
        if reason:
            deletion_stats["in_period"]["total"] += count
            if reason.value == "filled_via_jobon":
                deletion_stats["in_period"]["filled_via_jobon"] = count
            elif reason.value == "expired":
                deletion_stats["in_period"]["expired"] = count
    
    stats["deletion_reasons"] = deletion_stats
    
    # Erfolgreiche Vermittlungen: zwei Kanäle
    #   1) Angenommene Bewerbungen (Status ACCEPTED)
    #   2) Über JobOn besetzte Stellen (archiviert mit deletion_reason=filled_via_jobon)
    # Für die Erfolgsquote werden die vermittelten Stellen aus beiden Kanälen als
    # distinkte Stellen-IDs vereinigt, damit keine Stelle doppelt zählt.
    accepted_job_ids = {
        row[0] for row in db.query(Application.job_posting_id).filter(
            Application.status == ApplicationStatus.ACCEPTED
        ).distinct().all()
    }
    jobon_job_ids = {
        row[0] for row in db.query(JobPosting.id).filter(
            JobPosting.deletion_reason == JobDeletionReason.FILLED_VIA_JOBON
        ).all()
    }
    placed_jobs_total = len(accepted_job_ids | jobon_job_ids)
    
    total_jobs = stats["jobs"]["total"]
    
    stats["success_rate"] = {
        # Vermittlungen = angenommene Bewerbungen + über JobOn besetzte Stellen
        # (Doppelzählung möglich, falls beide Kanäle denselben Fall betreffen)
        "total_successes": stats["applications"]["accepted"] + deletion_stats["filled_via_jobon"],
        "successes_in_period": (
            stats["applications"]["accepted_in_period"]
            + deletion_stats["in_period"]["filled_via_jobon"]
        ),
        # Erfolgsquote = Anteil der vermittelten Stellen (angenommen oder über JobOn) an allen Stellen
        "success_percentage": round(
            (placed_jobs_total / total_jobs * 100)
            if total_jobs > 0 else 0, 1
        ),
        "accepted_applications": stats["applications"]["accepted"],  # Zusätzlich: Anzahl angenommener Bewerbungen
        # Archivierte Stellen mit "über JobOn besetzt"
        "jobs_filled_via_jobon": deletion_stats["filled_via_jobon"],
        "jobs_filled_in_period": deletion_stats["in_period"]["filled_via_jobon"]
    }

    # ==================== IJP-UNTERPORTAL (getrennt von JobOn) ====================
    # Eigener Block, damit IJP-Studenten & -Vermittlungen im Dashboard klar getrennt
    # von den JobOn-Zahlen erscheinen (und später leicht herauslösbar sind).
    from app.models.job_request import JobRequest, JobRequestStatus

    ijp_applicants_q = db.query(Applicant).filter(Applicant.portal == "ijp")
    ijp_new_registrations = db.query(Applicant).join(
        User, Applicant.user_id == User.id
    ).filter(
        Applicant.portal == "ijp",
        User.created_at >= period_start_utc
    ).count()

    # Vermittlungs-Aufträge (Job-Requests) von IJP-Studenten
    ijp_requests_q = db.query(JobRequest).join(
        Applicant, JobRequest.applicant_id == Applicant.id
    ).filter(Applicant.portal == "ijp")

    placed_statuses = [JobRequestStatus.PLACED, JobRequestStatus.COMPLETED]
    closed_statuses = placed_statuses + [
        JobRequestStatus.REJECTED, JobRequestStatus.IJP_REJECTED,
        JobRequestStatus.CANCELLED, JobRequestStatus.WITHDRAWN
    ]

    stats["ijp"] = {
        "registrations_total": ijp_applicants_q.count(),
        "registrations_in_period": ijp_new_registrations,
        "requests_total": ijp_requests_q.count(),
        "requests_in_period": ijp_requests_q.filter(JobRequest.created_at >= period_start_utc).count(),
        "requests_active": ijp_requests_q.filter(~JobRequest.status.in_(closed_statuses)).count(),
        "placements_total": ijp_requests_q.filter(JobRequest.status.in_(placed_statuses)).count(),
        "placements_in_period": ijp_requests_q.filter(
            JobRequest.status.in_(placed_statuses),
            JobRequest.updated_at >= period_start_utc
        ).count(),
    }

    return stats


@router.get("/email-stats")
async def get_email_stats(
    days: int = Query(30, ge=1, le=365, description="Zeitraum in Tagen"),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Holt E-Mail-Statistiken nach Typ für das Admin-Dashboard"""
    from app.models.email_log import EmailLog
    
    period_start = datetime.utcnow() - timedelta(days=days)
    
    # E-Mail-Typen Labels (deutsch)
    type_labels = {
        "welcome": "Registrierung",
        "password_reset": "Passwort vergessen",
        "application_received": "Bewerbung eingegangen",
        "new_application": "Neue Bewerbung (Firma)",
        "application_status": "Status-Update",
        "job_match": "Passende Stelle",
        "job_digest": "Wöchentlicher Digest",
        "company_pending": "Firma wartet",
        "company_activated": "Firma aktiviert",
        "admin_notification": "Admin-Benachrichtigung",
        "cold_outreach": "Kaltakquise",
        "other": "Sonstige"
    }
    
    # Statistiken nach Typ
    stats_by_type = db.query(
        EmailLog.email_type,
        func.count(EmailLog.id).label("total"),
        func.sum(EmailLog.success).label("success")
    ).filter(
        EmailLog.created_at >= period_start
    ).group_by(EmailLog.email_type).all()
    
    # Ergebnis formatieren
    result = {
        "period_days": days,
        "total_sent": 0,
        "total_success": 0,
        "total_failed": 0,
        "by_type": []
    }
    
    for email_type, total, success in stats_by_type:
        success = success or 0
        failed = total - success
        result["total_sent"] += total
        result["total_success"] += success
        result["total_failed"] += failed
        
        # email_type ist jetzt ein String, nicht mehr ein Enum
        type_str = email_type.lower() if email_type else "other"
        result["by_type"].append({
            "type": type_str,
            "label": type_labels.get(type_str, type_str),
            "total": total,
            "success": success,
            "failed": failed
        })
    
    # Sortieren nach Anzahl
    result["by_type"].sort(key=lambda x: x["total"], reverse=True)
    
    # Letzte 10 E-Mails
    recent_emails = db.query(EmailLog).order_by(
        EmailLog.created_at.desc()
    ).limit(10).all()
    
    def format_datetime_utc(dt):
        """Stellt sicher, dass datetime als UTC ISO-String zurückgegeben wird"""
        if dt is None:
            return None
        # Falls keine Zeitzone, nehme UTC an
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    
    result["recent"] = [
        {
            "type": (e.email_type.lower() if e.email_type else "other"),
            "label": type_labels.get(e.email_type.lower() if e.email_type else "other", "Sonstige"),
            "recipient": e.recipient_email,
            "subject": e.subject,
            "success": e.success == 1,
            "created_at": format_datetime_utc(e.created_at)
        }
        for e in recent_emails
    ]
    
    return result


@router.get("/cold-outreach-stats")
async def get_cold_outreach_stats(
    days: int = Query(30, ge=1, le=365, description="Zeitraum in Tagen"),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Holt Kaltakquise-Statistiken pro Mitarbeiter für das Admin-Dashboard"""
    from app.models.email_log import EmailLog
    
    period_start = datetime.utcnow() - timedelta(days=days)
    
    # Gesamt-Statistik für Kaltakquise
    total_stats = db.query(
        func.count(EmailLog.id).label("total"),
        func.sum(EmailLog.success).label("success")
    ).filter(
        EmailLog.email_type == "cold_outreach",
        EmailLog.created_at >= period_start
    ).first()
    
    total = total_stats.total or 0
    success = total_stats.success or 0
    
    # Statistik pro Mitarbeiter
    by_user = db.query(
        EmailLog.sent_by_user_id,
        User.email,
        func.count(EmailLog.id).label("total"),
        func.sum(EmailLog.success).label("success")
    ).join(
        User, EmailLog.sent_by_user_id == User.id, isouter=True
    ).filter(
        EmailLog.email_type == "cold_outreach",
        EmailLog.created_at >= period_start
    ).group_by(
        EmailLog.sent_by_user_id, User.email
    ).order_by(
        func.count(EmailLog.id).desc()
    ).all()
    
    # Statistik pro Tag (für Chart)
    by_day = db.query(
        func.date(EmailLog.created_at).label("date"),
        func.count(EmailLog.id).label("total")
    ).filter(
        EmailLog.email_type == "cold_outreach",
        EmailLog.created_at >= period_start
    ).group_by(
        func.date(EmailLog.created_at)
    ).order_by(
        func.date(EmailLog.created_at)
    ).all()
    
    return {
        "period_days": days,
        "total": total,
        "success": success,
        "failed": total - success,
        "by_user": [
            {
                "user_id": user_id,
                "email": email or "Unbekannt",
                "total": t,
                "success": s or 0,
                "failed": t - (s or 0)
            }
            for user_id, email, t, s in by_user
        ],
        "by_day": [
            {
                "date": d.isoformat() if d else None,
                "total": t
            }
            for d, t in by_day
        ]
    }


class EmailAttachment(BaseModel):
    filename: str
    content: str  # Base64 encoded
    type: str  # MIME type


class ColdOutreachEmailRequest(BaseModel):
    to: str
    subject: str
    content: str
    is_html: bool = False
    from_email: Optional[str] = "business@jobon.work"
    from_name: Optional[str] = "JobOn"
    attachments: Optional[List[EmailAttachment]] = []
    # None = bisheriges Verhalten (Gmail falls konfiguriert), True = Gmail erzwingen,
    # False = immer über SendGrid mit dem gewählten Absender senden.
    use_gmail: Optional[bool] = None


@router.post("/cold-outreach/send")
async def send_cold_outreach_email(
    request: ColdOutreachEmailRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Sendet eine Kaltakquise-E-Mail mit optionalen Anhängen"""
    from app.models.email_log import EmailLog
    from app.services.email_service import EmailService
    
    email_service = EmailService()
    
    try:
        # E-Mail senden - HTML oder Plain Text
        if request.is_html:
            html_content = request.content
        else:
            # Plain Text zu einfachem HTML konvertieren
            html_content = request.content.replace('\n', '<br>')
            html_content = f"<div style='font-family: Arial, sans-serif;'>{html_content}</div>"
        
        # Anhänge vorbereiten
        attachments_data = None
        if request.attachments:
            attachments_data = [
                {
                    "filename": att.filename,
                    "content": att.content,
                    "type": att.type
                }
                for att in request.attachments
            ]
        
        # Tatsächlichen Absender bestimmen (spiegelt send_outreach): Gmail-SMTP
        # überschreibt den Absender mit dem Gmail-Konto, sonst gewählte Adresse.
        want_gmail = email_service.outreach_smtp_enabled if request.use_gmail is None else bool(request.use_gmail)
        if want_gmail and email_service.outreach_smtp_enabled:
            effective_sender = email_service.outreach_from_email or email_service.outreach_smtp_user
        else:
            effective_sender = request.from_email or "business@jobon.work"

        # Nutzt Gmail-SMTP falls konfiguriert (send_outreach), sonst SendGrid.
        # Anhänge (PDF) funktionieren in beiden Wegen.
        success = email_service.send_outreach(
            to_email=request.to,
            subject=request.subject,
            html_content=html_content,
            attachments=attachments_data,
            from_email=request.from_email or "business@jobon.work",
            from_name=request.from_name or "JobOn",
            email_type="cold_outreach",
            use_gmail=request.use_gmail,
        )

        # Log erstellen
        log = EmailLog(
            email_type="cold_outreach",
            recipient_email=request.to,
            subject=request.subject,
            success=1 if success else 0,
            sent_by_user_id=current_user.id,
            sender_email=effective_sender,
        )
        db.add(log)
        db.commit()

        if success:
            return {"success": True, "message": "E-Mail gesendet"}
        else:
            raise HTTPException(status_code=500, detail="E-Mail konnte nicht gesendet werden")

    except Exception as e:
        # Fehler loggen
        log = EmailLog(
            email_type="cold_outreach",
            recipient_email=request.to,
            subject=request.subject,
            success=0,
            sent_by_user_id=current_user.id,
            sender_email=(request.from_email or "business@jobon.work"),
        )
        db.add(log)
        db.commit()
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/cold-outreach/config")
async def get_cold_outreach_config(
    current_user: User = Depends(require_admin),
):
    """Meldet, ob der Gmail-SMTP-Versand konfiguriert ist (für den UI-Umschalter)."""
    from app.services.email_service import EmailService
    svc = EmailService()
    return {
        "gmail_enabled": bool(getattr(svc, "outreach_smtp_enabled", False)),
        "gmail_from": getattr(svc, "outreach_from_email", "") or getattr(svc, "outreach_smtp_user", "") or "",
        "gmail_from_name": getattr(svc, "outreach_from_name", "") or "",
    }


class CheckRecipientsRequest(BaseModel):
    emails: List[str] = []


@router.post("/cold-outreach/check-recipients")
async def check_cold_outreach_recipients(
    body: CheckRecipientsRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Prüft eine Empfängerliste: normalisiert, entfernt Dubletten/ungültige und
    trennt in 'neu' vs. 'bereits kontaktiert' (anhand des Kaltakquise-Logs)."""
    import re as _re
    from app.models.email_log import EmailLog

    email_re = _re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    seen: set = set()
    cleaned: List[str] = []
    invalid = 0
    dupes = 0
    for raw in (body.emails or []):
        e = (raw or "").strip().lower()
        if not e:
            continue
        if not email_re.match(e):
            invalid += 1
            continue
        if e in seen:
            dupes += 1
            continue
        seen.add(e)
        cleaned.append(e)

    contacted: dict = {}
    if cleaned:
        logs = db.query(
            EmailLog.recipient_email, EmailLog.created_at, EmailLog.sender_email,
        ).filter(
            EmailLog.email_type == "cold_outreach",
            func.lower(EmailLog.recipient_email).in_(cleaned),
        ).order_by(EmailLog.created_at.desc()).all()
        for r in logs:
            key = (r.recipient_email or "").lower()
            if not key:
                continue
            if key not in contacted:
                # erster Treffer = neuester (desc sortiert) -> letzter Absender/Datum
                contacted[key] = {"last": r.created_at, "cnt": 0, "sender": r.sender_email}
            contacted[key]["cnt"] += 1

    new = [e for e in cleaned if e not in contacted]
    already = [
        {"email": e, "last_sent_at": contacted[e]["last"], "times": contacted[e]["cnt"], "last_sender": contacted[e]["sender"]}
        for e in cleaned if e in contacted
    ]
    return {
        "input_count": len(body.emails or []),
        "unique_valid": len(cleaned),
        "invalid": invalid,
        "duplicates_in_list": dupes,
        "new": new,
        "already_contacted": already,
    }


@router.get("/cold-outreach/contacts")
async def search_cold_outreach_contacts(
    search: str = "",
    limit: int = Query(100, ge=1, le=500),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Durchsuchbare Übersicht aller je kontaktierten Kaltakquise-Adressen
    (aggregiert aus dem E-Mail-Log): letzte Kontaktaufnahme + Anzahl."""
    from app.models.email_log import EmailLog

    q = db.query(
        EmailLog.recipient_email, EmailLog.created_at, EmailLog.sender_email, EmailLog.success,
    ).filter(EmailLog.email_type == "cold_outreach")
    if search and search.strip():
        q = q.filter(EmailLog.recipient_email.ilike(f"%{search.strip()}%"))
    rows = q.order_by(EmailLog.created_at.desc()).limit(5000).all()

    agg: dict = {}
    for r in rows:
        key = (r.recipient_email or "").lower()
        if not key:
            continue
        if key not in agg:
            # neuester Eintrag zuerst -> letzter Absender/Datum
            agg[key] = {"email": key, "last_sent_at": r.created_at, "last_sender": r.sender_email, "times": 0, "successful": 0}
        agg[key]["times"] += 1
        if r.success:
            agg[key]["successful"] += 1

    contacts = list(agg.values())[:limit]
    return {"contacts": contacts, "count": len(contacts)}


class ImportSentRequest(BaseModel):
    emails: List[str] = []
    sender_email: str
    subject: Optional[str] = "(Import: bereits gesendet)"
    sent_at: Optional[str] = None  # ISO-Datum, optional


@router.post("/cold-outreach/import-sent")
async def import_sent_cold_outreach(
    body: ImportSentRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Trägt bereits (außerhalb des Tools) versendete Adressen als 'kontaktiert'
    ins Kaltakquise-Log ein – inkl. tatsächlichem Absender – damit der
    Dubletten-Check sie kennt."""
    import re as _re
    from datetime import datetime as _dt
    from app.models.email_log import EmailLog

    sender = (body.sender_email or "").strip().lower()
    if not sender:
        raise HTTPException(status_code=400, detail="Absender-E-Mail ist erforderlich")

    when = None
    if body.sent_at:
        try:
            when = _dt.fromisoformat(body.sent_at)
        except Exception:
            when = None

    email_re = _re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    seen: set = set()
    added = 0
    skipped = 0
    invalid = 0
    for raw in (body.emails or []):
        e = (raw or "").strip().lower()
        if not e:
            continue
        if not email_re.match(e):
            invalid += 1
            continue
        if e in seen:
            continue
        seen.add(e)
        exists = db.query(EmailLog.id).filter(
            EmailLog.email_type == "cold_outreach",
            func.lower(EmailLog.recipient_email) == e,
        ).first()
        if exists:
            skipped += 1
            continue
        kwargs = dict(
            email_type="cold_outreach",
            recipient_email=e,
            subject=(body.subject or "(Import)")[:500],
            success=1,
            sent_by_user_id=current_user.id,
            sender_email=sender,
        )
        if when:
            kwargs["created_at"] = when
        db.add(EmailLog(**kwargs))
        added += 1
    db.commit()
    return {"added": added, "skipped_existing": skipped, "invalid": invalid}


@router.get("/users")
async def list_users(
    role: Optional[UserRole] = None,
    search: Optional[str] = None,
    portal: Optional[str] = None,  # "jobon" | "ijp" – filtert nach Portal-Zugehörigkeit
    sort_by: Optional[str] = Query("created_at", description="Sortierfeld: email, role, created_at, last_login_at, is_active"),
    sort_dir: Optional[str] = Query("desc", description="Sortierrichtung: asc oder desc"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Listet alle Benutzer mit serverseitiger Sortierung"""
    query = db.query(User)

    if role:
        query = query.filter(User.role == role)

    if search:
        query = query.filter(User.email.ilike(f"%{search}%"))

    # Portal-Filter: IJP-Studenten vs. normales JobOn
    ijp_user_ids = db.query(Applicant.user_id).filter(Applicant.portal == "ijp")
    if portal == "ijp":
        query = query.filter(User.id.in_(ijp_user_ids))
    elif portal == "jobon":
        query = query.filter(~User.id.in_(ijp_user_ids))

    total = query.count()
    
    # Serverseitige Sortierung mit korrekter NULL-Behandlung
    sort_column = getattr(User, sort_by, User.created_at)
    if sort_dir == "asc":
        # Bei aufsteigend: NULL-Werte ans Ende (z.B. "Noch nie" bei last_login_at)
        query = query.order_by(sort_column.asc().nullslast())
    else:
        # Bei absteigend: NULL-Werte ans Ende
        query = query.order_by(sort_column.desc().nullslast())
    
    users = query.offset(skip).limit(limit).all()
    
    result = []
    for user in users:
        user_data = {
            "id": user.id,
            "email": user.email,
            "role": user.role,
            "is_active": user.is_active,
            "created_at": user.created_at,
            "last_login_at": user.last_login_at,
            "portal": "jobon"  # Default; für IJP-Studenten unten überschrieben
        }

        # Zusätzliche Daten je nach Rolle
        if user.role == UserRole.APPLICANT:
            applicant = db.query(Applicant).filter(Applicant.user_id == user.id).first()
            if applicant:
                user_data["applicant_id"] = applicant.id
                user_data["name"] = f"{applicant.first_name} {applicant.last_name}"
                user_data["position_type"] = applicant.position_type
                user_data["portal"] = getattr(applicant, "portal", "jobon") or "jobon"
                # Herkunft/Partner-Quelle – schon ab Registrierung sichtbar + editierbar (vor dem Auftrag)
                user_data["invite_source"] = getattr(applicant, "invite_source", None)
                user_data["invite_source_country"] = getattr(applicant, "invite_source_country", None)
                user_data["partner_edit_override"] = bool(getattr(applicant, "partner_edit_override", False))
        elif user.role == UserRole.COMPANY:
            company = db.query(Company).filter(Company.user_id == user.id).first()
            if company:
                user_data["name"] = company.company_name
                user_data["company_id"] = company.id
                user_data["is_premium"] = bool(company.is_premium)

        result.append(user_data)
    
    return {"total": total, "users": result}


@router.put("/users/{user_id}/toggle-active")
async def toggle_user_active(
    user_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Aktiviert/Deaktiviert einen Benutzer. Bei Firmen wird eine Aktivierungs-E-Mail gesendet."""
    from app.services.email_service import email_service
    
    user = db.query(User).filter(User.id == user_id).first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Benutzer nicht gefunden"
        )
    
    if user.id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Sie können sich nicht selbst deaktivieren"
        )
    
    was_inactive = not user.is_active
    user.is_active = not user.is_active
    db.commit()

    # Wenn eine FIRMA deaktiviert wird: ihre aktiven Stellen ebenfalls deaktivieren,
    # sonst bleiben sie öffentlich sichtbar / in der Sitemap.
    if not user.is_active and user.role == UserRole.COMPANY:
        _company = db.query(Company).filter(Company.user_id == user.id).first()
        if _company:
            from app.models.job_posting import JobPosting
            db.query(JobPosting).filter(
                JobPosting.company_id == _company.id,
                JobPosting.is_active == True
            ).update({JobPosting.is_active: False}, synchronize_session=False)
            db.commit()

    # Wenn eine FIRMA aktiviert wird, sende Aktivierungs-E-Mail
    if user.is_active and was_inactive and user.role == UserRole.COMPANY:
        company = db.query(Company).filter(Company.user_id == user.id).first()
        if company:
            email_service.send_company_activated(
                to_email=user.email,
                company_name=company.company_name
            )
    
    return {"message": f"Benutzer {'aktiviert' if user.is_active else 'deaktiviert'}", "is_active": user.is_active}


@router.put("/users/{user_id}/toggle-premium")
async def toggle_company_premium(
    user_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Schaltet den Premium-Status einer Firma an/aus."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user or user.role != UserRole.COMPANY:
        raise HTTPException(status_code=404, detail="Firma nicht gefunden")

    company = db.query(Company).filter(Company.user_id == user.id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Firmenprofil nicht gefunden")

    company.is_premium = not bool(company.is_premium)
    db.commit()
    return {"message": f"Premium {'aktiviert' if company.is_premium else 'deaktiviert'}", "is_premium": company.is_premium}


@router.post("/users/{user_id}/reset-stripe")
async def reset_company_stripe(
    user_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Setzt alle Stripe-Felder einer Firma zurück (z.B. um Test-Daten zu entfernen).
    is_premium bleibt unangetastet – das steuerst du separat über den Premium-Toggle."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user or user.role != UserRole.COMPANY:
        raise HTTPException(status_code=404, detail="Firma nicht gefunden")

    company = db.query(Company).filter(Company.user_id == user.id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Firmenprofil nicht gefunden")

    company.stripe_customer_id = None
    company.stripe_subscription_id = None
    company.premium_status = None
    company.premium_until = None
    company.premium_cancel_at_period_end = False
    db.commit()
    return {"message": "Stripe-Daten zurückgesetzt"}


@router.get("/jobs")
async def list_all_jobs(
    is_active: Optional[bool] = None,
    position_type: Optional[PositionType] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Listet alle Stellenangebote für Admin (ohne gelöschte – die haben eine eigene Ansicht)"""
    query = db.query(JobPosting).filter(JobPosting.deletion_reason.is_(None))

    if is_active is not None:
        query = query.filter(JobPosting.is_active == is_active)
    
    if position_type:
        query = query.filter(JobPosting.position_type == position_type)
    
    total = query.count()
    jobs = query.order_by(JobPosting.created_at.desc()).offset(skip).limit(limit).all()
    
    from app.models.job_interaction import JobInteraction, InteractionType

    result = []
    for job in jobs:
        company = db.query(Company).filter(Company.id == job.company_id).first()
        app_count = db.query(Application).filter(Application.job_posting_id == job.id).count()
        like_count = db.query(JobInteraction).filter(
            JobInteraction.job_posting_id == job.id,
            JobInteraction.interaction_type == InteractionType.LIKE
        ).count()

        result.append({
            "id": job.id,
            "title": job.title,
            "slug": job.slug,
            "position_type": job.position_type,
            "location": job.location,
            "is_active": job.is_active,
            "is_external": job.is_external or False,
            "enrichment_source": job.enrichment_source,
            "created_at": job.created_at,
            "company_name": company.company_name if company else "Unbekannt",
            "application_count": app_count,
            "view_count": job.view_count or 0,
            "like_count": like_count,
            "external_click_count": job.external_click_count or 0,
            "email_click_count": job.email_click_count or 0,
            "phone_click_count": job.phone_click_count or 0,
            "available_languages": job.available_languages or ["de"]
        })
    
    return {"total": total, "jobs": result}


@router.get("/archived-jobs")
async def list_archived_jobs(
    reason: Optional[str] = None,
    limit: int = Query(200, ge=1, le=500),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Detail-Liste archivierter Stellen inkl. Grund (z.B. 'über JobOn besetzt').

    Optionaler Filter nach deletion_reason. Neueste zuerst.
    """
    from app.models.job_posting import JobDeletionReason, DELETION_REASON_LABELS

    query = db.query(JobPosting).filter(JobPosting.deletion_reason.isnot(None))
    if reason:
        try:
            query = query.filter(JobPosting.deletion_reason == JobDeletionReason(reason))
        except ValueError:
            pass

    jobs = query.order_by(
        func.coalesce(JobPosting.deleted_at, JobPosting.archived_at).desc()
    ).limit(limit).all()

    result = []
    for job in jobs:
        company = db.query(Company).filter(Company.id == job.company_id).first()
        app_count = db.query(Application).filter(
            Application.job_posting_id == job.id
        ).count()
        result.append({
            "id": job.id,
            "title": job.title,
            "location": job.location,
            "view_count": job.view_count or 0,
            "company_name": (
                company.company_name if company
                else (job.external_employer_name or "Unbekannt")
            ),
            "is_external": job.is_external or False,
            "deletion_reason": job.deletion_reason.value if job.deletion_reason else None,
            "deletion_reason_label": DELETION_REASON_LABELS.get(job.deletion_reason)
            if job.deletion_reason else None,
            "deletion_reason_note": job.deletion_reason_note,
            "deleted_at": job.deleted_at or job.archived_at,
            "application_count": app_count,
        })

    return {"jobs": result, "total": len(result)}


@router.get("/jobs/{job_id}")
async def admin_get_job(
    job_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Gibt vollständige Job-Daten zurück — auch inaktive/Entwurf-Stellen."""
    job = db.query(JobPosting).filter(JobPosting.id == job_id).first()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stelle nicht gefunden")

    company = job.company
    return {
        "id": job.id,
        "title": job.title,
        "description": job.description,
        "tasks": job.tasks,
        "requirements": job.requirements,
        "benefits": job.benefits,
        "location": job.location,
        "address": job.address,
        "postal_code": job.postal_code,
        "contact_person": job.contact_person,
        "contact_phone": job.contact_phone,
        "contact_email": job.contact_email,
        "employment_type": job.employment_type.value if job.employment_type else None,
        "position_type": job.position_type.value if job.position_type else None,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "salary_type": job.salary_type,
        "start_date": job.start_date.isoformat() if job.start_date else None,
        "end_date": job.end_date.isoformat() if job.end_date else None,
        "deadline": job.deadline.isoformat() if job.deadline else None,
        "remote_possible": job.remote_possible,
        "accommodation_provided": job.accommodation_provided,
        "external_employer_name": job.external_employer_name,
        "external_url": job.external_url,
        "external_source": job.external_source,
        "is_active": job.is_active,
        "is_draft": job.is_draft,
        "company_name": company.company_name if company else None,
        "country": job.country or "DE",
        "work_authorization_requirement": getattr(job, "work_authorization_requirement", "not_relevant") or "not_relevant",
        "german_required": job.german_required.value if job.german_required else "none",
        "english_required": job.english_required.value if job.english_required else "none",
        "german_importance": getattr(job, "german_importance", "required") or "required",
        "english_importance": getattr(job, "english_importance", "required") or "required",
        "translations": job.translations or {},
        "available_languages": job.available_languages or ["de"],
    }


@router.delete("/jobs/{job_id}")
async def admin_delete_job(
    job_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Löscht ein Stellenangebot (Admin)"""
    job = db.query(JobPosting).filter(JobPosting.id == job_id).first()
    
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stellenangebot nicht gefunden"
        )
    
    # Bewerbungen löschen
    db.query(Application).filter(Application.job_posting_id == job_id).delete()
    
    db.delete(job)
    db.commit()
    
    return {"message": "Stellenangebot gelöscht"}


class AdminUpdateJobRequest(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    tasks: Optional[str] = None
    requirements: Optional[str] = None
    benefits: Optional[str] = None
    translations: Optional[dict] = None
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    salary_type: Optional[str] = None
    location: Optional[str] = None
    address: Optional[str] = None
    postal_code: Optional[str] = None
    country: Optional[str] = None  # DE | AT | CH
    available_languages: Optional[list] = None
    work_authorization_requirement: Optional[str] = None  # required|support_offered|not_relevant
    contact_person: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    employment_type: Optional[str] = None
    position_type: Optional[str] = None
    start_date: Optional[str] = None   # ISO date string
    end_date: Optional[str] = None
    deadline: Optional[str] = None
    remote_possible: Optional[bool] = None
    accommodation_provided: Optional[bool] = None
    external_employer_name: Optional[str] = None
    external_url: Optional[str] = None
    is_active: Optional[bool] = None
    is_draft: Optional[bool] = None
    german_required: Optional[str] = None   # none|a1|a2|b1|b2|c1|c2|native
    english_required: Optional[str] = None  # none|a1|a2|b1|b2|c1|c2|native
    german_importance: Optional[str] = None   # required|desirable|optional
    english_importance: Optional[str] = None


@router.put("/jobs/{job_id}")
async def admin_update_job(
    job_id: int,
    request: AdminUpdateJobRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Aktualisiert ein Stellenangebot (Admin - für Formatierungskorrekturen)"""
    job = db.query(JobPosting).filter(JobPosting.id == job_id).first()

    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stellenangebot nicht gefunden"
        )

    was_active = job.is_active

    # Einfache Textfelder
    for field in ("title", "description", "tasks", "requirements", "benefits",
                  "location", "address", "postal_code", "country", "contact_person",
                  "contact_phone", "contact_email", "external_employer_name",
                  "external_url", "translations", "available_languages",
                  "work_authorization_requirement"):
        val = getattr(request, field, None)
        if val is not None:
            setattr(job, field, val)

    # Felder die explizit None sein dürfen (Löschen)
    for field in ("salary_min", "salary_max", "salary_type", "employment_type",
                  "position_type", "remote_possible", "accommodation_provided"):
        if field in request.model_fields_set:
            setattr(job, field, getattr(request, field))

    # Datums-Felder (ISO string → date)
    from datetime import date as _date
    for field in ("start_date", "end_date", "deadline"):
        if field in request.model_fields_set:
            raw = getattr(request, field)
            if raw:
                try:
                    setattr(job, field, _date.fromisoformat(raw))
                except ValueError:
                    pass
            else:
                setattr(job, field, None)

    # Sprachanforderungen
    from app.models.job_posting import RequiredLanguageLevel
    if request.german_required is not None:
        try:
            job.german_required = RequiredLanguageLevel(request.german_required) if request.german_required != "none" else None
        except ValueError:
            pass
    if request.english_required is not None:
        try:
            job.english_required = RequiredLanguageLevel(request.english_required) if request.english_required != "none" else None
        except ValueError:
            pass
    if request.german_importance is not None:
        job.german_importance = request.german_importance
    if request.english_importance is not None:
        job.english_importance = request.english_importance

    # Aktivierung / Draft
    if request.is_draft is not None:
        job.is_draft = request.is_draft
    if request.is_active is not None:
        job.is_active = request.is_active
        if request.is_active:
            job.is_draft = False
        if request.is_active and job.published_at is None:
            job.published_at = datetime.utcnow()

    job.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(job)

    # Slug aktualisieren falls Titel geändert
    if request.title is not None:
        from app.api.jobs import update_job_slug
        update_job_slug(job, db)

    # Bewerber benachrichtigen wenn Job jetzt aktiv ist (und vorher nicht war)
    if request.is_active and not was_active:
        try:
            from app.services.job_notification_service import notify_applicants_about_new_job
            notify_applicants_about_new_job(job, db)
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning(f"Bewerber-Benachrichtigung fehlgeschlagen: {exc}")

    return {"message": "Stellenangebot aktualisiert", "id": job.id}


# ========== PREMIUM: HERVORGEHOBENE ANZEIGEN ==========

class FeaturedJobRequest(BaseModel):
    is_featured: bool
    featured_days: Optional[int] = None  # Anzahl Tage (None = unbegrenzt)


@router.put("/jobs/{job_id}/featured")
async def toggle_featured_job(
    job_id: int,
    request: FeaturedJobRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Aktiviert/Deaktiviert die Hervorhebung einer Stelle (Admin only)"""
    job = db.query(JobPosting).filter(JobPosting.id == job_id).first()
    
    if not job:
        raise HTTPException(status_code=404, detail="Stellenangebot nicht gefunden")
    
    job.is_featured = request.is_featured
    job.featured_by_admin = True
    
    if request.is_featured:
        job.featured_approved_at = datetime.utcnow()
        if request.featured_days:
            job.featured_until = datetime.utcnow() + timedelta(days=request.featured_days)
        else:
            job.featured_until = None  # Unbegrenzt
    else:
        job.featured_until = None
        job.featured_approved_at = None
    
    db.commit()
    
    return {
        "message": f"Stelle {'hervorgehoben' if request.is_featured else 'Hervorhebung entfernt'}",
        "is_featured": job.is_featured,
        "featured_until": job.featured_until.isoformat() if job.featured_until else None
    }


@router.get("/jobs/featured")
async def list_featured_jobs(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Listet alle hervorgehobenen Stellen"""
    jobs = db.query(JobPosting).filter(
        JobPosting.is_featured == True
    ).order_by(JobPosting.featured_approved_at.desc()).all()
    
    return [{
        "id": j.id,
        "title": j.title,
        "company_name": j.company.company_name if j.company else j.external_employer_name,
        "is_featured": j.is_featured,
        "featured_until": j.featured_until.isoformat() if j.featured_until else None,
        "featured_by_admin": j.featured_by_admin,
        "is_active": j.is_active
    } for j in jobs]


@router.get("/applications")
async def list_all_applications(
    status_filter: Optional[ApplicationStatus] = None,
    position_type: Optional[PositionType] = None,
    invite_source: Optional[str] = None,
    search: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Listet alle Bewerbungen für Admin mit erweiterten Filtern"""
    query = db.query(Application).join(Applicant).join(JobPosting)
    # IJP-Bewerber sind nicht Teil des normalen JobOn-Bewerbungsflusses
    query = query.filter(Applicant.portal != "ijp")

    if status_filter:
        query = query.filter(Application.status == status_filter)
    
    if position_type:
        query = query.filter(JobPosting.position_type == position_type)

    if invite_source:
        query = query.filter(Applicant.invite_source.ilike(f"%{invite_source}%"))
    
    if search:
        search_term = f"%{search}%"
        query = query.filter(
            (Applicant.first_name.ilike(search_term)) |
            (Applicant.last_name.ilike(search_term)) |
            (JobPosting.title.ilike(search_term))
        )
    
    total = query.count()
    applications = query.order_by(Application.applied_at.desc()).offset(skip).limit(limit).all()
    
    result = []
    for app in applications:
        applicant = db.query(Applicant).filter(Applicant.id == app.applicant_id).first()
        applicant_user = db.query(User).filter(User.id == applicant.user_id).first() if applicant else None
        job = db.query(JobPosting).filter(JobPosting.id == app.job_posting_id).first()
        company = db.query(Company).filter(Company.id == job.company_id).first() if job else None
        doc_count = db.query(Document).filter(Document.applicant_id == applicant.id).count() if applicant else 0
        
        result.append({
            "id": app.id,
            "status": app.status.value,
            "status_label": APPLICATION_STATUS_LABELS.get(app.status, app.status.value),
            "status_color": APPLICATION_STATUS_COLORS.get(app.status, "gray"),
            "applied_at": app.applied_at,
            "updated_at": app.updated_at,
            "applicant_id": applicant.id if applicant else None,
            "applicant_name": f"{applicant.first_name} {applicant.last_name}" if applicant else "Unbekannt",
            "applicant_email": applicant_user.email if applicant_user else None,
            "applicant_phone": applicant.phone if applicant else None,
            # Stellenart der STELLE (nicht des Bewerber-Profils) – das ist die Spalte "Stellenart"
            "position_type": job.position_type.value if job and job.position_type else None,
            "applicant_position_type": applicant.position_type.value if applicant and applicant.position_type else None,
            "invite_source": applicant.invite_source if applicant else None,
            "invite_source_country": applicant.invite_source_country if applicant else None,
            "job_id": job.id if job else None,
            "job_title": job.title if job else "Unbekannt",
            "company_name": company.company_name if company else "Unbekannt",
            "document_count": doc_count,
            "admin_notes": app.admin_notes,
        })
    
    return {"total": total, "applications": result}


@router.get("/applications/invite-sources")
async def get_invite_sources(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Gibt alle verwendeten Einladungsquellen zurück"""
    sources = db.query(Applicant.invite_source).filter(
        Applicant.invite_source.isnot(None)
    ).distinct().all()
    
    return {
        "sources": [s[0] for s in sources if s[0]]
    }


@router.get("/applications/{application_id}")
async def get_application_details(
    application_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Holt detaillierte Informationen zu einer Bewerbung inkl. Bewerber und Dokumente"""
    app = db.query(Application).filter(Application.id == application_id).first()
    if not app:
        raise HTTPException(status_code=404, detail="Bewerbung nicht gefunden")
    
    applicant = db.query(Applicant).filter(Applicant.id == app.applicant_id).first()
    applicant_user = db.query(User).filter(User.id == applicant.user_id).first() if applicant else None
    job = db.query(JobPosting).filter(JobPosting.id == app.job_posting_id).first()
    company = db.query(Company).filter(Company.id == job.company_id).first() if job else None
    documents = db.query(Document).filter(Document.applicant_id == applicant.id).all() if applicant else []
    
    return {
        "application": {
            "id": app.id,
            "status": app.status.value,
            "status_label": APPLICATION_STATUS_LABELS.get(app.status, app.status.value),
            "applicant_message": app.applicant_message,
            "company_notes": app.company_notes,
            "admin_notes": app.admin_notes,
            "applied_at": app.applied_at,
            "updated_at": app.updated_at,
        },
        "applicant": {
            "id": applicant.id if applicant else None,
            "first_name": applicant.first_name if applicant else None,
            "last_name": applicant.last_name if applicant else None,
            "email": applicant_user.email if applicant_user else None,
            "phone": applicant.phone if applicant else None,
            "date_of_birth": applicant.date_of_birth if applicant else None,
            "nationality": applicant.nationality if applicant else None,
            "position_type": applicant.position_type.value if applicant and applicant.position_type else None,
            "address": {
                "street": applicant.street if applicant else None,
                "house_number": applicant.house_number if applicant else None,
                "postal_code": applicant.postal_code if applicant else None,
                "city": applicant.city if applicant else None,
                "country": applicant.country if applicant else None,
            },
            "german_level": applicant.german_level.value if applicant and applicant.german_level else None,
            "english_level": applicant.english_level.value if applicant and applicant.english_level else None,
            "work_experience_years": applicant.work_experience_years if applicant else None,
            "university_name": applicant.university_name if applicant else None,
            "field_of_study": applicant.field_of_study if applicant else None,
        },
        "job": {
            "id": job.id if job else None,
            "title": job.title if job else None,
            "position_type": job.position_type.value if job and job.position_type else None,
            "company_name": company.company_name if company else None,
        },
        "documents": [
            {
                "id": doc.id,
                "document_type": doc.document_type.value,
                "original_name": doc.original_name,
                "file_path": doc.file_path,
                "file_size": doc.file_size,
                "uploaded_at": doc.uploaded_at,
            }
            for doc in documents
        ]
    }


@router.get("/applications/{application_id}/match-breakdown")
async def get_application_match_breakdown(
    application_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Zeigt dem Admin, wie sich der Matching-Score zusammensetzt (inkl. CV-Analyse)."""
    from app.services.matching_service import calculate_match_score

    app = db.query(Application).filter(Application.id == application_id).first()
    if not app:
        raise HTTPException(status_code=404, detail="Bewerbung nicht gefunden")
    applicant = db.query(Applicant).filter(Applicant.id == app.applicant_id).first()
    job = db.query(JobPosting).filter(JobPosting.id == app.job_posting_id).first()
    if not applicant or not job:
        raise HTTPException(status_code=404, detail="Bewerber oder Stelle nicht gefunden")

    result = calculate_match_score(applicant, job, db=db, include_admin_details=True)
    # max_scores (inkl. dynamischem Positionstyp-Gewicht) kommt aus calculate_match_score
    result["stored_score"] = app.match_score
    return result


class UpdateApplicationStatusRequest(BaseModel):
    status: ApplicationStatus
    admin_notes: Optional[str] = None


@router.put("/applications/{application_id}/status")
async def update_application_status(
    application_id: int,
    data: UpdateApplicationStatusRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Aktualisiert den Status einer Bewerbung (Admin)"""
    app = db.query(Application).filter(Application.id == application_id).first()
    if not app:
        raise HTTPException(status_code=404, detail="Bewerbung nicht gefunden")
    
    old_status = app.status
    app.status = data.status
    if data.admin_notes is not None:
        app.admin_notes = data.admin_notes
    
    db.commit()
    db.refresh(app)
    
    # E-Mail an Bewerber senden bei Statusänderung
    if data.status != old_status:
        applicant = db.query(Applicant).filter(Applicant.id == app.applicant_id).first()
        applicant_user = db.query(User).filter(User.id == applicant.user_id).first() if applicant else None
        job = db.query(JobPosting).filter(JobPosting.id == app.job_posting_id).first()
        
        if applicant_user and job:
            from app.services.email_service import email_service
            email_service.send_application_status_update(
                to_email=applicant_user.email,
                applicant_name=f"{applicant.first_name} {applicant.last_name}",
                job_title=job.title,
                company_name="IJP Portal",
                new_status=data.status.value,
                lang=(applicant_user.preferred_language or "de")
            )
    
    return {
        "message": "Status aktualisiert",
        "status": app.status.value,
        "status_label": APPLICATION_STATUS_LABELS.get(app.status, app.status.value)
    }


@router.get("/applications/export/csv")
async def export_applications_csv(
    status_filter: Optional[ApplicationStatus] = None,
    position_type: Optional[PositionType] = None,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Exportiert Bewerbungen als CSV"""
    from fastapi.responses import StreamingResponse
    import csv
    import io
    
    query = db.query(Application).join(Applicant).join(JobPosting)
    # IJP-Bewerber sind nicht Teil des normalen JobOn-Bewerbungsflusses
    query = query.filter(Applicant.portal != "ijp")

    if status_filter:
        query = query.filter(Application.status == status_filter)
    if position_type:
        query = query.filter(Applicant.position_type == position_type)
    
    applications = query.order_by(Application.applied_at.desc()).all()
    
    # CSV erstellen
    output = io.StringIO()
    writer = csv.writer(output, delimiter=';')
    
    # Header
    writer.writerow([
        'ID', 'Bewerbungsdatum', 'Status', 'Vorname', 'Nachname', 'E-Mail', 'Telefon',
        'Geburtsdatum', 'Nationalität', 'Stellenart', 'Stadt', 'Land',
        'Deutschkenntnisse', 'Englischkenntnisse', 'Stellentitel', 'Unternehmen', 'Notizen'
    ])
    
    for app in applications:
        applicant = db.query(Applicant).filter(Applicant.id == app.applicant_id).first()
        applicant_user = db.query(User).filter(User.id == applicant.user_id).first() if applicant else None
        job = db.query(JobPosting).filter(JobPosting.id == app.job_posting_id).first()
        company = db.query(Company).filter(Company.id == job.company_id).first() if job else None
        
        writer.writerow([
            app.id,
            app.applied_at.strftime('%d.%m.%Y %H:%M') if app.applied_at else '',
            APPLICATION_STATUS_LABELS.get(app.status, app.status.value),
            _csv_safe(applicant.first_name if applicant else ''),
            _csv_safe(applicant.last_name if applicant else ''),
            _csv_safe(applicant_user.email if applicant_user else ''),
            _csv_safe(applicant.phone if applicant else ''),
            applicant.date_of_birth.strftime('%d.%m.%Y') if applicant and applicant.date_of_birth else '',
            _csv_safe(applicant.nationality if applicant else ''),
            applicant.position_type.value if applicant and applicant.position_type else '',
            _csv_safe(applicant.city if applicant else ''),
            _csv_safe(applicant.country if applicant else ''),
            applicant.german_level.value if applicant and applicant.german_level else '',
            applicant.english_level.value if applicant and applicant.english_level else '',
            _csv_safe(job.title if job else ''),
            _csv_safe(company.company_name if company else ''),
            _csv_safe(app.admin_notes or '')
        ])
    
    output.seek(0)
    
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=bewerbungen_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"}
    )


@router.get("/applicants/{applicant_id}/documents")
async def get_applicant_documents(
    applicant_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Listet alle Dokumente eines Bewerbers"""
    applicant = db.query(Applicant).filter(Applicant.id == applicant_id).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Bewerber nicht gefunden")
    
    documents = db.query(Document).filter(Document.applicant_id == applicant_id).all()
    
    return {
        "applicant": {
            "id": applicant.id,
            "name": f"{applicant.first_name} {applicant.last_name}"
        },
        "documents": [
            {
                "id": doc.id,
                "document_type": doc.document_type.value,
                "original_name": doc.original_name,
                "file_path": doc.file_path,
                "file_size": doc.file_size,
                "uploaded_at": doc.uploaded_at,
            }
            for doc in documents
        ]
    }


@router.get("/applicants/{applicant_id}/documents/download-all")
async def download_all_documents(
    applicant_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Erstellt ein ZIP-Archiv mit allen Dokumenten eines Bewerbers"""
    from fastapi.responses import StreamingResponse
    import zipfile
    import io
    import os
    from app.core.config import settings
    
    applicant = db.query(Applicant).filter(Applicant.id == applicant_id).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Bewerber nicht gefunden")
    
    documents = db.query(Document).filter(Document.applicant_id == applicant_id).all()
    
    if not documents:
        raise HTTPException(status_code=404, detail="Keine Dokumente vorhanden")
    
    # ZIP erstellen
    zip_buffer = io.BytesIO()
    files_added = 0
    
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
        for doc in documents:
            # Baue den vollständigen Pfad: uploads/{applicant_id}/{filename}
            full_path = os.path.join(settings.UPLOAD_DIR, str(applicant_id), doc.file_name)
            
            if os.path.exists(full_path):
                archive_name = f"{doc.document_type.value}_{doc.original_name}"
                zip_file.write(full_path, archive_name)
                files_added += 1
            elif os.path.exists(doc.file_path):
                # Fallback: Versuche den gespeicherten Pfad direkt
                archive_name = f"{doc.document_type.value}_{doc.original_name}"
                zip_file.write(doc.file_path, archive_name)
                files_added += 1
    
    if files_added == 0:
        raise HTTPException(status_code=404, detail="Keine Dateien auf dem Server gefunden")
    from app.services import download_monitor
    download_monitor.record(*download_monitor.actor_for_user(current_user),
                            applicant_id=applicant_id, kind="zip", file_count=files_added)
    
    zip_buffer.seek(0)
    filename = f"dokumente_{applicant.first_name}_{applicant.last_name}_{datetime.now().strftime('%Y%m%d')}.zip"
    
    return StreamingResponse(
        iter([zip_buffer.getvalue()]),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.get("/applicants")
async def list_all_applicants(
    position_type: Optional[PositionType] = None,
    search: Optional[str] = None,
    invite_source: Optional[str] = None,  # Filter nach Einladungsquelle
    portal: str = "jobon",  # "jobon" (Default), "ijp" = IJP-Sektion, "all" = beides
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Listet alle Bewerber mit Filtern. Default zeigt nur JobOn-Bewerber (IJP separat)."""
    query = db.query(Applicant)

    if portal == "ijp":
        query = query.filter(Applicant.portal == "ijp")
    elif portal != "all":
        query = query.filter(Applicant.portal != "ijp")

    if position_type:
        query = query.filter(Applicant.position_type == position_type)

    if search:
        search_term = f"%{search}%"
        query = query.filter(
            (Applicant.first_name.ilike(search_term)) |
            (Applicant.last_name.ilike(search_term))
        )

    if invite_source:
        query = query.filter(Applicant.invite_source.ilike(f"%{invite_source}%"))

    total = query.count()
    applicants = query.order_by(Applicant.id.desc()).offset(skip).limit(limit).all()
    
    result = []
    for applicant in applicants:
        user = db.query(User).filter(User.id == applicant.user_id).first()
        app_count = db.query(Application).filter(Application.applicant_id == applicant.id).count()
        doc_count = db.query(Document).filter(Document.applicant_id == applicant.id).count()
        
        result.append({
            "id": applicant.id,
            "first_name": applicant.first_name,
            "last_name": applicant.last_name,
            "email": user.email if user else None,
            "phone": applicant.phone,
            "position_type": applicant.position_type.value if applicant.position_type else None,
            "nationality": applicant.nationality,
            "city": applicant.city,
            "application_count": app_count,
            "document_count": doc_count,
            "invite_source": applicant.invite_source,
            "invite_source_country": applicant.invite_source_country,
        })
    
    return {"total": total, "applicants": result}


class UpdateApplicantSourceRequest(BaseModel):
    invite_source: Optional[str] = None  # leer/None = direkt (keine Quelle)


@router.patch("/applicants/{applicant_id}/source")
async def update_applicant_source(
    applicant_id: int,
    data: UpdateApplicantSourceRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Setzt/korrigiert die Quelle (Partner) eines Bewerbers nachträglich.

    invite_source muss exakt dem partner_source eines Partner-Links entsprechen,
    damit der Bewerber in der Partner-Ansicht erscheint. Leerer Wert = direkt.
    """
    applicant = db.query(Applicant).filter(Applicant.id == applicant_id).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Bewerber nicht gefunden")

    source = (data.invite_source or "").strip() or None
    applicant.invite_source = source
    if source is None:
        # Auf "direkt" zurücksetzen: auch Token-Verknüpfung und Land entfernen
        applicant.invite_source_country = None
        applicant.invite_token_id = None
    else:
        # Manuelle Zuordnung: ggf. Land vom passenden Partner-Link übernehmen entfällt
        # (Partner-Links haben kein Land); Token-Verknüpfung lösen, da manuell gesetzt
        applicant.invite_token_id = None
    db.commit()
    return {"message": "Quelle aktualisiert", "invite_source": source}


class UpdateApplicantPortalRequest(BaseModel):
    portal: str  # "ijp" | "jobon"


@router.patch("/applicants/{applicant_id}/portal")
async def update_applicant_portal(
    applicant_id: int,
    data: UpdateApplicantPortalRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Setzt das Portal eines Bewerbers (IJP-Student vs. JobOn) – z.B. um Studenten,
    die sich faelschlich per Google als normaler Nutzer angemeldet haben, nachtraeglich
    korrekt als IJP-Studenten zu markieren."""
    applicant = db.query(Applicant).filter(Applicant.id == applicant_id).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Bewerber nicht gefunden")
    portal = "ijp" if data.portal == "ijp" else "jobon"
    applicant.portal = portal
    db.commit()
    return {"message": "Portal aktualisiert", "portal": portal}


class PartnerEditOverrideRequest(BaseModel):
    allowed: bool


@router.patch("/applicants/{applicant_id}/partner-edit")
async def update_partner_edit_override(
    applicant_id: int,
    data: PartnerEditOverrideRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Admin schaltet frei, dass der Partner diesen Studenten bearbeiten darf – auch
    wenn der Student ein eigenes Passwort hat (überschreibt die normale Regel)."""
    applicant = db.query(Applicant).filter(Applicant.id == applicant_id).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Bewerber nicht gefunden")
    applicant.partner_edit_override = bool(data.allowed)
    db.commit()
    return {"message": "Freigabe aktualisiert", "allowed": bool(data.allowed)}


class AdminMessageRequest(BaseModel):
    message: str
    subject: Optional[str] = None
    link: Optional[str] = "profile"  # profile | ijp | none


@router.post("/applicants/{applicant_id}/message")
async def send_admin_message_to_applicant(
    applicant_id: int,
    data: AdminMessageRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Admin schickt dem Studenten eine freie Nachricht (In-App-Benachrichtigung + E-Mail),
    optional mit Verlinkung zu Profil oder IJP-Auftrag."""
    from app.models.notification import Notification
    from app.services.email_service import email_service

    applicant = db.query(Applicant).filter(Applicant.id == applicant_id).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Bewerber nicht gefunden")
    user = db.query(User).filter(User.id == applicant.user_id).first()
    if not user:
        raise HTTPException(status_code=400, detail="Kein Nutzerkonto zum Bewerber gefunden")

    msg = (data.message or "").strip()
    if not msg:
        raise HTTPException(status_code=400, detail="Bitte eine Nachricht eingeben")
    subject = (data.subject or "").strip() or "Nachricht von IJP"

    link = (data.link or "profile")
    ref_map = {"profile": "profile", "ijp": "job_request", "none": "info"}
    path_map = {"profile": "/applicant/profile", "ijp": "/applicant/ijp-auftrag", "none": "/applicant/profile"}
    reference_type = ref_map.get(link, "profile")
    cta_path = path_map.get(link, "/applicant/profile")

    db.add(Notification(
        user_id=user.id,
        type="admin_message",
        reference_type=reference_type,
        title=subject,
        message=msg,
    ))
    db.commit()

    if user.email:
        try:
            email_service.send_admin_message(user.email, applicant.first_name or "", subject, msg, cta_path)
        except Exception:
            pass

    return {"success": True}


class AdminIjpManagedRequest(BaseModel):
    allowed: bool


class ImportJobRequest(BaseModel):
    url: str
    company_id: int


@router.patch("/companies/{company_id}/ijp-managed")
async def admin_set_company_ijp_managed(
    company_id: int,
    data: AdminIjpManagedRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Admin schaltet eine Firma fuer den Managed Service frei (IJP darf Stellen schalten)."""
    company = db.query(Company).filter(Company.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Firma nicht gefunden")
    company.ijp_managed_posting = bool(data.allowed)
    if data.allowed and not company.ijp_managed_consent_at:
        company.ijp_managed_consent_at = datetime.utcnow()
    db.commit()
    return {"message": "Gespeichert", "ijp_managed_posting": company.ijp_managed_posting}


@router.get("/companies/ijp-managed")
async def admin_list_ijp_managed_companies(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Company)
        .filter(Company.ijp_managed_posting == True)  # noqa: E712
        .order_by(Company.company_name.asc())
        .all()
    )
    return [
        {
            "id": c.id,
            "company_name": c.company_name,
            "consent_at": c.ijp_managed_consent_at.isoformat() if c.ijp_managed_consent_at else None,
        }
        for c in rows
    ]


@router.get("/companies/list")
async def admin_list_all_companies(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Alle registrierten Firmen (fuer Admin-Auswahl/Freischaltung)."""
    rows = db.query(Company).order_by(Company.company_name.asc()).all()
    out = []
    for c in rows:
        u = db.query(User).filter(User.id == c.user_id).first()
        out.append({
            "id": c.id,
            "company_name": c.company_name or (u.email if u else f"Firma {c.id}"),
            "email": u.email if u else None,
            "ijp_managed_posting": bool(getattr(c, "ijp_managed_posting", False)),
        })
    return out


@router.post("/jobs/import-from-url")
async def admin_import_job_from_url(
    data: ImportJobRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Importiert eine Stelle aus einer URL (KI) und legt sie als Entwurf unter der Firma an."""
    import re as _re
    from starlette.concurrency import run_in_threadpool
    from app.models.job_posting import JobPosting
    from app.services.job_import_service import import_job_from_url
    from app.core.config import settings as _cfg

    company = db.query(Company).filter(Company.id == data.company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Firma nicht gefunden")
    if not getattr(company, "ijp_managed_posting", False):
        raise HTTPException(status_code=400, detail="Diese Firma hat IJP das Schalten nicht erlaubt.")

    url = (data.url or "").strip()
    if not url.startswith("http"):
        raise HTTPException(status_code=400, detail="Bitte eine gültige URL angeben (http/https).")

    anthropic_key = getattr(_cfg, "ANTHROPIC_API_KEY", "") or ""
    openai_key = getattr(_cfg, "OPENAI_API_KEY", "") or ""
    gemini_key = getattr(_cfg, "GOOGLE_AI_API_KEY", "") or getattr(_cfg, "GOOGLE_API_KEY", "") or ""
    try:
        extracted = await run_in_threadpool(import_job_from_url, url, anthropic_key, openai_key, gemini_key)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Import fehlgeschlagen: {e}")

    title = (extracted.get("title") or "Importierte Stelle").strip()[:255]
    job = JobPosting(
        company_id=company.id,
        title=title,
        description=extracted.get("description"),
        tasks=extracted.get("tasks"),
        requirements=extracted.get("requirements"),
        benefits=extracted.get("benefits"),
        location=extracted.get("location"),
        postal_code=extracted.get("postal_code"),
        country=extracted.get("country") or "DE",
        position_types=extracted.get("position_types") or [],
        salary_min=extracted.get("salary_min"),
        salary_max=extracted.get("salary_max"),
        salary_type=extracted.get("salary_type"),
        contact_email=extracted.get("contact_email"),
        contact_phone=extracted.get("contact_phone"),
        is_active=False,
        is_draft=True,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    # Slug fuer spaetere Veroeffentlichung setzen
    base = _re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "stelle"
    job.slug = f"{base[:80]}-{job.id}"
    db.commit()

    return {"job_id": job.id, "title": job.title, "company": company.company_name, "extracted": extracted}


@router.post("/applicants/{applicant_id}/onbehalf")
async def admin_onbehalf_access(
    applicant_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Admin-Zugriffstoken, um das Profil/Dokumente eines Bewerbers im isolierten Tab
    selbst auszufüllen – unabhängig von Partner-Link/Quelle/Passwort. Kurzlebig (2h)."""
    from app.core.security import create_access_token
    from datetime import timedelta
    applicant = db.query(Applicant).filter(Applicant.id == applicant_id).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Bewerber nicht gefunden")
    user = db.query(User).filter(User.id == applicant.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Konto nicht gefunden")
    token = create_access_token(data={"sub": str(user.id)}, expires_delta=timedelta(hours=2))
    return {
        "access_token": token,
        "user": {
            "id": user.id,
            "email": user.email,
            "role": user.role.value,
            "is_active": user.is_active,
            "portal": getattr(applicant, "portal", "jobon") or "jobon",
        },
    }


@router.get("/applicants/export/csv")
async def export_applicants_csv(
    invite_source: Optional[str] = None,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Exportiert Bewerber als CSV (mit Einladungsquelle)"""
    from fastapi.responses import StreamingResponse
    import csv
    import io
    
    query = db.query(Applicant).join(User, Applicant.user_id == User.id)
    # IJP-Bewerber nicht in den JobOn-Bewerber-Export aufnehmen
    query = query.filter(Applicant.portal != "ijp")

    if invite_source:
        query = query.filter(Applicant.invite_source.ilike(f"%{invite_source}%"))

    applicants = query.order_by(Applicant.id.desc()).all()
    
    # CSV erstellen
    output = io.StringIO()
    writer = csv.writer(output, delimiter=';')
    
    # Header
    writer.writerow([
        'ID', 'Vorname', 'Nachname', 'E-Mail', 'Telefon', 'Nationalität',
        'Stadt', 'Land', 'Positionstyp', 'Deutschkenntnisse', 'Englischkenntnisse',
        'Einladungsquelle', 'Einladungsland', 'Registriert am'
    ])
    
    # Daten
    for a in applicants:
        writer.writerow([
            a.id,
            _csv_safe(a.first_name or ''),
            _csv_safe(a.last_name or ''),
            _csv_safe(a.user.email if a.user else ''),
            _csv_safe(a.phone or ''),
            _csv_safe(a.nationality or ''),
            _csv_safe(a.city or ''),
            _csv_safe(a.country or ''),
            a.position_type.value if a.position_type else '',
            a.german_level.value if a.german_level else '',
            a.english_level.value if a.english_level else '',
            _csv_safe(a.invite_source or ''),
            _csv_safe(a.invite_source_country or ''),
            a.user.created_at.strftime('%Y-%m-%d %H:%M') if a.user and a.user.created_at else ''
        ])
    
    output.seek(0)
    
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=bewerber_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"}
    )


class CreateAdminRequest(BaseModel):
    email: EmailStr
    password: str


@router.post("/users/create-admin")
async def create_admin_user(
    data: CreateAdminRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Erstellt einen neuen Admin-Benutzer (nur für Admins)"""
    from app.core.security import get_password_hash
    
    # Prüfen ob E-Mail bereits existiert
    existing_user = db.query(User).filter(User.email == data.email).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="E-Mail bereits registriert"
        )
    
    # Passwort-Validierung
    if len(data.password) < 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Passwort muss mindestens 6 Zeichen haben"
        )
    
    admin = User(
        email=data.email,
        password_hash=get_password_hash(data.password),
        role=UserRole.ADMIN,
        is_active=True
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    
    return {
        "message": "Admin-Benutzer erstellt",
        "user": {
            "id": admin.id,
            "email": admin.email,
            "role": admin.role.value,
            "created_at": admin.created_at
        }
    }


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Löscht einen Benutzer (nur für Admins)"""
    user = db.query(User).filter(User.id == user_id).first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Benutzer nicht gefunden"
        )
    
    if user.id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Sie können sich nicht selbst löschen"
        )
    
    # Password Reset Tokens löschen (falls vorhanden)
    db.query(PasswordResetToken).filter(PasswordResetToken.user_id == user_id).delete()

    # Benachrichtigungen löschen (user_id ist NOT NULL -> sonst FK-Fehler beim Löschen)
    from app.models.notification import Notification
    db.query(Notification).filter(Notification.user_id == user_id).delete(synchronize_session=False)

    # Team-Mitgliedschaften des Nutzers löschen
    from app.models.company_member import CompanyMember
    db.query(CompanyMember).filter(CompanyMember.user_id == user_id).delete(synchronize_session=False)

    # Zugehörige Daten löschen
    if user.role == UserRole.APPLICANT:
        applicant = db.query(Applicant).filter(Applicant.user_id == user_id).first()
        if applicant:
            # IJP-Aufträge löschen (WICHTIG: vor Applicant löschen!)
            from app.models.job_request import JobRequest
            from app.models.interview import Interview
            from app.models.application import ApplicationDocument
            db.query(JobRequest).filter(JobRequest.applicant_id == applicant.id).delete()
            # Zuerst application_documents löschen (FK auf documents)
            doc_ids = [d.id for d in db.query(Document).filter(Document.applicant_id == applicant.id).all()]
            if doc_ids:
                db.query(ApplicationDocument).filter(ApplicationDocument.document_id.in_(doc_ids)).delete(synchronize_session=False)
            # Dann Dokumente löschen
            db.query(Document).filter(Document.applicant_id == applicant.id).delete()
            # Interviews löschen (vor Bewerbungen!)
            applications = db.query(Application).filter(Application.applicant_id == applicant.id).all()
            for app in applications:
                db.query(Interview).filter(Interview.application_id == app.id).delete()
            # Dann Bewerbungen löschen
            db.query(Application).filter(Application.applicant_id == applicant.id).delete()
            db.delete(applicant)
    elif user.role == UserRole.COMPANY:
        company = db.query(Company).filter(Company.user_id == user_id).first()
        if company:
            from app.models.interview import Interview
            jobs = db.query(JobPosting).filter(JobPosting.company_id == company.id).all()
            for job in jobs:
                # Interviews zu Bewerbungen dieser Jobs löschen
                applications = db.query(Application).filter(Application.job_posting_id == job.id).all()
                for app in applications:
                    db.query(Interview).filter(Interview.application_id == app.id).delete()
                db.query(Application).filter(Application.job_posting_id == job.id).delete()
            db.query(JobPosting).filter(JobPosting.company_id == company.id).delete()
            db.delete(company)
    
    db.delete(user)
    db.commit()
    
    return {"message": "Benutzer gelöscht"}


# ==================== FEATURE FLAGS / SETTINGS ====================

@router.get("/settings")
async def get_all_settings(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Holt alle globalen Einstellungen (Admin only)"""
    from app.services.settings_service import get_all_settings
    return get_all_settings(db)


from pydantic import BaseModel
from typing import Union

class SettingUpdateRequest(BaseModel):
    value: Union[bool, int, str, list]

@router.put("/settings/{key}")
async def update_setting(
    key: str,
    data: SettingUpdateRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Aktualisiert eine globale Einstellung (Admin only)"""
    from app.services.settings_service import set_setting
    
    setting = set_setting(db, key, data.value, current_user.id)
    
    return {
        "message": f"Einstellung '{key}' wurde aktualisiert",
        "key": key,
        "value": data.value
    }


@router.get("/settings/feature-flags")
async def get_feature_flags(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Holt alle Feature Flags und Einstellungen (Admin only)"""
    from app.services.settings_service import get_setting
    
    return {
        "matching_enabled_for_companies": get_setting(db, "matching_enabled_for_companies", True),
        "matching_enabled_for_applicants": get_setting(db, "matching_enabled_for_applicants", True),
        "auto_deactivate_expired_jobs": get_setting(db, "auto_deactivate_expired_jobs", True),
        "archive_deletion_days": get_setting(db, "archive_deletion_days", 90),
        "max_job_deadline_days": get_setting(db, "max_job_deadline_days", 90),
        "job_notifications_enabled": get_setting(db, "job_notifications_enabled", True),
        "job_notifications_threshold": get_setting(db, "job_notifications_threshold", 85),
        "boost_notifications_threshold": get_setting(db, "boost_notifications_threshold", get_setting(db, "job_notifications_threshold", 85)),
        "instant_job_notifications_enabled": get_setting(db, "instant_job_notifications_enabled", True),
        "weekly_digest_enabled": get_setting(db, "weekly_digest_enabled", True),
        "weekly_digest_days": get_setting(db, "weekly_digest_days", [1]),
        "weekly_digest_hour": get_setting(db, "weekly_digest_hour", 9)
    }


@router.get("/settings/archive-deletion-preview")
async def get_archive_deletion_preview(
    days: int = Query(90, ge=1, le=365),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """
    Zeigt an, wie viele archivierte Stellen gelöscht werden würden,
    wenn die Archiv-Löschfrist auf X Tage gesetzt wird.
    """
    from app.models.job_posting import JobPosting
    
    cutoff = datetime.utcnow() - timedelta(days=days)
    
    affected_jobs = db.query(JobPosting).filter(
        JobPosting.is_archived == True,
        JobPosting.archived_at != None,
        JobPosting.archived_at < cutoff
    ).all()
    
    return {
        "days": days,
        "affected_count": len(affected_jobs),
        "affected_jobs": [
            {
                "id": job.id,
                "title": job.title,
                "archived_at": job.archived_at.isoformat() if job.archived_at else None,
                "days_archived": (datetime.utcnow() - job.archived_at).days if job.archived_at else 0
            }
            for job in affected_jobs[:20]  # Maximal 20 anzeigen
        ],
        "warning": f"Bei einer Änderung auf {days} Tage würden {len(affected_jobs)} archivierte Stellen sofort gelöscht!" if len(affected_jobs) > 0 else None
    }


# ==================== E-MAIL BENACHRICHTIGUNGEN ====================

@router.post("/email/trigger-digest")
async def trigger_weekly_digest(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Löst den wöchentlichen Job-Digest manuell aus (Admin only)"""
    from app.services.job_notification_service import send_weekly_job_digest
    import traceback
    import logging
    
    try:
        emails_sent = send_weekly_job_digest(db)
        return {
            "success": True,
            "message": f"Wöchentlicher Digest wurde an {emails_sent} Bewerber gesendet",
            "emails_sent": emails_sent
        }
    except Exception as e:
        logging.getLogger(__name__).error(f"Digest trigger error: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Fehler beim Senden: {str(e)}")


@router.get("/email/templates")
async def get_email_templates(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Gibt Vorschau der E-Mail-Vorlagen zurück (Admin only)"""
    from app.services.email_service import email_service
    
    # Beispieldaten für Vorschau
    sample_job = {
        "title": "Servicekraft im Hotel (m/w/d)",
        "company_name": "Muster Hotel GmbH",
        "location": "München",
        "match_score": 92,
        "job_slug": "servicekraft-im-hotel-muenchen-123"
    }
    
    sample_jobs_list = [
        {"job": type('Job', (), {
            "title": "Servicekraft im Hotel (m/w/d)",
            "company": type('Company', (), {"company_name": "Muster Hotel GmbH"})(),
            "location": "München",
            "url_slug": "servicekraft-im-hotel-muenchen-123"
        })(), "score": 92},
        {"job": type('Job', (), {
            "title": "Kellner/in im Restaurant",
            "company": type('Company', (), {"company_name": "Restaurant Beispiel"})(),
            "location": "Berlin",
            "url_slug": "kellner-restaurant-berlin-456"
        })(), "score": 87},
        {"job": type('Job', (), {
            "title": "Rezeptionist/in",
            "company": type('Company', (), {"company_name": "Hotel Sonnenschein"})(),
            "location": "Hamburg",
            "url_slug": "rezeptionist-hamburg-789"
        })(), "score": 85}
    ]
    
    # Generiere HTML-Vorlagen
    templates = {}
    
    # 1. Neue Stelle Benachrichtigung
    templates["new_job_notification"] = {
        "name": "Neue passende Stelle",
        "description": "Wird sofort gesendet, wenn eine neue Stelle zum Profil passt",
        "subject": f"🎯 Neue passende Stelle: {sample_job['title']}",
        "html": f"""
        <html><body style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
            <div style="background: linear-gradient(135deg, #2563eb 0%, #1d4ed8 100%); color: white; padding: 30px; text-align: center; border-radius: 10px 10px 0 0;">
                <h1 style="margin: 0;">🎯 New Job Match!</h1>
                <p style="margin: 10px 0 0 0; opacity: 0.9;">A position matching your profile</p>
            </div>
            <div style="padding: 30px; background: #f9fafb;">
                <p>Hello Max Mustermann,</p>
                <p>Great news! A new position has been posted that matches your profile:</p>
                
                <div style="background: white; border-radius: 12px; padding: 20px; margin: 20px 0; border-left: 4px solid #2563eb;">
                    <h2 style="margin: 0 0 10px 0; color: #1f2937;">{sample_job['title']}</h2>
                    <p style="margin: 5px 0; color: #6b7280;">🏢 {sample_job['company_name']}</p>
                    <p style="margin: 5px 0; color: #6b7280;">📍 {sample_job['location']}</p>
                    <div style="margin-top: 15px; padding: 10px; background: #ecfdf5; border-radius: 8px; text-align: center;">
                        <span style="color: #059669; font-weight: bold; font-size: 18px;">✨ {sample_job['match_score']}% Match</span>
                    </div>
                </div>
                
                <div style="text-align: center; margin: 30px 0;">
                    <a href="https://www.jobonportal.de/jobs/{sample_job['job_slug']}" 
                       style="background: #2563eb; color: white; padding: 15px 30px; text-decoration: none; border-radius: 8px; font-weight: bold; display: inline-block;">
                        View Position →
                    </a>
                </div>
                
                <p style="color: #6b7280; font-size: 14px;">Best regards,<br>Your JobOn Team</p>
            </div>
        </body></html>
        """
    }
    
    # 2. Wöchentlicher Digest
    jobs_html = ""
    for match in sample_jobs_list:
        job = match["job"]
        score = match["score"]
        jobs_html += f"""
        <div style="background: white; border-radius: 12px; padding: 20px; margin: 15px 0; border-left: 4px solid #2563eb;">
            <div style="display: flex; justify-content: space-between; align-items: start;">
                <div>
                    <h3 style="margin: 0 0 8px 0; color: #1f2937;">{job.title}</h3>
                    <p style="margin: 3px 0; color: #6b7280; font-size: 14px;">🏢 {job.company.company_name}</p>
                    <p style="margin: 3px 0; color: #6b7280; font-size: 14px;">📍 {job.location}</p>
                </div>
                <div style="background: #ecfdf5; padding: 8px 12px; border-radius: 20px;">
                    <span style="color: #059669; font-weight: bold;">{score}%</span>
                </div>
            </div>
            <a href="https://www.jobonportal.de/jobs/{job.url_slug}" 
               style="color: #2563eb; text-decoration: none; font-size: 14px; margin-top: 10px; display: inline-block;">
                View Details →
            </a>
        </div>
        """
    
    templates["weekly_digest"] = {
        "name": "Wöchentlicher Job-Digest",
        "description": "Zusammenfassung aller passenden Stellen der letzten Woche",
        "subject": "📬 Your Weekly Job Matches - 3 new positions!",
        "html": f"""
        <html><body style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
            <div style="background: linear-gradient(135deg, #7c3aed 0%, #5b21b6 100%); color: white; padding: 30px; text-align: center; border-radius: 10px 10px 0 0;">
                <h1 style="margin: 0;">📬 Weekly Job Digest</h1>
                <p style="margin: 10px 0 0 0; opacity: 0.9;">Your personalized job matches</p>
            </div>
            <div style="padding: 30px; background: #f9fafb;">
                <p>Hello Max Mustermann,</p>
                <p>Here are the <strong>3 new positions</strong> from the last week that match your profile:</p>
                
                {jobs_html}
                
                <div style="text-align: center; margin: 30px 0;">
                    <a href="https://www.jobonportal.de/jobs" 
                       style="background: #7c3aed; color: white; padding: 15px 30px; text-decoration: none; border-radius: 8px; font-weight: bold; display: inline-block;">
                        View All Jobs →
                    </a>
                </div>
                
                <p style="color: #6b7280; font-size: 14px;">Best regards,<br>Your JobOn Team</p>
            </div>
        </body></html>
        """
    }
    
    return templates


# ==================== DSGVO / DATENSCHUTZ ====================

@router.get("/gdpr/export/{user_id}")
async def export_user_data(
    user_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """
    DSGVO Art. 15: Recht auf Auskunft - Exportiert alle Daten eines Benutzers als JSON
    """
    from app.models.job_request import JobRequest
    from app.services.storage_service import storage_service
    
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Benutzer nicht gefunden")
    
    export_data = {
        "export_date": datetime.utcnow().isoformat(),
        "export_type": "DSGVO Art. 15 Datenauskunft",
        "user": {
            "id": user.id,
            "email": user.email,
            "role": user.role.value,
            "is_active": user.is_active,
            "created_at": user.created_at.isoformat() if user.created_at else None,
        }
    }
    
    if user.role == UserRole.APPLICANT:
        applicant = db.query(Applicant).filter(Applicant.user_id == user_id).first()
        if applicant:
            # Alle Bewerberdaten
            export_data["applicant"] = {
                "id": applicant.id,
                "first_name": applicant.first_name,
                "last_name": applicant.last_name,
                "gender": applicant.gender.value if applicant.gender else None,
                "date_of_birth": applicant.date_of_birth.isoformat() if applicant.date_of_birth else None,
                "place_of_birth": applicant.place_of_birth,
                "nationality": applicant.nationality,
                "phone": applicant.phone,
                "address": {
                    "street": applicant.street,
                    "house_number": applicant.house_number,
                    "postal_code": applicant.postal_code,
                    "city": applicant.city,
                    "country": applicant.country,
                },
                "university": {
                    "name": applicant.university_name,
                    "street": applicant.university_street,
                    "house_number": applicant.university_house_number,
                    "postal_code": applicant.university_postal_code,
                    "city": applicant.university_city,
                    "country": applicant.university_country,
                    "field_of_study": applicant.field_of_study,
                    "current_semester": applicant.current_semester,
                },
                "semester_break": {
                    "start": applicant.semester_break_start.isoformat() if applicant.semester_break_start else None,
                    "end": applicant.semester_break_end.isoformat() if applicant.semester_break_end else None,
                    "continue_studying": applicant.continue_studying,
                },
                "languages": {
                    "german_level": applicant.german_level.value if applicant.german_level else None,
                    "english_level": applicant.english_level.value if applicant.english_level else None,
                    "other_languages": applicant.other_languages or [],
                },
                "work_experience": applicant.work_experience,
                "work_experience_years": applicant.work_experience_years,
                "work_experiences": applicant.work_experiences or [],
                "position_type": applicant.position_type.value if applicant.position_type else None,
                "position_types": applicant.position_types or [],
                "profession": applicant.profession,
                "degree": applicant.degree,
                "degree_year": applicant.degree_year,
                "desired_profession": applicant.desired_profession,
                "school_degree": applicant.school_degree,
                "available_from": applicant.available_from.isoformat() if applicant.available_from else None,
                "available_until": applicant.available_until.isoformat() if applicant.available_until else None,
                "preferred_work_area": applicant.preferred_work_area,
                "been_to_germany": applicant.been_to_germany,
                "germany_details": applicant.germany_details,
                "additional_info": applicant.additional_info,
                "privacy_accepted": applicant.privacy_accepted,
                "privacy_accepted_at": applicant.privacy_accepted_at.isoformat() if applicant.privacy_accepted_at else None,
                "anabin": {
                    "verified": applicant.anabin_verified,
                    "match_score": applicant.anabin_match_score,
                    "institution_name": applicant.anabin_institution_name,
                    "status": applicant.anabin_status,
                    "notes": applicant.anabin_notes,
                    "checked_at": applicant.anabin_checked_at.isoformat() if applicant.anabin_checked_at else None,
                }
            }
            
            # Dokumente
            documents = db.query(Document).filter(Document.applicant_id == applicant.id).all()
            export_data["documents"] = [
                {
                    "id": doc.id,
                    "type": doc.document_type.value,
                    "file_name": doc.file_name,
                    "original_name": doc.original_name,
                    "file_path": doc.file_path,  # Pfad zum Download
                    "file_size": doc.file_size,
                    "uploaded_at": doc.uploaded_at.isoformat() if doc.uploaded_at else None,
                    "is_verified": doc.is_verified,
                }
                for doc in documents
            ]
            
            # Bewerbungen
            applications = db.query(Application).filter(Application.applicant_id == applicant.id).all()
            export_data["applications"] = [
                {
                    "id": app.id,
                    "job_title": app.job_posting.title if app.job_posting else None,
                    "company": app.job_posting.company.company_name if app.job_posting and app.job_posting.company else None,
                    "status": app.status.value,
                    "applied_at": app.applied_at.isoformat() if app.applied_at else None,
                    "applicant_message": app.applicant_message,
                }
                for app in applications
            ]
            
            # IJP-Aufträge
            job_requests = db.query(JobRequest).filter(JobRequest.applicant_id == applicant.id).all()
            export_data["job_requests"] = [
                {
                    "id": req.id,
                    "position_type": req.position_type.value,
                    "status": req.status.value,
                    "notes": req.notes,
                    "admin_notes": req.admin_notes,
                    "created_at": req.created_at.isoformat() if req.created_at else None,
                }
                for req in job_requests
            ]
    
    elif user.role == UserRole.COMPANY:
        company = db.query(Company).filter(Company.user_id == user_id).first()
        if company:
            export_data["company"] = {
                "id": company.id,
                "company_name": company.company_name,
                "legal_form": company.legal_form,
                "street": company.street,
                "house_number": company.house_number,
                "postal_code": company.postal_code,
                "city": company.city,
                "country": company.country,
                "phone": company.phone,
                "website": company.website,
                "description": company.description,
                "industry": company.industry,
                "company_size": company.company_size,
                "contact_person": company.contact_person,
            }
            
            # Stellenangebote
            jobs = db.query(JobPosting).filter(JobPosting.company_id == company.id).all()
            export_data["job_postings"] = [
                {
                    "id": job.id,
                    "title": job.title,
                    "description": job.description,
                    "location": job.location,
                    "is_active": job.is_active,
                    "created_at": job.created_at.isoformat() if job.created_at else None,
                }
                for job in jobs
            ]
    
    return export_data


@router.delete("/gdpr/data/{user_id}")
async def delete_user_data(
    user_id: int,
    delete_documents: bool = Query(True, description="Dokumente aus dem Storage löschen"),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """
    DSGVO Art. 17: Recht auf Löschung - Löscht personenbezogene Daten ohne den Account zu löschen.
    Der Account bleibt bestehen (für Audit-Trail), aber alle persönlichen Daten werden anonymisiert.
    """
    from app.services.storage_service import storage_service
    from app.models.job_request import JobRequest
    
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Benutzer nicht gefunden")
    
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="Sie können Ihre eigenen Daten nicht löschen")
    
    deleted_items = {
        "documents_deleted": 0,
        "documents_from_storage": 0,
        "applicant_anonymized": False,
        "company_anonymized": False,
        "applications_deleted": 0,
        "job_requests_deleted": 0,
    }
    
    if user.role == UserRole.APPLICANT:
        applicant = db.query(Applicant).filter(Applicant.user_id == user_id).first()
        if applicant:
            # 1. Dokumente löschen (aus Datenbank UND Storage)
            documents = db.query(Document).filter(Document.applicant_id == applicant.id).all()
            for doc in documents:
                if delete_documents and doc.file_path:
                    success, error = await storage_service.delete_file(doc.file_path)
                    if success:
                        deleted_items["documents_from_storage"] += 1
                db.delete(doc)
                deleted_items["documents_deleted"] += 1
            
            # 2. Bewerbungen löschen
            applications = db.query(Application).filter(Application.applicant_id == applicant.id).all()
            for app in applications:
                db.delete(app)
                deleted_items["applications_deleted"] += 1
            
            # 3. IJP-Aufträge löschen
            job_requests = db.query(JobRequest).filter(JobRequest.applicant_id == applicant.id).all()
            for req in job_requests:
                db.delete(req)
                deleted_items["job_requests_deleted"] += 1
            
            # 4. Bewerberprofil anonymisieren
            applicant.first_name = "[GELÖSCHT]"
            applicant.last_name = "[GELÖSCHT]"
            applicant.date_of_birth = None
            applicant.place_of_birth = None
            applicant.nationality = None
            applicant.phone = None
            applicant.street = None
            applicant.house_number = None
            applicant.postal_code = None
            applicant.city = None
            applicant.country = None
            applicant.university_name = None
            applicant.university_street = None
            applicant.university_house_number = None
            applicant.university_postal_code = None
            applicant.university_city = None
            applicant.university_country = None
            applicant.field_of_study = None
            applicant.work_experience = None
            applicant.work_experiences = []
            applicant.germany_details = None
            applicant.additional_info = None
            applicant.profile_image = None
            deleted_items["applicant_anonymized"] = True
    
    elif user.role == UserRole.COMPANY:
        company = db.query(Company).filter(Company.user_id == user_id).first()
        if company:
            # Firmenprofil anonymisieren
            company.company_name = "[GELÖSCHT]"
            company.street = None
            company.house_number = None
            company.postal_code = None
            company.city = None
            company.phone = None
            company.website = None
            company.description = None
            company.contact_person = None
            company.contact_email = None
            deleted_items["company_anonymized"] = True
    
    # User-Email anonymisieren
    user.email = f"deleted_{user.id}@anonymized.local"
    user.is_active = False
    
    db.commit()
    
    return {
        "message": "Personenbezogene Daten wurden gelöscht/anonymisiert",
        "user_id": user_id,
        "details": deleted_items
    }


@router.get("/gdpr/documents/{user_id}")
async def get_user_documents_for_deletion(
    user_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Listet alle Dokumente eines Benutzers für selektive Löschung"""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Benutzer nicht gefunden")
    
    if user.role != UserRole.APPLICANT:
        return {"documents": [], "message": "Nur Bewerber haben Dokumente"}
    
    applicant = db.query(Applicant).filter(Applicant.user_id == user_id).first()
    if not applicant:
        return {"documents": [], "message": "Kein Bewerberprofil gefunden"}
    
    documents = db.query(Document).filter(Document.applicant_id == applicant.id).all()
    
    return {
        "user_id": user_id,
        "applicant_id": applicant.id,
        "applicant_name": f"{applicant.first_name} {applicant.last_name}",
        "documents": [
            {
                "id": doc.id,
                "type": doc.document_type.value,
                "type_label": {
                    "passport": "Reisepass",
                    "cv": "Lebenslauf",
                    "photo": "Bewerbungsfoto",
                    "enrollment_cert": "Immatrikulationsbescheinigung",
                    "enrollment_trans": "Immatrikulation (Übersetzung)",
                    "ba_declaration": "BA-Erklärung",
                    "language_cert": "Sprachzertifikat",
                    "diploma": "Zeugnis/Diplom",
                    "school_cert": "Schulzeugnis",
                    "work_reference": "Arbeitszeugnis",
                    "visa": "Visum",
                    "other": "Sonstiges",
                }.get(doc.document_type.value, doc.document_type.value),
                "original_name": doc.original_name,
                "file_size_kb": round(doc.file_size / 1024, 1) if doc.file_size else None,
                "uploaded_at": doc.uploaded_at.isoformat() if doc.uploaded_at else None,
            }
            for doc in documents
        ]
    }


@router.delete("/gdpr/documents/{document_id}")
async def delete_single_document(
    document_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Löscht ein einzelnes Dokument (aus Datenbank und Storage)"""
    from app.services.storage_service import storage_service
    
    document = db.query(Document).filter(Document.id == document_id).first()
    if not document:
        raise HTTPException(status_code=404, detail="Dokument nicht gefunden")
    
    # Aus Storage löschen
    storage_deleted = False
    if document.file_path:
        success, error = await storage_service.delete_file(document.file_path)
        storage_deleted = success
    
    # Aus Datenbank löschen
    db.delete(document)
    db.commit()
    
    return {
        "message": "Dokument gelöscht",
        "document_id": document_id,
        "storage_deleted": storage_deleted
    }


# ==================== MATCHING ====================

@router.get("/matching/job/{job_id}")
async def get_job_matches(
    job_id: int,
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Findet die besten Bewerber-Matches für eine Stelle (Admin only)"""
    from app.services.matching_service import get_top_matches_for_job
    from app.services.settings_service import is_company_matching_enabled
    
    if not is_company_matching_enabled(db):
        return {"matches": [], "message": "Matching ist deaktiviert"}
    
    matches = get_top_matches_for_job(db, job_id, limit)
    return {"matches": matches, "total": len(matches)}


@router.get("/matching/applicant/{applicant_id}")
async def get_applicant_matches(
    applicant_id: int,
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Findet die besten Stellen-Matches für einen Bewerber (Admin only)"""
    from app.services.matching_service import get_top_matches_for_applicant
    from app.services.settings_service import is_applicant_matching_enabled
    
    if not is_applicant_matching_enabled(db):
        return {"matches": [], "message": "Matching ist deaktiviert"}
    
    matches = get_top_matches_for_applicant(db, applicant_id, limit)
    return {"matches": matches, "total": len(matches)}


# ========== ADMIN JOB TRANSLATION ==========

class AdminTranslateJobRequest(BaseModel):
    languages: List[str]  # Zielsprachen, z.B. ["de", "en", "ru"]
    source_lang: Optional[str] = "de"  # Quellsprache des vorhandenen Inhalts


@router.post("/jobs/{job_id}/translate")
async def admin_translate_job(
    job_id: int,
    request: AdminTranslateJobRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """
    Admin übersetzt eine Stellenanzeige in die gewählten Sprachen.
    Markiert die Stelle als 'admin_translated'.
    """
    from app.services.translation_service import translate_job_fields, get_deepl_status
    
    # Job laden
    job = db.query(JobPosting).filter(JobPosting.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Stelle nicht gefunden")
    
    # DeepL Status prüfen
    deepl_status = get_deepl_status()
    if not deepl_status.get("configured"):
        raise HTTPException(
            status_code=503, 
            detail="Übersetzungsservice nicht verfügbar. Bitte DEEPL_API_KEY konfigurieren."
        )
    
    # Verfügbare Sprachen (DE jetzt auch als Ziel erlaubt, z.B. wenn eine Firma
    # nur auf Spanisch geschaltet hat und Deutsch nachträglich erzeugt werden soll)
    valid_languages = ["de", "en", "es", "ru"]
    source_lang = (request.source_lang or "de").lower()
    languages_to_translate = [lang for lang in request.languages if lang in valid_languages and lang != source_lang]

    if not languages_to_translate:
        raise HTTPException(status_code=400, detail="Keine gültigen Zielsprachen angegeben")

    # Bestehende Übersetzungen laden oder initialisieren
    translations = job.translations or {}
    available_languages = job.available_languages or ["de"]
    admin_translated_languages = job.admin_translated_languages or []

    _FIELDS = ["title", "description", "tasks", "requirements", "benefits"]

    # Quellinhalt bestimmen: DE = Basisfelder; sonst translations[source] mit Fallback
    # auf die Basisfelder (Firma hat die Fremdsprache oft in die DE-Felder eingetragen).
    if source_lang == "de":
        src = {f: getattr(job, f) for f in _FIELDS}
    else:
        tr = translations.get(source_lang) or {}
        src = {f: (tr.get(f) or getattr(job, f)) for f in _FIELDS}

    translated_languages = []
    errors = []

    for target_lang in languages_to_translate:
        try:
            translated = await translate_job_fields(
                title=src.get("title"),
                description=src.get("description"),
                tasks=src.get("tasks"),
                requirements=src.get("requirements"),
                benefits=src.get("benefits"),
                target_lang=target_lang,
                source_lang=source_lang,
            )

            if translated and translated.get('title'):
                if target_lang == "de":
                    # Deutsch wird die Basis der Stelle
                    for f in _FIELDS:
                        if translated.get(f) is not None:
                            setattr(job, f, translated[f])
                else:
                    translations[target_lang] = translated
                if target_lang not in available_languages:
                    available_languages.append(target_lang)
                if target_lang not in admin_translated_languages:
                    admin_translated_languages.append(target_lang)
                translated_languages.append(target_lang)
            else:
                errors.append(f"{target_lang}: Übersetzung fehlgeschlagen")

        except Exception as e:
            errors.append(f"{target_lang}: {str(e)}")

    # Original-Quellsprache erhalten, wenn sie nicht Deutsch ist (damit die vom
    # Betrieb eingegebene Fassung als eigene Sprache auswählbar bleibt).
    if source_lang != "de" and translated_languages:
        translations[source_lang] = {f: src.get(f) for f in _FIELDS}
        if source_lang not in available_languages:
            available_languages.append(source_lang)
    
    # Job aktualisieren
    if translated_languages:
        # SQLAlchemy erkennt JSON-Änderungen nicht automatisch - flag_modified verwenden
        from sqlalchemy.orm.attributes import flag_modified
        
        job.translations = translations
        job.available_languages = available_languages
        job.admin_translated = True
        job.admin_translated_at = datetime.utcnow()
        job.admin_translated_languages = admin_translated_languages
        
        # Explizit als geändert markieren für JSON-Felder
        flag_modified(job, 'translations')
        flag_modified(job, 'available_languages')
        flag_modified(job, 'admin_translated_languages')
        
        db.commit()
    
    return {
        "success": len(translated_languages) > 0,
        "job_id": job_id,
        "translated_languages": translated_languages,
        "errors": errors,
        "message": f"Stelle in {len(translated_languages)} Sprache(n) übersetzt" if translated_languages else "Keine Übersetzungen erstellt"
    }


@router.get("/jobs/{job_id}/translation-status")
async def get_job_translation_status(
    job_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Gibt den Übersetzungsstatus einer Stelle zurück"""
    job = db.query(JobPosting).filter(JobPosting.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Stelle nicht gefunden")
    
    return {
        "job_id": job_id,
        "available_languages": job.available_languages or ["de"],
        "admin_translated": job.admin_translated or False,
        "admin_translated_at": job.admin_translated_at,
        "admin_translated_languages": job.admin_translated_languages or [],
        "has_translations": bool(job.translations)
    }


# ==================== E-MAIL-SPERRLISTE (SUPPRESSION) ====================

class EmailSuppressionCreate(BaseModel):
    email: str
    reason: Optional[str] = None


@router.get("/email-suppressions")
async def list_email_suppressions(current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Alle gesperrten E-Mail-Adressen (bekommen NIE E-Mails)."""
    from app.models.email_suppression import EmailSuppression
    rows = db.query(EmailSuppression).order_by(EmailSuppression.created_at.desc()).all()
    return [
        {"id": r.id, "email": r.email, "reason": r.reason,
         "created_at": r.created_at.isoformat() if r.created_at else None}
        for r in rows
    ]


@router.post("/email-suppressions")
async def add_email_suppression(data: EmailSuppressionCreate, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Adresse sperren – ab sofort geht KEINE E-Mail mehr an sie raus."""
    from app.models.email_suppression import EmailSuppression
    addr = (data.email or "").strip().lower()
    if not addr or "@" not in addr:
        raise HTTPException(status_code=400, detail="Ungültige E-Mail-Adresse")
    existing = db.query(EmailSuppression).filter(EmailSuppression.email == addr).first()
    if existing:
        return {"id": existing.id, "email": existing.email, "reason": existing.reason, "already": True}
    row = EmailSuppression(email=addr, reason=(data.reason or None))
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "email": row.email, "reason": row.reason, "already": False}


@router.delete("/email-suppressions/{suppression_id}", status_code=204)
async def delete_email_suppression(suppression_id: int, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Sperre aufheben."""
    from app.models.email_suppression import EmailSuppression
    row = db.query(EmailSuppression).filter(EmailSuppression.id == suppression_id).first()
    if row:
        db.delete(row)
        db.commit()


# ==================== EINLADUNGS-TOKENS ====================

class InviteTokenCreate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    expires_in_days: Optional[int] = None  # None = unbegrenzt
    max_uses: Optional[int] = None  # None = unbegrenzt


@router.get("/invite-tokens")
async def list_invite_tokens(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Listet alle Einladungs-Tokens"""
    from app.models.invite_token import InviteToken
    
    tokens = db.query(InviteToken).order_by(InviteToken.created_at.desc()).all()
    
    return [
        {
            "id": t.id,
            "token": t.token,
            "name": t.name,
            "description": t.description,
            "expires_at": t.expires_at.isoformat() if t.expires_at else None,
            "max_uses": t.max_uses,
            "current_uses": t.current_uses,
            "is_active": t.is_active,
            "is_valid": t.is_valid(),
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "last_used_at": t.last_used_at.isoformat() if t.last_used_at else None,
            "created_by_email": t.created_by.email if t.created_by else None,
            "registration_url": f"/register?invite={t.token}",
        }
        for t in tokens
    ]


@router.post("/invite-tokens")
async def create_invite_token(
    data: InviteTokenCreate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Erstellt einen neuen Einladungs-Token für Firmen-Registrierung"""
    from app.models.invite_token import InviteToken
    
    expires_at = None
    if data.expires_in_days:
        expires_at = datetime.utcnow() + timedelta(days=data.expires_in_days)
    
    token = InviteToken(
        token=InviteToken.generate_token(),
        created_by_id=current_user.id,
        name=data.name,
        description=data.description,
        expires_at=expires_at,
        max_uses=data.max_uses
    )
    
    db.add(token)
    db.commit()
    db.refresh(token)
    
    return {
        "id": token.id,
        "token": token.token,
        "name": token.name,
        "description": token.description,
        "expires_at": token.expires_at.isoformat() if token.expires_at else None,
        "max_uses": token.max_uses,
        "current_uses": token.current_uses,
        "is_active": token.is_active,
        "is_valid": token.is_valid(),
        "created_at": token.created_at.isoformat() if token.created_at else None,
        "last_used_at": None,
        "created_by_email": current_user.email,
        "registration_url": f"/register?invite={token.token}"
    }


@router.delete("/invite-tokens/{token_id}")
async def delete_invite_token(
    token_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Löscht einen Einladungs-Token permanent"""
    from app.models.invite_token import InviteToken
    
    token = db.query(InviteToken).filter(InviteToken.id == token_id).first()
    if not token:
        raise HTTPException(status_code=404, detail="Token nicht gefunden")
    
    db.delete(token)
    db.commit()
    
    return {"message": "Token gelöscht"}


@router.put("/invite-tokens/{token_id}/toggle")
async def toggle_invite_token(
    token_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Aktiviert/Deaktiviert einen Einladungs-Token"""
    from app.models.invite_token import InviteToken
    
    token = db.query(InviteToken).filter(InviteToken.id == token_id).first()
    if not token:
        raise HTTPException(status_code=404, detail="Token nicht gefunden")
    
    token.is_active = not token.is_active
    db.commit()
    
    return {
        "id": token.id,
        "is_active": token.is_active,
        "message": "Token aktiviert" if token.is_active else "Token deaktiviert"
    }


# ============ Gemeldete Stellen (Job Reports) ============

@router.get("/job-reports")
async def get_job_reports(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Listet alle gemeldeten Stellen für Admins"""
    from app.models.job_interaction import JobInteraction, InteractionType, REPORT_REASON_LABELS
    from sqlalchemy.orm import joinedload
    
    reports = db.query(JobInteraction).options(
        joinedload(JobInteraction.applicant),
        joinedload(JobInteraction.job_posting)
    ).filter(
        JobInteraction.interaction_type == InteractionType.REPORT
    ).order_by(JobInteraction.created_at.desc()).all()
    
    result = []
    for report in reports:
        job = report.job_posting
        applicant = report.applicant
        
        result.append({
            "id": report.id,
            "job_id": job.id if job else None,
            "job_title": job.title if job else "Gelöscht",
            "job_company": job.company.company_name if job and job.company else None,
            "job_is_active": job.is_active if job else False,
            "reporter_name": f"{applicant.first_name} {applicant.last_name}" if applicant else "Unbekannt",
            "reporter_email": applicant.user.email if applicant and applicant.user else None,
            "reason": report.report_reason.value if report.report_reason else None,
            "reason_label": REPORT_REASON_LABELS.get(report.report_reason, "Unbekannt") if report.report_reason else "Unbekannt",
            "note": report.report_note,
            "created_at": report.created_at.isoformat() if report.created_at else None
        })
    
    return {
        "reports": result,
        "total": len(result)
    }


@router.delete("/job-reports/{report_id}")
async def dismiss_job_report(
    report_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Verwirft/löscht eine Meldung (Admin hat sie bearbeitet)"""
    from app.models.job_interaction import JobInteraction, InteractionType
    
    report = db.query(JobInteraction).filter(
        JobInteraction.id == report_id,
        JobInteraction.interaction_type == InteractionType.REPORT
    ).first()
    
    if not report:
        raise HTTPException(status_code=404, detail="Meldung nicht gefunden")
    
    db.delete(report)
    db.commit()
    
    return {"message": "Meldung verworfen"}


@router.get("/timeline")
async def get_timeline_stats(
    days: int = Query(30, ge=7, le=365, description="Zeitraum in Tagen"),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Holt tägliche Statistiken für Timeline-Charts"""
    from zoneinfo import ZoneInfo
    
    berlin_tz = ZoneInfo("Europe/Berlin")
    now_berlin = datetime.now(berlin_tz)
    
    # Startdatum berechnen
    start_date = (now_berlin - timedelta(days=days-1)).replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc = start_date.astimezone(timezone.utc).replace(tzinfo=None)
    
    # IJP-Studenten (Unterportal) nicht in die JobOn-Timeline zählen
    ijp_user_ids = db.query(Applicant.user_id).filter(Applicant.portal == "ijp")
    not_ijp = ~User.id.in_(ijp_user_ids)

    # SQLite-kompatible Datums-Extraktion mit func.date()
    # Tägliche Registrierungen
    daily_users = db.query(
        func.date(User.created_at).label("date"),
        func.count(User.id).label("count")
    ).filter(
        User.created_at >= start_utc,
        not_ijp
    ).group_by(func.date(User.created_at)).all()

    # Tägliche Registrierungen aufgeteilt nach Rolle (Bewerber vs. Firmen)
    daily_applicants = db.query(
        func.date(User.created_at).label("date"),
        func.count(User.id).label("count")
    ).filter(
        User.created_at >= start_utc,
        User.role == UserRole.APPLICANT,
        not_ijp
    ).group_by(func.date(User.created_at)).all()

    daily_companies = db.query(
        func.date(User.created_at).label("date"),
        func.count(User.id).label("count")
    ).filter(
        User.created_at >= start_utc,
        User.role == UserRole.COMPANY
    ).group_by(func.date(User.created_at)).all()

    # Tägliche Bewerbungen
    daily_applications = db.query(
        func.date(Application.applied_at).label("date"),
        func.count(Application.id).label("count")
    ).filter(
        Application.applied_at >= start_utc
    ).group_by(func.date(Application.applied_at)).all()
    
    # Tägliche neue Stellen
    daily_jobs = db.query(
        func.date(JobPosting.created_at).label("date"),
        func.count(JobPosting.id).label("count")
    ).filter(
        JobPosting.created_at >= start_utc
    ).group_by(func.date(JobPosting.created_at)).all()
    
    # Tägliche Logins
    daily_logins = db.query(
        func.date(User.last_login_at).label("date"),
        func.count(User.id).label("count")
    ).filter(
        User.last_login_at >= start_utc,
        not_ijp
    ).group_by(func.date(User.last_login_at)).all()
    
    # Daten in ein Dictionary umwandeln für einfachen Zugriff
    users_dict = {str(d) if d else "": c for d, c in daily_users if d}
    applicants_dict = {str(d) if d else "": c for d, c in daily_applicants if d}
    companies_dict = {str(d) if d else "": c for d, c in daily_companies if d}
    apps_dict = {str(d) if d else "": c for d, c in daily_applications if d}
    jobs_dict = {str(d) if d else "": c for d, c in daily_jobs if d}
    logins_dict = {str(d) if d else "": c for d, c in daily_logins if d}
    
    # Timeline-Daten für jeden Tag erstellen
    timeline = []
    current_date = start_date.date()
    end_date = now_berlin.date()
    
    while current_date <= end_date:
        date_str = str(current_date)
        timeline.append({
            "date": date_str,
            "label": current_date.strftime("%d.%m."),
            "users": users_dict.get(date_str, 0),
            "applicants": applicants_dict.get(date_str, 0),
            "companies": companies_dict.get(date_str, 0),
            "applications": apps_dict.get(date_str, 0),
            "jobs": jobs_dict.get(date_str, 0),
            "logins": logins_dict.get(date_str, 0)
        })
        current_date += timedelta(days=1)

    # Kumulative Summen berechnen
    cumulative = {
        "users": 0,
        "applicants": 0,
        "companies": 0,
        "applications": 0,
        "jobs": 0
    }

    for day in timeline:
        cumulative["users"] += day["users"]
        cumulative["applicants"] += day["applicants"]
        cumulative["companies"] += day["companies"]
        cumulative["applications"] += day["applications"]
        cumulative["jobs"] += day["jobs"]
        day["cumulative_users"] = cumulative["users"]
        day["cumulative_applicants"] = cumulative["applicants"]
        day["cumulative_companies"] = cumulative["companies"]
        day["cumulative_applications"] = cumulative["applications"]
        day["cumulative_jobs"] = cumulative["jobs"]

    return {
        "period_days": days,
        "timeline": timeline,
        "totals": {
            "users": cumulative["users"],
            "applicants": cumulative["applicants"],
            "companies": cumulative["companies"],
            "applications": cumulative["applications"],
            "jobs": cumulative["jobs"]
        }
    }


# ==================== BEWERBER-EINLADUNGS-TOKENS ====================

class ApplicantInviteCreate(BaseModel):
    source_name: str  # Pflicht: z.B. "Sprachschule Taschkent"
    source_country: Optional[str] = None  # z.B. "Usbekistan"
    description: Optional[str] = None
    expires_in_days: Optional[int] = None  # None = unbegrenzt
    max_uses: Optional[int] = None  # None = unbegrenzt
    portal_type: Optional[str] = "jobon"  # "jobon" | "ijp"


def _invite_registration_url(token: str, portal_type: str) -> str:
    """Registrierungs-URL für einen Einladungs-Token – IJP-Links führen ins IJP-Unterportal."""
    base = "/register/ijp" if portal_type == "ijp" else "/register"
    return f"{base}?source={token}"


@router.get("/applicant-invites")
async def list_applicant_invites(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Listet alle Bewerber-Einladungs-Tokens mit Statistiken"""
    from app.models.applicant_invite import ApplicantInviteToken
    from app.models.applicant import Applicant
    
    tokens = db.query(ApplicantInviteToken).order_by(ApplicantInviteToken.created_at.desc()).all()
    
    result = []
    for t in tokens:
        # Zähle registrierte Bewerber mit diesem Token
        registered_count = db.query(Applicant).filter(Applicant.invite_token_id == t.id).count()
        
        result.append({
            "id": t.id,
            "token": t.token,
            "source_name": t.source_name,
            "source_country": t.source_country,
            "description": t.description,
            "is_active": t.is_active,
            "is_valid": t.is_valid(),
            "expires_at": t.expires_at.isoformat() if t.expires_at else None,
            "max_uses": t.max_uses,
            "current_uses": t.current_uses,
            "registered_applicants": registered_count,
            "portal_type": getattr(t, "portal_type", "jobon"),
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "last_used_at": t.last_used_at.isoformat() if t.last_used_at else None,
            "created_by_email": t.created_by.email if t.created_by else None,
            "registration_url": _invite_registration_url(t.token, getattr(t, "portal_type", "jobon")),
        })
    
    return {
        "invites": result,
        "total": len(result)
    }


@router.post("/applicant-invites")
async def create_applicant_invite(
    data: ApplicantInviteCreate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Erstellt einen neuen Bewerber-Einladungs-Token"""
    from app.models.applicant_invite import ApplicantInviteToken
    
    if not data.source_name or not data.source_name.strip():
        raise HTTPException(status_code=400, detail="Quellenname ist erforderlich")
    
    expires_at = None
    if data.expires_in_days:
        expires_at = datetime.utcnow() + timedelta(days=data.expires_in_days)
    
    portal_type = "ijp" if (data.portal_type or "jobon") == "ijp" else "jobon"

    token = ApplicantInviteToken(
        token=ApplicantInviteToken.generate_token(data.source_name.strip()),
        created_by_id=current_user.id,
        source_name=data.source_name.strip(),
        source_country=data.source_country.strip() if data.source_country else None,
        description=data.description,
        expires_at=expires_at,
        max_uses=data.max_uses,
        portal_type=portal_type
    )
    
    db.add(token)
    db.commit()
    db.refresh(token)
    
    return {
        "id": token.id,
        "token": token.token,
        "source_name": token.source_name,
        "source_country": token.source_country,
        "description": token.description,
        "is_active": token.is_active,
        "is_valid": token.is_valid(),
        "expires_at": token.expires_at.isoformat() if token.expires_at else None,
        "max_uses": token.max_uses,
        "current_uses": 0,
        "registered_applicants": 0,
        "portal_type": token.portal_type,
        "created_at": token.created_at.isoformat() if token.created_at else None,
        "last_used_at": None,
        "created_by_email": current_user.email,
        "registration_url": _invite_registration_url(token.token, token.portal_type)
    }


@router.delete("/applicant-invites/{invite_id}")
async def delete_applicant_invite(
    invite_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Löscht einen Bewerber-Einladungs-Token"""
    from app.models.applicant_invite import ApplicantInviteToken
    
    token = db.query(ApplicantInviteToken).filter(ApplicantInviteToken.id == invite_id).first()
    if not token:
        raise HTTPException(status_code=404, detail="Einladung nicht gefunden")
    
    db.delete(token)
    db.commit()
    
    return {"message": "Einladung gelöscht"}


@router.put("/applicant-invites/{invite_id}/toggle")
async def toggle_applicant_invite(
    invite_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Aktiviert/Deaktiviert einen Bewerber-Einladungs-Token"""
    from app.models.applicant_invite import ApplicantInviteToken
    
    token = db.query(ApplicantInviteToken).filter(ApplicantInviteToken.id == invite_id).first()
    if not token:
        raise HTTPException(status_code=404, detail="Einladung nicht gefunden")
    
    token.is_active = not token.is_active
    db.commit()
    
    return {
        "id": token.id,
        "is_active": token.is_active,
        "message": "Einladung aktiviert" if token.is_active else "Einladung deaktiviert"
    }


@router.get("/applicant-invites/{invite_id}/applicants")
async def get_invite_applicants(
    invite_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Listet alle Bewerber, die sich über diesen Einladungslink registriert haben"""
    from app.models.applicant_invite import ApplicantInviteToken
    from app.models.applicant import Applicant
    
    token = db.query(ApplicantInviteToken).filter(ApplicantInviteToken.id == invite_id).first()
    if not token:
        raise HTTPException(status_code=404, detail="Einladung nicht gefunden")
    
    applicants = db.query(Applicant).filter(Applicant.invite_token_id == invite_id).all()
    
    return {
        "source_name": token.source_name,
        "source_country": token.source_country,
        "applicants": [
            {
                "id": a.id,
                "name": f"{a.first_name} {a.last_name}",
                "email": a.user.email if a.user else None,
                "nationality": a.nationality,
                "registered_at": a.user.created_at.isoformat() if a.user and a.user.created_at else None,
            }
            for a in applicants
        ],
        "total": len(applicants)
    }


@router.post("/test-email-digest")
async def test_email_digest(
    email: str = Query(..., description="E-Mail-Adresse für den Test"),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """
    Sendet eine Test-E-Mail mit echten Jobs an die angegebene Adresse.
    Nur für Admins.
    """
    from app.services.email_service import email_service
    
    # Echte aktive Jobs laden
    jobs = db.query(JobPosting).filter(
        JobPosting.is_active == True,
        JobPosting.is_draft == False
    ).order_by(JobPosting.created_at.desc()).limit(5).all()
    
    if not jobs:
        raise HTTPException(status_code=404, detail="Keine aktiven Jobs gefunden")
    
    # Matching jobs Format erstellen
    matching_jobs = []
    for i, job in enumerate(jobs):
        matching_jobs.append({
            "job": job,
            "score": 85 - (i * 5)  # 85, 80, 75, 70, 65
        })
    
    # E-Mail senden
    success = email_service.send_weekly_job_digest(
        to_email=email,
        applicant_name="Test User",
        matching_jobs=matching_jobs
    )
    
    return {
        "success": success,
        "email": email,
        "jobs_count": len(matching_jobs),
        "jobs": [{"title": j["job"].title, "score": j["score"]} for j in matching_jobs]
    }
