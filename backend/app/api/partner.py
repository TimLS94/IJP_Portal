"""
Partner-Links API

Öffentliche read-only Ansicht für externe Partner (Sprachschulen, Agenturen),
die Bewerber an IJP vermitteln. Kein Login — nur Token-Validierung.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, File, Form
from fastapi.responses import Response
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import Optional, List
from datetime import datetime, timedelta
from pydantic import BaseModel

from app.core.database import get_db, utc_now
from app.core.config import settings
from app.core.security import get_current_user, verify_password, get_password_hash, create_access_token, decode_token
from app.models.user import User, UserRole
from app.models.partner_link import PartnerLink
from app.models.interview_candidate import InterviewCandidate
from app.models.applicant import Applicant
from app.models.document import Document, DocumentType, DOCUMENT_REQUIREMENTS
from app.models.job_request import JobRequest, JobRequestStatus, JOB_REQUEST_STATUS_LABELS, JOB_REQUEST_STATUS_COLORS, INTERNAL_JOB_REQUEST_STATUSES
from app.models.applicant import PositionType
from app.models.partner_employer import PartnerEmployerOption, ApplicantEmployerWish
from app.models.ijp import IJPBetrieb

import logging
logger = logging.getLogger(__name__)

router = APIRouter(tags=["Partner"])

# Gültigkeit des Zugangs, mit dem ein Partner das Studentenprofil im neuen Tab
# ausfüllt (statt 30 Tage wie ein normaler Login).
_ONBEHALF_TTL = timedelta(hours=8)

# ── Document type labels ───────────────────────────────────────────────────────

DOC_TYPE_LABELS = {
    DocumentType.PASSPORT: "Reisepass",
    DocumentType.CV: "Lebenslauf",
    DocumentType.PHOTO: "Bewerbungsfoto",
    DocumentType.ENROLLMENT_CERT: "Immatrikulationsbescheinigung",
    DocumentType.ENROLLMENT_TRANSLATION: "Immatrikulation (Übersetzung)",
    DocumentType.BA_DECLARATION: "BA-Erklärung",
    DocumentType.LANGUAGE_CERT: "Sprachzertifikat",
    DocumentType.DIPLOMA: "Abschlusszeugnis",
    DocumentType.SCHOOL_CERT: "Schulzeugnis",
    DocumentType.WORK_REFERENCE: "Arbeitszeugnis",
    DocumentType.VISA: "Visum",
    DocumentType.COVER_LETTER: "Anschreiben",
    DocumentType.OTHER: "Sonstiges",
}

POSITION_TYPE_LABELS = {
    "studentenferienjob": "Studentenferienjob",
    "saisonjob": "Saisonjob",
    "fachkraft": "Fachkraft",
    "ausbildung": "Ausbildung",
    "workandholiday": "Work & Holiday",
}

GENDER_LABELS = {
    "male": "Männlich",
    "female": "Weiblich",
    "diverse": "Divers",
}


def _compose_address(applicant: Applicant) -> str:
    """Baut die Heimatadresse als einzeiligen String zusammen (für CSV/Anzeige)."""
    street = " ".join(p for p in [(applicant.street or "").strip(), (applicant.house_number or "").strip()] if p).strip()
    city = " ".join(p for p in [(applicant.postal_code or "").strip(), (applicant.city or "").strip()] if p).strip()
    parts = [p for p in [street, city, (applicant.country or "").strip()] if p]
    return ", ".join(parts)


def _build_applicant_entry(applicant: Applicant, db: Session) -> dict:
    """Baut einen Datensatz für die Partner-Ansicht auf."""
    # E-Mail-Adresse des Bewerbers (für den Partner sichtbar)
    _user = db.query(User).filter(User.id == applicant.user_id).first()
    _email = _user.email if _user else None
    # Aktiver IJP-Auftrag (neuester)
    job_request = (
        db.query(JobRequest)
        .filter(JobRequest.applicant_id == applicant.id)
        .order_by(JobRequest.created_at.desc())
        .first()
    )

    # Position type: bevorzuge JobRequest, Fallback auf Profil
    if job_request and job_request.position_type:
        pos_type = job_request.position_type.value
    elif applicant.position_type:
        pos_type = applicant.position_type.value
    else:
        pos_type = None

    # Dokument-Checkliste
    uploaded_docs = db.query(Document.document_type).filter(Document.applicant_id == applicant.id).all()
    uploaded_types = {d[0] for d in uploaded_docs}

    from app.services.document_requirements_service import get_for_position
    requirements = get_for_position(db, pos_type) if pos_type else {}
    required_docs = requirements.get("required", [])
    optional_docs = requirements.get("optional", [])

    doc_checklist_required = [
        {
            "type": dt.value,
            "label": DOC_TYPE_LABELS.get(dt, dt.value),
            "uploaded": dt in uploaded_types,
        }
        for dt in required_docs
    ]
    doc_checklist_optional = [
        {
            "type": dt.value,
            "label": DOC_TYPE_LABELS.get(dt, dt.value),
            "uploaded": dt in uploaded_types,
        }
        for dt in optional_docs
    ]

    required_complete = all(d["uploaded"] for d in doc_checklist_required)
    required_count = sum(1 for d in doc_checklist_required if d["uploaded"])

    # Status für den Partner (public_status hat Vorrang)
    if job_request:
        display_status = job_request.public_status or job_request.status
        if job_request.public_status:
            status_label = JOB_REQUEST_STATUS_LABELS.get(job_request.public_status)
            status_color = JOB_REQUEST_STATUS_COLORS.get(job_request.public_status)
        elif job_request.status in INTERNAL_JOB_REQUEST_STATUSES:
            status_label = "In Bearbeitung"
            status_color = "blue"
        else:
            status_label = JOB_REQUEST_STATUS_LABELS.get(job_request.status)
            status_color = JOB_REQUEST_STATUS_COLORS.get(job_request.status)
    else:
        display_status = None
        status_label = None
        status_color = None

    # Von IJP „an den Partner" geschickte Unterlagen (zum Download im Partner-Portal).
    shared_docs = (
        db.query(Document)
        .filter(Document.applicant_id == applicant.id, Document.shared_with_partner == True)  # noqa: E712
        .order_by(Document.uploaded_at.desc())
        .all()
    )
    shared_documents = [
        {
            "id": d.id,
            "label": d.description or DOC_TYPE_LABELS.get(d.document_type, "Dokument"),
            "original_name": d.original_name,
            "uploaded_at": d.uploaded_at,
        }
        for d in shared_docs
    ]

    return {
        "applicant_id": applicant.id,
        "first_name": applicant.first_name,
        "last_name": applicant.last_name,
        "email": _email,
        # Editierbar, sobald der Link "Daten nachträglich bearbeiten erlauben"
        # gesetzt hat (dieser Gate wird in get_partner_view angewendet) – unabhängig
        # davon, ob der Student ein eigenes Passwort hat.
        "editable_by_partner": bool(_user),
        "has_password": bool(_user and _user.password_hash),  # True = Student verwaltet selbst
        "position_type": pos_type,
        "position_type_label": POSITION_TYPE_LABELS.get(pos_type) if pos_type else None,
        "registered_at": applicant.created_at if hasattr(applicant, "created_at") else None,
        # Personendaten für CSV-Export
        "gender": applicant.gender.value if getattr(applicant, "gender", None) else None,
        "gender_label": GENDER_LABELS.get(applicant.gender.value) if getattr(applicant, "gender", None) else None,
        "salutation": {"male": "Herr", "female": "Frau"}.get(applicant.gender.value, "") if getattr(applicant, "gender", None) else "",
        "date_of_birth": applicant.date_of_birth if getattr(applicant, "date_of_birth", None) else None,
        "place_of_birth": applicant.place_of_birth or None,
        "studying_since": applicant.studying_since if getattr(applicant, "studying_since", None) else None,
        "address": _compose_address(applicant),
        "street": applicant.street or None,
        "house_number": applicant.house_number or None,
        "postal_code": applicant.postal_code or None,
        "city": applicant.city or None,
        "country": applicant.country or None,
        "has_drivers_license": getattr(applicant, "has_drivers_license", None),
        "drivers_license_classes": getattr(applicant, "drivers_license_classes", None) or None,
        "semester_break_start": applicant.semester_break_start if getattr(applicant, "semester_break_start", None) else None,
        "semester_break_end": applicant.semester_break_end if getattr(applicant, "semester_break_end", None) else None,
        # IJP-Auftrag
        "has_job_request": job_request is not None,
        "job_request_id": job_request.id if job_request else None,
        "job_request_created_at": job_request.created_at if job_request else None,
        "job_request_status": display_status.value if display_status else None,
        "job_request_status_label": status_label,
        "job_request_status_color": status_color,
        # Aktueller öffentlicher Status (für das Partner-Status-Feld: Botschaft/Visum/Reise)
        "public_status": job_request.public_status.value if (job_request and job_request.public_status) else None,
        "travel_date": (job_request.travel_date.date().isoformat() if (job_request and job_request.travel_date) else None),
        # Dokument-Übersicht
        "docs_required_total": len(doc_checklist_required),
        "docs_required_uploaded": required_count,
        "docs_complete": required_complete,
        "doc_checklist_required": doc_checklist_required,
        "doc_checklist_optional": doc_checklist_optional,
        "total_docs_uploaded": len(uploaded_types),
        # Von IJP an den Partner bereitgestellte Unterlagen (Download im Partner-Portal)
        "shared_documents": shared_documents,
    }


# ── Admin-Schemas ──────────────────────────────────────────────────────────────

class CreatePartnerLinkSchema(BaseModel):
    name: str
    partner_source: str
    notes: Optional[str] = None
    can_add_students: Optional[bool] = None
    can_edit_students: Optional[bool] = None
    can_add_interview_candidates: Optional[bool] = None
    send_onboarding_email: Optional[bool] = None
    notification_emails: Optional[str] = None
    documents_to_partner: Optional[bool] = None
    can_import_students: Optional[bool] = None
    import_template: Optional[str] = None
    can_import_documents: Optional[bool] = None
    password: Optional[str] = None  # Klartext zum Setzen; leer/None = kein Passwort
    employer_option_ids: Optional[List[int]] = None  # CRM-Betriebe fürs Wunsch-Arbeitgeber-Dropdown


class UpdatePartnerLinkSchema(BaseModel):
    name: Optional[str] = None
    partner_source: Optional[str] = None
    is_active: Optional[bool] = None
    notes: Optional[str] = None
    can_add_students: Optional[bool] = None
    can_edit_students: Optional[bool] = None
    can_add_interview_candidates: Optional[bool] = None
    send_onboarding_email: Optional[bool] = None
    notification_emails: Optional[str] = None
    documents_to_partner: Optional[bool] = None
    can_import_students: Optional[bool] = None
    import_template: Optional[str] = None
    can_import_documents: Optional[bool] = None
    password: Optional[str] = None  # Klartext zum Setzen; "" = Passwortschutz entfernen
    employer_option_ids: Optional[List[int]] = None  # None = unverändert, [] = Liste leeren


def require_admin(current_user: User = Depends(get_current_user)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin-Rechte erforderlich")
    return current_user


# ── Wunsch-Arbeitgeber: Hilfsfunktionen ──────────────────────────────────────

def _employer_options(db: Session, link: "PartnerLink") -> list:
    """Vom Admin für diesen Partner freigegebene CRM-Betriebe (alphabetisch)."""
    rows = (
        db.query(IJPBetrieb.id, IJPBetrieb.name)
        .join(PartnerEmployerOption, PartnerEmployerOption.betrieb_id == IJPBetrieb.id)
        .filter(PartnerEmployerOption.partner_link_id == link.id)
        .order_by(IJPBetrieb.name.asc())
        .all()
    )
    return [{"id": bid, "name": name} for bid, name in rows]


def _set_employer_options(db: Session, link: "PartnerLink", ids: List[int]) -> None:
    wanted = {int(i) for i in ids}
    if wanted:
        found = {bid for (bid,) in db.query(IJPBetrieb.id).filter(IJPBetrieb.id.in_(wanted)).all()}
        missing = wanted - found
        if missing:
            raise HTTPException(status_code=400, detail=f"Unbekannte Betriebe: {sorted(missing)}")
    current = {o.betrieb_id: o for o in db.query(PartnerEmployerOption).filter(PartnerEmployerOption.partner_link_id == link.id).all()}
    for bid, opt in current.items():
        if bid not in wanted:
            db.delete(opt)
    for bid in wanted - set(current):
        db.add(PartnerEmployerOption(partner_link_id=link.id, betrieb_id=bid))


# ── Admin Endpoints ────────────────────────────────────────────────────────────

@router.get("/admin/partner-links")
async def list_partner_links(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Listet alle Partner-Links."""
    links = db.query(PartnerLink).order_by(PartnerLink.created_at.desc()).all()
    result = []
    for link in links:
        applicant_count = (
            db.query(func.count(Applicant.id))
            .filter(Applicant.invite_source == link.partner_source)
            .scalar()
        )
        result.append({
            "id": link.id,
            "name": link.name,
            "partner_source": link.partner_source,
            "token": link.token,
            "is_active": link.is_active,
            "notes": link.notes,
            "can_add_students": bool(getattr(link, "can_add_students", True)),
            "can_edit_students": bool(getattr(link, "can_edit_students", False)),
            "can_add_interview_candidates": bool(getattr(link, "can_add_interview_candidates", False)),
            "send_onboarding_email": bool(getattr(link, "send_onboarding_email", True)),
            "notification_emails": getattr(link, "notification_emails", None) or "",
            "documents_to_partner": bool(getattr(link, "documents_to_partner", False)),
            "can_import_students": bool(getattr(link, "can_import_students", False)),
            "import_template": getattr(link, "import_template", None) or "",
            "can_import_documents": bool(getattr(link, "can_import_documents", False)),
            "has_password": bool(getattr(link, "password_hash", None)),
            "password": getattr(link, "password_plain", None),  # Klartext (nur Admin) zum Wiederanzeigen
            "applicant_count": applicant_count,
            "employer_option_ids": [o["id"] for o in _employer_options(db, link)],
            "created_at": link.created_at,
            "last_accessed_at": link.last_accessed_at,
        })
    return {"links": result}


@router.post("/admin/partner-links")
async def create_partner_link(
    data: CreatePartnerLinkSchema,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Erstellt einen neuen Partner-Link."""
    link = PartnerLink(
        name=data.name,
        partner_source=data.partner_source,
        token=PartnerLink.generate_token(),
        notes=data.notes,
        can_add_students=True if data.can_add_students is None else data.can_add_students,
        can_edit_students=False if data.can_edit_students is None else data.can_edit_students,
        can_add_interview_candidates=False if data.can_add_interview_candidates is None else data.can_add_interview_candidates,
        send_onboarding_email=True if data.send_onboarding_email is None else data.send_onboarding_email,
        notification_emails=((data.notification_emails or "").strip() or None),
        documents_to_partner=False if data.documents_to_partner is None else data.documents_to_partner,
        can_import_students=False if data.can_import_students is None else data.can_import_students,
        import_template=((data.import_template or "").strip() or None),
        can_import_documents=False if data.can_import_documents is None else data.can_import_documents,
        password_hash=(get_password_hash(data.password) if (data.password or "").strip() else None),
        password_plain=((data.password or "").strip() or None),
    )
    db.add(link)
    db.commit()
    db.refresh(link)
    if data.employer_option_ids:
        _set_employer_options(db, link, data.employer_option_ids)
        db.commit()
    return {"id": link.id, "token": link.token, "name": link.name}


@router.patch("/admin/partner-links/{link_id}")
async def update_partner_link(
    link_id: int,
    data: UpdatePartnerLinkSchema,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Aktualisiert einen Partner-Link (Name, Quelle, aktiv/inaktiv)."""
    link = db.query(PartnerLink).filter(PartnerLink.id == link_id).first()
    if not link:
        raise HTTPException(status_code=404, detail="Link nicht gefunden")
    if data.name is not None:
        link.name = data.name
    if data.partner_source is not None:
        link.partner_source = data.partner_source
    if data.is_active is not None:
        link.is_active = data.is_active
    if data.notes is not None:
        link.notes = data.notes
    if data.can_add_students is not None:
        link.can_add_students = data.can_add_students
    if data.can_edit_students is not None:
        link.can_edit_students = data.can_edit_students
    if data.can_add_interview_candidates is not None:
        link.can_add_interview_candidates = data.can_add_interview_candidates
    if data.send_onboarding_email is not None:
        link.send_onboarding_email = data.send_onboarding_email
    if data.notification_emails is not None:
        link.notification_emails = data.notification_emails.strip() or None
    if data.documents_to_partner is not None:
        link.documents_to_partner = data.documents_to_partner
    if data.can_import_students is not None:
        link.can_import_students = data.can_import_students
    if data.import_template is not None:
        link.import_template = data.import_template.strip() or None
    if data.can_import_documents is not None:
        link.can_import_documents = data.can_import_documents
    if data.password is not None:
        # "" entfernt den Passwortschutz, sonst neues Passwort setzen.
        link.password_hash = get_password_hash(data.password) if data.password.strip() else None
        link.password_plain = data.password.strip() or None
    if data.employer_option_ids is not None:
        _set_employer_options(db, link, data.employer_option_ids)
    db.commit()
    return {"message": "Aktualisiert"}


@router.delete("/admin/partner-links/{link_id}")
async def delete_partner_link(
    link_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Löscht einen Partner-Link."""
    link = db.query(PartnerLink).filter(PartnerLink.id == link_id).first()
    if not link:
        raise HTTPException(status_code=404, detail="Link nicht gefunden")
    db.delete(link)
    db.commit()
    return {"message": "Gelöscht"}


# ── Public Partner Endpoint ────────────────────────────────────────────────────

def _partner_authorized(link: "PartnerLink", request: Request) -> bool:
    """True, wenn der Link offen ist (kein Passwort gesetzt) ODER ein gültiges
    Partner-Session-Token für genau diesen Link mitgeschickt wurde (nach /login)."""
    if not getattr(link, "password_hash", None):
        return True
    tok = request.headers.get("X-Partner-Token") or request.query_params.get("pt") or ""
    payload = decode_token(tok)
    if not payload or payload.get("scope") != "partner_portal":
        return False
    return payload.get("sub") == f"partner:{link.id}"


class PartnerLoginSchema(BaseModel):
    password: str


@router.get("/partner/{token}/meta")
async def partner_meta(token: str, db: Session = Depends(get_db)):
    """Öffentlich: nur Name + ob der Link ein Passwort verlangt (keine Bewerberdaten)."""
    link = db.query(PartnerLink).filter(PartnerLink.token == token).first()
    if not link:
        raise HTTPException(status_code=404, detail="Link nicht gefunden")
    return {
        "partner_name": link.name,
        "is_active": bool(link.is_active),
        "requires_password": bool(getattr(link, "password_hash", None)),
        "can_add_interview_candidates": bool(getattr(link, "can_add_interview_candidates", False)),
    }


@router.post("/partner/{token}/login")
async def partner_login(token: str, data: PartnerLoginSchema, request: Request, db: Session = Depends(get_db)):
    """Prüft das vom Admin gesetzte Link-Passwort und gibt ein kurzlebiges
    Partner-Session-Token zurück (12h), das die Partner-Endpunkte autorisiert."""
    # Brute-Force-Schutz gegen das Raten des Link-Passworts (429 bei zu vielen Versuchen)
    from app.core.rate_limiter import rate_limit_partner_login
    await rate_limit_partner_login(request, link_token=token)
    link = db.query(PartnerLink).filter(PartnerLink.token == token).first()
    if not link or not link.is_active:
        raise HTTPException(status_code=404, detail="Link nicht gefunden oder deaktiviert")
    if getattr(link, "password_hash", None) and not verify_password(data.password, link.password_hash):
        raise HTTPException(status_code=403, detail="Falsches Passwort")
    partner_token = create_access_token(
        data={"sub": f"partner:{link.id}", "scope": "partner_portal"},
        expires_delta=timedelta(hours=12),
    )
    return {"partner_token": partner_token}


@router.get("/partner/{token}")
async def get_partner_view(
    token: str,
    request: Request,
    date_from: Optional[str] = Query(None, description="ISO date, filter: IJP Auftrag ab"),
    date_to: Optional[str] = Query(None, description="ISO date, filter: IJP Auftrag bis"),
    db: Session = Depends(get_db),
):
    """
    Öffentlicher Endpunkt für Partner-Links.
    Gibt eine gefilterte, read-only Übersicht aller Bewerber dieses Partners zurück.
    Kein Login erforderlich — nur Token-Validierung (plus Passwort, falls gesetzt).
    """
    link = db.query(PartnerLink).filter(PartnerLink.token == token).first()
    if not link:
        raise HTTPException(status_code=404, detail="Link nicht gefunden")
    if not link.is_active:
        raise HTTPException(status_code=403, detail="Dieser Link wurde deaktiviert")
    if not _partner_authorized(link, request):
        raise HTTPException(status_code=401, detail="Passwort erforderlich")

    # Letzten Zugriff festhalten
    link.last_accessed_at = utc_now()
    db.commit()

    # Alle Bewerber dieses Partners
    applicants = (
        db.query(Applicant)
        .filter(Applicant.invite_source == link.partner_source)
        .order_by(Applicant.id.desc())
        .all()
    )

    # Datums-Filter: wenn gesetzt, nur Bewerber mit IJP-Auftrag im Zeitraum
    if date_from or date_to:
        try:
            dt_from = datetime.fromisoformat(date_from) if date_from else None
            dt_to = datetime.fromisoformat(date_to).replace(hour=23, minute=59, second=59) if date_to else None
        except ValueError:
            raise HTTPException(status_code=400, detail="Ungültiges Datumsformat (ISO: YYYY-MM-DD)")

        filtered = []
        for applicant in applicants:
            jr = (
                db.query(JobRequest)
                .filter(JobRequest.applicant_id == applicant.id)
                .order_by(JobRequest.created_at.desc())
                .first()
            )
            if jr is None:
                continue
            jr_date = jr.created_at
            if jr_date and jr_date.tzinfo:
                jr_date = jr_date.replace(tzinfo=None)
            if dt_from and jr_date < dt_from:
                continue
            if dt_to and jr_date > dt_to:
                continue
            filtered.append(applicant)
        applicants = filtered

    can_edit = bool(getattr(link, "can_edit_students", False))
    entries = [_build_applicant_entry(a, db) for a in applicants]
    # Bearbeiten nur, wenn der Admin es für diesen Partner freigegeben hat.
    if not can_edit:
        for e in entries:
            e["editable_by_partner"] = False

    # Wunsch-Arbeitgeber (nur aus der für diesen Partner freigegebenen Liste)
    employer_options = _employer_options(db, link)
    wish_by_applicant = {}
    if entries:
        ids = [e["applicant_id"] for e in entries if e.get("applicant_id")]
        if ids:
            wish_by_applicant = {
                aid: (bid, name) for aid, bid, name in
                db.query(ApplicantEmployerWish.applicant_id, IJPBetrieb.id, IJPBetrieb.name)
                .join(IJPBetrieb, IJPBetrieb.id == ApplicantEmployerWish.betrieb_id)
                .filter(ApplicantEmployerWish.applicant_id.in_(ids)).all()
            }
    for e in entries:
        w = wish_by_applicant.get(e.get("applicant_id"))
        e["employer_wish_id"] = w[0] if w else None
        e["employer_wish_name"] = w[1] if w else None

    # Zusammenfassung
    total = len(entries)
    commissioned = sum(1 for e in entries if e["has_job_request"])
    docs_complete = sum(1 for e in entries if e["docs_complete"])

    return {
        "partner_name": link.name,
        "total_applicants": total,
        "commissioned_count": commissioned,
        "docs_complete_count": docs_complete,
        "can_add_students": bool(getattr(link, "can_add_students", True)),
        "can_edit_students": can_edit,
        "can_add_interview_candidates": bool(getattr(link, "can_add_interview_candidates", False)),
        "can_import_students": _import_enabled(link),
        "import_template": (getattr(link, "import_template", None) or ""),
        "import_template_label": _import_template_label(link),
        "can_import_documents": bool(getattr(link, "can_import_documents", False)),
        "employer_options": employer_options,
        "applicants": entries,
    }


# ==========================================================================
# Excel-Import: Partner legt mehrere Studenten per Excel-Datei an
# ==========================================================================
def _import_enabled(link) -> bool:
    """True, wenn der Admin den Excel-Import für diesen Link freigegeben UND eine
    gültige, bekannte Vorlage gewählt hat."""
    from app.services import student_import_service as sis
    if not bool(getattr(link, "can_import_students", False)):
        return False
    return sis.get_template(getattr(link, "import_template", None) or "") is not None


def _import_template_label(link) -> str:
    from app.services import student_import_service as sis
    tpl = sis.get_template(getattr(link, "import_template", None) or "")
    return tpl["label"] if tpl else ""


async def _read_upload(file: UploadFile) -> bytes:
    """Lädt die hochgeladene Datei (max. 5 MB) und prüft die Endung grob."""
    name = (file.filename or "").lower()
    if not name.endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Bitte eine Excel-Datei (.xlsx) hochladen.")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Die Datei ist leer.")
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Die Datei ist zu groß (max. 5 MB).")
    return content


def _import_link_or_403(token: str, request: Request, db: Session):
    """Gemeinsame Zugangsprüfung für die Import-Endpunkte."""
    link = db.query(PartnerLink).filter(PartnerLink.token == token).first()
    if not link or not link.is_active:
        raise HTTPException(status_code=404, detail="Link nicht gefunden oder deaktiviert")
    if not _partner_authorized(link, request):
        raise HTTPException(status_code=401, detail="Passwort erforderlich")
    if not _import_enabled(link):
        raise HTTPException(status_code=403, detail="Der Excel-Import ist für diesen Link nicht freigegeben.")
    return link


@router.get("/admin/import-templates")
async def list_import_templates(current_user: User = Depends(require_admin)):
    """Liste der verfügbaren Excel-Import-Vorlagen (für das Admin-Dropdown)."""
    from app.services import student_import_service as sis
    return {"templates": sis.list_templates()}


@router.get("/partner/{token}/import/template")
async def partner_import_template(token: str, request: Request, db: Session = Depends(get_db)):
    """Leere Vorlagen-Excel zum Herunterladen (passend zur konfigurierten Vorlage)."""
    from app.services import student_import_service as sis
    link = _import_link_or_403(token, request, db)
    content = sis.build_template_xlsx(link.import_template)
    if content is None:
        raise HTTPException(status_code=400, detail="Vorlage nicht verfügbar.")
    tpl = sis.get_template(link.import_template)
    fname = f"Import_{(tpl['key'] if tpl else 'vorlage')}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.post("/partner/{token}/import/preview")
async def partner_import_preview(
    token: str,
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Liest die hochgeladene Excel-Datei und gibt eine Vorschau zurück
    (neu / Duplikat / Fehler je Zeile) – es wird NICHTS angelegt."""
    from app.services import student_import_service as sis
    from app.core.rate_limiter import check_rate_limit, get_client_ip
    await check_rate_limit(f"ip:{get_client_ip(request)}", "partner_import", max_requests=20, window_seconds=60)

    link = _import_link_or_403(token, request, db)
    content = await _read_upload(file)
    parsed = sis.parse_upload(content, link.import_template)
    if not parsed.get("ok"):
        raise HTTPException(status_code=400, detail=parsed.get("error") or "Datei konnte nicht gelesen werden.")
    return sis.classify(db, parsed)


@router.post("/partner/{token}/import/commit")
async def partner_import_commit(
    token: str,
    request: Request,
    file: UploadFile = File(...),
    send_email: bool = Form(False),
    db: Session = Depends(get_db),
):
    """Legt die als 'neu' erkannten Studenten aus der Excel-Datei an. Duplikate
    (E-Mail bereits vorhanden) und Fehlerzeilen werden übersprungen."""
    from app.services import student_import_service as sis
    from app.core.rate_limiter import check_rate_limit, get_client_ip
    await check_rate_limit(f"ip:{get_client_ip(request)}", "partner_import", max_requests=20, window_seconds=60)

    link = _import_link_or_403(token, request, db)
    content = await _read_upload(file)
    parsed = sis.parse_upload(content, link.import_template)
    if not parsed.get("ok"):
        raise HTTPException(status_code=400, detail=parsed.get("error") or "Datei konnte nicht gelesen werden.")
    result = sis.commit(db, link, parsed, send_email=bool(send_email))

    # Benachrichtigung an IJP (Telegram), damit der Import nicht unbemerkt bleibt
    try:
        from app.services.alert_service import notify_text
        if result.get("created"):
            notify_text(
                f"partner-import:{link.id}:{result['created']}",
                f"📥 Partner-Import: {link.name} hat {result['created']} Student(en) angelegt "
                f"({result['skipped_duplicate']} Duplikate, {result['failed']} Fehler).",
            )
    except Exception:
        pass
    return result


# ==========================================================================
# Dokument-Import: Partner lädt Studenten-Unterlagen als ZIP hoch
# Zuordnung über die Personen-ID (FJ27-xxx) im Datei-/Ordnernamen gegen
# Applicant.partner_ref – nur für Studenten DIESES Partners. Siehe
# document_import_service. Nur PDF wird gespeichert.
# ==========================================================================
def _doc_import_link_or_403(token: str, request: Request, db: Session):
    link = db.query(PartnerLink).filter(PartnerLink.token == token).first()
    if not link or not link.is_active:
        raise HTTPException(status_code=404, detail="Link nicht gefunden oder deaktiviert")
    if not _partner_authorized(link, request):
        raise HTTPException(status_code=401, detail="Passwort erforderlich")
    if not bool(getattr(link, "can_import_documents", False)):
        raise HTTPException(status_code=403, detail="Der Dokument-Import ist für diesen Link nicht freigegeben.")
    return link


async def _read_zip_upload(file: UploadFile) -> bytes:
    """Lädt die hochgeladene ZIP (max. 300 MB) und prüft die Endung grob."""
    name = (file.filename or "").lower()
    if not name.endswith(".zip"):
        raise HTTPException(status_code=400, detail="Bitte eine ZIP-Datei (.zip) hochladen.")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Die Datei ist leer.")
    if len(content) > 300 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Die Datei ist zu groß (max. 300 MB).")
    return content


@router.post("/partner/{token}/documents/import/preview")
async def partner_doc_import_preview(
    token: str,
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Liest die ZIP und gibt eine Vorschau zurück (je Datei: Student, Typ, Status:
    neu / Duplikat / übersprungen-kein-PDF / nicht-zuordenbar) – es wird NICHTS gespeichert."""
    from app.services import document_import_service as dis
    from app.core.rate_limiter import check_rate_limit, get_client_ip
    await check_rate_limit(f"ip:{get_client_ip(request)}", "partner_doc_import", max_requests=20, window_seconds=60)

    link = _doc_import_link_or_403(token, request, db)
    content = await _read_zip_upload(file)
    parsed = dis.parse_zip(content)
    if not parsed.get("ok"):
        raise HTTPException(status_code=400, detail=parsed.get("error") or "Archiv konnte nicht gelesen werden.")
    result = dis.classify(db, link, parsed)
    # Internen ZIP-Pfad nicht an den Client geben
    for r in result.get("rows", []):
        r.pop("path", None)
    return result


@router.post("/partner/{token}/documents/import/commit")
async def partner_doc_import_commit(
    token: str,
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Speichert die als 'neu' erkannten PDF-Dokumente an den passenden Studenten."""
    from app.services import document_import_service as dis
    from app.core.rate_limiter import check_rate_limit, get_client_ip
    await check_rate_limit(f"ip:{get_client_ip(request)}", "partner_doc_import", max_requests=20, window_seconds=60)

    link = _doc_import_link_or_403(token, request, db)
    content = await _read_zip_upload(file)
    result = await dis.commit(db, link, content)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error") or "Import fehlgeschlagen.")

    try:
        from app.services.alert_service import notify_text
        if result.get("created"):
            notify_text(
                f"partner-doc-import:{link.id}:{result['created']}",
                f"📎 Partner-Dokument-Import: {link.name} hat {result['created']} Dokument(e) hochgeladen "
                f"({result.get('skipped_duplicate', 0)} Duplikate, {result.get('skipped_nonpdf', 0)} kein PDF, "
                f"{result.get('unmatched', 0)} nicht zuordenbar, {result.get('failed', 0)} Fehler).",
            )
    except Exception:
        pass
    return result


@router.get("/partner/{token}/documents/{document_id}")
async def partner_download_document(
    token: str,
    document_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    """Partner lädt ein von IJP „an den Partner" freigegebenes Dokument herunter.
    Erlaubt nur, wenn das Dokument shared_with_partner=True ist UND zu einem
    Studenten DIESES Partners (invite_source == partner_source) gehört."""
    link = db.query(PartnerLink).filter(PartnerLink.token == token).first()
    if not link or not link.is_active:
        raise HTTPException(status_code=404, detail="Link nicht gefunden oder deaktiviert")
    if not _partner_authorized(link, request):
        raise HTTPException(status_code=401, detail="Passwort erforderlich")

    document = db.query(Document).filter(Document.id == document_id).first()
    if not document or not getattr(document, "shared_with_partner", False):
        raise HTTPException(status_code=404, detail="Dokument nicht gefunden")

    applicant = db.query(Applicant).filter(Applicant.id == document.applicant_id).first()
    if not applicant or applicant.invite_source != link.partner_source:
        raise HTTPException(status_code=403, detail="Keine Berechtigung für dieses Dokument")

    from app.services.document_service import DocumentService
    file_content = await DocumentService.get_file_content(document)
    if file_content is None:
        raise HTTPException(status_code=404, detail="Datei nicht gefunden")
    from app.services import download_monitor
    download_monitor.record(f"partner:{link.id}", f"Partner-Link {link.name}", "partner",
                            applicant_id=document.applicant_id, document_id=document.id, request=request)

    safe_name = (document.original_name or "dokument.pdf").encode("ascii", "ignore").decode("ascii") or "dokument.pdf"
    return Response(
        content=file_content,
        media_type=document.mime_type or "application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


@router.get("/partner/{token}/documents.zip")
async def partner_export_documents(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """ZIP-Export aller von IJP „an den Partner" bereitgestellten Unterlagen
    (shared_with_partner) aller Studenten dieses Partners. Je Student ein Ordner."""
    import io as _io
    import zipfile as _zipfile
    import re as _re

    link = db.query(PartnerLink).filter(PartnerLink.token == token).first()
    if not link or not link.is_active:
        raise HTTPException(status_code=404, detail="Link nicht gefunden oder deaktiviert")
    if not _partner_authorized(link, request):
        raise HTTPException(status_code=401, detail="Passwort erforderlich")

    applicants = (
        db.query(Applicant)
        .filter(Applicant.invite_source == link.partner_source)
        .all()
    )
    name_by_id = {}
    for a in applicants:
        base = f"{a.last_name or ''}_{a.first_name or ''}".strip("_") or f"Student_{a.id}"
        name_by_id[a.id] = _re.sub(r"[^A-Za-z0-9_\-]+", "_", base)
    app_ids = list(name_by_id.keys())

    docs = (
        db.query(Document)
        .filter(Document.applicant_id.in_(app_ids), Document.shared_with_partner == True)  # noqa: E712
        .order_by(Document.applicant_id, Document.uploaded_at)
        .all()
    ) if app_ids else []

    if not docs:
        raise HTTPException(status_code=404, detail="Keine von IJP bereitgestellten Unterlagen vorhanden")

    from app.services.document_service import DocumentService
    buf = _io.BytesIO()
    used = set()
    added = 0
    with _zipfile.ZipFile(buf, "w", _zipfile.ZIP_DEFLATED) as zf:
        for doc in docs:
            content = await DocumentService.get_file_content(doc)
            if content is None:
                continue
            folder = name_by_id.get(doc.applicant_id, "Student")
            fname = _re.sub(r"[^A-Za-z0-9_.\- ]+", "_", doc.original_name or f"dokument_{doc.id}.pdf")
            arc = f"{folder}/{fname}"
            n = 1
            while arc in used:
                n += 1
                arc = f"{folder}/{n}_{fname}"
            used.add(arc)
            zf.writestr(arc, content)
            added += 1

    if added == 0:
        raise HTTPException(status_code=404, detail="Keine Dateien gefunden")
    from app.services import download_monitor
    download_monitor.record(f"partner:{link.id}", f"Partner-Link {link.name}", "partner",
                            kind="zip", file_count=added, request=request)

    buf.seek(0)
    fname = f"unterlagen_{_re.sub(r'[^A-Za-z0-9_-]+', '_', link.name)}.zip"
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


class PartnerApplicantCreate(BaseModel):
    first_name: str
    last_name: str
    email: str
    phone: Optional[str] = None
    consent: bool = False


@router.post("/partner/{token}/applicants")
async def partner_add_applicant(token: str, data: PartnerApplicantCreate, request: Request, db: Session = Depends(get_db)):
    """Ein Partner legt über seinen Link selbst einen Studenten (Bewerber) an.
    Der Bewerber wird der Partner-Quelle zugeordnet und erscheint sofort in der
    Partner-Ansicht. Kein Passwort (Konto ist später per 'Passwort vergessen'/Google
    übernehmbar). Selbst-Registrierung per Link funktioniert unverändert weiter."""
    from datetime import date as _date

    link = db.query(PartnerLink).filter(PartnerLink.token == token).first()
    if not link or not link.is_active:
        raise HTTPException(status_code=404, detail="Link nicht gefunden oder deaktiviert")
    if not _partner_authorized(link, request):
        raise HTTPException(status_code=401, detail="Passwort erforderlich")
    if not getattr(link, "can_add_students", True):
        raise HTTPException(status_code=403, detail="Das Anlegen von Studenten ist für diesen Link nicht freigegeben.")

    first = (data.first_name or "").strip()
    last = (data.last_name or "").strip()
    email = (data.email or "").strip().lower()
    if not first or not last:
        raise HTTPException(status_code=400, detail="Vor- und Nachname erforderlich")
    if "@" not in email or "." not in email:
        raise HTTPException(status_code=400, detail="Ungültige E-Mail-Adresse")
    if not data.consent:
        raise HTTPException(status_code=400, detail="Bitte die Einwilligung des Studenten bestätigen")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=400, detail="Diese E-Mail ist bereits registriert")

    # Anlegen in try/except: schlägt der Insert fehl (z.B. E-Mail-Dublette durch eine
    # Race-Condition bei mehreren schnellen Einträgen), MUSS zurückgerollt werden –
    # sonst bleibt die Session "aborted" und vergiftet die Verbindung (InFailedSqlTransaction),
    # was Folge-Anfragen reißt und einen Teil der Studenten still verschluckt.
    try:
        user = User(email=email, password_hash=None, role=UserRole.APPLICANT, is_active=True)
        db.add(user)
        db.flush()  # ID generieren

        applicant = Applicant(
            user_id=user.id,
            first_name=first,
            last_name=last,
            phone=((data.phone or "").strip() or None),
            invite_source=link.partner_source,
            privacy_accepted=True,   # Partner bestätigt die Einwilligung des Studenten
            privacy_accepted_at=_date.today(),
            portal="ijp",            # IJP-Studenten-Unterportal (nicht der öffentliche JobOn-Pool)
        )
        db.add(applicant)
        db.commit()
        db.refresh(applicant)
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        import logging
        logging.getLogger(__name__).error(f"Partner-Student anlegen fehlgeschlagen ({email}): {e}")
        # Falls parallel schon angelegt: existierenden Account als Erfolg behandeln wäre riskant
        # (fremde Zuordnung) – daher klare Fehlermeldung, Partner kann erneut/korrigiert eintragen.
        raise HTTPException(
            status_code=409,
            detail="Student konnte nicht angelegt werden (evtl. ist die E-Mail bereits vergeben). Bitte Angaben prüfen und erneut versuchen.",
        )

    # KEINE automatische Beauftragung mehr: der Student wird nur gespeichert.
    # Der IJP-Auftrag entsteht erst durch die EXPLIZITE Beauftragung ("IJP beauftragen"
    # nach dem Profil-Speichern) – erst dann gilt er als beauftragt.

    # Onboarding-Mail (Passwort-Setzen-Link, 7 Tage gültig), wenn für diesen Link aktiviert.
    # Fallback für den Studenten bleibt jederzeit "Passwort vergessen" mit seiner E-Mail.
    if getattr(link, "send_onboarding_email", True):
        try:
            from app.models.password_reset import PasswordResetToken
            from app.services.email_service import email_service
            from datetime import timedelta
            reset = PasswordResetToken(
                user_id=user.id,
                token=PasswordResetToken.generate_token(),
                expires_at=utc_now() + timedelta(days=7),
            )
            db.add(reset)
            db.commit()
            email_service.send_student_onboarding_email(email, f"{first} {last}".strip(), reset.token)
        except Exception:
            db.rollback()

    from app.core.security import create_access_token
    access_token = create_access_token(data={"sub": str(user.id)}, expires_delta=_ONBEHALF_TTL)
    return {
        "access_token": access_token,
        "user": {"id": user.id, "email": user.email, "role": user.role.value, "is_active": user.is_active, "portal": "ijp"},
        "applicant": _build_applicant_entry(applicant, db),
    }


@router.post("/partner/{token}/applicants/{applicant_id}/access")
async def partner_applicant_access(token: str, applicant_id: int, request: Request, db: Session = Depends(get_db)):
    """Zugriffs-Token für einen vom Partner angelegten Studenten – damit der Partner
    dessen vollständiges Profil + Dokumente im echten Formular ausfüllen kann.
    Nur innerhalb der Partner-Quelle und nur für Studenten OHNE eigenes Passwort
    (selbst-registrierte verwalten ihr Profil selbst)."""
    from app.core.security import create_access_token

    link = db.query(PartnerLink).filter(PartnerLink.token == token).first()
    if not link or not link.is_active:
        raise HTTPException(status_code=404, detail="Link nicht gefunden oder deaktiviert")
    if not _partner_authorized(link, request):
        raise HTTPException(status_code=401, detail="Passwort erforderlich")
    if not getattr(link, "can_edit_students", False):
        raise HTTPException(status_code=403, detail="Das Bearbeiten von Studentendaten ist für diesen Link nicht freigegeben.")

    applicant = db.query(Applicant).filter(
        Applicant.id == applicant_id,
        Applicant.invite_source == link.partner_source,
    ).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Student nicht gefunden")

    user = db.query(User).filter(User.id == applicant.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Konto nicht gefunden")
    # Link-Freigabe "Daten nachträglich bearbeiten erlauben" genügt – auch bei
    # Studenten mit eigenem Passwort (vom Admin pro Link gesteuert).

    access_token = create_access_token(data={"sub": str(user.id)}, expires_delta=_ONBEHALF_TTL)
    return {
        "access_token": access_token,
        "user": {"id": user.id, "email": user.email, "role": user.role.value, "is_active": user.is_active, "portal": getattr(applicant, "portal", "ijp") or "ijp"},
    }


# ── Partner meldet Status (Botschaftstermin/Visum/Reise) ───────────────────────

class PartnerSetStatusSchema(BaseModel):
    status: Optional[str] = None  # einer von PARTNER_SETTABLE_STATUSES; leer/None = zurücksetzen
    travel_date: Optional[str] = None  # Reisedatum (bei "Reisedaten festgelegt")


@router.get("/partner/{token}/settable-statuses")
async def partner_settable_statuses(token: str, request: Request, db: Session = Depends(get_db)):
    """Status, die der Partner selbst melden darf (für das Dropdown)."""
    from app.models.job_request import PARTNER_SETTABLE_STATUSES
    link = db.query(PartnerLink).filter(PartnerLink.token == token).first()
    if not link or not link.is_active:
        raise HTTPException(status_code=404, detail="Link nicht gefunden oder deaktiviert")
    if not _partner_authorized(link, request):
        raise HTTPException(status_code=401, detail="Passwort erforderlich")
    # Reihenfolge wie im Ablauf
    order = [
        JobRequestStatus.EMBASSY_APPOINTMENT_REQUESTED,
        JobRequestStatus.EMBASSY_APPOINTMENT_RECEIVED,
        JobRequestStatus.VISA_RECEIVED,
        JobRequestStatus.TRAVEL_DATES_SET,
    ]
    return {"statuses": [
        {"value": s.value, "label": JOB_REQUEST_STATUS_LABELS.get(s), "color": JOB_REQUEST_STATUS_COLORS.get(s)}
        for s in order if s in PARTNER_SETTABLE_STATUSES
    ]}


@router.post("/partner/{token}/applicants/{applicant_id}/status")
async def partner_set_status(token: str, applicant_id: int, data: PartnerSetStatusSchema, request: Request, db: Session = Depends(get_db)):
    """Der Partner meldet einen Status (Botschaftstermin beantragt/erhalten,
    Visum erhalten, Reisedaten festgelegt). Setzt den öffentlichen Status (Student
    sieht ihn) und benachrichtigt IJP."""
    from app.models.job_request import PARTNER_SETTABLE_STATUSES
    from app.models.notification import Notification
    import json as _json

    link = db.query(PartnerLink).filter(PartnerLink.token == token).first()
    if not link or not link.is_active:
        raise HTTPException(status_code=404, detail="Link nicht gefunden oder deaktiviert")
    if not _partner_authorized(link, request):
        raise HTTPException(status_code=401, detail="Passwort erforderlich")

    applicant = db.query(Applicant).filter(
        Applicant.id == applicant_id,
        Applicant.invite_source == link.partner_source,
    ).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Student nicht gefunden")

    req = (
        db.query(JobRequest)
        .filter(JobRequest.applicant_id == applicant.id)
        .order_by(JobRequest.created_at.desc())
        .first()
    )
    if not req:
        raise HTTPException(status_code=404, detail="Für diesen Studenten liegt kein IJP-Auftrag vor.")

    # Status validieren / zurücksetzen
    raw = (data.status or "").strip()
    if not raw:
        req.public_status = None
        db.commit()
        return {"ok": True, "public_status": None, "public_status_label": None}
    try:
        new_status = JobRequestStatus(raw)
    except ValueError:
        raise HTTPException(status_code=400, detail="Unbekannter Status")
    if new_status not in PARTNER_SETTABLE_STATUSES:
        raise HTTPException(status_code=403, detail="Dieser Status darf vom Partner nicht gesetzt werden.")

    req.public_status = new_status
    # Reisedatum bei "Reisedaten festgelegt"
    if new_status == JobRequestStatus.TRAVEL_DATES_SET and (data.travel_date or "").strip():
        try:
            req.travel_date = datetime.fromisoformat(data.travel_date.replace("Z", "+00:00"))
        except Exception:
            pass
    db.commit()

    label = JOB_REQUEST_STATUS_LABELS.get(new_status)
    name = f"{applicant.first_name or ''} {applicant.last_name or ''}".strip() or f"Student #{applicant.id}"

    # IJP benachrichtigen (In-App an alle Admins + E-Mail)
    admins = []
    try:
        admins = db.query(User).filter(User.role == UserRole.ADMIN, User.is_active == True).all()  # noqa: E712
        for a in admins:
            db.add(Notification(
                user_id=a.id,
                type="partner_status",
                reference_id=req.id,
                reference_type="job_request",
                title="Partner hat einen Status gemeldet",
                message=f"{link.name}: {name} → {label}",
                notification_key="notifications.partnerStatus",
                notification_params=_json.dumps({"partner": link.name, "name": name, "status": label}),
            ))
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error(f"Partner-Status-Notification fehlgeschlagen: {exc}")

    try:
        from app.services.email_service import email_service
        for a in admins:
            email_service.send_email(
                to_email=a.email,
                subject=f"Partner-Status: {name} → {label}",
                html_content=(
                    f"<p>Der Partner <strong>{link.name}</strong> hat einen Status gemeldet:</p>"
                    f"<p><strong>{name}</strong> → <strong>{label}</strong></p>"
                ),
                email_type="partner_status",
            )
    except Exception as exc:
        logger.error(f"Partner-Status-E-Mail fehlgeschlagen: {exc}")

    return {"ok": True, "public_status": new_status.value, "public_status_label": label}


# ── Bewerbungsgespräch-Kandidaten (reine IJP-Thematik) ─────────────────────────
# Angelegt von IJP (Admin) ODER von einem freigeschalteten Partner.

class InterviewCandidateSchema(BaseModel):
    first_name: str
    last_name: str
    german_level: Optional[str] = None
    english_level: Optional[str] = None
    notes: Optional[str] = None
    interview_done: Optional[bool] = False
    interview_date: Optional[str] = None  # ISO (YYYY-MM-DD)
    # Nur Admin: Partner zuordnen + mit Studenten-Konto verknüpfen (von Partner-Endpunkten ignoriert)
    partner_source: Optional[str] = None
    applicant_id: Optional[int] = None


class InterviewCandidateUpdateSchema(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    german_level: Optional[str] = None
    english_level: Optional[str] = None
    notes: Optional[str] = None
    interview_done: Optional[bool] = None
    interview_date: Optional[str] = None
    # Nur Admin: Partner zuordnen + mit Studenten-Konto verknüpfen (0 = Verknüpfung lösen)
    partner_source: Optional[str] = None
    applicant_id: Optional[int] = None


def _parse_iso_date(value: Optional[str]):
    """'YYYY-MM-DD' -> date | None. Leerer String -> None (Datum löschen)."""
    from datetime import date as _date
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    try:
        return _date.fromisoformat(value[:10])
    except ValueError:
        raise HTTPException(status_code=400, detail="Ungültiges Datum (Format: YYYY-MM-DD)")


def _candidate_dict(c: "InterviewCandidate", partner_name: Optional[str] = None, db: Optional[Session] = None) -> dict:
    # Verknüpftes Studenten-Konto (für klickbaren Link in der Admin-Liste)
    linked_student = None
    if getattr(c, "applicant_id", None) and db is not None:
        appl = db.query(Applicant).filter(Applicant.id == c.applicant_id).first()
        if appl:
            _u = db.query(User).filter(User.id == appl.user_id).first()
            linked_student = {
                "applicant_id": appl.id,
                "user_id": appl.user_id,
                "name": f"{appl.first_name or ''} {appl.last_name or ''}".strip() or f"Bewerber #{appl.id}",
                "email": _u.email if _u else None,
            }
    return {
        "id": c.id,
        "first_name": c.first_name,
        "last_name": c.last_name,
        "german_level": c.german_level,
        "english_level": c.english_level,
        "notes": c.notes,
        "interview_done": bool(c.interview_done),
        "interview_date": c.interview_date.isoformat() if c.interview_date else None,
        "has_cv": bool(c.cv_content),
        "cv_filename": c.cv_filename,
        "partner_source": c.partner_source,
        "partner_name": partner_name,
        "applicant_id": getattr(c, "applicant_id", None),
        "linked_student": linked_student,
        "created_at": c.created_at,
        "updated_at": c.updated_at,
    }


def _admin_link_fields(c: "InterviewCandidate", data, db: Session) -> None:
    """Admin-only: ordnet den Kandidaten einem Partner zu und/oder verknüpft ihn mit
    einem bestehenden Studenten-Konto (mit Auto-Fill von Name/Sprachen aus dem Profil)."""
    # Partner zuordnen (partner_source -> partner_link_id)
    if data.partner_source is not None:
        ps = (data.partner_source or "").strip() or None
        c.partner_source = ps
        if ps:
            link = db.query(PartnerLink).filter(PartnerLink.partner_source == ps).first()
            c.partner_link_id = link.id if link else None
        else:
            c.partner_link_id = None
    # Studenten-Konto verknüpfen (0/None-Sonderfall: 0 = Verknüpfung lösen)
    if data.applicant_id is not None:
        if data.applicant_id == 0:
            c.applicant_id = None
        else:
            appl = db.query(Applicant).filter(Applicant.id == data.applicant_id).first()
            if not appl:
                raise HTTPException(status_code=404, detail="Student nicht gefunden")
            c.applicant_id = appl.id
            # Auto-Fill aus dem Profil (Name + Sprachniveaus)
            if appl.first_name:
                c.first_name = appl.first_name
            if appl.last_name:
                c.last_name = appl.last_name
            gl = getattr(appl, "german_level", None)
            el = getattr(appl, "english_level", None)
            if gl:
                c.german_level = gl.value if hasattr(gl, "value") else str(gl)
            if el:
                c.english_level = el.value if hasattr(el, "value") else str(el)
            # Partner ggf. automatisch vom Studenten übernehmen, wenn noch nicht gesetzt
            if not c.partner_source and getattr(appl, "invite_source", None):
                c.partner_source = appl.invite_source
                link = db.query(PartnerLink).filter(PartnerLink.partner_source == appl.invite_source).first()
                c.partner_link_id = link.id if link else None


def _apply_candidate_fields(c: "InterviewCandidate", data, *, partial: bool):
    """Setzt die Felder aus dem Schema. partial=True -> nur gesetzte Felder (PATCH)."""
    if not partial or data.first_name is not None:
        if data.first_name is not None:
            c.first_name = data.first_name.strip()
    if not partial or data.last_name is not None:
        if data.last_name is not None:
            c.last_name = data.last_name.strip()
    if not partial or data.german_level is not None:
        c.german_level = (data.german_level or "").strip() or None
    if not partial or data.english_level is not None:
        c.english_level = (data.english_level or "").strip() or None
    if not partial or data.notes is not None:
        c.notes = (data.notes or "").strip() or None
    if data.interview_done is not None:
        c.interview_done = bool(data.interview_done)
    if not partial or data.interview_date is not None:
        c.interview_date = _parse_iso_date(data.interview_date)


async def _store_cv(c: "InterviewCandidate", file: UploadFile, db: Session) -> None:
    """Hängt genau 1 PDF als Lebenslauf an den Kandidaten (ersetzt ein vorhandenes)."""
    fname = (file.filename or "").strip()
    if not fname.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Nur PDF-Dateien sind erlaubt")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Datei ist leer")
    if len(content) > settings.MAX_FILE_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"Datei zu groß. Maximum: {settings.MAX_FILE_SIZE // (1024 * 1024)} MB",
        )
    if not content.lstrip()[:5].startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="Die Datei ist keine gültige PDF.")
    c.cv_content = content
    c.cv_filename = fname[:255]
    c.cv_mime = "application/pdf"
    c.cv_uploaded_at = utc_now()
    db.commit()


def _cv_response(c: "InterviewCandidate") -> Response:
    """Liefert den angehängten Lebenslauf als PDF-Download (ASCII-sicherer Name)."""
    if not c.cv_content:
        raise HTTPException(status_code=404, detail="Kein Lebenslauf angehängt")
    safe_name = (c.cv_filename or "lebenslauf.pdf").encode("ascii", "ignore").decode("ascii") or "lebenslauf.pdf"
    return Response(
        content=c.cv_content,
        media_type=c.cv_mime or "application/pdf",
        headers={"Content-Disposition": f'inline; filename="{safe_name}"'},
    )


# ── Admin: Kandidaten verwalten (sieht ALLE, auch die der Partner) ─────────────

@router.get("/admin/interview-candidates")
async def admin_list_interview_candidates(
    partner_source: Optional[str] = Query(None),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = db.query(InterviewCandidate)
    if partner_source:
        q = q.filter(InterviewCandidate.partner_source == partner_source)
    candidates = q.order_by(InterviewCandidate.created_at.desc()).all()
    # Partner-Namen (source -> name) für die Anzeige
    source_to_name = {
        l.partner_source: l.name
        for l in db.query(PartnerLink).all()
    }
    return {
        "candidates": [
            _candidate_dict(c, source_to_name.get(c.partner_source) if c.partner_source else None, db=db)
            for c in candidates
        ]
    }


@router.get("/admin/interview-candidates/partner-students")
async def admin_list_partner_students(
    partner_source: str = Query(..., description="invite_source des Partners"),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Listet die Studenten (Applicants) eines Partners – für die Verknüpfungs-Auswahl."""
    appls = (
        db.query(Applicant)
        .filter(Applicant.invite_source == partner_source)
        .order_by(Applicant.id.desc())
        .all()
    )
    students = []
    for a in appls:
        u = db.query(User).filter(User.id == a.user_id).first()
        students.append({
            "applicant_id": a.id,
            "name": f"{a.first_name or ''} {a.last_name or ''}".strip() or f"Bewerber #{a.id}",
            "email": u.email if u else None,
        })
    return {"students": students}


@router.post("/admin/interview-candidates")
async def admin_create_interview_candidate(
    data: InterviewCandidateSchema,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if not (data.first_name or "").strip() or not (data.last_name or "").strip():
        raise HTTPException(status_code=400, detail="Vor- und Nachname erforderlich")
    c = InterviewCandidate(created_by_user_id=current_user.id)
    _apply_candidate_fields(c, data, partial=False)
    _admin_link_fields(c, data, db)
    db.add(c)
    db.commit()
    db.refresh(c)
    return _candidate_dict(c, db=db)


@router.patch("/admin/interview-candidates/{candidate_id}")
async def admin_update_interview_candidate(
    candidate_id: int,
    data: InterviewCandidateUpdateSchema,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    c = db.query(InterviewCandidate).filter(InterviewCandidate.id == candidate_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Kandidat nicht gefunden")
    _apply_candidate_fields(c, data, partial=True)
    _admin_link_fields(c, data, db)
    db.commit()
    db.refresh(c)
    return _candidate_dict(c, db=db)


@router.delete("/admin/interview-candidates/{candidate_id}")
async def admin_delete_interview_candidate(
    candidate_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    c = db.query(InterviewCandidate).filter(InterviewCandidate.id == candidate_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Kandidat nicht gefunden")
    db.delete(c)
    db.commit()
    return {"message": "Gelöscht"}


@router.post("/admin/interview-candidates/{candidate_id}/cv")
async def admin_upload_candidate_cv(
    candidate_id: int,
    file: UploadFile = File(...),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    c = db.query(InterviewCandidate).filter(InterviewCandidate.id == candidate_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Kandidat nicht gefunden")
    await _store_cv(c, file, db)
    db.refresh(c)
    return _candidate_dict(c)


@router.get("/admin/interview-candidates/{candidate_id}/cv")
async def admin_download_candidate_cv(
    candidate_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    c = db.query(InterviewCandidate).filter(InterviewCandidate.id == candidate_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Kandidat nicht gefunden")
    return _cv_response(c)


@router.delete("/admin/interview-candidates/{candidate_id}/cv")
async def admin_delete_candidate_cv(
    candidate_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    c = db.query(InterviewCandidate).filter(InterviewCandidate.id == candidate_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Kandidat nicht gefunden")
    c.cv_content = None
    c.cv_filename = None
    c.cv_mime = None
    c.cv_uploaded_at = None
    db.commit()
    return {"message": "Lebenslauf entfernt"}


# ── Partner: eigene Kandidaten (nur wenn freigeschaltet) ───────────────────────

def _partner_candidate_link(token: str, request: Request, db: Session) -> "PartnerLink":
    """Validiert den Partner-Link + die Freischaltung für Kandidaten und gibt ihn zurück."""
    link = db.query(PartnerLink).filter(PartnerLink.token == token).first()
    if not link or not link.is_active:
        raise HTTPException(status_code=404, detail="Link nicht gefunden oder deaktiviert")
    if not _partner_authorized(link, request):
        raise HTTPException(status_code=401, detail="Passwort erforderlich")
    if not getattr(link, "can_add_interview_candidates", False):
        raise HTTPException(status_code=403, detail="Das Anlegen von Gesprächs-Kandidaten ist für diesen Link nicht freigegeben.")
    return link


@router.get("/partner/{token}/interview-candidates")
async def partner_list_interview_candidates(token: str, request: Request, db: Session = Depends(get_db)):
    link = _partner_candidate_link(token, request, db)
    candidates = (
        db.query(InterviewCandidate)
        .filter(InterviewCandidate.partner_link_id == link.id)
        .order_by(InterviewCandidate.created_at.desc())
        .all()
    )
    return {"candidates": [_candidate_dict(c, link.name) for c in candidates]}


@router.post("/partner/{token}/interview-candidates")
async def partner_create_interview_candidate(token: str, data: InterviewCandidateSchema, request: Request, db: Session = Depends(get_db)):
    link = _partner_candidate_link(token, request, db)
    if not (data.first_name or "").strip() or not (data.last_name or "").strip():
        raise HTTPException(status_code=400, detail="Vor- und Nachname erforderlich")
    c = InterviewCandidate(partner_link_id=link.id, partner_source=link.partner_source)
    _apply_candidate_fields(c, data, partial=False)
    db.add(c)
    db.commit()
    db.refresh(c)
    return _candidate_dict(c, link.name)


@router.patch("/partner/{token}/interview-candidates/{candidate_id}")
async def partner_update_interview_candidate(token: str, candidate_id: int, data: InterviewCandidateUpdateSchema, request: Request, db: Session = Depends(get_db)):
    link = _partner_candidate_link(token, request, db)
    c = db.query(InterviewCandidate).filter(
        InterviewCandidate.id == candidate_id,
        InterviewCandidate.partner_link_id == link.id,
    ).first()
    if not c:
        raise HTTPException(status_code=404, detail="Kandidat nicht gefunden")
    _apply_candidate_fields(c, data, partial=True)
    db.commit()
    db.refresh(c)
    return _candidate_dict(c, link.name)


@router.delete("/partner/{token}/interview-candidates/{candidate_id}")
async def partner_delete_interview_candidate(token: str, candidate_id: int, request: Request, db: Session = Depends(get_db)):
    link = _partner_candidate_link(token, request, db)
    c = db.query(InterviewCandidate).filter(
        InterviewCandidate.id == candidate_id,
        InterviewCandidate.partner_link_id == link.id,
    ).first()
    if not c:
        raise HTTPException(status_code=404, detail="Kandidat nicht gefunden")
    db.delete(c)
    db.commit()
    return {"message": "Gelöscht"}


def _partner_own_candidate(token: str, candidate_id: int, request: Request, db: Session):
    """Validiert Link+Freigabe und gibt den Kandidaten dieses Partners zurück (404 sonst)."""
    link = _partner_candidate_link(token, request, db)
    c = db.query(InterviewCandidate).filter(
        InterviewCandidate.id == candidate_id,
        InterviewCandidate.partner_link_id == link.id,
    ).first()
    if not c:
        raise HTTPException(status_code=404, detail="Kandidat nicht gefunden")
    return link, c


@router.post("/partner/{token}/interview-candidates/{candidate_id}/cv")
async def partner_upload_candidate_cv(token: str, candidate_id: int, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db)):
    link, c = _partner_own_candidate(token, candidate_id, request, db)
    await _store_cv(c, file, db)
    db.refresh(c)
    return _candidate_dict(c, link.name)


@router.get("/partner/{token}/interview-candidates/{candidate_id}/cv")
async def partner_download_candidate_cv(token: str, candidate_id: int, request: Request, db: Session = Depends(get_db)):
    _link, c = _partner_own_candidate(token, candidate_id, request, db)
    if c.cv_content:
        from app.services import download_monitor
        download_monitor.record(f"partner:{_link.id}", f"Partner-Link {_link.name}", "partner",
                                kind="candidate_cv", request=request)
    return _cv_response(c)


@router.delete("/partner/{token}/interview-candidates/{candidate_id}/cv")
async def partner_delete_candidate_cv(token: str, candidate_id: int, request: Request, db: Session = Depends(get_db)):
    _link, c = _partner_own_candidate(token, candidate_id, request, db)
    c.cv_content = None
    c.cv_filename = None
    c.cv_mime = None
    c.cv_uploaded_at = None
    db.commit()
    return {"message": "Lebenslauf entfernt"}


class PartnerEmployerWishSchema(BaseModel):
    betrieb_id: Optional[int] = None  # None = Wunsch entfernen


@router.post("/partner/{token}/applicants/{applicant_id}/employer-wish")
def partner_set_employer_wish(token: str, applicant_id: int, data: PartnerEmployerWishSchema, request: Request, db: Session = Depends(get_db)):
    """Partner schlägt einen Arbeitgeber für einen seiner Studenten vor.
    Nur aus der vom Admin freigegebenen Liste; die echte Zuordnung macht IJP."""
    link = db.query(PartnerLink).filter(PartnerLink.token == token).first()
    if not link or not link.is_active:
        raise HTTPException(status_code=404, detail="Link nicht gefunden oder deaktiviert")
    if not _partner_authorized(link, request):
        raise HTTPException(status_code=401, detail="Passwort erforderlich")
    applicant = db.query(Applicant).filter(
        Applicant.id == applicant_id,
        Applicant.invite_source == link.partner_source,
    ).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Student nicht gefunden")

    wish = db.query(ApplicantEmployerWish).filter(ApplicantEmployerWish.applicant_id == applicant.id).first()
    if data.betrieb_id is None:
        if wish:
            db.delete(wish)
            db.commit()
        return {"ok": True, "employer_wish_id": None, "employer_wish_name": None}

    allowed = {o["id"]: o["name"] for o in _employer_options(db, link)}
    if data.betrieb_id not in allowed:
        raise HTTPException(status_code=403, detail="Dieser Arbeitgeber steht für euch nicht zur Auswahl.")
    if wish:
        wish.betrieb_id = data.betrieb_id
        wish.partner_link_id = link.id
    else:
        db.add(ApplicantEmployerWish(applicant_id=applicant.id, betrieb_id=data.betrieb_id, partner_link_id=link.id))
    db.commit()
    return {"ok": True, "employer_wish_id": data.betrieb_id, "employer_wish_name": allowed[data.betrieb_id]}
