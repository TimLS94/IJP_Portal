"""
API Endpoints für IJP-Aufträge (Job Requests)
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query, UploadFile, File, Form, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func as _sa_func
from typing import Optional, List
from datetime import datetime
from pydantic import BaseModel
import csv
import io
import zipfile
import os

from app.core.database import get_db
from app.core.security import get_current_user
from app.core.config import settings
from app.models.user import User, UserRole
from app.models.applicant import Applicant, PositionType
from app.models.job_request import JobRequest, JobRequestStatus, JOB_REQUEST_STATUS_LABELS, JOB_REQUEST_STATUS_COLORS, INTERNAL_JOB_REQUEST_STATUSES
from app.models.document import Document, DocumentType
from app.models.notification import Notification
from app.services.document_service import DocumentService
from app.services.email_service import email_service

router = APIRouter(prefix="/job-requests", tags=["IJP-Aufträge"])


# ========== PYDANTIC SCHEMAS ==========

class CreateJobRequestSchema(BaseModel):
    privacy_consent: bool
    preferred_location: Optional[str] = None
    preferred_start_date: Optional[datetime] = None
    notes: Optional[str] = None
    selected_position_types: Optional[List[str]] = None
    language: Optional[str] = "de"  # Sprache, in der der Datenschutz-Text akzeptiert wurde


class UpdateJobRequestStatusSchema(BaseModel):
    status: JobRequestStatus
    public_status: Optional[JobRequestStatus] = None  # Was der Student sieht (None = löschen)
    clear_public_status: bool = False                 # Explizit auf None setzen
    admin_notes: Optional[str] = None
    matched_company_name: Optional[str] = None
    matched_job_title: Optional[str] = None
    interview_date: Optional[str] = None  # ISO format date string
    interview_link: Optional[str] = None  # Zoom/Teams/Meet Link
    contract_date: Optional[str] = None   # ISO format date string
    travel_date: Optional[str] = None     # Reisedatum (bei Status "Reisedaten festgelegt")


# ========== DATENSCHUTZ TEXT ==========

PRIVACY_CONSENT_TEXTS = {
    "de": """
DATENSCHUTZERKLÄRUNG - IJP Vermittlungsservice

Mit Ihrer Zustimmung erklären Sie sich einverstanden, dass:

1. DATENVERARBEITUNG
IJP International Job Placement Ihre personenbezogenen Daten (Name, Kontaktdaten,
Qualifikationen, Dokumente) zum Zweck der Arbeitsvermittlung verarbeitet.

2. DATENWEITERGABE AN PARTNERUNTERNEHMEN
Ihre Daten und Dokumente an potenzielle Arbeitgeber (Partnerunternehmen)
weitergegeben werden dürfen, soweit dies für die Stellenvermittlung erforderlich ist.

3. ZWECKBINDUNG
Die Datenverarbeitung erfolgt ausschließlich zum Zweck der Arbeitsvermittlung
und damit verbundener Dienstleistungen.

4. SPEICHERDAUER
Ihre Daten werden für die Dauer des Vermittlungsprozesses sowie für einen
angemessenen Zeitraum danach gespeichert (max. 2 Jahre nach Abschluss).

5. WIDERRUF
Sie können Ihre Einwilligung jederzeit mit Wirkung für die Zukunft widerrufen.
Ein Widerruf berührt nicht die Rechtmäßigkeit der bis dahin erfolgten Verarbeitung.

6. IHRE RECHTE
Sie haben das Recht auf Auskunft, Berichtigung, Löschung und Einschränkung
der Verarbeitung Ihrer Daten gemäß DSGVO.

Datum der Zustimmung: {date}
""",
    "en": """
PRIVACY POLICY - IJP Placement Service

By giving your consent, you agree that:

1. DATA PROCESSING
IJP International Job Placement processes your personal data (name, contact details,
qualifications, documents) for the purpose of job placement.

2. SHARING WITH PARTNER COMPANIES
Your data and documents may be shared with potential employers (partner companies)
insofar as this is necessary for job placement.

3. PURPOSE LIMITATION
Data processing is carried out exclusively for the purpose of job placement
and related services.

4. STORAGE PERIOD
Your data will be stored for the duration of the placement process and for a
reasonable period afterwards (max. 2 years after completion).

5. WITHDRAWAL
You can withdraw your consent at any time with effect for the future.
A withdrawal does not affect the lawfulness of processing carried out until then.

6. YOUR RIGHTS
You have the right to information, rectification, erasure and restriction
of the processing of your data in accordance with the GDPR.

Date of consent: {date}
""",
    "es": """
POLÍTICA DE PRIVACIDAD - Servicio de colocación IJP

Al dar tu consentimiento, aceptas que:

1. TRATAMIENTO DE DATOS
IJP International Job Placement trata tus datos personales (nombre, datos de contacto,
cualificaciones, documentos) con el fin de la intermediación laboral.

2. CESIÓN A EMPRESAS COLABORADORAS
Tus datos y documentos pueden cederse a posibles empleadores (empresas colaboradoras)
en la medida en que sea necesario para la intermediación laboral.

3. LIMITACIÓN DE LA FINALIDAD
El tratamiento de datos se realiza exclusivamente con el fin de la intermediación
laboral y los servicios relacionados.

4. PLAZO DE CONSERVACIÓN
Tus datos se conservarán durante el proceso de intermediación y durante un período
razonable posterior (máx. 2 años tras su finalización).

5. REVOCACIÓN
Puedes revocar tu consentimiento en cualquier momento con efecto para el futuro.
La revocación no afecta a la licitud del tratamiento realizado hasta entonces.

6. TUS DERECHOS
Tienes derecho de acceso, rectificación, supresión y limitación del tratamiento
de tus datos conforme al RGPD.

Fecha del consentimiento: {date}
""",
    "ru": """
ПОЛИТИКА КОНФИДЕНЦИАЛЬНОСТИ - Служба трудоустройства IJP

Давая согласие, вы соглашаетесь с тем, что:

1. ОБРАБОТКА ДАННЫХ
IJP International Job Placement обрабатывает ваши персональные данные (имя, контактные
данные, квалификацию, документы) в целях трудоустройства.

2. ПЕРЕДАЧА КОМПАНИЯМ-ПАРТНЁРАМ
Ваши данные и документы могут передаваться потенциальным работодателям (компаниям-
партнёрам) в той мере, в какой это необходимо для трудоустройства.

3. ОГРАНИЧЕНИЕ ЦЕЛИ
Обработка данных осуществляется исключительно в целях трудоустройства и связанных
с ним услуг.

4. СРОК ХРАНЕНИЯ
Ваши данные хранятся в течение процесса трудоустройства и в течение разумного
периода после него (макс. 2 года после завершения).

5. ОТЗЫВ
Вы можете отозвать согласие в любое время с действием на будущее. Отзыв не влияет
на законность обработки, осуществлённой до этого момента.

6. ВАШИ ПРАВА
Вы имеете право на доступ, исправление, удаление и ограничение обработки ваших
данных в соответствии с GDPR.

Дата согласия: {date}
""",
}


def get_privacy_consent_text(lang: str = "de") -> str:
    tpl = PRIVACY_CONSENT_TEXTS.get((lang or "de").split("-")[0], PRIVACY_CONSENT_TEXTS["de"])
    return tpl.format(date=datetime.now().strftime("%d.%m.%Y um %H:%M Uhr"))


# ========== HELPER ==========

def require_admin(current_user: User = Depends(get_current_user)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin-Rechte erforderlich")
    return current_user


# ========== BEWERBER ENDPOINTS ==========

POSITION_TYPE_LABELS = {
    PositionType.STUDENTENFERIENJOB: "Studentenferienjob",
    PositionType.SAISONJOB: "Saisonjob",
    PositionType.FACHKRAFT: "Fachkraft",
    PositionType.AUSBILDUNG: "Ausbildung",
}

@router.get("/my")
async def get_my_job_requests(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Holt alle aktiven IJP-Aufträge des Bewerbers (einer pro Stellenart)"""
    if current_user.role != UserRole.APPLICANT:
        raise HTTPException(status_code=403, detail="Nur für Bewerber")
    
    applicant = db.query(Applicant).filter(Applicant.user_id == current_user.id).first()
    if not applicant:
        return {"has_requests": False, "requests": []}
    
    job_requests = db.query(JobRequest).filter(
        JobRequest.applicant_id == applicant.id,
        JobRequest.status.notin_([JobRequestStatus.CANCELLED, JobRequestStatus.COMPLETED, JobRequestStatus.WITHDRAWN])
    ).order_by(JobRequest.created_at.desc()).all()
    
    if not job_requests:
        return {"has_requests": False, "requests": []}
    
    def _public_status(req):
        """Gibt den für den Bewerber sichtbaren Status zurück.
        Priorität: public_status > gemaskter interner Status."""
        if req.public_status:
            return (
                req.public_status.value,
                JOB_REQUEST_STATUS_LABELS.get(req.public_status),
                JOB_REQUEST_STATUS_COLORS.get(req.public_status),
            )
        if req.status in INTERNAL_JOB_REQUEST_STATUSES:
            return req.status.value, "In Bearbeitung", "blue"
        return req.status.value, JOB_REQUEST_STATUS_LABELS.get(req.status), JOB_REQUEST_STATUS_COLORS.get(req.status)

    return {
        "has_requests": True,
        "requests": [
            {
                "id": req.id,
                "position_type": req.position_type.value if req.position_type else None,
                "position_type_label": POSITION_TYPE_LABELS.get(req.position_type, "Allgemein") if req.position_type else "Allgemein",
                **dict(zip(
                    ("status", "status_label", "status_color"),
                    _public_status(req)
                )),
                "privacy_consent": req.privacy_consent,
                "privacy_consent_date": req.privacy_consent_date,
                "preferred_location": req.preferred_location,
                "preferred_start_date": req.preferred_start_date,
                "notes": req.notes,
                "matched_company_name": req.matched_company_name,
                "matched_job_title": req.matched_job_title,
                "interview_date": req.interview_date,
                "interview_link": req.interview_link,
                "contract_date": req.contract_date,
                "travel_date": req.travel_date,
                "created_at": req.created_at,
                "updated_at": req.updated_at,
            }
            for req in job_requests
        ]
    }


@router.get("/privacy-text")
async def get_privacy_text(lang: str = "de"):
    """Gibt den Datenschutz-Text in der gewünschten Sprache zurück (de/en/es/ru)."""
    return {"text": get_privacy_consent_text(lang)}


@router.post("")
async def create_job_requests(
    data: CreateJobRequestSchema,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Erstellt IJP-Aufträge für alle gewählten Stellenarten (Bewerber beauftragt IJP)"""
    if current_user.role != UserRole.APPLICANT:
        raise HTTPException(status_code=403, detail="Nur für Bewerber")
    
    if not data.privacy_consent:
        raise HTTPException(
            status_code=400, 
            detail="Sie müssen der Datenschutzerklärung zustimmen"
        )
    
    applicant = db.query(Applicant).filter(Applicant.user_id == current_user.id).first()
    if not applicant:
        raise HTTPException(status_code=400, detail="Bitte vervollständigen Sie zuerst Ihr Profil")
    
    # Prüfen ob Profil vollständig
    required_fields = ['first_name', 'last_name', 'phone']
    for field in required_fields:
        if not getattr(applicant, field, None):
            raise HTTPException(
                status_code=400, 
                detail=f"Bitte vervollständigen Sie Ihr Profil (fehlt: {field})"
            )
    
    # Alle Stellenarten aus dem Profil ermitteln
    profile_types = []
    if getattr(applicant, 'position_types', None) and len(applicant.position_types) > 0:
        for pt in applicant.position_types:
            try:
                profile_types.append(PositionType(pt))
            except ValueError:
                pass
    elif getattr(applicant, 'position_type', None):
        profile_types.append(applicant.position_type)

    if not profile_types:
        raise HTTPException(
            status_code=400,
            detail="Bitte wählen Sie mindestens eine Stellenart in Ihrem Profil"
        )

    # Wenn der Nutzer gezielt Stellenarten gewählt hat, nur diese verwenden
    if data.selected_position_types:
        selected = []
        for pt_str in data.selected_position_types:
            try:
                pt = PositionType(pt_str)
                if pt in profile_types:
                    selected.append(pt)
            except ValueError:
                pass
        if not selected:
            raise HTTPException(
                status_code=400,
                detail="Keine gültige Stellenart ausgewählt"
            )
        position_types = selected
    else:
        position_types = profile_types
    
    # Prüfen welche Stellenarten bereits aktive Aufträge haben
    existing_requests = db.query(JobRequest).filter(
        JobRequest.applicant_id == applicant.id,
        JobRequest.status.notin_([JobRequestStatus.CANCELLED, JobRequestStatus.COMPLETED, JobRequestStatus.WITHDRAWN])
    ).all()
    
    existing_position_types = {req.position_type for req in existing_requests if req.position_type}
    
    # Nur für neue Stellenarten Aufträge erstellen
    new_position_types = [pt for pt in position_types if pt not in existing_position_types]
    
    if not new_position_types:
        raise HTTPException(
            status_code=400, 
            detail="Für alle ausgewählten Stellenarten haben Sie bereits aktive Aufträge"
        )
    
    created_requests = []
    privacy_text = get_privacy_consent_text(data.language or "de")
    
    for position_type in new_position_types:
        job_request = JobRequest(
            applicant_id=applicant.id,
            position_type=position_type,
            privacy_consent=True,
            privacy_consent_date=datetime.utcnow(),
            privacy_consent_text=privacy_text,
            preferred_location=data.preferred_location,
            preferred_start_date=data.preferred_start_date,
            notes=data.notes,
            status=JobRequestStatus.PENDING
        )
        db.add(job_request)
        created_requests.append(job_request)

    # Datenschutz-Einwilligung auch am Bewerber vermerken (wurde oben via
    # data.privacy_consent bestätigt). Vorhandenes Datum nicht überschreiben.
    if not applicant.privacy_accepted:
        applicant.privacy_accepted = True
        applicant.privacy_accepted_at = datetime.utcnow().date()

    db.commit()
    
    # E-Mail an Bewerber
    position_labels = [POSITION_TYPE_LABELS.get(pt, pt.value) for pt in new_position_types]
    email_service.send_email(
        to_email=current_user.email,
        subject="IJP-Aufträge erfolgreich erstellt",
        html_content=f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                <h1 style="color: #2563eb;">IJP-Aufträge erstellt!</h1>
                <p>Hallo {applicant.first_name},</p>
                <p>Ihre IJP-Aufträge wurden erfolgreich erstellt für:</p>
                <ul style="background: #f3f4f6; padding: 15px 15px 15px 35px; border-radius: 8px; margin: 20px 0;">
                    {"".join(f"<li><strong>{label}</strong></li>" for label in position_labels)}
                </ul>
                <p>Wir werden Ihre Unterlagen prüfen und uns bei passenden Stellen bei Ihnen melden.</p>
                <p>Mit freundlichen Grüßen,<br>Ihr IJP-Team</p>
            </div>
        </body>
        </html>
        """
    )
    
    return {
        "message": f"{len(created_requests)} IJP-Auftrag(e) erfolgreich erstellt",
        "created_count": len(created_requests),
        "position_types": [pt.value for pt in new_position_types]
    }


@router.delete("/my/{request_id}")
async def cancel_my_job_request(
    request_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Storniert einen einzelnen IJP-Auftrag"""
    if current_user.role != UserRole.APPLICANT:
        raise HTTPException(status_code=403, detail="Nur für Bewerber")
    
    applicant = db.query(Applicant).filter(Applicant.user_id == current_user.id).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Profil nicht gefunden")
    
    job_request = db.query(JobRequest).filter(
        JobRequest.id == request_id,
        JobRequest.applicant_id == applicant.id,
        JobRequest.status.notin_([JobRequestStatus.CANCELLED, JobRequestStatus.COMPLETED, JobRequestStatus.WITHDRAWN])
    ).first()
    
    if not job_request:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden")
    
    job_request.status = JobRequestStatus.WITHDRAWN
    db.commit()
    
    return {"message": "Auftrag zurückgezogen"}


# ========== ADMIN ENDPOINTS ==========

@router.get("/admin/status-options")
async def get_status_options(current_user: User = Depends(require_admin)):
    """Gibt alle Status-Optionen zurück"""
    return {
        "statuses": [
            {
                "value": status.value,
                "label": JOB_REQUEST_STATUS_LABELS.get(status),
                "color": JOB_REQUEST_STATUS_COLORS.get(status),
                "is_internal": status in INTERNAL_JOB_REQUEST_STATUSES,
            }
            for status in JobRequestStatus
        ]
    }


@router.get("/admin/invite-sources")
async def get_invite_sources(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Gibt alle einzigartigen invite_source-Werte zurück (alle Bewerber, unabhängig von Aufträgen)."""
    rows = (
        db.query(Applicant.invite_source)
        .filter(Applicant.invite_source.isnot(None))
        .distinct()
        .order_by(Applicant.invite_source)
        .all()
    )
    return {"sources": [r[0] for r in rows if r[0]]}


@router.get("/admin/nationalities")
async def get_nationalities(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Nationalitäten der Bewerber mit IJP-Auftrag (Rohwert + lesbares Label) für den Filter."""
    from app.api.ijp import _resolve_nationality
    rows = (
        db.query(Applicant.nationality)
        .join(JobRequest, JobRequest.applicant_id == Applicant.id)
        .filter(Applicant.nationality.isnot(None), Applicant.nationality != "")
        .distinct()
        .all()
    )
    vals = {r[0] for r in rows if r[0]}
    out = [{"value": v, "label": _resolve_nationality(v)} for v in vals]
    out.sort(key=lambda x: x["label"].lower())
    return {"nationalities": out}


@router.get("/admin")
async def list_job_requests(
    status_filter: Optional[JobRequestStatus] = None,
    position_type: Optional[PositionType] = None,
    search: Optional[str] = None,
    invite_source: Optional[str] = None,
    invite_sources: Optional[List[str]] = Query(None, description="Mehrere Partner einschließen (nur diese)"),
    exclude_sources: Optional[List[str]] = Query(None, description="Mehrere Partner ausschließen"),
    gender: Optional[str] = Query(None, description="Geschlecht: male|female|diverse"),
    nationality: Optional[str] = Query(None, description="Nationalität (Rohwert)"),
    german_level: Optional[str] = Query(None, description="Deutschkenntnisse: none|a1|a2|b1|b2|c1|c2"),
    betrieb_id: Optional[int] = Query(None, description="Zugeteilter Arbeitgeber (CRM-Betrieb-ID); 0 = ohne Zuteilung"),
    sort: Optional[str] = Query(None, description="Sortierung: german_asc|german_desc|status_asc|status_desc|ferien_* (Standard: Datum absteigend)"),
    date_from: Optional[str] = Query(None, description="ISO date YYYY-MM-DD"),
    date_to: Optional[str] = Query(None, description="ISO date YYYY-MM-DD"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Listet alle IJP-Aufträge für Admin"""
    query = db.query(JobRequest).join(Applicant)

    if status_filter:
        query = query.filter(JobRequest.status == status_filter)

    if position_type:
        query = query.filter(JobRequest.position_type == position_type)

    if search:
        search_term = f"%{search}%"
        query = query.filter(
            (Applicant.first_name.ilike(search_term)) |
            (Applicant.last_name.ilike(search_term))
        )

    # Partner-Filter: Einzelwert (Legacy), Mehrfach-Einschluss und Ausschluss.
    if invite_source:
        query = query.filter(Applicant.invite_source == invite_source)

    if invite_sources:
        query = query.filter(Applicant.invite_source.in_(invite_sources))

    if exclude_sources:
        # Ausgeschlossene Partner raus; Direkt-Bewerber (ohne Quelle) bleiben drin.
        query = query.filter(
            (Applicant.invite_source.is_(None)) | (~Applicant.invite_source.in_(exclude_sources))
        )

    if gender in ("male", "female", "diverse"):
        query = query.filter(Applicant.gender == gender)

    if nationality:
        query = query.filter(Applicant.nationality == nationality)

    if german_level in ("none", "a1", "a2", "b1", "b2", "c1", "c2"):
        query = query.filter(Applicant.german_level == german_level)

    # Arbeitgeber-Filter: konkrete Betrieb-ID, oder 0 = nur ohne Zuteilung
    if betrieb_id is not None:
        if betrieb_id == 0:
            query = query.filter(JobRequest.assigned_betrieb_id.is_(None))
        else:
            query = query.filter(JobRequest.assigned_betrieb_id == betrieb_id)

    if date_from:
        try:
            dt_from = datetime.fromisoformat(date_from)
            query = query.filter(JobRequest.created_at >= dt_from)
        except ValueError:
            pass

    if date_to:
        try:
            from datetime import timedelta
            dt_to = datetime.fromisoformat(date_to) + timedelta(days=1)
            query = query.filter(JobRequest.created_at < dt_to)
        except ValueError:
            pass
    
    total = query.count()

    # Sortierung: Deutschkenntnisse (Rang none<a1<...<c2) oder Semesterferien
    # (Start/Ende; Bewerber ohne Ferien – z.B. Nicht-Studenten – immer ans Ende),
    # sonst Datum absteigend.
    order_cols = None
    if sort in ("german_asc", "german_desc"):
        from sqlalchemy import case
        german_rank = case(
            (Applicant.german_level == "none", 0),
            (Applicant.german_level == "a1", 1),
            (Applicant.german_level == "a2", 2),
            (Applicant.german_level == "b1", 3),
            (Applicant.german_level == "b2", 4),
            (Applicant.german_level == "c1", 5),
            (Applicant.german_level == "c2", 6),
            else_=-1,
        )
        order_cols = [german_rank.asc() if sort == "german_asc" else german_rank.desc()]
    elif sort in ("ferien_start_asc", "ferien_start_desc", "ferien_end_asc", "ferien_end_desc"):
        col = Applicant.semester_break_start if sort.startswith("ferien_start") else Applicant.semester_break_end
        # NULLS LAST: Aufträge ohne Semesterferien rutschen immer ans Ende.
        order_cols = [col.asc().nullslast() if sort.endswith("_asc") else col.desc().nullslast()]
    elif sort in ("status_asc", "status_desc"):
        from sqlalchemy import case
        # Nach Pipeline-Reihenfolge (Definitionsreihenfolge des Enums), nicht alphabetisch.
        status_rank = case(
            {st.value: i for i, st in enumerate(JobRequestStatus)},
            value=JobRequest.status,
            else_=999,
        )
        order_cols = [status_rank.asc() if sort == "status_asc" else status_rank.desc()]

    if order_cols:
        requests = (
            query.options(joinedload(JobRequest.assigned_betrieb))
            .order_by(*order_cols, JobRequest.created_at.desc())
            .offset(skip).limit(limit).all()
        )
    else:
        requests = (
            query.options(joinedload(JobRequest.assigned_betrieb))
            .order_by(JobRequest.created_at.desc())
            .offset(skip).limit(limit).all()
        )

    # Performance: Applicants/Users/Dokument-Zähler gebündelt laden statt N+1 pro Auftrag
    # (verhindert sehr lange Ladezeiten in der Bewerberaufträge-Liste).
    applicant_ids = [req.applicant_id for req in requests if req.applicant_id]
    applicants_map = {}
    users_map = {}
    doc_counts = {}
    if applicant_ids:
        _apps = db.query(Applicant).filter(Applicant.id.in_(applicant_ids)).all()
        applicants_map = {a.id: a for a in _apps}
        _user_ids = [a.user_id for a in _apps if a.user_id]
        if _user_ids:
            users_map = {u.id: u for u in db.query(User).filter(User.id.in_(_user_ids)).all()}
        doc_counts = dict(
            db.query(Document.applicant_id, _sa_func.count(Document.id))
            .filter(Document.applicant_id.in_(applicant_ids))
            .group_by(Document.applicant_id)
            .all()
        )

    # Aktive Partner-Links gebündelt laden (für das Dokument-Routing je Student).
    from app.models.partner_link import PartnerLink
    partner_by_source = {
        l.partner_source: l
        for l in db.query(PartnerLink).filter(PartnerLink.is_active == True).all()  # noqa: E712
    }

    # Wunsch-Arbeitgeber des Partners (Vorschlag) gebündelt laden
    from app.models.partner_employer import ApplicantEmployerWish
    from app.models.ijp import IJPBetrieb
    wish_map = dict(
        db.query(ApplicantEmployerWish.applicant_id, IJPBetrieb.name)
        .join(IJPBetrieb, IJPBetrieb.id == ApplicantEmployerWish.betrieb_id)
        .filter(ApplicantEmployerWish.applicant_id.in_(applicant_ids)).all()
    ) if applicant_ids else {}

    from app.api.ijp import _resolve_nationality
    _GENDER_LABELS = {"male": "Männlich", "female": "Weiblich", "diverse": "Divers"}

    result = []
    for req in requests:
        applicant = applicants_map.get(req.applicant_id)
        user = users_map.get(applicant.user_id) if applicant else None
        doc_count = doc_counts.get(applicant.id, 0) if applicant else 0

        _gender_val = applicant.gender.value if (applicant and applicant.gender) else None
        _german_val = applicant.german_level.value if (applicant and applicant.german_level) else None
        _nat_raw = applicant.nationality if applicant else None

        # Dokument-Routing: existiert ein Partner? Standard + Pro-Student-Übersteuerung.
        _link = partner_by_source.get(applicant.invite_source) if (applicant and applicant.invite_source) else None
        _override = (getattr(applicant, "documents_recipient", None) or None) if applicant else None
        _partner_default = "partner" if (_link and bool(getattr(_link, "documents_to_partner", False))) else "student"
        _effective = _override if _override in ("partner", "student") else (_partner_default if _link else "student")

        result.append({
            "id": req.id,
            "applicant_id": applicant.id if applicant else None,
            "applicant_name": f"{applicant.first_name} {applicant.last_name}" if applicant else "Unbekannt",
            "applicant_email": user.email if user else None,
            "applicant_phone": applicant.phone if applicant else None,
            "gender": _gender_val,
            "gender_label": _GENDER_LABELS.get(_gender_val) if _gender_val else None,
            "nationality": _nat_raw,
            "nationality_label": _resolve_nationality(_nat_raw or "") if _nat_raw else None,
            "german_level": _german_val,
            "german_level_label": (_german_val.upper() if _german_val and _german_val != "none" else ("Keine" if _german_val == "none" else None)),
            "semester_break_start": applicant.semester_break_start if (applicant and applicant.semester_break_start) else None,
            "semester_break_end": applicant.semester_break_end if (applicant and applicant.semester_break_end) else None,
            # WICHTIG: position_type vom JobRequest nehmen, nicht vom Applicant!
            "position_type": req.position_type.value if req.position_type else None,
            "status": req.status.value,
            "status_label": JOB_REQUEST_STATUS_LABELS.get(req.status),
            "status_color": JOB_REQUEST_STATUS_COLORS.get(req.status),
            "public_status": req.public_status.value if req.public_status else None,
            "public_status_label": JOB_REQUEST_STATUS_LABELS.get(req.public_status) if req.public_status else None,
            "privacy_consent": req.privacy_consent,
            "privacy_consent_date": req.privacy_consent_date,
            "preferred_location": req.preferred_location,
            "notes": req.notes,
            "admin_notes": req.admin_notes,
            "document_count": doc_count,
            "invite_source": applicant.invite_source if applicant else None,
            "invite_source_country": applicant.invite_source_country if applicant else None,
            # Dokument-Routing (für den Umschalter im Senden-Dialog)
            "has_partner": _link is not None,
            "partner_name": _link.name if _link else None,
            "partner_default_recipient": _partner_default,       # 'partner'|'student'
            "documents_recipient": _override,                    # None = Standard
            "effective_doc_recipient": _effective,               # 'partner'|'student'
            "assigned_betrieb_name": req.assigned_betrieb.name if req.assigned_betrieb else None,
            "partner_employer_wish": wish_map.get(applicant.id) if applicant else None,
            "created_at": req.created_at,
            "updated_at": req.updated_at,
        })
    
    return {"total": total, "requests": result}


@router.get("/admin/{request_id}")
async def get_job_request_details(
    request_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Holt detaillierte Informationen zu einem IJP-Auftrag"""
    req = db.query(JobRequest).filter(JobRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden")
    
    applicant = db.query(Applicant).filter(Applicant.id == req.applicant_id).first()
    user = db.query(User).filter(User.id == applicant.user_id).first() if applicant else None
    documents = db.query(Document).filter(Document.applicant_id == applicant.id).all() if applicant else []
    
    return {
        "request": {
            "id": req.id,
            "status": req.status.value,
            "status_label": JOB_REQUEST_STATUS_LABELS.get(req.status),
            "status_color": JOB_REQUEST_STATUS_COLORS.get(req.status),
            "public_status": req.public_status.value if req.public_status else None,
            "public_status_label": JOB_REQUEST_STATUS_LABELS.get(req.public_status) if req.public_status else None,
            "privacy_consent": req.privacy_consent,
            "privacy_consent_date": req.privacy_consent_date,
            "preferred_location": req.preferred_location,
            "preferred_start_date": req.preferred_start_date,
            "notes": req.notes,
            "admin_notes": req.admin_notes,
            # Vermittlungs-Daten
            "matched_company_name": req.matched_company_name,
            "matched_job_title": req.matched_job_title,
            "interview_date": req.interview_date,
            "interview_link": req.interview_link,
            "contract_date": req.contract_date,
            "travel_date": req.travel_date,
            # Intern zugeteilter Arbeitgeber (CRM-Betrieb)
            "assigned_betrieb_id": req.assigned_betrieb_id,
            "assigned_betrieb_name": req.assigned_betrieb.name if req.assigned_betrieb else None,
            "worked_at_employer_before": bool(getattr(req, "worked_at_employer_before", False)),
            "created_at": req.created_at,
            "updated_at": req.updated_at,
            # Position Type vom Auftrag!
            "position_type": req.position_type.value if req.position_type else None,
        },
        "applicant": {
            "id": applicant.id if applicant else None,
            "first_name": applicant.first_name if applicant else None,
            "last_name": applicant.last_name if applicant else None,
            "email": user.email if user else None,
            "phone": applicant.phone if applicant else None,
            "date_of_birth": applicant.date_of_birth if applicant else None,
            "nationality": applicant.nationality if applicant else None,
            # Quelle/Partner-Zuordnung (für die Quelle-Auswahl im Modal)
            "invite_source": applicant.invite_source if applicant else None,
            "invite_source_country": applicant.invite_source_country if applicant else None,
            # Profil-Stellenart (kann von Auftrags-Stellenart abweichen)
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
            "university_address": {
                "street": applicant.university_street if applicant else None,
                "house_number": applicant.university_house_number if applicant else None,
                "postal_code": applicant.university_postal_code if applicant else None,
                "city": applicant.university_city if applicant else None,
                "country": applicant.university_country if applicant else None,
            },
            "field_of_study": applicant.field_of_study if applicant else None,
            "current_semester": applicant.current_semester if applicant else None,
            # Semesterferien
            "semester_break_start": applicant.semester_break_start if applicant else None,
            "semester_break_end": applicant.semester_break_end if applicant else None,
            "continue_studying": applicant.continue_studying if applicant else None,
            "portal": getattr(applicant, "portal", "jobon") if applicant else None,
        },
        "documents": [
            {
                "id": doc.id,
                "document_type": doc.document_type.value,
                "original_name": doc.original_name,
                "file_path": doc.file_path,
                "uploaded_at": doc.uploaded_at,
                "shared_with_betrieb": bool(doc.shared_with_betrieb),
                "shared_with_partner": bool(getattr(doc, "shared_with_partner", False)),
            }
            for doc in documents
        ],
        "doc_routing": _doc_routing_info(db, applicant),
    }


def _doc_routing_info(db: Session, applicant) -> dict:
    """Routing-Status für den Senden-Dialog: existiert ein Partner, was ist der
    Standard, was die Pro-Student-Übersteuerung, und was gilt effektiv."""
    link = _resolve_partner_link(db, applicant)
    override = (getattr(applicant, "documents_recipient", None) or None) if applicant else None
    return {
        "has_partner": link is not None,
        "partner_name": link.name if link else None,
        "partner_default_recipient": "partner" if (link and bool(getattr(link, "documents_to_partner", False))) else "student",
        "documents_recipient": override,                       # None = Standard
        "effective_doc_recipient": _effective_doc_recipient(applicant, link),
    }


class AssignBetriebSchema(BaseModel):
    betrieb_id: Optional[int] = None  # None = Zuweisung entfernen


@router.put("/admin/{request_id}/assign-betrieb")
async def assign_betrieb_to_request(
    request_id: int,
    data: AssignBetriebSchema,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Teilt einem IJP-Auftrag intern einen Arbeitgeber (CRM-Betrieb) zu."""
    from app.models.ijp import IJPBetrieb
    req = db.query(JobRequest).filter(JobRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden")

    if data.betrieb_id is not None:
        betrieb = db.query(IJPBetrieb).filter(IJPBetrieb.id == data.betrieb_id).first()
        if not betrieb:
            raise HTTPException(status_code=404, detail="Betrieb nicht gefunden")
        req.assigned_betrieb_id = betrieb.id
        name = betrieb.name
    else:
        req.assigned_betrieb_id = None
        name = None
    db.commit()
    return {"assigned_betrieb_id": req.assigned_betrieb_id, "assigned_betrieb_name": name}


class WorkedBeforeSchema(BaseModel):
    worked_before: bool


@router.put("/admin/{request_id}/worked-before")
async def set_worked_at_employer_before(
    request_id: int,
    data: WorkedBeforeSchema,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Admin-Flag: Kandidat war bereits beim (zugeteilten) Arbeitgeber tätig.
    Nur für Admins; im Firmen-Portal für die Firma sichtbar."""
    req = db.query(JobRequest).filter(JobRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden")
    req.worked_at_employer_before = bool(data.worked_before)
    db.commit()
    return {"worked_at_employer_before": req.worked_at_employer_before}


def _resolve_partner_link(db: Session, applicant: Applicant):
    """Aktiver PartnerLink des Studenten (über invite_source) oder None."""
    from app.models.partner_link import PartnerLink
    if not applicant or not applicant.invite_source:
        return None
    return (
        db.query(PartnerLink)
        .filter(PartnerLink.partner_source == applicant.invite_source, PartnerLink.is_active == True)  # noqa: E712
        .first()
    )


def _effective_doc_recipient(applicant: Applicant, link) -> str:
    """'partner' oder 'student'. Ohne Partner immer 'student'.
    Reihenfolge: Pro-Student-Übersteuerung > Partner-Standard > 'student'."""
    if not link:
        return "student"
    override = (getattr(applicant, "documents_recipient", None) or "").strip().lower()
    if override in ("partner", "student"):
        return override
    return "partner" if bool(getattr(link, "documents_to_partner", False)) else "student"


def _notify_partner_status_change(db: Session, req: JobRequest, email_status) -> None:
    """Schickt den am Partner-Link hinterlegten E-Mail-Adressen eine Status-Update-Mail,
    wenn sich der (sichtbare) Status eines Bewerbers dieses Partners geändert hat.
    Partner wird über applicant.invite_source == PartnerLink.partner_source gefunden."""
    from app.models.partner_link import PartnerLink

    applicant = db.query(Applicant).filter(Applicant.id == req.applicant_id).first()
    if not applicant or not applicant.invite_source:
        return
    link = (
        db.query(PartnerLink)
        .filter(PartnerLink.partner_source == applicant.invite_source, PartnerLink.is_active == True)  # noqa: E712
        .first()
    )
    if not link:
        return
    recipients = link.notification_email_list
    if not recipients:
        return

    status_label = JOB_REQUEST_STATUS_LABELS.get(email_status, "")
    position_label = POSITION_TYPE_LABELS.get(req.position_type, "Allgemein") if req.position_type else "Allgemein"
    name = f"{applicant.first_name or ''} {applicant.last_name or ''}".strip() or f"Bewerber #{applicant.id}"
    html = f"""
    <html><body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
      <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
        <h2 style="color: #2563eb; margin: 0 0 4px;">IJP – Status-Update</h2>
        <p style="color:#6b7280; margin:0 0 20px;">Benachrichtigung für Partner „{link.name}"</p>
        <p>Der Status eines Ihrer vermittelten Bewerber hat sich geändert:</p>
        <div style="background:#f1f5f9; padding:16px; border-radius:10px; margin:16px 0;">
          <p style="margin:0 0 6px;"><strong>Bewerber:</strong> {name}</p>
          <p style="margin:0 0 6px;"><strong>Bereich:</strong> {position_label}</p>
          <p style="margin:0;"><strong>Neuer Status:</strong> <span style="color:#1d4ed8; font-weight:bold;">{status_label}</span></p>
        </div>
        <p style="color:#6b7280; font-size:13px;">Sie erhalten diese E-Mail, weil Ihre Adresse am Partner-Zugang hinterlegt ist.</p>
        <p style="color:#9ca3af; font-size:12px; margin-top:24px;">IJP International Job Placement UG (haftungsbeschränkt) · Husemannstr. 9, 10435 Berlin</p>
      </div>
    </body></html>
    """
    for addr in recipients:
        try:
            email_service.send_email(
                to_email=addr,
                subject=f"IJP Status-Update: {name} – {status_label}",
                html_content=html,
            )
        except Exception:
            import logging
            logging.getLogger(__name__).warning(f"Partner-Status-Mail an {addr} fehlgeschlagen")


@router.put("/admin/{request_id}/status")
async def update_job_request_status(
    request_id: int,
    data: UpdateJobRequestStatusSchema,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Aktualisiert den Status eines IJP-Auftrags"""
    req = db.query(JobRequest).filter(JobRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden")
    
    old_status = req.status
    old_public_status = req.public_status
    old_interview_link = req.interview_link
    old_interview_date = req.interview_date
    req.status = data.status

    # Öffentlichen Status setzen oder löschen
    if data.clear_public_status:
        req.public_status = None
    elif data.public_status is not None:
        req.public_status = data.public_status

    # Optionale Felder aktualisieren
    if data.admin_notes is not None:
        req.admin_notes = data.admin_notes
    if data.matched_company_name is not None:
        req.matched_company_name = data.matched_company_name
    if data.matched_job_title is not None:
        req.matched_job_title = data.matched_job_title
    if data.interview_link is not None:
        req.interview_link = data.interview_link if data.interview_link else None
    if data.interview_date:
        from datetime import datetime
        try:
            req.interview_date = datetime.fromisoformat(data.interview_date.replace('Z', '+00:00'))
        except:
            req.interview_date = None
    if data.contract_date:
        from datetime import datetime
        try:
            req.contract_date = datetime.fromisoformat(data.contract_date.replace('Z', '+00:00'))
        except:
            req.contract_date = None
    if data.travel_date is not None:
        from datetime import datetime
        if (data.travel_date or "").strip():
            try:
                req.travel_date = datetime.fromisoformat(data.travel_date.replace('Z', '+00:00'))
            except Exception:
                req.travel_date = None
        else:
            req.travel_date = None

    db.commit()
    db.refresh(req)
    
    # E-Mail-Trigger:
    # 1. public_status hat sich geändert → Student bekommt die public_status-Beschriftung
    # 2. interner Status wechselt auf einen nicht-internen Wert (kein public_status gesetzt) → wie bisher
    new_public_status = req.public_status
    public_status_changed = new_public_status != old_public_status
    internal_status_changed_to_public = (data.status != old_status and data.status not in INTERNAL_JOB_REQUEST_STATUSES)
    email_status = new_public_status if public_status_changed and new_public_status else (
        data.status if internal_status_changed_to_public else None
    )

    if email_status:
        applicant = db.query(Applicant).filter(Applicant.id == req.applicant_id).first()
        user = db.query(User).filter(User.id == applicant.user_id).first() if applicant else None
        
        if user:
            # In-App-Benachrichtigung (Glocke) zusaetzlich zur E-Mail
            import json as _json_notif
            _status_label = JOB_REQUEST_STATUS_LABELS.get(email_status, "")
            db.add(Notification(
                user_id=user.id,
                type="ijp_status",
                reference_id=req.id,
                reference_type="job_request",
                title="Status aktualisiert",
                message=f"Dein IJP-Auftrag hat einen neuen Status: {_status_label}",
                notification_key="notifications.ijpStatus",
                notification_params=_json_notif.dumps({"status": _status_label}),
            ))
            db.commit()

            # Position Type Label
            position_label = POSITION_TYPE_LABELS.get(req.position_type, "Allgemein") if req.position_type else "Allgemein"
            
            # Interview-Details für E-Mail
            interview_section = ""
            if req.interview_date or req.interview_link:
                interview_section = """
                <div style="background: #fef3c7; padding: 15px; border-radius: 8px; margin: 20px 0; border-left: 4px solid #f59e0b;">
                    <h3 style="color: #92400e; margin: 0 0 10px 0;">📅 Interview-Details</h3>
                """
                if req.interview_date:
                    interview_date_str = req.interview_date.strftime("%d.%m.%Y um %H:%M Uhr")
                    interview_section += f'<p style="margin: 5px 0;"><strong>Termin:</strong> {interview_date_str}</p>'
                if req.interview_link:
                    interview_section += f'<p style="margin: 5px 0;"><strong>Link:</strong> <a href="{req.interview_link}" style="color: #2563eb;">{req.interview_link}</a></p>'
                interview_section += "</div>"
            
            # Firma-Details für E-Mail
            company_section = ""
            if req.matched_company_name or req.matched_job_title:
                company_section = """
                <div style="background: #ede9fe; padding: 15px; border-radius: 8px; margin: 20px 0; border-left: 4px solid #8b5cf6;">
                    <h3 style="color: #5b21b6; margin: 0 0 10px 0;">🏢 Vermittlung an</h3>
                """
                if req.matched_company_name:
                    company_section += f'<p style="margin: 5px 0;"><strong>Firma:</strong> {req.matched_company_name}</p>'
                if req.matched_job_title:
                    company_section += f'<p style="margin: 5px 0;"><strong>Position:</strong> {req.matched_job_title}</p>'
                company_section += "</div>"
            
            # Frontend URL aus Settings oder Fallback
            frontend_url = getattr(settings, 'FRONTEND_URL', 'https://ijp-portal.vercel.app')
            
            email_service.send_email(
                to_email=user.email,
                subject=f"IJP Update: {JOB_REQUEST_STATUS_LABELS.get(email_status)} - {position_label}",
                html_content=f"""
                <html>
                <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                    <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                        <div style="text-align: center; margin-bottom: 30px;">
                            <h1 style="color: #2563eb; margin: 0;">IJP - International Job Placement</h1>
                            <p style="color: #6b7280; margin: 5px 0;">Status-Update zu Ihrem Vermittlungsauftrag</p>
                        </div>

                        <p>Hallo {applicant.first_name},</p>

                        <p>wir freuen uns, Ihnen mitzuteilen, dass sich der Status Ihres IJP-Auftrags für <strong>{position_label}</strong> geändert hat:</p>

                        <div style="background: linear-gradient(135deg, #dbeafe 0%, #bfdbfe 100%); padding: 20px; border-radius: 12px; margin: 25px 0; text-align: center; border: 1px solid #93c5fd;">
                            <p style="margin: 0 0 5px 0; color: #6b7280; font-size: 14px;">Neuer Status:</p>
                            <strong style="font-size: 22px; color: #1d4ed8;">{JOB_REQUEST_STATUS_LABELS.get(email_status)}</strong>
                        </div>
                        
                        {company_section}
                        {interview_section}
                        
                        <p>Loggen Sie sich in Ihr Konto ein, um alle Details zu sehen und auf dem Laufenden zu bleiben:</p>
                        
                        <div style="text-align: center; margin: 30px 0;">
                            <a href="{frontend_url}/applicant/ijp-auftrag" style="background: linear-gradient(135deg, #2563eb 0%, #1d4ed8 100%); color: white; padding: 14px 32px; text-decoration: none; border-radius: 8px; display: inline-block; font-weight: bold; box-shadow: 0 4px 6px rgba(37, 99, 235, 0.3);">
                                Jetzt ansehen →
                            </a>
                        </div>
                        
                        <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 30px 0;">
                        
                        <p style="color: #6b7280; font-size: 14px;">
                            Bei Fragen stehen wir Ihnen gerne zur Verfügung unter 
                            <a href="mailto:service@internationaljobplacement.com" style="color: #2563eb;">service@internationaljobplacement.com</a>
                        </p>
                        
                        <p>Mit freundlichen Grüßen,<br><strong>Ihr IJP-Team</strong></p>
                        
                        <div style="margin-top: 30px; padding-top: 20px; border-top: 1px solid #e5e7eb; text-align: center;">
                            <p style="color: #9ca3af; font-size: 12px; margin: 0;">
                                IJP International Job Placement UG (haftungsbeschränkt)<br>
                                Husemannstr. 9, 10435 Berlin
                            </p>
                        </div>
                    </div>
                </body>
                </html>
                """
            )

    # Partner-Benachrichtigung: Ändert sich der (für den Studenten sichtbare) Status,
    # bekommen die am Partner-Link hinterlegten E-Mail-Adressen eine Status-Update-Mail.
    if email_status:
        try:
            _notify_partner_status_change(db, req, email_status)
        except Exception as _e:
            import logging
            logging.getLogger(__name__).warning(f"Partner-Status-Mail fehlgeschlagen (Auftrag {req.id}): {_e}")

    # Interview-Link/-Termin nachträglich hinzugefügt/geändert (OHNE Status-Wechsel):
    # separate E-Mail an den Kandidaten – inkl. Link direkt in der Mail.
    # Nur bei LINK-Änderung triggern (das Frontend kürzt das Datum auf YYYY-MM-DD,
    # ein Datumsvergleich würde sonst falsch-positiv auslösen).
    interview_changed = (req.interview_link or None) != (old_interview_link or None)
    if interview_changed and not email_status and req.interview_link:
        applicant = db.query(Applicant).filter(Applicant.id == req.applicant_id).first()
        user = db.query(User).filter(User.id == applicant.user_id).first() if applicant else None
        if user:
            frontend_url = getattr(settings, 'FRONTEND_URL', 'https://www.jobonportal.de')
            link_added = bool(req.interview_link) and (req.interview_link != old_interview_link)
            headline = ("Der Link zu Ihrem Vorstellungsgespräch wurde hinzugefügt"
                        if link_added else "Ihre Interview-Details wurden aktualisiert")
            details = ""
            if req.interview_date:
                details += f'<p style="margin:5px 0;"><strong>Termin:</strong> {req.interview_date.strftime("%d.%m.%Y um %H:%M Uhr")}</p>'
            if req.interview_link:
                details += (f'<p style="margin:5px 0;"><strong>Link zum Gespräch:</strong> '
                            f'<a href="{req.interview_link}" style="color:#2563eb;">{req.interview_link}</a></p>')
            try:
                email_service.send_email(
                    to_email=user.email,
                    subject="IJP: Link zum Vorstellungsgespräch",
                    html_content=f"""
                    <html><body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                        <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                            <div style="text-align: center; margin-bottom: 25px;">
                                <h1 style="color: #2563eb; margin: 0;">IJP - International Job Placement</h1>
                            </div>
                            <p>Hallo {applicant.first_name},</p>
                            <p>{headline}:</p>
                            <div style="background: #fef3c7; padding: 15px; border-radius: 8px; margin: 20px 0; border-left: 4px solid #f59e0b;">
                                <h3 style="color: #92400e; margin: 0 0 10px 0;">📅 Vorstellungsgespräch</h3>
                                {details}
                            </div>
                            <div style="text-align: center; margin: 30px 0;">
                                <a href="{frontend_url}/applicant/ijp-auftrag" style="background: #2563eb; color: white; padding: 14px 32px; text-decoration: none; border-radius: 8px; display: inline-block; font-weight: bold;">Details ansehen →</a>
                            </div>
                            <p>Mit freundlichen Grüßen,<br><strong>Ihr IJP-Team</strong></p>
                        </div>
                    </body></html>
                    """
                )
            except Exception as _e:
                import logging
                logging.getLogger(__name__).warning(f"Interview-Update-Mail fehlgeschlagen (Auftrag {req.id}): {_e}")

    return {
        "message": "Status aktualisiert",
        "status": req.status.value,
        "status_label": JOB_REQUEST_STATUS_LABELS.get(req.status)
    }


class RequestDocumentsSchema(BaseModel):
    document_types: Optional[List[str]] = None  # Labels der angeforderten Unterlagen
    message: Optional[str] = None


@router.post("/admin/{request_id}/request-documents")
async def request_documents_for_job_request(
    request_id: int,
    data: RequestDocumentsSchema,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Admin fordert für einen IJP-Auftrag Unterlagen vom Studenten nach (E-Mail)."""
    req = db.query(JobRequest).filter(JobRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden")
    applicant = db.query(Applicant).filter(Applicant.id == req.applicant_id).first()
    user = db.query(User).filter(User.id == applicant.user_id).first() if applicant else None
    if not user or not user.email:
        raise HTTPException(status_code=400, detail="Keine E-Mail-Adresse des Studenten vorhanden")

    docs = [d for d in (data.document_types or []) if (d or "").strip()]
    msg = (data.message or "").strip() or None
    if not docs and not msg:
        raise HTTPException(status_code=400, detail="Bitte Unterlagen auswählen oder eine Nachricht angeben")

    ok = email_service.send_ijp_document_request(
        to_email=user.email,
        applicant_name=f"{applicant.first_name} {applicant.last_name}",
        requested_documents=docs,
        message=msg,
    )
    return {"success": bool(ok), "email": user.email}


@router.post("/admin/{request_id}/send-document")
async def send_document_to_student(
    request_id: int,
    files: List[UploadFile] = File(...),
    document_label: Optional[str] = Form("Dokument"),
    recipient: Optional[str] = Form(None),  # "partner"|"student"|None (= Standard)
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Admin haengt ein oder mehrere Dokumente (z.B. Arbeitsvertrag,
    Arbeitsgenehmigung) ueber das Portal an. Je nach Routing geht es
      - an den Studenten (Portal + In-App-Benachrichtigung + E-Mail) oder
      - an den Partner (im Partner-Portal zum Download + Hinweis-E-Mail; Student
        bekommt nichts).
    Mehrere Dateien = eine Benachrichtigung + eine E-Mail."""
    import json as _json
    req = db.query(JobRequest).filter(JobRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden")
    applicant = db.query(Applicant).filter(Applicant.id == req.applicant_id).first()
    if not applicant:
        raise HTTPException(status_code=400, detail="Kein Bewerberprofil gefunden")
    user = db.query(User).filter(User.id == applicant.user_id).first()

    # Routing bestimmen: expliziter Override dieses Sendevorgangs > Standard
    # (Pro-Student-Einstellung bzw. Partner-Default). Ohne Partner immer "student".
    link = _resolve_partner_link(db, applicant)
    chosen = (recipient or "").strip().lower()
    if chosen in ("partner", "student") and link:
        effective = chosen
    else:
        effective = _effective_doc_recipient(applicant, link)
    to_partner = (effective == "partner" and link is not None)

    label = (document_label or "Dokument").strip() or "Dokument"
    file_list = [f for f in (files or []) if f is not None]
    if not file_list:
        raise HTTPException(status_code=400, detail="Bitte mindestens eine Datei auswählen")

    # Alle Dateien VOR dem Speichern prüfen: sonst bleibt bei einer ungültigen
    # zweiten Datei die erste halb gespeichert (ohne Freigabe/Benachrichtigung).
    for f in file_list:
        await DocumentService.validate_pdf_upload(f)

    saved_ids = []
    for f in file_list:
        document = await DocumentService.save_file(
            file=f,
            applicant_id=applicant.id,
            document_type=DocumentType.OTHER,
            description=label,
            db=db,
        )
        # Fuer den Partner freigeben (nur dann im Partner-Portal sichtbar).
        document.shared_with_partner = bool(to_partner)
        saved_ids.append(document.id)

    count = len(saved_ids)
    label_display = label if count == 1 else f"{label} ({count} Dateien)"
    applicant_name = f"{applicant.first_name} {applicant.last_name}".strip()

    if to_partner:
        # NUR an den Partner: keine Studenten-Benachrichtigung/-E-Mail.
        db.commit()
        recipients = link.notification_email_list
        if recipients:
            portal_url = f"{getattr(settings, 'FRONTEND_URL', 'https://www.jobonportal.de')}/partner/{link.token}"
            for addr in recipients:
                try:
                    email_service.send_partner_document_ready(
                        addr, link.name, applicant_name, label_display, portal_url
                    )
                except Exception:
                    pass
        return {
            "success": True, "document_ids": saved_ids, "count": count, "label": label,
            "recipient": "partner", "partner_name": link.name,
            "notified_emails": len(link.notification_email_list),
        }

    # An den Studenten (Standardverhalten).
    db.add(Notification(
        user_id=applicant.user_id,
        type="portal_document",
        reference_id=saved_ids[0] if saved_ids else None,
        reference_type="document",
        title="Neues Dokument verfügbar",
        message=f"{label_display} wurde in deinen Dokumenten hinterlegt.",
        notification_key="notifications.portalDocument",
        notification_params=_json.dumps({"document": label_display}),
    ))
    db.commit()

    if user and user.email:
        try:
            email_service.send_portal_document_ready(user.email, applicant_name, label_display)
        except Exception:
            pass

    return {
        "success": True, "document_ids": saved_ids, "count": count, "label": label,
        "recipient": "student",
    }


class DocumentRecipientSchema(BaseModel):
    recipient: Optional[str] = None  # "partner" | "student" | "default"/None


@router.post("/admin/{request_id}/document-recipient")
async def set_document_recipient(
    request_id: int,
    data: DocumentRecipientSchema,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Legt pro Student fest, wohin künftig hochgeladene Unterlagen gehen:
    'partner', 'student' oder 'default' (= Standard des Partners verwenden).
    Wirkt auf künftige Uploads; bereits gesendete Dokumente bleiben unberührt."""
    req = db.query(JobRequest).filter(JobRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden")
    applicant = db.query(Applicant).filter(Applicant.id == req.applicant_id).first()
    if not applicant:
        raise HTTPException(status_code=400, detail="Kein Bewerberprofil gefunden")

    val = (data.recipient or "").strip().lower()
    if val in ("", "default", "standard", "none"):
        applicant.documents_recipient = None
    elif val in ("partner", "student"):
        applicant.documents_recipient = val
    else:
        raise HTTPException(status_code=400, detail="Ungültiger Wert")
    db.commit()

    link = _resolve_partner_link(db, applicant)
    return {
        "success": True,
        "documents_recipient": applicant.documents_recipient,  # None = Standard
        "effective": _effective_doc_recipient(applicant, link),
        "has_partner": link is not None,
        "partner_name": link.name if link else None,
        "partner_default": "partner" if (link and bool(getattr(link, "documents_to_partner", False))) else "student",
    }


@router.get("/admin/export/csv")
async def export_job_requests_csv(
    status_filter: Optional[JobRequestStatus] = None,
    position_type: Optional[PositionType] = None,
    betrieb_id: Optional[int] = Query(None, description="Zugeteilter Arbeitgeber; 0 = ohne Zuteilung"),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Exportiert IJP-Aufträge als CSV mit vollständigen Profildaten"""
    query = db.query(JobRequest).join(Applicant)

    if status_filter:
        query = query.filter(JobRequest.status == status_filter)
    if position_type:
        query = query.filter(Applicant.position_type == position_type)
    if betrieb_id is not None:
        if betrieb_id == 0:
            query = query.filter(JobRequest.assigned_betrieb_id.is_(None))
        else:
            query = query.filter(JobRequest.assigned_betrieb_id == betrieb_id)

    requests = query.order_by(JobRequest.created_at.desc()).all()
    
    output = io.StringIO()
    # UTF-8 BOM, damit Excel Umlaute & kyrillische Zeichen korrekt anzeigt
    # (sonst wird aus „Mär"/„Киргизия" Buchstabensalat).
    output.write('﻿')
    writer = csv.writer(output, delimiter=';')

    def _txt(v):
        """Zwingt Excel, den Wert als Text zu behandeln. Verhindert, dass
        Telefonnummern (reine Ziffern -> 9,9E+11) oder Hausnummern wie
        „14/3"/„1/5" automatisch in Zahlen/Datumswerte umgewandelt werden."""
        if v is None:
            return ''
        s = str(v).strip()
        if not s:
            return ''
        return '="' + s.replace('"', '""') + '"'

    # Header - Alle Profildaten
    writer.writerow([
        # Auftrag
        'Auftrags-ID', 'Auftragsdatum', 'Status', 'Bevorzugte Region', 'Bewerber-Notizen', 'Admin-Notizen',
        'Datenschutz-Zustimmung', 'Datenschutz-Datum',
        # Persönliche Daten
        'Vorname', 'Nachname', 'E-Mail', 'Telefon', 'Geburtsdatum', 'Geburtsort', 'Nationalität',
        # Adresse
        'Straße', 'Hausnummer', 'PLZ', 'Stadt', 'Land',
        # Stellenart
        'Stellenart',
        # Qualifikationen
        'Deutschkenntnisse', 'Englischkenntnisse', 'Weitere Sprachen',
        'Berufserfahrung (Jahre)', 'Berufserfahrung (Details)',
        'Schon in Deutschland gewesen', 'Deutschland-Details',
        # Studenten-Daten
        'Universität', 'Uni-Stadt', 'Uni-Land', 'Studienfach', 'Fachsemester',
        'Semesterferien von', 'Semesterferien bis', 'Weiterstudieren',
        # Fachkraft/Ausbildung
        'Beruf', 'Abschluss', 'Abschlussjahr', 'Schulabschluss', 'Wunschberuf',
        # Verfügbarkeit
        'Verfügbar ab', 'Verfügbar bis', 'Bevorzugter Arbeitsbereich',
        # Meta
        'Zusätzliche Infos', 'Anzahl Dokumente'
    ])
    
    for req in requests:
        applicant = db.query(Applicant).filter(Applicant.id == req.applicant_id).first()
        user = db.query(User).filter(User.id == applicant.user_id).first() if applicant else None
        doc_count = db.query(Document).filter(Document.applicant_id == applicant.id).count() if applicant else 0
        
        # Andere Sprachen als String
        other_langs = ''
        if applicant and applicant.other_languages:
            try:
                langs = applicant.other_languages if isinstance(applicant.other_languages, list) else []
                other_langs = ', '.join([f"{l.get('language', '')}: {l.get('level', '')}" for l in langs])
            except:
                other_langs = str(applicant.other_languages)
        
        writer.writerow([
            # Auftrag
            req.id,
            req.created_at.strftime('%d.%m.%Y %H:%M') if req.created_at else '',
            JOB_REQUEST_STATUS_LABELS.get(req.status, req.status.value),
            req.preferred_location or '',
            req.notes or '',
            req.admin_notes or '',
            'Ja' if req.privacy_consent else 'Nein',
            req.privacy_consent_date.strftime('%d.%m.%Y %H:%M') if req.privacy_consent_date else '',
            # Persönliche Daten
            applicant.first_name if applicant else '',
            applicant.last_name if applicant else '',
            user.email if user else '',
            _txt(applicant.phone) if applicant else '',
            applicant.date_of_birth.strftime('%d.%m.%Y') if applicant and applicant.date_of_birth else '',
            applicant.place_of_birth if applicant else '',
            applicant.nationality if applicant else '',
            # Adresse
            applicant.street if applicant else '',
            _txt(applicant.house_number) if applicant else '',
            _txt(applicant.postal_code) if applicant else '',
            applicant.city if applicant else '',
            applicant.country if applicant else '',
            # Stellenart
            applicant.position_type.value if applicant and applicant.position_type else '',
            # Qualifikationen
            applicant.german_level.value if applicant and applicant.german_level else '',
            applicant.english_level.value if applicant and applicant.english_level else '',
            other_langs,
            applicant.work_experience_years if applicant else '',
            applicant.work_experience if applicant else '',
            'Ja' if applicant and applicant.been_to_germany else 'Nein',
            applicant.germany_details if applicant else '',
            # Studenten-Daten
            applicant.university_name if applicant else '',
            applicant.university_city if applicant else '',
            applicant.university_country if applicant else '',
            applicant.field_of_study if applicant else '',
            applicant.current_semester if applicant else '',
            applicant.semester_break_start.strftime('%d.%m.%Y') if applicant and applicant.semester_break_start else '',
            applicant.semester_break_end.strftime('%d.%m.%Y') if applicant and applicant.semester_break_end else '',
            'Ja' if applicant and applicant.continue_studying else 'Nein',
            # Fachkraft/Ausbildung
            applicant.profession if applicant else '',
            applicant.degree if applicant else '',
            applicant.degree_year if applicant else '',
            applicant.school_degree if applicant else '',
            applicant.desired_profession if applicant else '',
            # Verfügbarkeit
            applicant.available_from.strftime('%d.%m.%Y') if applicant and applicant.available_from else '',
            applicant.available_until.strftime('%d.%m.%Y') if applicant and applicant.available_until else '',
            applicant.preferred_work_area if applicant else '',
            # Meta
            applicant.additional_info if applicant else '',
            doc_count
        ])
    
    output.seek(0)
    
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=ijp_auftraege_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"}
    )


@router.get("/admin/{request_id}/documents/download-all")
async def download_all_documents(
    request_id: int,
    request: Request,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Lädt alle Dokumente eines IJP-Auftrags als ZIP herunter"""
    req = db.query(JobRequest).filter(JobRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden")
    
    applicant = db.query(Applicant).filter(Applicant.id == req.applicant_id).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Bewerber nicht gefunden")
    
    documents = db.query(Document).filter(Document.applicant_id == applicant.id).all()
    
    if not documents:
        raise HTTPException(status_code=404, detail="Keine Dokumente vorhanden")
    
    # WICHTIG: In Produktion liegen die Dateien im R2/Cloud-Storage, NICHT lokal.
    # Daher jede Datei über den Storage-Service holen (wie beim Einzel-Download),
    # statt vom lokalen Dateisystem zu lesen.
    from app.services.storage_service import storage_service
    zip_buffer = io.BytesIO()
    files_added = 0

    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
        for doc in documents:
            content = None
            try:
                ok, content, _err = await storage_service.download_file(doc.file_path)
                if not ok:
                    content = None
            except Exception:
                content = None
            # Fallback auf lokales Dateisystem (nur Dev)
            if content is None:
                full_path = os.path.join(settings.UPLOAD_DIR, str(applicant.id), doc.file_name)
                for p in (full_path, doc.file_path):
                    try:
                        if p and os.path.exists(p):
                            with open(p, "rb") as fh:
                                content = fh.read()
                            break
                    except Exception:
                        pass
            if content:
                # doc.id als Prefix verhindert Namenskollisionen (z.B. mehrere "Sonstiges")
                archive_name = f"{doc.id}_{doc.document_type.value}_{doc.original_name}"
                zip_file.writestr(archive_name, content)
                files_added += 1

    if files_added == 0:
        raise HTTPException(status_code=404, detail="Keine Dateien gefunden auf dem Server")
    from app.services import download_monitor
    download_monitor.record(*download_monitor.actor_for_user(current_user),
                            applicant_id=applicant.id, kind="zip", file_count=files_added, request=request)
    
    zip_buffer.seek(0)
    filename = f"dokumente_auftrag_{req.id}_{applicant.first_name}_{applicant.last_name}.zip"
    
    return StreamingResponse(
        iter([zip_buffer.getvalue()]),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )
