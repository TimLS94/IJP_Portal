from fastapi import APIRouter, Depends, HTTPException, status, Query, BackgroundTasks
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import exists as sa_exists
from sqlalchemy.orm import Session, joinedload
from typing import List, Optional
import re
from datetime import datetime, timedelta, date

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User, UserRole
from app.models.company import Company
from app.models.company_member import CompanyMember
from app.models.job_posting import JobPosting, JobDeletionReason
from app.models.applicant import PositionType
from app.schemas.job_posting import JobPostingCreate, JobPostingUpdate, JobPostingResponse, JobPostingListResponse
from app.services.settings_service import get_setting
from app.services.slug_service import generate_job_slug, extract_id_from_slug
from app.services.google_indexing_service import google_indexing_service
from app.services.email_service import email_service


def _notify_applicants_job_closed(job, company, db: Session) -> None:
    """Informiert Bewerber mit noch offener Bewerbung, dass die Stelle geschlossen/
    besetzt wurde, und setzt ihre Bewerbung auf 'abgelehnt'. Neutrale Absage (AGG-sicher),
    respektiert die Absage-Mail-Einstellung der Firma. Muss VOR dem Löschen laufen."""
    from app.models.application import Application, ApplicationStatus

    # Noch laufende Bewerbungen (nicht bereits abgeschlossen/abgelehnt/zurückgezogen)
    OPEN_STATES = {
        ApplicationStatus.PENDING, ApplicationStatus.IJP_REVIEW, ApplicationStatus.IJP_APPROVED,
        ApplicationStatus.SENT_TO_COMPANY, ApplicationStatus.COMPANY_REVIEW,
        ApplicationStatus.INTERVIEW_SCHEDULED, ApplicationStatus.INTERVIEW_DONE,
        ApplicationStatus.CONTRACT_SENT,
    }
    apps = db.query(Application).filter(Application.job_posting_id == job.id).all()
    for app in apps:
        if app.status not in OPEN_STATES:
            continue
        applicant = app.applicant
        if not applicant:
            continue
        user = db.query(User).filter(User.id == applicant.user_id).first()
        app.status = ApplicationStatus.REJECTED  # Stelle besetzt/geschlossen
        if user and user.email and company.rejection_email_enabled:
            try:
                email_service.send_rejection_email(
                    to_email=user.email,
                    applicant_name=f"{applicant.first_name} {applicant.last_name}",
                    job_title=job.title,
                    company_name=company.company_name,
                    custom_subject=company.rejection_email_subject,
                    custom_text=company.rejection_email_text,
                    applicant_gender=applicant.gender,
                    applicant_last_name=applicant.last_name,
                )
            except Exception:
                import logging
                logging.getLogger(__name__).warning(f"Absage-Mail an {user.email} fehlgeschlagen")
    # commit erfolgt im Aufrufer


def _exclude_deactivated_company_jobs(query, db: Session):
    """Blendet Stellen von deaktivierten Firmen aus der öffentlichen Sicht aus.
    Deaktivierte Firmen (User.is_active == False) sollen keine sichtbaren Stellen haben."""
    from sqlalchemy import or_ as _or
    # WICHTIG: Nur echte, vom Admin deaktivierte Firmen ausblenden – NICHT die
    # Platzhalter-Firmen gescrapter BA-Stellen (die sind per Design is_active=False,
    # ihre externen Stellen sollen aber sichtbar bleiben).
    inactive_ids = [
        c_id for (c_id,) in db.query(Company.id)
        .join(User, User.id == Company.user_id)
        .filter(User.is_active == False, Company.is_scraped == False)
        .all()
    ]
    if inactive_ids:
        query = query.filter(
            _or(JobPosting.company_id.is_(None), JobPosting.company_id.notin_(inactive_ids))
        )
    return query

# Standard-Wert falls Setting nicht existiert (wird aus DB überschrieben)
DEFAULT_MAX_DEADLINE_DAYS = 90

router = APIRouter(prefix="/jobs", tags=["Stellenangebote"])


def get_company_for_user(user: User, db: Session) -> Company:
    """Holt die Firma für einen User - funktioniert für Owner UND Teammitglieder"""
    # 1. Erst prüfen ob User direkt eine Company hat (Owner)
    company = db.query(Company).filter(Company.user_id == user.id).first()
    if company:
        return company
    
    # 2. Prüfen ob User Teammitglied einer Company ist
    membership = db.query(CompanyMember).filter(
        CompanyMember.user_id == user.id,
        CompanyMember.is_active == True
    ).first()
    
    if membership:
        return membership.company
    
    return None


def get_max_deadline_days(db: Session) -> int:
    """Liest die maximale Deadline aus den Admin-Settings"""
    return get_setting(db, "max_job_deadline_days", DEFAULT_MAX_DEADLINE_DAYS)


@router.get("/settings/public")
async def get_public_job_settings(db: Session = Depends(get_db)):
    """Gibt öffentliche Job-Einstellungen zurück (für Formulare)"""
    max_days = get_max_deadline_days(db)
    archive_days = get_setting(db, "archive_deletion_days", 90)
    return {
        "max_job_deadline_days": max_days,
        "archive_deletion_days": archive_days
    }


def _strip_html_text(s) -> str:
    return re.sub(r"<[^>]*>", "", s or "").replace("&nbsp;", " ").strip()


def _validate_required_job_fields(title, description):
    """Pflichtfelder für eine veröffentlichte Stelle: Titel + Beschreibung.
    Die Basisfelder sind der (deutsche) Standardinhalt – so kann keine Stelle nur
    in einer Fremdsprache / ohne Deutsch geschaltet werden."""
    if not (title or "").strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Titel ist ein Pflichtfeld (auf Deutsch).")
    if not _strip_html_text(description):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Beschreibung ist ein Pflichtfeld (auf Deutsch).")


FEATURED_TOP_SLOTS = 5


def select_pinned_featured(featured_ids, slots: int = FEATURED_TOP_SLOTS, seed: int = 0) -> set:
    """Wählt aus den aktuell hervorgehobenen Job-IDs die 'gepinnten' Top-Slots.
    - <= slots: alle (Verhalten wie bisher, kein Effekt bei wenigen Featured).
    - > slots: deterministische, seed-abhängige Rotation, damit nicht immer dieselben
      oben stehen ('hervorgehoben' entwertet sich bei vielen Premium-Stellen nicht).
    """
    ids = sorted(i for i in (featured_ids or []) if i is not None)
    if len(ids) <= slots:
        return set(ids)
    n = len(ids)
    off = seed % n
    rotated = ids[off:] + ids[:off]
    return set(rotated[:slots])


def _featured_top_rank(query, now):
    """Baut den Sortier-Ausdruck für 'gepinnte Featured zuerst' (mit Rotation).
    Fällt bei Fehlern auf das bisherige 'alle aktiven Featured zuerst' zurück."""
    from sqlalchemy import case, and_, or_
    featured_active = and_(
        JobPosting.is_featured == True,
        or_(JobPosting.featured_until == None, JobPosting.featured_until > now),
    )
    try:
        featured_ids = [r[0] for r in query.with_entities(JobPosting.id).filter(featured_active).all()]
        pinned = select_pinned_featured(featured_ids, seed=now.toordinal())
        if pinned:
            return case((JobPosting.id.in_(pinned), 1), else_=0)
    except Exception:
        pass
    return case((featured_active, 1), else_=0)


@router.get("/public", response_model=List[JobPostingResponse])
async def list_public_jobs(
    position_type: Optional[PositionType] = None,
    location: Optional[str] = None,
    country: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db)
):
    """Listet alle öffentlichen aktiven Stellenangebote (für SSR/SEO)"""
    query = db.query(JobPosting).options(
        joinedload(JobPosting.company)
    ).filter(
        JobPosting.is_active == True,
        JobPosting.is_draft == False,
        JobPosting.is_archived == False
    )

    if position_type:
        from sqlalchemy import or_ as _or_pt, cast as _cast, String as _String
        # Prüfe sowohl das Legacy-Feld position_type als auch das neue position_types Array.
        # WICHTIG: json_contains ist MySQL und existiert auf PostgreSQL NICHT -> stattdessen
        # das JSON-Array als Text prüfen (portabel für Postgres + SQLite). Der Wert ist ein
        # kontrolliertes Enum, daher kein Injection-Risiko.
        query = query.filter(
            _or_pt(
                JobPosting.position_type == position_type,
                _cast(JobPosting.position_types, _String).like(f'%"{position_type.value}"%')
            )
        )

    if location:
        query = query.filter(JobPosting.location.ilike(f"%{location}%"))

    if country:
        from sqlalchemy import or_ as _or
        # Bestand ohne gesetztes Land gilt als DE
        if country.upper() == "DE":
            query = query.filter(_or(JobPosting.country == "DE", JobPosting.country == None))
        else:
            query = query.filter(JobPosting.country == country.upper())

    # Stellen deaktivierter Firmen ausblenden
    query = _exclude_deactivated_company_jobs(query, db)

    # Hervorgehobene Jobs zuerst (mit Slot-Limit + Rotation), dann nach Erstellungsdatum
    top_rank = _featured_top_rank(query, datetime.utcnow())
    jobs = query.order_by(
        top_rank.desc(),
        JobPosting.created_at.desc()
    ).offset(skip).limit(limit).all()
    return jobs


@router.get("/sitemap/urls")
async def get_sitemap_urls(db: Session = Depends(get_db)):
    """
    Gibt alle aktiven, EIGENEN Job-URLs für die Sitemap zurück.
    Externe (BA-)Stellen sind Duplicate Content -> nicht in die Sitemap.
    Format: [{url: "/jobs/slug-id", lastmod: "2026-01-15", title: "..."}]
    """
    _q = db.query(JobPosting).filter(
        JobPosting.is_active == True,
        JobPosting.is_archived == False,
        JobPosting.is_draft == False,  # Entwürfe ausblenden
        JobPosting.is_external.isnot(True)  # externe Stellen nicht indexieren
    )
    jobs = _exclude_deactivated_company_jobs(_q, db).all()
    
    urls = []
    for job in jobs:
        # Slug generieren falls nicht vorhanden
        if not job.slug:
            job.slug = generate_job_slug(job.title, job.location, job.accommodation_provided)
            db.commit()
        
        url_slug = f"{job.slug}-{job.id}"
        # has_en: echte englische Übersetzung vorhanden -> /en/jobs/<slug> existiert
        _tr = job.translations if isinstance(job.translations, dict) else {}
        _en = _tr.get("en") if isinstance(_tr, dict) else None
        has_en = bool(_en and (str(_en.get("title") or "").strip() or str(_en.get("description") or "").strip()))
        urls.append({
            "url": f"/jobs/{url_slug}",
            "lastmod": job.updated_at.strftime("%Y-%m-%d") if job.updated_at else job.created_at.strftime("%Y-%m-%d"),
            "title": job.title,
            "location": job.location,
            "id": job.id,
            "has_en": has_en,
        })
    
    return {"urls": urls, "count": len(urls)}


@router.get("/sitemap.xml")
async def get_sitemap_xml(db: Session = Depends(get_db)):
    """
    Generiert eine vollständige Sitemap.xml mit allen aktiven Jobs.
    """
    _q = db.query(JobPosting).filter(
        JobPosting.is_active == True,
        JobPosting.is_archived == False,
        JobPosting.is_draft == False,  # Entwürfe ausblenden
        JobPosting.is_external.isnot(True)  # externe (BA-)Stellen: Duplicate Content
    )
    jobs = _exclude_deactivated_company_jobs(_q, db).all()

    base_url = "https://www.jobonportal.de"
    
    # XML Header
    xml_parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        # Statische Seiten
        f'  <url><loc>{base_url}/</loc><changefreq>weekly</changefreq><priority>1.0</priority></url>',
        f'  <url><loc>{base_url}/jobs</loc><changefreq>daily</changefreq><priority>0.9</priority></url>',
        f'  <url><loc>{base_url}/stellenarten</loc><changefreq>weekly</changefreq><priority>0.8</priority></url>',
        f'  <url><loc>{base_url}/blog</loc><changefreq>weekly</changefreq><priority>0.7</priority></url>',
        f'  <url><loc>{base_url}/about</loc><changefreq>monthly</changefreq><priority>0.5</priority></url>',
        f'  <url><loc>{base_url}/contact</loc><changefreq>monthly</changefreq><priority>0.5</priority></url>',
        f'  <url><loc>{base_url}/faq</loc><changefreq>monthly</changefreq><priority>0.6</priority></url>',
    ]
    
    # Dynamische Job-URLs
    for job in jobs:
        if not job.slug:
            job.slug = generate_job_slug(job.title, job.location, job.accommodation_provided)
            db.commit()
        
        url_slug = f"{job.slug}-{job.id}"
        lastmod = job.updated_at.strftime("%Y-%m-%d") if job.updated_at else job.created_at.strftime("%Y-%m-%d")
        xml_parts.append(f'  <url><loc>{base_url}/jobs/{url_slug}</loc><lastmod>{lastmod}</lastmod><changefreq>weekly</changefreq><priority>0.8</priority></url>')
    
    xml_parts.append('</urlset>')
    
    xml_content = '\n'.join(xml_parts)
    
    return Response(
        content=xml_content,
        media_type="application/xml",
        headers={"Content-Type": "application/xml; charset=utf-8"}
    )


@router.get("", response_model=List[JobPostingResponse])
async def list_jobs(
    position_type: Optional[PositionType] = None,
    location: Optional[str] = None,
    search: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db)
):
    """Listet alle aktiven Stellenangebote (öffentlich)"""
    query = db.query(JobPosting).options(
        joinedload(JobPosting.company)
    ).filter(
        JobPosting.is_active == True,
        JobPosting.is_draft == False  # Entwürfe ausblenden
    )

    if position_type:
        from sqlalchemy import or_ as _or_pt2, cast as _cast2, String as _String2
        # json_contains ist MySQL und existiert auf PostgreSQL NICHT -> JSON-Array als Text prüfen.
        query = query.filter(
            _or_pt2(
                JobPosting.position_type == position_type,
                _cast2(JobPosting.position_types, _String2).like(f'%"{position_type.value}"%')
            )
        )

    if location:
        query = query.filter(JobPosting.location.ilike(f"%{location}%"))

    if search:
        terms = [t.strip() for t in search.split() if t.strip()]
        for term in terms:
            pattern = f"%{term}%"
            query = query.filter(
                (JobPosting.title.ilike(pattern)) |
                (JobPosting.description.ilike(pattern)) |
                (JobPosting.tasks.ilike(pattern)) |
                (JobPosting.requirements.ilike(pattern)) |
                (JobPosting.benefits.ilike(pattern)) |
                (JobPosting.location.ilike(pattern)) |
                (JobPosting.external_employer_name.ilike(pattern)) |
                (sa_exists().where(
                    Company.id == JobPosting.company_id,
                    Company.company_name.ilike(pattern)
                ))
            )

    # Stellen deaktivierter Firmen ausblenden
    query = _exclude_deactivated_company_jobs(query, db)

    # Hervorgehobene Jobs zuerst (mit Slot-Limit + Rotation), dann nach Erstellungsdatum
    top_rank = _featured_top_rank(query, datetime.utcnow())
    jobs = query.order_by(
        top_rank.desc(),
        JobPosting.created_at.desc()
    ).offset(skip).limit(limit).all()
    return jobs


def update_job_slug(job: JobPosting, db: Session) -> str:
    """Generiert und speichert den Slug für einen Job"""
    slug = generate_job_slug(
        title=job.title,
        location=job.location,
        accommodation=job.accommodation_provided
    )
    job.slug = slug
    db.commit()
    return slug


def get_job_url_slug(job: JobPosting) -> str:
    """Gibt den vollständigen URL-Slug zurück (slug-id)"""
    slug = job.slug or generate_job_slug(job.title, job.location, job.accommodation_provided)
    return f"{slug}-{job.id}"


@router.get("/by-slug/{slug_with_id}")
async def get_job_by_slug(slug_with_id: str, db: Session = Depends(get_db)):
    """
    SEO-freundlicher Endpoint für Jobdetails.
    URL-Format: /jobs/by-slug/housekeeping-hallenberg-unterkunft-12
    
    - Extrahiert die ID aus dem Slug (falls vorhanden)
    - Oder sucht direkt nach dem Slug in der Datenbank
    - Prüft ob der Slug korrekt ist (canonical redirect)
    - Gibt Job-Daten + canonical_url zurück
    """
    slug_part, job_id = extract_id_from_slug(slug_with_id)
    
    job = None
    
    # Erst nach ID suchen (wenn vorhanden)
    if job_id is not None:
        job = db.query(JobPosting).options(
            joinedload(JobPosting.company)
        ).filter(JobPosting.id == job_id).first()
    
    # Fallback: Nach Slug in der Datenbank suchen
    if job is None:
        job = db.query(JobPosting).options(
            joinedload(JobPosting.company)
        ).filter(JobPosting.slug == slug_with_id).first()
    
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stellenangebot nicht gefunden"
        )

    # Stellen deaktivierter (echter) Firmen öffentlich nicht anzeigen (404).
    # Gescrapte BA-Firmen sind per Design is_active=False -> NICHT ausblenden.
    if job.company_id is not None:
        _owner = db.query(User.is_active, Company.is_scraped).join(
            Company, Company.user_id == User.id
        ).filter(Company.id == job.company_id).first()
        if _owner and _owner[0] is False and not _owner[1]:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Stellenangebot nicht gefunden"
            )

    # Inaktive Jobs sind öffentlich nicht zugänglich.
    # Archivierte (früher öffentliche) Stellen: 410 Gone -> Google entfernt sie sauber
    # ohne "Soft 404". Nie-veröffentlichte (Entwürfe): 404.
    if not job.is_active:
        if getattr(job, "is_archived", False):
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="Stellenangebot ist abgelaufen"
            )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stellenangebot nicht gefunden"
        )

    # Slug generieren falls nicht vorhanden
    if not job.slug:
        update_job_slug(job, db)

    # View Count erhöhen
    job.view_count = (job.view_count or 0) + 1
    db.commit()
    
    # Canonical URL berechnen
    canonical_slug = get_job_url_slug(job)
    canonical_url = f"/jobs/{canonical_slug}"
    
    # Prüfen ob Redirect nötig (falscher Slug)
    needs_redirect = slug_with_id != canonical_slug

    # validThrough für Google JobPosting: Bewerbungsschluss, sonst Fallback auf
    # Veröffentlichung + Max-Deadline (Standard 90 Tage). Liegt der Fallback in der
    # Vergangenheit (alte Dauer-Stelle ohne Deadline), auf heute + Max-Deadline setzen,
    # damit die aktive Stelle nie fälschlich als "abgelaufen" gilt.
    if job.deadline:
        valid_through = job.deadline
    else:
        max_days = get_max_deadline_days(db)
        base_dt = job.published_at or job.created_at or datetime.utcnow()
        fallback = base_dt.date() + timedelta(days=max_days)
        today = date.today()
        valid_through = fallback if fallback >= today else today + timedelta(days=max_days)

    # Job-Daten als Dict für erweiterte Response
    job_data = {
        "id": job.id,
        "company_id": job.company_id,
        "slug": job.slug,
        "title": job.title,
        "position_type": job.position_type.value if job.position_type else None,
        "employment_type": job.employment_type.value if job.employment_type else None,
        "description": job.description,
        "tasks": job.tasks,
        "requirements": job.requirements,
        "benefits": job.benefits,
        "location": job.location,
        "address": job.address,
        "postal_code": job.postal_code,
        "country": job.country or "DE",
        "remote_possible": job.remote_possible,
        "accommodation_provided": job.accommodation_provided,
        "start_date": job.start_date,
        "end_date": job.end_date,
        "contact_person": job.contact_person,
        "contact_phone": job.contact_phone,
        "contact_email": job.contact_email,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "salary_type": job.salary_type,
        "german_required": job.german_required.value if job.german_required else None,
        "english_required": job.english_required.value if job.english_required else None,
        "german_importance": getattr(job, "german_importance", "required") or "required",
        "english_importance": getattr(job, "english_importance", "required") or "required",
        "other_languages_required": job.other_languages_required,
        "additional_requirements": job.additional_requirements,
        "is_active": job.is_active,
        "is_archived": job.is_archived,
        "created_at": job.created_at,
        "published_at": job.published_at,
        "updated_at": job.updated_at,
        "deadline": job.deadline,
        "valid_through": valid_through,  # für Google validThrough (inkl. Fallback)
        "translations": job.translations,
        "available_languages": job.available_languages,
        "admin_translated": job.admin_translated or False,
        "admin_translated_at": job.admin_translated_at,
        "admin_translated_languages": job.admin_translated_languages or [],
        "company_id": job.company.id if job.company else None,
        "company_name": job.company.company_name if job.company else None,
        "company_logo": job.company.logo if job.company else None,
        "company_industry": job.company.industry if job.company else None,
        "company_city": job.company.city if job.company else None,
        "company_country": job.company.country if job.company else None,
        "company_description": job.company.description if job.company else None,
        "company_website": job.company.website if job.company else None,
        # Statistiken
        "view_count": job.view_count or 0,
        # SEO-spezifische Felder
        "canonical_url": canonical_url,
        "url_slug": canonical_slug,
        "needs_redirect": needs_redirect,
        # Externe Jobs
        "is_external": job.is_external or False,
        "external_source": job.external_source,
        "external_url": job.external_url,
        "external_employer_name": job.external_employer_name,
    }

    return job_data


@router.get("/related/{job_id}")
async def get_related_jobs(job_id: int, limit: int = Query(6, ge=1, le=12), db: Session = Depends(get_db)):
    """Ähnliche aktive Stellen für die interne Verlinkung (SEO).

    Priorisiert gleiche Stellenart bzw. gleichen Ort; füllt mit weiteren aktuellen
    Stellen auf. Externe (BA-)Stellen werden ausgeschlossen (Duplicate Content).
    """
    from sqlalchemy import or_, case

    base = db.query(JobPosting).filter(
        JobPosting.is_active == True,
        JobPosting.is_archived == False,
        JobPosting.is_draft == False,
        JobPosting.is_external.isnot(True),
        JobPosting.id != job_id,
    )

    current = db.query(JobPosting).filter(JobPosting.id == job_id).first()

    results: list = []
    seen: set = set()

    if current is not None:
        # 1) Gleiche Stellenart oder gleicher Ort zuerst
        preferred = base.filter(
            or_(
                JobPosting.position_type == current.position_type,
                JobPosting.location == current.location,
            )
        ).order_by(JobPosting.created_at.desc()).limit(limit).all()
        for j in preferred:
            if j.id not in seen:
                seen.add(j.id)
                results.append(j)

    # 2) Mit weiteren aktuellen Stellen auffüllen
    if len(results) < limit:
        fill = base.order_by(JobPosting.created_at.desc()).limit(limit * 2).all()
        for j in fill:
            if j.id not in seen:
                seen.add(j.id)
                results.append(j)
            if len(results) >= limit:
                break

    return {
        "jobs": [
            {
                "id": j.id,
                "title": j.title,
                "location": j.location,
                "position_type": j.position_type.value if j.position_type else None,
                "url": f"/jobs/{get_job_url_slug(j)}",
            }
            for j in results[:limit]
        ]
    }


# ========== JOB TEMPLATES (muss vor /{job_id} stehen!) ==========

@router.get("/templates")
async def get_job_templates(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Listet alle Vorlagen der Firma"""
    from app.models.job_template import JobTemplate
    
    if current_user.role != UserRole.COMPANY:
        raise HTTPException(status_code=403, detail="Nur für Firmen")
    
    company = get_company_for_user(current_user, db)
    if not company:
        raise HTTPException(status_code=404, detail="Firmen-Profil nicht gefunden")
    
    templates = db.query(JobTemplate).filter(
        JobTemplate.company_id == company.id
    ).order_by(JobTemplate.updated_at.desc()).all()
    
    return templates


@router.post("/templates")
async def create_job_template(
    template_data: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Erstellt eine neue Vorlage"""
    from app.models.job_template import JobTemplate
    
    if current_user.role != UserRole.COMPANY:
        raise HTTPException(status_code=403, detail="Nur für Firmen")
    
    company = get_company_for_user(current_user, db)
    if not company:
        raise HTTPException(status_code=404, detail="Firmen-Profil nicht gefunden")
    
    # Name ist Pflicht
    if not template_data.get('name'):
        raise HTTPException(status_code=400, detail="Vorlagenname ist erforderlich")
    
    # Hilfsfunktion: Leere Strings zu None konvertieren
    def clean_value(val, is_int=False):
        if val == '' or val is None:
            return None
        if is_int:
            try:
                return int(val)
            except (ValueError, TypeError):
                return None
        return val
    
    template = JobTemplate(
        company_id=company.id,
        name=template_data.get('name'),
        title=clean_value(template_data.get('title')),
        position_type=clean_value(template_data.get('position_type')) or 'general',
        position_types=template_data.get('position_types', []),
        employment_type=clean_value(template_data.get('employment_type')),
        description=clean_value(template_data.get('description')),
        tasks=clean_value(template_data.get('tasks')),
        requirements=clean_value(template_data.get('requirements')),
        benefits=clean_value(template_data.get('benefits')),
        location=clean_value(template_data.get('location')),
        address=clean_value(template_data.get('address')),
        postal_code=clean_value(template_data.get('postal_code')),
        remote_possible=template_data.get('remote_possible', False),
        accommodation_provided=template_data.get('accommodation_provided', False),
        contact_person=clean_value(template_data.get('contact_person')),
        contact_phone=clean_value(template_data.get('contact_phone')),
        contact_email=clean_value(template_data.get('contact_email')),
        salary_min=clean_value(template_data.get('salary_min'), is_int=True),
        salary_max=clean_value(template_data.get('salary_max'), is_int=True),
        salary_type=clean_value(template_data.get('salary_type')),
        german_required=clean_value(template_data.get('german_required')),
        english_required=clean_value(template_data.get('english_required')),
        other_languages_required=template_data.get('other_languages_required', []),
        additional_requirements=template_data.get('additional_requirements', {}),
        translations=template_data.get('translations', {}),
        available_languages=template_data.get('available_languages', ['de'])
    )
    
    db.add(template)
    db.commit()
    db.refresh(template)
    
    return template


@router.get("/templates/{template_id}")
async def get_job_template(
    template_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Gibt eine einzelne Vorlage zurück"""
    from app.models.job_template import JobTemplate
    
    if current_user.role != UserRole.COMPANY:
        raise HTTPException(status_code=403, detail="Nur für Firmen")
    
    company = get_company_for_user(current_user, db)
    template = db.query(JobTemplate).filter(
        JobTemplate.id == template_id,
        JobTemplate.company_id == company.id
    ).first()
    
    if not template:
        raise HTTPException(status_code=404, detail="Vorlage nicht gefunden")
    
    return template


@router.put("/templates/{template_id}")
async def update_job_template(
    template_id: int,
    template_data: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Aktualisiert eine Vorlage"""
    from app.models.job_template import JobTemplate
    
    if current_user.role != UserRole.COMPANY:
        raise HTTPException(status_code=403, detail="Nur für Firmen")
    
    company = get_company_for_user(current_user, db)
    template = db.query(JobTemplate).filter(
        JobTemplate.id == template_id,
        JobTemplate.company_id == company.id
    ).first()
    
    if not template:
        raise HTTPException(status_code=404, detail="Vorlage nicht gefunden")
    
    # Felder aktualisieren
    for key, value in template_data.items():
        if hasattr(template, key) and key not in ['id', 'company_id', 'created_at']:
            setattr(template, key, value)
    
    db.commit()
    db.refresh(template)
    
    return template


@router.delete("/templates/{template_id}")
async def delete_job_template(
    template_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Löscht eine Vorlage"""
    from app.models.job_template import JobTemplate
    
    if current_user.role != UserRole.COMPANY:
        raise HTTPException(status_code=403, detail="Nur für Firmen")
    
    company = get_company_for_user(current_user, db)
    template = db.query(JobTemplate).filter(
        JobTemplate.id == template_id,
        JobTemplate.company_id == company.id
    ).first()
    
    if not template:
        raise HTTPException(status_code=404, detail="Vorlage nicht gefunden")
    
    db.delete(template)
    db.commit()
    
    return {"success": True, "message": "Vorlage gelöscht"}


# ========== JOB CRUD ==========

@router.get("/{job_id}", response_model=JobPostingResponse)
async def get_job(job_id: int, db: Session = Depends(get_db)):
    """Gibt ein Stellenangebot zurück (öffentlich) - Legacy-Endpoint für Rückwärtskompatibilität"""
    job = db.query(JobPosting).options(
        joinedload(JobPosting.company)
    ).filter(JobPosting.id == job_id).first()
    
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stellenangebot nicht gefunden"
        )
    
    # Slug generieren falls nicht vorhanden
    if not job.slug:
        update_job_slug(job, db)
    
    return job


@router.post("", response_model=JobPostingResponse)
async def create_job(
    job_data: JobPostingCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Erstellt ein neues Stellenangebot (nur Firmen)"""
    if current_user.role != UserRole.COMPANY:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nur Firmen können Stellenangebote erstellen"
        )
    
    company = get_company_for_user(current_user, db)
    if not company:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Firmen-Profil nicht gefunden"
        )
    
    job_dict = job_data.model_dump()

    # position_types -> position_type Synchronisation (Legacy-Kompatibilität)
    # Wenn position_types gesetzt ist, setze position_type auf den ersten Wert
    if job_dict.get("position_types") and len(job_dict["position_types"]) > 0:
        first_type = job_dict["position_types"][0]
        try:
            job_dict["position_type"] = PositionType(first_type)
        except ValueError:
            job_dict["position_type"] = None
    elif job_dict.get("position_type") and not job_dict.get("position_types"):
        # Umgekehrt: wenn nur position_type gesetzt ist, in position_types übernehmen
        pt_value = job_dict["position_type"].value if hasattr(job_dict["position_type"], "value") else str(job_dict["position_type"])
        job_dict["position_types"] = [pt_value]

    # Pflichtfelder nur bei tatsächlicher Veröffentlichung erzwingen (Entwürfe dürfen leer sein)
    will_publish = bool(job_dict.get("is_active", True)) and not bool(job_dict.get("is_draft", False))
    if will_publish:
        _validate_required_job_fields(job_dict.get("title"), job_dict.get("description"))

    # Deadline-Validierung: Max aus Admin-Settings
    max_deadline_days = get_max_deadline_days(db)
    if job_dict.get('deadline'):
        max_deadline = date.today() + timedelta(days=max_deadline_days)
        if job_dict['deadline'] > max_deadline:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Die Deadline darf maximal {max_deadline_days} Tage in der Zukunft liegen"
            )
        if job_dict['deadline'] < date.today():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Die Deadline darf nicht in der Vergangenheit liegen"
            )
    
    job = JobPosting(
        company_id=company.id,
        **job_dict
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    
    # SEO: Slug generieren
    update_job_slug(job, db)
    db.refresh(job)
    
    # Notify matching applicants about new job (if active and not draft)
    if job.is_active and not job.is_draft:
        try:
            from app.services.job_notification_service import notify_applicants_about_new_job
            notify_applicants_about_new_job(job, db)
        except Exception as e:
            import logging
            logging.getLogger(__name__).error(f"Job notification failed: {e}")
        
        # Google Indexing: Neue Stelle zur Indexierung anmelden
        try:
            import asyncio
            asyncio.create_task(google_indexing_service.request_indexing(
                f"https://www.jobonportal.de/jobs/{job.slug}-{job.id}",
                "URL_UPDATED"
            ))
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"Google Indexing request failed: {e}")

        # SEO: eigene Stelle automatisch nach Englisch übersetzen (-> /en/jobs/<slug>)
        if not getattr(job, "is_external", False):
            from app.services.translation_service import auto_translate_job_to_english
            background_tasks.add_task(auto_translate_job_to_english, job.id)

    return job


@router.put("/{job_id}", response_model=JobPostingResponse)
async def update_job(
    job_id: int,
    job_data: JobPostingUpdate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Aktualisiert ein Stellenangebot (nur eigene)"""
    if current_user.role != UserRole.COMPANY:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nur Firmen können Stellenangebote bearbeiten"
        )
    
    company = get_company_for_user(current_user, db)
    job = db.query(JobPosting).filter(
        JobPosting.id == job_id,
        JobPosting.company_id == company.id
    ).first()
    
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stellenangebot nicht gefunden oder keine Berechtigung"
        )
    
    update_data = job_data.model_dump(exclude_unset=True)
    
    # position_types -> position_type Synchronisation (Legacy-Kompatibilität)
    if "position_types" in update_data and update_data["position_types"] and len(update_data["position_types"]) > 0:
        first_type = update_data["position_types"][0]
        try:
            update_data["position_type"] = PositionType(first_type)
        except ValueError:
            update_data["position_type"] = None
    elif "position_type" in update_data and update_data["position_type"] and "position_types" not in update_data:
        # Umgekehrt: wenn nur position_type gesetzt ist, in position_types übernehmen
        pt_value = update_data["position_type"].value if hasattr(update_data["position_type"], "value") else str(update_data["position_type"])
        update_data["position_types"] = [pt_value]
    
    # Prüfen ob Slug-relevante Felder geändert werden
    slug_fields_changed = any(
        field in update_data and getattr(job, field) != update_data[field]
        for field in ['title', 'location', 'accommodation_provided']
    )
    
    for field, value in update_data.items():
        setattr(job, field, value)

    # Wird eine Draft-Stelle aktiviert, Draft-Flag automatisch entfernen
    published_from_draft = False
    if update_data.get("is_active") is True and job.is_draft:
        job.is_draft = False
        published_from_draft = True
        if job.published_at is None:
            from datetime import datetime
            job.published_at = datetime.utcnow()

    # Pflichtfelder erzwingen, sobald die Stelle (danach) aktiv/veröffentlicht ist
    if job.is_active and not job.is_draft:
        _validate_required_job_fields(job.title, job.description)

    db.commit()

    # SEO: Slug aktualisieren wenn relevante Felder geändert wurden
    if slug_fields_changed:
        update_job_slug(job, db)

    db.refresh(job)

    # Entwurf -> jetzt veröffentlicht: Broadcast (Telegram-Gruppe/Abonnenten) +
    # Bewerber-Benachrichtigungen nachholen. Feuert nur beim ERSTEN Live-Gehen
    # (danach ist is_draft False), also kein Re-Broadcast bei späteren Edits.
    if published_from_draft and job.is_active and not job.is_draft:
        try:
            from app.services.job_notification_service import notify_applicants_about_new_job
            notify_applicants_about_new_job(job, db)
        except Exception as e:
            import logging
            logging.getLogger(__name__).error(f"Job-Benachrichtigung (Entwurf veröffentlicht) fehlgeschlagen: {e}")

    # SEO: fehlende EN-Übersetzung für eigene, veröffentlichte Stellen nachziehen
    # (-> /en/jobs/<slug>). Der Task ist idempotent: vorhandene EN-Texte bleiben erhalten.
    if job.is_active and not job.is_draft and not getattr(job, "is_external", False):
        from app.services.translation_service import auto_translate_job_to_english
        background_tasks.add_task(auto_translate_job_to_english, job.id)

    return job


@router.delete("/{job_id}")
async def delete_job(
    job_id: int,
    permanent: bool = False,
    deletion_reason: Optional[str] = None,
    deletion_reason_note: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Archiviert oder löscht ein Stellenangebot (nur eigene).
    Mit permanent=true wird die Stelle endgültig gelöscht, sonst nur archiviert.
    deletion_reason: Grund für das Löschen (filled_via_jobon, filled_via_other, etc.)
    deletion_reason_note: Optionale Notiz bei 'other'"""
    from app.models.application import Application
    
    if current_user.role != UserRole.COMPANY:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nur Firmen können Stellenangebote löschen"
        )
    
    company = get_company_for_user(current_user, db)
    job = db.query(JobPosting).filter(
        JobPosting.id == job_id,
        JobPosting.company_id == company.id
    ).first()
    
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stellenangebot nicht gefunden oder keine Berechtigung"
        )
    
    # Löschgrund speichern (für Statistiken)
    if deletion_reason:
        try:
            job.deletion_reason = JobDeletionReason(deletion_reason)
        except ValueError:
            pass  # Ungültiger Grund ignorieren
    job.deletion_reason_note = deletion_reason_note
    job.deleted_at = datetime.utcnow()

    # Bewerber offener Bewerbungen automatisch über die Schließung/Besetzung informieren.
    # Nur bei bewusster Schließung (deletion_reason gesetzt), vor dem endgültigen Löschen.
    if deletion_reason:
        try:
            _notify_applicants_job_closed(job, company, db)
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"Bewerber-Benachrichtigung beim Schließen fehlgeschlagen: {e}")

    if permanent:
        # Endgültig löschen
        applications_count = db.query(Application).filter(Application.job_posting_id == job_id).count()
        
        # Google Indexing: URL aus Index entfernen
        try:
            import asyncio
            asyncio.create_task(google_indexing_service.request_indexing(
                f"https://www.jobonportal.de/jobs/{job.slug}-{job.id}",
                "URL_DELETED"
            ))
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"Google Indexing removal failed: {e}")
        
        db.query(Application).filter(Application.job_posting_id == job_id).delete()
        db.delete(job)
        db.commit()
        return {
            "message": "Stellenangebot endgültig gelöscht",
            "deleted_applications": applications_count
        }
    else:
        # Archivieren (soft delete)
        job.is_active = False
        job.is_archived = True
        job.archived_at = datetime.utcnow()
        db.commit()
        
        # Google Indexing: URL aus Index entfernen
        try:
            import asyncio
            asyncio.create_task(google_indexing_service.request_indexing(
                f"https://www.jobonportal.de/jobs/{job.slug}-{job.id}",
                "URL_DELETED"
            ))
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"Google Indexing removal failed: {e}")
        
        return {
            "message": "Stellenangebot archiviert",
            "can_be_reactivated": True
        }


@router.post("/{job_id}/reactivate", response_model=JobPostingResponse)
async def reactivate_job(
    job_id: int,
    background_tasks: BackgroundTasks,
    new_deadline: Optional[date] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Reaktiviert ein archiviertes Stellenangebot (nur eigene).
    Optional kann eine neue Deadline gesetzt werden (max 1 Monat)."""
    if current_user.role != UserRole.COMPANY:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nur Firmen können Stellenangebote reaktivieren"
        )
    
    company = get_company_for_user(current_user, db)
    job = db.query(JobPosting).filter(
        JobPosting.id == job_id,
        JobPosting.company_id == company.id
    ).first()
    
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stellenangebot nicht gefunden oder keine Berechtigung"
        )
    
    if not job.is_archived:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Diese Stelle ist nicht archiviert"
        )
    
    # Deadline-Validierung (aus Admin-Settings)
    max_deadline_days = get_max_deadline_days(db)
    if new_deadline:
        max_deadline = date.today() + timedelta(days=max_deadline_days)
        if new_deadline > max_deadline:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Die Deadline darf maximal {max_deadline_days} Tage in der Zukunft liegen"
            )
        if new_deadline < date.today():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Die Deadline darf nicht in der Vergangenheit liegen"
            )
        job.deadline = new_deadline
    else:
        # Standard: Max Tage ab heute
        job.deadline = date.today() + timedelta(days=max_deadline_days)
    
    job.is_active = True
    job.is_draft = False
    job.is_archived = False
    job.archived_at = None
    job.updated_at = datetime.utcnow()
    if job.published_at is None:
        job.published_at = datetime.utcnow()

    db.commit()
    db.refresh(job)

    # Google Indexing: Reaktivierte Stelle zur Indexierung anmelden
    try:
        import asyncio
        asyncio.create_task(google_indexing_service.request_indexing(
            f"https://www.jobonportal.de/jobs/{job.slug}-{job.id}",
            "URL_UPDATED"
        ))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f"Google Indexing request failed: {e}")

    # SEO: fehlende EN-Übersetzung nachziehen (idempotent), falls eigene Stelle
    if not getattr(job, "is_external", False):
        from app.services.translation_service import auto_translate_job_to_english
        background_tasks.add_task(auto_translate_job_to_english, job.id)

    return job


@router.get("/my/jobs")
async def get_my_jobs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Listet alle eigenen Stellenangebote (nur Firmen) mit Statistiken"""
    from app.models.job_interaction import JobInteraction, InteractionType
    from app.models.application import Application, ApplicationStatus
    from sqlalchemy import func
    
    if current_user.role != UserRole.COMPANY:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nur Firmen können auf diesen Endpunkt zugreifen"
        )
    
    company = get_company_for_user(current_user, db)
    if not company:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Firmen-Profil nicht gefunden"
        )
    
    jobs = db.query(JobPosting).filter(
        JobPosting.company_id == company.id,
        (JobPosting.is_archived == False) | (JobPosting.is_archived == None)
    ).order_by(JobPosting.created_at.desc()).all()
    
    # Statistiken für alle Jobs auf einmal laden (effizienter)
    job_ids = [job.id for job in jobs]
    
    # Wenn keine Jobs, leere Dicts
    like_counts = {}
    application_counts = {}
    new_application_counts = {}

    if job_ids:
        # Like-Counts pro Job
        like_counts = dict(
            db.query(JobInteraction.job_posting_id, func.count(JobInteraction.id))
            .filter(
                JobInteraction.job_posting_id.in_(job_ids),
                JobInteraction.interaction_type == InteractionType.LIKE
            )
            .group_by(JobInteraction.job_posting_id)
            .all()
        )
        
        # Application-Counts pro Job
        application_counts = dict(
            db.query(Application.job_posting_id, func.count(Application.id))
            .filter(Application.job_posting_id.in_(job_ids))
            .group_by(Application.job_posting_id)
            .all()
        )

        # Neue/unbearbeitete Bewerbungen pro Job = Status "pending" (eingereicht,
        # noch nicht bearbeitet), ohne gefilterte ("stille") Bewerbungen.
        new_application_counts = dict(
            db.query(Application.job_posting_id, func.count(Application.id))
            .filter(
                Application.job_posting_id.in_(job_ids),
                Application.status == ApplicationStatus.PENDING,
                Application.is_filtered == False,  # noqa: E712
            )
            .group_by(Application.job_posting_id)
            .all()
        )

    # Jobs mit Statistiken zurückgeben
    result = []
    for job in jobs:
        position_type_value = job.position_type.value if job.position_type else None
        job_dict = {
            "id": job.id,
            "title": job.title,
            "slug": job.slug,
            "location": job.location,
            "is_active": job.is_active,
            "is_draft": job.is_draft,
            "created_at": job.created_at,
            "deadline": job.deadline,
            "position_type": position_type_value,
            "position_types": [position_type_value] if position_type_value else [],  # Abwärtskompatibilität für altes Frontend
            "admin_translated": job.admin_translated,
            "admin_translated_at": job.admin_translated_at,
            "keep_archived": job.keep_archived,
            "view_count": job.view_count or 0,
            "like_count": like_counts.get(job.id, 0),
            "application_count": application_counts.get(job.id, 0),
            "new_application_count": new_application_counts.get(job.id, 0),
            "email_click_count": job.email_click_count or 0,
            "phone_click_count": job.phone_click_count or 0,
            "is_featured": bool(job.is_featured),
            "featured_by_admin": bool(job.featured_by_admin),
            "featured_until": job.featured_until,
            "last_boosted_at": job.last_boosted_at,
        }
        result.append(job_dict)
    
    return result


@router.get("/my/jobs/archived", response_model=List[JobPostingResponse])
async def get_archived_jobs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Listet alle archivierten Stellenangebote der Firma"""
    if current_user.role != UserRole.COMPANY:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nur Firmen können auf diesen Endpunkt zugreifen"
        )
    
    company = get_company_for_user(current_user, db)
    if not company:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Firmen-Profil nicht gefunden"
        )
    
    # Archivierte Stellen: entweder keep_archived=True ODER nicht älter als 30 Tage
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)
    from sqlalchemy import or_
    jobs = db.query(JobPosting).filter(
        JobPosting.company_id == company.id,
        JobPosting.is_archived == True,
        # Stellen mit keep_archived=True werden immer angezeigt, sonst nur wenn nicht zu alt
        or_(
            JobPosting.keep_archived == True,
        JobPosting.archived_at >= thirty_days_ago
        )
    ).order_by(JobPosting.archived_at.desc()).all()
    
    return jobs


@router.delete("/{job_id}/permanent")
async def delete_job_permanent(
    job_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Löscht ein archiviertes Stellenangebot endgültig (nur eigene)"""
    from app.models.application import Application
    
    if current_user.role != UserRole.COMPANY:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nur Firmen können Stellenangebote löschen"
        )
    
    company = get_company_for_user(current_user, db)
    job = db.query(JobPosting).filter(
        JobPosting.id == job_id,
        JobPosting.company_id == company.id
    ).first()
    
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stellenangebot nicht gefunden oder keine Berechtigung"
        )
    
    # Endgültig löschen
    applications_count = db.query(Application).filter(Application.job_posting_id == job_id).count()
    db.query(Application).filter(Application.job_posting_id == job_id).delete()
    db.delete(job)
    db.commit()
    return {
        "message": "Stellenangebot endgültig gelöscht",
        "deleted_applications": applications_count
    }


from pydantic import BaseModel

class TranslateJobRequest(BaseModel):
    languages: List[str]  # z.B. ["en", "es", "ru"]


@router.post("/{job_id}/translate")
async def translate_job(
    job_id: int,
    request: TranslateJobRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Firma übersetzt ihre eigene Stellenanzeige in die gewählten Sprachen.
    Verwendet DeepL API.
    """
    from app.services.translation_service import translate_job_fields, get_deepl_status
    from sqlalchemy.orm.attributes import flag_modified
    
    # Firma prüfen
    company = get_company_for_user(current_user, db)
    if not company:
        raise HTTPException(status_code=403, detail="Nur für Firmen")
    
    # Job laden und prüfen ob er zur Firma gehört
    job = db.query(JobPosting).filter(
        JobPosting.id == job_id,
        JobPosting.company_id == company.id
    ).first()
    if not job:
        raise HTTPException(status_code=404, detail="Stelle nicht gefunden oder keine Berechtigung")
    
    # DeepL Status prüfen
    deepl_status = get_deepl_status()
    if not deepl_status.get("configured"):
        raise HTTPException(
            status_code=503, 
            detail="Übersetzungsservice nicht verfügbar. Bitte kontaktieren Sie den Support."
        )
    
    # Verfügbare Sprachen
    valid_languages = ["en", "es", "ru"]
    languages_to_translate = [lang for lang in request.languages if lang in valid_languages]
    
    if not languages_to_translate:
        raise HTTPException(status_code=400, detail="Keine gültigen Sprachen angegeben")
    
    # Bestehende Übersetzungen laden oder initialisieren
    translations = job.translations or {}
    available_languages = job.available_languages or ["de"]
    
    translated_languages = []
    errors = []
    
    for target_lang in languages_to_translate:
        try:
            # Übersetzen
            translated = await translate_job_fields(
                title=job.title,
                description=job.description,
                tasks=job.tasks,
                requirements=job.requirements,
                benefits=job.benefits,
                target_lang=target_lang,
                source_lang='de'
            )
            
            if translated and translated.get('title'):
                translations[target_lang] = translated
                if target_lang not in available_languages:
                    available_languages.append(target_lang)
                translated_languages.append(target_lang)
            else:
                errors.append(f"{target_lang}: Übersetzung fehlgeschlagen")
                
        except Exception as e:
            errors.append(f"{target_lang}: {str(e)}")
    
    # Job aktualisieren
    if translated_languages:
        job.translations = translations
        job.available_languages = available_languages
        flag_modified(job, "translations")
        flag_modified(job, "available_languages")
        db.commit()
    
    return {
        "success": len(translated_languages) > 0,
        "translated_languages": translated_languages,
        "errors": errors,
        "available_languages": job.available_languages
    }


class TranslateTextRequest(BaseModel):
    texts: dict  # {"title": "...", "description": "...", etc.}
    target_language: str  # "en", "es", "ru"


@router.post("/translate-text")
async def translate_text_direct(
    request: TranslateTextRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Direkte Textübersetzung für Firmen (ohne Job-ID).
    Wird verwendet beim Erstellen neuer Stellen.
    """
    from app.services.translation_service import translate_job_fields, get_deepl_status
    
    # Firma prüfen
    company = get_company_for_user(current_user, db)
    if not company:
        raise HTTPException(status_code=403, detail="Nur für Firmen")
    
    # DeepL Status prüfen
    deepl_status = get_deepl_status()
    if not deepl_status.get("configured"):
        raise HTTPException(
            status_code=503, 
            detail="Übersetzungsservice nicht verfügbar"
        )
    
    # Gültige Sprachen
    valid_languages = ["en", "es", "ru"]
    target_lang = request.target_language.lower()
    if target_lang not in valid_languages:
        raise HTTPException(status_code=400, detail="Ungültige Zielsprache")
    
    try:
        translated = await translate_job_fields(
            title=request.texts.get("title", ""),
            description=request.texts.get("description", ""),
            tasks=request.texts.get("tasks", ""),
            requirements=request.texts.get("requirements", ""),
            benefits=request.texts.get("benefits", ""),
            target_lang=target_lang,
            source_lang='de'
        )
        
        return translated
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Übersetzung fehlgeschlagen: {str(e)}")


class AiGenerateJobRequest(BaseModel):
    prompt: str


@router.post("/ai-generate")
async def ai_generate_job(
    request: AiGenerateJobRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Erzeugt aus Freitext-Stichpunkten eine vollständige, AGG-konforme
    Stellenanzeige (Felder für das Formular). Nur für Firmen.
    """
    company = get_company_for_user(current_user, db)
    if not company:
        raise HTTPException(status_code=403, detail="Nur für Firmen")

    # Premium-Gate: KI-Stellengenerator nur für Premium-Accounts
    if not getattr(company, "is_premium", False):
        raise HTTPException(status_code=403, detail="Diese Funktion ist nur für Premium-Accounts verfügbar.")

    prompt = (request.prompt or "").strip()
    if len(prompt) < 10:
        raise HTTPException(status_code=400, detail="Bitte gib ein paar mehr Stichpunkte ein (mind. 10 Zeichen).")
    if len(prompt) > 4000:
        raise HTTPException(status_code=400, detail="Eingabe zu lang (max. 4000 Zeichen).")

    company_context = {
        "company_name": company.company_name,
        "industry": company.industry,
        "city": company.city,
        "website": company.website,
        "description": company.description,
    }

    from app.services.job_writer_service import generate_job_posting
    result = generate_job_posting(prompt, company_context)

    if not result:
        raise HTTPException(
            status_code=500,
            detail="KI-Generierung fehlgeschlagen. Ist der ANTHROPIC_API_KEY konfiguriert?"
        )

    # Token-Verbrauch zur Auswertung mitschreiben (kumulative Zähler in den Settings)
    usage = result.pop("_usage", {"input_tokens": 0, "output_tokens": 0})
    try:
        from app.services.settings_service import get_setting, set_setting
        count = int(get_setting(db, "ai_job_gen_count", 0) or 0) + 1
        in_tok = int(get_setting(db, "ai_job_gen_input_tokens", 0) or 0) + int(usage.get("input_tokens", 0))
        out_tok = int(get_setting(db, "ai_job_gen_output_tokens", 0) or 0) + int(usage.get("output_tokens", 0))
        set_setting(db, "ai_job_gen_count", count)
        set_setting(db, "ai_job_gen_input_tokens", in_tok)
        set_setting(db, "ai_job_gen_output_tokens", out_tok)
        db.commit()
    except Exception:
        db.rollback()

    # Kontaktdaten aus dem Firmenprofil vorbefüllen (nur wenn noch nicht in der Anzeige)
    result["contact_person"] = company.contact_person or None
    result["contact_phone"] = company.phone or None
    result["contact_email"] = current_user.email or None
    # Standort aus Profil ergänzen, falls die KI keinen erkannt hat
    # PLZ nur dann vom Firmensitz übernehmen, wenn auch der Ort vom Firmensitz kommt –
    # sonst entsteht z.B. „Norderney" + Berliner PLZ (falsche Adresse im Google-JobPosting).
    if not result.get("location") and company.city:
        result["location"] = company.city
        if not result.get("postal_code") and company.postal_code:
            result["postal_code"] = company.postal_code

    return result


@router.get("/{job_id}/match")
async def get_job_match_score(
    job_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Berechnet den Matching-Score zwischen Bewerber und Stelle (nur für eingeloggte Bewerber)"""
    from app.models.applicant import Applicant
    from app.services.matching_service import calculate_match_score
    from app.services.settings_service import is_applicant_matching_enabled
    
    # Feature Flag prüfen
    if not is_applicant_matching_enabled(db):
        return {"enabled": False, "message": "Matching ist derzeit deaktiviert"}
    
    # Nur für Bewerber
    if current_user.role != UserRole.APPLICANT:
        return {"enabled": False, "message": "Matching nur für Bewerber verfügbar"}
    
    job = db.query(JobPosting).filter(JobPosting.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Stelle nicht gefunden")
    
    applicant = db.query(Applicant).filter(Applicant.user_id == current_user.id).first()
    if not applicant:
        return {"enabled": True, "message": "Profil unvollständig", "total_score": 0}
    
    match = calculate_match_score(applicant, job)
    return {
        "enabled": True,
        "job_id": job_id,
        **match
    }


# ============ Job Interactions (Like/Report) ============

class LikeJobRequest(BaseModel):
    pass  # Keine Parameter nötig


class ReportJobRequest(BaseModel):
    reason: str  # ReportReason value
    note: Optional[str] = None


@router.post("/{job_id}/like")
async def like_job(
    job_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Bewerber merkt sich eine Stelle (Like)"""
    from app.models.job_interaction import JobInteraction, InteractionType
    from app.models.applicant import Applicant
    
    if current_user.role != UserRole.APPLICANT:
        raise HTTPException(status_code=403, detail="Nur für Bewerber")
    
    applicant = db.query(Applicant).filter(Applicant.user_id == current_user.id).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Bewerber-Profil nicht gefunden")
    
    job = db.query(JobPosting).filter(JobPosting.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Stelle nicht gefunden")
    
    # Prüfen ob bereits geliked
    existing = db.query(JobInteraction).filter(
        JobInteraction.applicant_id == applicant.id,
        JobInteraction.job_posting_id == job_id,
        JobInteraction.interaction_type == InteractionType.LIKE
    ).first()
    
    if existing:
        # Unlike - entfernen
        db.delete(existing)
        db.commit()
        return {"liked": False, "message": "Stelle aus Merkliste entfernt"}
    
    # Like hinzufügen
    interaction = JobInteraction(
        applicant_id=applicant.id,
        job_posting_id=job_id,
        interaction_type=InteractionType.LIKE
    )
    db.add(interaction)
    db.commit()
    
    return {"liked": True, "message": "Stelle gemerkt"}


@router.post("/{job_id}/report")
async def report_job(
    job_id: int,
    request: ReportJobRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Bewerber meldet eine Stelle negativ"""
    from app.models.job_interaction import JobInteraction, InteractionType, ReportReason
    from app.models.applicant import Applicant
    
    if current_user.role != UserRole.APPLICANT:
        raise HTTPException(status_code=403, detail="Nur für Bewerber")
    
    applicant = db.query(Applicant).filter(Applicant.user_id == current_user.id).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Bewerber-Profil nicht gefunden")
    
    job = db.query(JobPosting).filter(JobPosting.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Stelle nicht gefunden")
    
    # Validiere Grund
    try:
        reason = ReportReason(request.reason)
    except ValueError:
        raise HTTPException(status_code=400, detail="Ungültiger Meldegrund")
    
    # Prüfen ob bereits gemeldet
    existing = db.query(JobInteraction).filter(
        JobInteraction.applicant_id == applicant.id,
        JobInteraction.job_posting_id == job_id,
        JobInteraction.interaction_type == InteractionType.REPORT
    ).first()
    
    if existing:
        raise HTTPException(status_code=400, detail="Stelle bereits gemeldet")
    
    # Report hinzufügen
    interaction = JobInteraction(
        applicant_id=applicant.id,
        job_posting_id=job_id,
        interaction_type=InteractionType.REPORT,
        report_reason=reason,
        report_note=request.note
    )
    db.add(interaction)
    db.commit()
    
    return {"reported": True, "message": "Stelle gemeldet"}


@router.get("/my/liked")
async def get_liked_jobs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Gibt alle gemerkten Stellen des Bewerbers zurück"""
    from app.models.job_interaction import JobInteraction, InteractionType
    from app.models.applicant import Applicant
    
    if current_user.role != UserRole.APPLICANT:
        raise HTTPException(status_code=403, detail="Nur für Bewerber")
    
    applicant = db.query(Applicant).filter(Applicant.user_id == current_user.id).first()
    if not applicant:
        return {"jobs": [], "total": 0}
    
    liked_interactions = db.query(JobInteraction).filter(
        JobInteraction.applicant_id == applicant.id,
        JobInteraction.interaction_type == InteractionType.LIKE
    ).all()
    
    job_ids = [i.job_posting_id for i in liked_interactions]
    
    jobs = db.query(JobPosting).filter(
        JobPosting.id.in_(job_ids),
        JobPosting.is_active == True
    ).all()
    
    return {
        "jobs": [
            {
                "id": job.id,
                "title": job.title,
                "company_name": job.company.company_name if job.company else None,
                "location": job.location,
                "position_type": job.position_type.value if job.position_type else None,
                "deadline": job.deadline.isoformat() if job.deadline else None,
                "liked_at": next((i.created_at.isoformat() for i in liked_interactions if i.job_posting_id == job.id), None)
            }
            for job in jobs
        ],
        "total": len(jobs)
    }


@router.get("/{job_id}/interaction")
async def get_job_interaction(
    job_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Gibt den Interaktionsstatus für eine Stelle zurück (liked/reported)"""
    from app.models.job_interaction import JobInteraction, InteractionType
    from app.models.applicant import Applicant
    
    if current_user.role != UserRole.APPLICANT:
        return {"liked": False, "reported": False}
    
    applicant = db.query(Applicant).filter(Applicant.user_id == current_user.id).first()
    if not applicant:
        return {"liked": False, "reported": False}
    
    interactions = db.query(JobInteraction).filter(
        JobInteraction.applicant_id == applicant.id,
        JobInteraction.job_posting_id == job_id
    ).all()
    
    liked = any(i.interaction_type == InteractionType.LIKE for i in interactions)
    reported = any(i.interaction_type == InteractionType.REPORT for i in interactions)
    
    return {"liked": liked, "reported": reported}



@router.post("/{job_id}/external-click")
async def track_external_click(job_id: int, db: Session = Depends(get_db)):
    """Trackt einen Klick auf den externen Bewerbungslink (BA-Stellen)"""
    job = db.query(JobPosting).filter(JobPosting.id == job_id, JobPosting.is_active == True).first()
    if job and job.is_external:
        job.external_click_count = (job.external_click_count or 0) + 1
        db.commit()
    return {"tracked": True}


@router.post("/{job_id}/contact-click")
async def track_contact_click(job_id: int, type: str, db: Session = Depends(get_db)):
    """Trackt einen Klick auf die Kontakt-E-Mail bzw. -Telefonnummer einer Stelle
    (für Ad-/Performance-Messung). type = 'email' | 'phone'."""
    job = db.query(JobPosting).filter(JobPosting.id == job_id, JobPosting.is_active == True).first()
    if job:
        if type == "email":
            job.email_click_count = (job.email_click_count or 0) + 1
            db.commit()
        elif type == "phone":
            job.phone_click_count = (job.phone_click_count or 0) + 1
            db.commit()
    return {"tracked": True}


@router.post("/admin/reindex-all")
async def reindex_all_jobs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Admin: Alle aktiven Jobs an Google Indexing API senden.
    Nutze dies einmalig um bereits bestehende Jobs zu indexieren.
    Limit: Google erlaubt 200 Anfragen pro Tag (kostenfrei).
    """
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Nur für Admins")

    jobs = db.query(JobPosting).filter(
        JobPosting.is_active == True,
        JobPosting.is_archived == False,
        JobPosting.is_draft == False,
    ).all()
    # Externe (BA-)Stellen sind noindex -> nicht bei Google anmelden (verschwendet Kontingent)
    jobs = [j for j in jobs if not getattr(j, "is_external", False)]

    total = len(jobs)
    error_messages: dict = {}
    sent = 0
    errors = 0
    skipped = 0
    results = []

    # Google erlaubt 200 Indexing-Requests/Tag — bei mehr Jobs: Sitemap-Ping reicht
    DAILY_LIMIT = 200

    if not google_indexing_service.is_configured():
        # Kein API-Key: Sitemap-Ping als Fallback
        await google_indexing_service.ping_sitemap()
        return {
            "message": "Google Indexing API nicht konfiguriert. Sitemap-Ping gesendet.",
            "total_jobs": total,
            "api_configured": False,
        }

    for job in jobs[:DAILY_LIMIT]:
        if not job.slug:
            from app.services.slug_service import generate_job_slug as _gen_slug
            job.slug = _gen_slug(job.title, job.location, job.accommodation_provided)
            db.commit()

        url = f"https://www.jobonportal.de/jobs/{job.slug}-{job.id}"
        try:
            import asyncio
            success = await google_indexing_service.request_indexing(url, "URL_UPDATED")
            if success:
                sent += 1
                results.append({"url": url, "status": "ok"})
            else:
                errors += 1
                msg = google_indexing_service.last_error or "Unbekannter Fehler"
                error_messages[msg] = error_messages.get(msg, 0) + 1
                results.append({"url": url, "status": "error", "error": msg})
            # Rate-Limit: kurze Pause zwischen Anfragen
            await asyncio.sleep(0.1)
        except Exception as e:
            errors += 1
            results.append({"url": url, "status": f"error: {str(e)}"})

    skipped = max(0, total - DAILY_LIMIT)

    return {
        "message": f"{sent} Jobs zur Indexierung angemeldet, {errors} Fehler, {skipped} übersprungen (Daily Limit).",
        "total_jobs": total,
        "sent": sent,
        "errors": errors,
        "skipped_due_to_limit": skipped,
        "api_configured": True,
        "service_account": google_indexing_service.service_account_email,
        "error_messages": [{"message": m, "count": c} for m, c in error_messages.items()],
        "results": results,
    }


# ========== PREMIUM: HERVORHEBEN & BOOSTER ==========

FEATURE_LIMIT_PER_MONTH = 1   # Premium: 1 Stelle pro Monat hervorheben
BOOST_LIMIT_PER_MONTH = 2     # Premium: 2x pro Monat Booster aktivieren
FEATURE_DURATION_DAYS = 30


def _month_start() -> datetime:
    now = datetime.utcnow()
    return datetime(now.year, now.month, 1)


def _promotion_count(db: Session, company_id: int, kind: str) -> int:
    from app.models.job_promotion import JobPromotion
    return db.query(JobPromotion).filter(
        JobPromotion.company_id == company_id,
        JobPromotion.kind == kind,
        JobPromotion.created_at >= _month_start(),
    ).count()


@router.get("/promotions/status")
async def get_promotion_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Premium-Status + verbleibende Hervorhebungen/Booster im aktuellen Monat."""
    company = get_company_for_user(current_user, db)
    if not company:
        raise HTTPException(status_code=403, detail="Nur für Firmen")

    is_premium = bool(getattr(company, "is_premium", False))
    features_used = _promotion_count(db, company.id, "feature") if is_premium else 0
    boosts_used = _promotion_count(db, company.id, "boost") if is_premium else 0
    return {
        "is_premium": is_premium,
        "feature_limit": FEATURE_LIMIT_PER_MONTH,
        "feature_used": features_used,
        "feature_remaining": max(0, FEATURE_LIMIT_PER_MONTH - features_used),
        "boost_limit": BOOST_LIMIT_PER_MONTH,
        "boost_used": boosts_used,
        "boost_remaining": max(0, BOOST_LIMIT_PER_MONTH - boosts_used),
    }


def _get_own_job(job_id: int, company, db: Session) -> JobPosting:
    job = db.query(JobPosting).filter(
        JobPosting.id == job_id,
        JobPosting.company_id == company.id
    ).first()
    if not job:
        raise HTTPException(status_code=404, detail="Stelle nicht gefunden")
    return job


@router.post("/{job_id}/feature")
async def feature_own_job(
    job_id: int,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Premium: Eigene Stelle hervorheben (1x pro Monat)."""
    from app.models.job_promotion import JobPromotion
    company = get_company_for_user(current_user, db)
    if not company:
        raise HTTPException(status_code=403, detail="Nur für Firmen")
    if not getattr(company, "is_premium", False):
        raise HTTPException(status_code=403, detail="Diese Funktion ist nur für Premium-Accounts verfügbar.")

    if _promotion_count(db, company.id, "feature") >= FEATURE_LIMIT_PER_MONTH:
        raise HTTPException(status_code=429, detail="Du hast dein Hervorheben-Kontingent für diesen Monat aufgebraucht.")

    job = _get_own_job(job_id, company, db)
    job.is_featured = True
    job.featured_by_admin = False
    job.featured_requested_at = datetime.utcnow()
    job.featured_until = datetime.utcnow() + timedelta(days=FEATURE_DURATION_DAYS)
    db.add(JobPromotion(company_id=company.id, job_id=job.id, kind="feature"))
    db.commit()
    # FB-Gruppenpost (DE/ES) automatisch im Hintergrund generieren
    from app.services.facebook_post_generator import generate_and_store_job_post
    background_tasks.add_task(generate_and_store_job_post, job.id)
    return {"message": "Stelle wird hervorgehoben.", "featured_until": job.featured_until}


@router.post("/{job_id}/boost")
async def boost_own_job(
    job_id: int,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Premium: Booster für eigene Stelle aktivieren (2x pro Monat).
    Hat keine technische Wirkung – der Admin sieht die Anfrage und postet manuell."""
    from app.models.job_promotion import JobPromotion
    company = get_company_for_user(current_user, db)
    if not company:
        raise HTTPException(status_code=403, detail="Nur für Firmen")
    if not getattr(company, "is_premium", False):
        raise HTTPException(status_code=403, detail="Diese Funktion ist nur für Premium-Accounts verfügbar.")

    if _promotion_count(db, company.id, "boost") >= BOOST_LIMIT_PER_MONTH:
        raise HTTPException(status_code=429, detail="Du hast dein Booster-Kontingent für diesen Monat aufgebraucht.")

    job = _get_own_job(job_id, company, db)
    job.last_boosted_at = datetime.utcnow()
    db.add(JobPromotion(company_id=company.id, job_id=job.id, kind="boost"))
    db.commit()
    # FB-Gruppenpost (DE/ES) automatisch im Hintergrund generieren
    from app.services.facebook_post_generator import generate_and_store_job_post
    background_tasks.add_task(generate_and_store_job_post, job.id)
    used = _promotion_count(db, company.id, "boost")
    return {
        "message": "Stelle wird geboostert.",
        "boost_used": used,
        "boost_limit": BOOST_LIMIT_PER_MONTH,
        "last_boosted_at": job.last_boosted_at,
    }
