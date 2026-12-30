"""
IJP Dokumentenservice — Admin-Bereich
- CRUD für IJP-Betriebe
- Persistente, DB-gespeicherte Dokument-Vorlagen (editierbar)
- Template-basierte PDF-Generierung
"""
import io
import re
import os
import uuid
import logging
from datetime import datetime
from typing import Optional, List, Dict, Any
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, get_password_hash
from app.core.config import settings
from app.models.user import User, UserRole
from app.models.ijp import IJPBetrieb, IJPTemplate, CRMContact, CompanyDocument, CRMDeal, DEAL_STAGES, DEAL_STAGE_LABELS, CRMActivity, ACTIVITY_TYPES, ACTIVITY_TYPE_LABELS
from app.models.applicant import Applicant
from app.models.job_request import JobRequest, JOB_REQUEST_STATUS_LABELS
from app.models.document import Document
from app.models.betrieb_access import BetriebAccessLink

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ijp", tags=["IJP"])


# ── Auth helper ────────────────────────────────────────────────────────────────

def _require_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Nur Admins")
    return current_user


# ── Seed-Daten (werden beim ersten Start in die DB geschrieben) ────────────────

SEED_TEMPLATES = [
    {
        "doc_type": "vollmacht",
        "label": "Vollmacht",
        "template_text": """\
Vollmacht

Bevollmächtigender (Arbeitgeber):
{{betrieb_name}}
{{contact_person}}
{{street}}
{{postal_code}} {{city}}

Bevollmächtigter:
IJP International Job Placement UG
Tim Schäfer
Husemannstr. 9
10435 Berlin


Gegenstand der Vollmacht:

Hiermit bevollmächtigt {{betrieb_bezeichnung}} {{betrieb_name}}, vertreten durch {{contact_person}}, die Firma IJP International Job Placement UG mit Sitz in Berlin, die folgenden Aufgaben im Zusammenhang mit der Beantragung von Arbeitsgenehmigungen und Vorabzustimmungen zu übernehmen:

1. Erstellung der erforderlichen Unterlagen für die Beantragung von Arbeitsgenehmigungen bei der Bundesagentur für Arbeit.

2. Einreichung der Unterlagen bei den zuständigen Behörden.

3. Kommunikation mit der Bundesagentur für Arbeit sowie anderen relevanten Behörden in Bezug auf die Arbeitsgenehmigungen und Vorabzustimmungen.

4. Empfang der erteilten Arbeitsgenehmigungen, die an die Anschrift von IJP International Job Placement gesendet werden sollen:
IJP International Job Placement, c/o Schäfer, Husemannstr. 9, 10435 Berlin.

Diese Vollmacht gilt bis auf Widerruf und kann jederzeit schriftlich von {{betrieb_name}}, vertreten durch {{contact_person}}, widerrufen werden.


{{city}}, den {{date}}
Unterschrift des Bevollmächtigenden




{{contact_person}}
({{betrieb_name}})
[[SPALTEN_MITTE]]
Berlin, den {{date}}
Unterschrift des Bevollmächtigten




Tim Schäfer
(IJP International Job Placement UG)
[[SPALTEN_ENDE]]""",
        "variables": [
            {"key": "betrieb_name",        "label": "Firmenname"},
            {"key": "contact_person",      "label": "Ansprechpartner"},
            {"key": "street",              "label": "Straße"},
            {"key": "postal_code",         "label": "PLZ"},
            {"key": "city",                "label": "Ort"},
            {"key": "betriebsnummer",      "label": "Betriebsnummer"},
            {"key": "betrieb_bezeichnung", "label": "Bezeichnung (z.B. das Restaurant, der Betrieb, das Hotel)"},
            {"key": "date",                "label": "Datum (automatisch heute)"},
        ],
    },
    {
        "doc_type": "wohnungsbestaetigung",
        "label": "Wohnungsbestätigung",
        "template_text": """\
{{betrieb_name}}
{{contact_person}}
{{street}}
{{postal_code}} {{city}}


An die
Deutsche Botschaft


Betreff: Bestätigung zur Unterkunft und Übernahme der Anreisekosten


Sehr geehrte Damen und Herren,

hiermit bestätigen wir, dass {{gender_article}} {{applicant_name}} für den gesamten Zeitraum {{gender_possessive}} Beschäftigung in unserem Betrieb eine Unterkunft erhält. Die Unterkunft wird von uns organisiert und während der Dauer des Arbeitsverhältnisses zur Verfügung gestellt.

Des Weiteren erklären wir, dass wir bereit sind, die Anreisekosten des Arbeitnehmers zu übernehmen.

Diese Bestätigung erfolgt zur Vorlage bei der deutschen Botschaft im Rahmen des Visumverfahrens.

Für Rückfragen stehen wir Ihnen gerne zur Verfügung.

Mit freundlichen Grüßen


{{contact_person}}""",
        "variables": [
            {"key": "betrieb_name",       "label": "Betriebsname"},
            {"key": "contact_person",     "label": "Ansprechpartner"},
            {"key": "street",             "label": "Straße"},
            {"key": "postal_code",        "label": "PLZ"},
            {"key": "city",               "label": "Ort"},
            {"key": "applicant_name",     "label": "Name des Bewerbers"},
            {"key": "gender_article",     "label": "Geschlechtsartikel"},
            {"key": "gender_possessive",  "label": "Possessivpronomen (ihrer/seiner)"},
        ],
    },
]


def seed_ijp_templates(db: Session) -> None:
    """Schreibt fehlende Seed-Vorlagen in die DB (einmalig)."""
    for seed in SEED_TEMPLATES:
        exists = db.query(IJPTemplate).filter(IJPTemplate.doc_type == seed["doc_type"]).first()
        if not exists:
            db.add(IJPTemplate(**seed))
        else:
            # Backfill: neu hinzugekommene Variablen ergänzen, ohne bestehende Anpassungen zu überschreiben
            existing_keys = {v.get("key") for v in (exists.variables or [])}
            missing = [v for v in seed["variables"] if v.get("key") not in existing_keys]
            if missing:
                exists.variables = list(exists.variables or []) + missing
            # Einmalige Korrektur der veralteten IJP-Adresse in der Vollmacht
            # (ersetzt nur den alten Adress-String, lässt sonstige Anpassungen unberührt).
            if exists.doc_type == "vollmacht" and exists.template_text and "Lichtenberger Straße 34" in exists.template_text:
                exists.template_text = (
                    exists.template_text
                    .replace("Lichtenberger Straße 34\n10179 Berlin", "Husemannstr. 9\n10435 Berlin")
                    .replace("Lichtenberger Straße 34", "Husemannstr. 9")
                    .replace("10179 Berlin", "10435 Berlin")
                )
            # Verwaisten Spalten-Marker aus der Vollmacht entfernen (ohne MITTE/ENDE wirkungslos
            # und wurde frueher woertlich gedruckt).
            if exists.doc_type == "vollmacht" and exists.template_text and "[[SPALTEN_START]]" in exists.template_text and "[[SPALTEN_MITTE]]" not in exists.template_text:
                exists.template_text = exists.template_text.replace("[[SPALTEN_START]]\n", "").replace("[[SPALTEN_START]]", "")
    db.commit()


# ── Helper ────────────────────────────────────────────────────────────────────

def _substitute(template: str, variables: Dict[str, str]) -> str:
    for key, value in variables.items():
        template = template.replace(f"{{{{{key}}}}}", value)
    return template


def _betrieb_contact_person(betrieb: IJPBetrieb, db: Session) -> str:
    """Ansprechpartner des Betriebs. Ist das Feld leer, wird auf den
    CRM-Primärkontakt zurückgegriffen (sonst der erste CRM-Kontakt)."""
    direct = (betrieb.contact_person or "").strip()
    if direct:
        return direct
    contact = (
        db.query(CRMContact)
        .filter(CRMContact.company_id == betrieb.id)
        .order_by(CRMContact.is_primary.desc(), CRMContact.id.asc())
        .first()
    )
    if contact:
        name = " ".join(x for x in [(contact.first_name or "").strip(), (contact.last_name or "").strip()] if x).strip()
        if name:
            return name
    return ""


# ── Schemas ───────────────────────────────────────────────────────────────────

class BetriebCreate(BaseModel):
    name: str
    contact_person: Optional[str] = None
    street: Optional[str] = None
    postal_code: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    betriebsnummer: Optional[str] = None
    bezeichnung: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    website: Optional[str] = None
    industry: Optional[str] = None
    status: Optional[str] = None
    notes: Optional[str] = None


class BetriebResponse(BaseModel):
    id: int
    name: str
    contact_person: Optional[str] = None
    street: Optional[str] = None
    postal_code: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    betriebsnummer: Optional[str] = None
    bezeichnung: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    website: Optional[str] = None
    industry: Optional[str] = None
    status: Optional[str] = None
    notes: Optional[str] = None

    class Config:
        from_attributes = True


# ── CRM Schemas ───────────────────────────────────────────────────────────────

class ContactCreate(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    salutation: Optional[str] = None
    title: Optional[str] = None
    department: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    mobile: Optional[str] = None
    is_primary: bool = False


class ContactResponse(BaseModel):
    id: int
    company_id: int
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    salutation: Optional[str] = None
    title: Optional[str] = None
    department: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    mobile: Optional[str] = None
    is_primary: bool = False

    class Config:
        from_attributes = True


class CompanyWithContacts(BetriebResponse):
    contacts: List[ContactResponse] = []


class ApplicantOption(BaseModel):
    id: int
    first_name: str
    last_name: str
    email: str
    gender: Optional[str] = None
    city: Optional[str] = None       # Wohnort (fuer Vorbelegung "Ort" an der Unterschrift)
    country: Optional[str] = None


class TemplateVar(BaseModel):
    key: str
    label: str


class TemplateCreate(BaseModel):
    doc_type: str
    label: str
    template_text: str
    variables: List[TemplateVar] = []


class TemplateUpdate(BaseModel):
    label: str
    template_text: str
    variables: List[TemplateVar] = []


class TemplateResponse(BaseModel):
    id: int
    doc_type: str
    label: str
    template_text: str
    variables: List[Dict[str, str]] = []
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class DocumentRequest(BaseModel):
    doc_type: str
    betrieb_id: int
    applicant_id: Optional[int] = None
    gender: Optional[str] = None          # "female" | "male"
    custom_template: Optional[str] = None  # wenn None → DB-Template


# ── Betriebe CRUD ─────────────────────────────────────────────────────────────

@router.get("/betriebe", response_model=List[BetriebResponse])
def list_betriebe(db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    items = db.query(IJPBetrieb).order_by(IJPBetrieb.name).all()
    result = []
    for b in items:
        resp = BetriebResponse.model_validate(b)
        if not (b.contact_person or "").strip():
            # Fallback auf CRM-Primärkontakt, damit Vorschau/Dokument gefüllt sind.
            resp.contact_person = _betrieb_contact_person(b, db)
        result.append(resp)
    return result


@router.post("/betriebe", response_model=BetriebResponse, status_code=201)
def create_betrieb(data: BetriebCreate, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    betrieb = IJPBetrieb(**data.model_dump())
    db.add(betrieb)
    db.commit()
    db.refresh(betrieb)
    return betrieb


@router.put("/betriebe/{betrieb_id}", response_model=BetriebResponse)
def update_betrieb(betrieb_id: int, data: BetriebCreate, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    betrieb = db.query(IJPBetrieb).filter(IJPBetrieb.id == betrieb_id).first()
    if not betrieb:
        raise HTTPException(status_code=404, detail="Betrieb nicht gefunden")
    for key, value in data.model_dump().items():
        setattr(betrieb, key, value)
    betrieb.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(betrieb)
    return betrieb


@router.delete("/betriebe/{betrieb_id}", status_code=204)
def delete_betrieb(betrieb_id: int, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    betrieb = db.query(IJPBetrieb).filter(IJPBetrieb.id == betrieb_id).first()
    if not betrieb:
        raise HTTPException(status_code=404, detail="Betrieb nicht gefunden")
    db.delete(betrieb)
    db.commit()


# ── Betrieb-Portal-Zugang (passwortgeschützter Link) ──────────────────────────

class BetriebAccessSet(BaseModel):
    password: Optional[str] = None               # neues Passwort setzen
    is_active: Optional[bool] = None             # aktivieren/sperren
    notify_email: Optional[str] = None           # E-Mail für Status-Updates
    can_upload_documents: Optional[bool] = None  # Betrieb darf Unterlagen hochladen


def _portal_url(token: str) -> str:
    base = getattr(settings, "FRONTEND_URL", "https://www.jobonportal.de").rstrip("/")
    return f"{base}/betrieb/{token}"


def _access_payload(link: Optional[BetriebAccessLink], betrieb_id: int) -> dict:
    if not link:
        return {"exists": False, "betrieb_id": betrieb_id}
    return {
        "exists": True,
        "betrieb_id": betrieb_id,
        "token": link.token,
        "url": _portal_url(link.token),
        "is_active": link.is_active,
        "last_accessed_at": link.last_accessed_at.isoformat() if link.last_accessed_at else None,
        "notify_email": link.notify_email,
        "can_upload_documents": bool(link.can_upload_documents),
        "last_status_email_at": link.last_status_email_at.isoformat() if link.last_status_email_at else None,
    }


@router.get("/betriebe/{betrieb_id}/access")
def get_betrieb_access(betrieb_id: int, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    betrieb = db.query(IJPBetrieb).filter(IJPBetrieb.id == betrieb_id).first()
    if not betrieb:
        raise HTTPException(status_code=404, detail="Betrieb nicht gefunden")
    link = db.query(BetriebAccessLink).filter(BetriebAccessLink.betrieb_id == betrieb_id).first()
    return _access_payload(link, betrieb_id)


@router.post("/betriebe/{betrieb_id}/access")
def create_or_reset_betrieb_access(betrieb_id: int, data: BetriebAccessSet, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    """Erstellt den Zugang bzw. setzt ihn zurück (neuer Token). Passwort beim Erstellen Pflicht."""
    betrieb = db.query(IJPBetrieb).filter(IJPBetrieb.id == betrieb_id).first()
    if not betrieb:
        raise HTTPException(status_code=404, detail="Betrieb nicht gefunden")

    link = db.query(BetriebAccessLink).filter(BetriebAccessLink.betrieb_id == betrieb_id).first()
    if not link:
        if not data.password:
            raise HTTPException(status_code=400, detail="Passwort erforderlich")
        link = BetriebAccessLink(
            betrieb_id=betrieb_id,
            token=BetriebAccessLink.generate_token(),
            password_hash=get_password_hash(data.password),
            is_active=(True if data.is_active is None else data.is_active),
        )
        db.add(link)
    else:
        link.token = BetriebAccessLink.generate_token()
        if data.password:
            link.password_hash = get_password_hash(data.password)
        if data.is_active is not None:
            link.is_active = data.is_active
    _apply_access_settings(link, data)
    db.commit()
    db.refresh(link)
    return _access_payload(link, betrieb_id)


def _apply_access_settings(link: BetriebAccessLink, data: "BetriebAccessSet") -> None:
    """Gemeinsame, optionale Einstellungen (E-Mail, Upload-Freigabe) übernehmen."""
    if data.notify_email is not None:
        link.notify_email = (data.notify_email or "").strip() or None
    if data.can_upload_documents is not None:
        link.can_upload_documents = data.can_upload_documents


@router.patch("/betriebe/{betrieb_id}/access")
def update_betrieb_access(betrieb_id: int, data: BetriebAccessSet, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    """Passwort ändern, aktivieren/sperren, E-Mail/Upload-Freigabe setzen (Token bleibt)."""
    link = db.query(BetriebAccessLink).filter(BetriebAccessLink.betrieb_id == betrieb_id).first()
    if not link:
        raise HTTPException(status_code=404, detail="Zugang nicht gefunden")
    if data.password:
        link.password_hash = get_password_hash(data.password)
    if data.is_active is not None:
        link.is_active = data.is_active
    _apply_access_settings(link, data)
    db.commit()
    db.refresh(link)
    return _access_payload(link, betrieb_id)


@router.post("/betriebe/{betrieb_id}/access/send-status-update")
def send_betrieb_status_update(betrieb_id: int, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    """Schickt dem Betrieb manuell ein gesammeltes Status-Update per E-Mail:
    pro zugeteiltem Student der aktuelle Status + seit dem letzten Versand neu
    hinzugekommene freigegebene Unterlagen. Setzt danach den Zeitstempel."""
    from app.schemas.document import DOCUMENT_TYPE_LABELS
    from app.services.email_service import email_service

    link = db.query(BetriebAccessLink).filter(BetriebAccessLink.betrieb_id == betrieb_id).first()
    if not link:
        raise HTTPException(status_code=404, detail="Zugang nicht gefunden")
    if not link.notify_email:
        raise HTTPException(status_code=400, detail="Für diesen Betrieb ist keine E-Mail-Adresse hinterlegt.")

    betrieb = db.query(IJPBetrieb).filter(IJPBetrieb.id == betrieb_id).first()
    since = link.last_status_email_at
    reqs = (
        db.query(JobRequest)
        .filter(JobRequest.assigned_betrieb_id == betrieb_id)
        .order_by(JobRequest.created_at.desc())
        .all()
    )

    students = []
    total_new_docs = 0
    for req in reqs:
        a = req.applicant
        if a is None:
            continue
        status_val = req.public_status or req.status
        docs = (
            db.query(Document)
            .filter(Document.applicant_id == a.id, Document.shared_with_betrieb == True)
            .all()
        )
        new_docs = []
        for d in docs:
            if since is None or (d.uploaded_at and d.uploaded_at > since):
                new_docs.append(
                    DOCUMENT_TYPE_LABELS.get(
                        d.document_type, d.document_type.value if d.document_type else "Dokument"
                    )
                )
        total_new_docs += len(new_docs)
        students.append({
            "name": f"{a.first_name} {a.last_name}".strip(),
            "status_label": JOB_REQUEST_STATUS_LABELS.get(
                status_val, status_val.value if status_val else "—"
            ),
            "status_value": status_val.value if status_val else None,
            "new_docs": new_docs,
            "doc_count": len(docs),
        })

    if not students:
        raise HTTPException(status_code=400, detail="Diesem Betrieb sind keine Studenten zugeteilt.")

    ok = email_service.send_betrieb_status_update(
        to_email=link.notify_email,
        betrieb_name=betrieb.name if betrieb else "",
        students=students,
        since=since,
    )
    if not ok:
        raise HTTPException(status_code=502, detail="E-Mail konnte nicht versendet werden.")

    link.last_status_email_at = datetime.utcnow()
    db.commit()
    return {
        "ok": True,
        "sent_to": link.notify_email,
        "student_count": len(students),
        "new_documents": total_new_docs,
    }


@router.delete("/betriebe/{betrieb_id}/access", status_code=204)
def delete_betrieb_access(betrieb_id: int, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    link = db.query(BetriebAccessLink).filter(BetriebAccessLink.betrieb_id == betrieb_id).first()
    if link:
        db.delete(link)
        db.commit()


@router.get("/betriebe/{betrieb_id}/students")
def list_betrieb_students(betrieb_id: int, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    """Admin-Vorschau: zugeteilte Studenten inkl. Dokument-Freigabe-Status."""
    reqs = (
        db.query(JobRequest)
        .filter(JobRequest.assigned_betrieb_id == betrieb_id)
        .order_by(JobRequest.created_at.desc())
        .all()
    )
    out = []
    for req in reqs:
        a = req.applicant
        if not a:
            continue
        docs = db.query(Document).filter(Document.applicant_id == a.id).all()
        status_val = req.public_status or req.status
        out.append({
            "request_id": req.id,
            "applicant_id": a.id,
            "name": f"{a.first_name} {a.last_name}".strip(),
            "status": status_val.value if status_val else None,
            "status_label": JOB_REQUEST_STATUS_LABELS.get(status_val, status_val.value if status_val else ""),
            "documents": [
                {
                    "id": d.id,
                    "type": d.document_type.value if d.document_type else None,
                    "name": d.original_name,
                    "shared_with_betrieb": bool(d.shared_with_betrieb),
                }
                for d in docs
            ],
        })
    return out


class DocShareUpdate(BaseModel):
    shared_with_betrieb: Optional[bool] = None
    # Dokument nachträglich „an den Partner" freigeben/sperren (im Partner-Portal sichtbar).
    shared_with_partner: Optional[bool] = None


@router.patch("/documents/{document_id}/share")
def set_document_share(document_id: int, data: DocShareUpdate, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    """Ein Dokument für den Betrieb-Zugang und/oder den Partner freigeben / sperren.
    Es wird nur geändert, was explizit mitgeschickt wird."""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Dokument nicht gefunden")
    if data.shared_with_betrieb is not None:
        doc.shared_with_betrieb = data.shared_with_betrieb
    if data.shared_with_partner is not None:
        doc.shared_with_partner = data.shared_with_partner
    db.commit()
    return {
        "id": doc.id,
        "shared_with_betrieb": doc.shared_with_betrieb,
        "shared_with_partner": bool(getattr(doc, "shared_with_partner", False)),
    }


# ── Bewerber ──────────────────────────────────────────────────────────────────

@router.get("/applicants", response_model=List[ApplicantOption])
def list_applicants_for_ijp(search: Optional[str] = None, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    query = db.query(Applicant, User).join(User, User.id == Applicant.user_id).filter(User.is_active == True)
    if search:
        term = f"%{search}%"
        query = query.filter(
            (Applicant.first_name.ilike(term)) | (Applicant.last_name.ilike(term)) | (User.email.ilike(term))
        )
    rows = query.order_by(Applicant.last_name, Applicant.first_name).limit(100).all()
    return [
        ApplicantOption(id=a.id, first_name=a.first_name or "", last_name=a.last_name or "",
                        email=u.email, gender=a.gender.value if a.gender else None,
                        city=a.city or None, country=a.country or None)
        for a, u in rows
    ]


# Verfügbare Platzhalter, die generate_document automatisch füllt.
# Muss mit dem variables-Dict in generate_document übereinstimmen.
AVAILABLE_TEMPLATE_VARIABLES = [
    {"key": "betrieb_name",        "label": "Firmenname",                             "requires_applicant": False},
    {"key": "contact_person",      "label": "Ansprechpartner",                        "requires_applicant": False},
    {"key": "street",              "label": "Straße",                                 "requires_applicant": False},
    {"key": "postal_code",         "label": "PLZ",                                    "requires_applicant": False},
    {"key": "city",                "label": "Ort",                                    "requires_applicant": False},
    {"key": "betriebsnummer",      "label": "Betriebsnummer",                         "requires_applicant": False},
    {"key": "betrieb_bezeichnung", "label": "Bezeichnung (z.B. das Restaurant)",      "requires_applicant": False},
    {"key": "date",                "label": "Datum (automatisch heute)",              "requires_applicant": False},
    {"key": "applicant_name",      "label": "Name des Bewerbers",                     "requires_applicant": True},
    {"key": "gender_article",      "label": "Geschlechtsartikel (der/die Arbeitnehmer:in)", "requires_applicant": True},
    {"key": "gender_possessive",   "label": "Possessivpronomen (seiner/ihrer)",       "requires_applicant": True},
]


# ── Templates CRUD ────────────────────────────────────────────────────────────

@router.get("/template-variables")
def list_template_variables(current_user: User = Depends(_require_admin)):
    """Verfügbare Platzhalter für den Vorlagen-Editor."""
    return {"variables": AVAILABLE_TEMPLATE_VARIABLES}


@router.get("/templates", response_model=List[TemplateResponse])
def list_templates(db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    return db.query(IJPTemplate).order_by(IJPTemplate.label).all()


@router.get("/templates/{doc_type}", response_model=TemplateResponse)
def get_template(doc_type: str, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    tmpl = db.query(IJPTemplate).filter(IJPTemplate.doc_type == doc_type).first()
    if not tmpl:
        raise HTTPException(status_code=404, detail="Vorlage nicht gefunden")
    return tmpl


@router.post("/templates", response_model=TemplateResponse, status_code=201)
def create_template(data: TemplateCreate, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    # Slug validieren
    if not re.match(r'^[a-z0-9_-]+$', data.doc_type):
        raise HTTPException(status_code=400, detail="doc_type darf nur Kleinbuchstaben, Ziffern, _ und - enthalten")
    existing = db.query(IJPTemplate).filter(IJPTemplate.doc_type == data.doc_type).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Vorlage '{data.doc_type}' existiert bereits")
    tmpl = IJPTemplate(
        doc_type=data.doc_type,
        label=data.label,
        template_text=data.template_text,
        variables=[v.model_dump() for v in data.variables],
    )
    db.add(tmpl)
    db.commit()
    db.refresh(tmpl)
    return tmpl


@router.put("/templates/{doc_type}", response_model=TemplateResponse)
def update_template(doc_type: str, data: TemplateUpdate, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    tmpl = db.query(IJPTemplate).filter(IJPTemplate.doc_type == doc_type).first()
    if not tmpl:
        raise HTTPException(status_code=404, detail="Vorlage nicht gefunden")
    tmpl.label = data.label
    tmpl.template_text = data.template_text
    tmpl.variables = [v.model_dump() for v in data.variables]
    tmpl.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(tmpl)
    return tmpl


@router.delete("/templates/{doc_type}", status_code=204)
def delete_template(doc_type: str, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    tmpl = db.query(IJPTemplate).filter(IJPTemplate.doc_type == doc_type).first()
    if not tmpl:
        raise HTTPException(status_code=404, detail="Vorlage nicht gefunden")
    db.delete(tmpl)
    db.commit()


# ── PDF-Generierung ───────────────────────────────────────────────────────────

def _build_pdf_from_filled_text(filled_text: str, compact: bool = False) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib import colors

    buf = io.BytesIO()
    # Kompakt-Modus (z.B. Vollmacht): engere Ränder/Schrift/Abstände, damit das
    # Dokument auf eine Seite passt.
    margin = 1.8*cm if compact else 2.5*cm
    blank = 0.26*cm if compact else 0.45*cm
    sig_gap = 0.45*cm if compact else 0.7*cm
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin)
    styles = getSampleStyleSheet()
    normal = ParagraphStyle("ijp_normal", parent=styles["Normal"], fontName="Helvetica",
                            fontSize=10 if compact else 11, leading=13 if compact else 16,
                            spaceAfter=1 if compact else 2, alignment=TA_LEFT)
    title_style = ParagraphStyle("ijp_title", parent=normal, fontName="Helvetica-Bold",
                                 fontSize=14 if compact else 16, leading=18 if compact else 22,
                                 spaceAfter=8 if compact else 16)
    label_style = ParagraphStyle("ijp_label", parent=normal, fontName="Helvetica-Bold", spaceBefore=2 if compact else 4)

    def _safe(text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def _lines_to_story(text: str, heading: bool = False) -> list:
        items = []
        consecutive_blanks = 0
        title_pending = heading
        for line in text.split("\n"):
            stripped = line.strip()
            if not stripped:
                consecutive_blanks += 1
                if consecutive_blanks <= 2:
                    items.append(Spacer(1, blank))
                continue
            consecutive_blanks = 0
            # Leeres "Ort" am Zeilenanfang -> fuehrendes ", den" bereinigen
            if stripped.startswith(", den "):
                stripped = stripped[2:]
            safe = _safe(stripped)
            # Titel (erste nicht-leere Zeile des Dokuments) gross/fett
            if title_pending:
                items.append(Paragraph(safe, title_style))
                title_pending = False
            elif stripped.startswith("Unterschrift"):
                # Unterschriftslinie oberhalb der Bezeichnung
                items.append(Spacer(1, sig_gap))
                items.append(Paragraph("______________________________", normal))
                items.append(Paragraph(safe, normal))
            elif stripped.startswith("Betreff:"):
                items.append(Paragraph(f"<b>{safe}</b>", normal))
            elif stripped.endswith(":") and not stripped[:1].isdigit() and len(stripped) <= 60:
                # Abschnitts-Label (z.B. "Bevollmaechtigter:") fett
                items.append(Paragraph(safe, label_style))
            else:
                items.append(Paragraph(safe, normal))
        return items

    # Split text into segments; [[SPALTEN_START]]...[[SPALTEN_MITTE]]...[[SPALTEN_ENDE]] creates two-column tables
    story = []
    segments = re.split(r'\[\[SPALTEN_START\]\]|\[\[SPALTEN_MITTE\]\]|\[\[SPALTEN_ENDE\]\]', filled_text)

    if len(segments) == 4:
        # before, left_col, right_col, after
        story.extend(_lines_to_story(segments[0], heading=True))
        left_items = _lines_to_story(segments[1])
        right_items = _lines_to_story(segments[2])
        col_width = (A4[0] - 5*cm) / 2
        table = Table([[left_items, right_items]], colWidths=[col_width, col_width])
        table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))
        story.append(table)
        story.extend(_lines_to_story(segments[3]))
    else:
        # Unvollständige/verwaiste Spalten-Marker entfernen, damit sie nicht
        # wörtlich im PDF erscheinen (z.B. nur [[SPALTEN_START]] ohne MITTE/ENDE).
        cleaned = re.sub(r'\[\[SPALTEN_(START|MITTE|ENDE)\]\]', '', filled_text)
        story.extend(_lines_to_story(cleaned, heading=True))

    doc.build(story)
    return buf.getvalue()


@router.post("/documents/generate")
def generate_document(req: DocumentRequest, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    tmpl = db.query(IJPTemplate).filter(IJPTemplate.doc_type == req.doc_type).first()
    if not tmpl:
        raise HTTPException(status_code=404, detail=f"Vorlage '{req.doc_type}' nicht gefunden")

    betrieb = db.query(IJPBetrieb).filter(IJPBetrieb.id == req.betrieb_id).first()
    if not betrieb:
        raise HTTPException(status_code=404, detail="Betrieb nicht gefunden")

    applicant_name = ""
    if req.applicant_id:
        applicant = db.query(Applicant).filter(Applicant.id == req.applicant_id).first()
        if not applicant:
            raise HTTPException(status_code=404, detail="Bewerber nicht gefunden")
        applicant_name = f"{applicant.first_name or ''} {applicant.last_name or ''}".strip()
        gender = req.gender or (applicant.gender.value if applicant.gender else "male")
    else:
        gender = req.gender or "male"

    variables = {
        "betrieb_name":        betrieb.name,
        "contact_person":      _betrieb_contact_person(betrieb, db),
        "street":              betrieb.street or "",
        "postal_code":         betrieb.postal_code or "",
        "city":                betrieb.city or "",
        "betriebsnummer":      betrieb.betriebsnummer or "",
        "betrieb_bezeichnung": betrieb.bezeichnung or "die Firma",
        "date":                datetime.now().strftime("%d.%m.%Y"),
        "applicant_name":      applicant_name,
        "gender_article":      "die Arbeitnehmerin" if gender == "female" else "der Arbeitnehmer",
        "gender_possessive":   "ihrer" if gender == "female" else "seiner",
    }

    template_text = req.custom_template or tmpl.template_text
    filled = _substitute(template_text, variables)
    pdf_bytes = _build_pdf_from_filled_text(filled, compact=(req.doc_type == "vollmacht"))

    safe_betrieb = betrieb.name.replace(" ", "_")
    filename = f"{tmpl.label}_{safe_betrieb}.pdf" if not applicant_name else f"{tmpl.label}_{applicant_name.replace(' ', '_')}.pdf"

    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── CRM: Companies ────────────────────────────────────────────────────────────

@router.get("/crm/companies", response_model=List[CompanyWithContacts])
def crm_list_companies(
    search: Optional[str] = None,
    industry: Optional[str] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_admin),
):
    q = db.query(IJPBetrieb)
    if search:
        term = f"%{search}%"
        contact_match = db.query(CRMContact.company_id).filter(
            CRMContact.first_name.ilike(term)
            | CRMContact.last_name.ilike(term)
        ).subquery()
        q = q.filter(
            IJPBetrieb.name.ilike(term)
            | IJPBetrieb.city.ilike(term)
            | IJPBetrieb.industry.ilike(term)
            | IJPBetrieb.contact_person.ilike(term)
            | IJPBetrieb.id.in_(contact_match)
        )
    if industry:
        q = q.filter(IJPBetrieb.industry == industry)
    if status:
        q = q.filter(IJPBetrieb.status == status)
    return q.order_by(IJPBetrieb.name).all()


@router.post("/crm/companies", response_model=CompanyWithContacts, status_code=201)
def crm_create_company(
    data: BetriebCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_admin),
):
    company = IJPBetrieb(**data.model_dump())
    db.add(company)
    db.commit()
    db.refresh(company)
    return company


@router.get("/crm/companies/{company_id}", response_model=CompanyWithContacts)
def crm_get_company(
    company_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_admin),
):
    company = db.query(IJPBetrieb).filter(IJPBetrieb.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Firma nicht gefunden")
    return company


@router.put("/crm/companies/{company_id}", response_model=CompanyWithContacts)
def crm_update_company(
    company_id: int,
    data: BetriebCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_admin),
):
    company = db.query(IJPBetrieb).filter(IJPBetrieb.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Firma nicht gefunden")
    for key, value in data.model_dump().items():
        setattr(company, key, value)
    company.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(company)
    return company


@router.delete("/crm/companies/{company_id}", status_code=204)
def crm_delete_company(
    company_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_admin),
):
    company = db.query(IJPBetrieb).filter(IJPBetrieb.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Firma nicht gefunden")
    db.delete(company)
    db.commit()


# ── CRM: Contacts ─────────────────────────────────────────────────────────────

@router.post("/crm/companies/{company_id}/contacts", response_model=ContactResponse, status_code=201)
def crm_create_contact(
    company_id: int,
    data: ContactCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_admin),
):
    company = db.query(IJPBetrieb).filter(IJPBetrieb.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Firma nicht gefunden")
    contact = CRMContact(company_id=company_id, **data.model_dump())
    db.add(contact)
    # If this is marked primary, unset others
    if data.is_primary:
        db.query(CRMContact).filter(
            CRMContact.company_id == company_id, CRMContact.id != contact.id
        ).update({"is_primary": False})
    db.commit()
    db.refresh(contact)
    return contact


@router.put("/crm/contacts/{contact_id}", response_model=ContactResponse)
def crm_update_contact(
    contact_id: int,
    data: ContactCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_admin),
):
    contact = db.query(CRMContact).filter(CRMContact.id == contact_id).first()
    if not contact:
        raise HTTPException(status_code=404, detail="Kontakt nicht gefunden")
    for key, value in data.model_dump().items():
        setattr(contact, key, value)
    if data.is_primary:
        db.query(CRMContact).filter(
            CRMContact.company_id == contact.company_id, CRMContact.id != contact_id
        ).update({"is_primary": False})
    contact.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(contact)
    return contact


@router.delete("/crm/contacts/{contact_id}", status_code=204)
def crm_delete_contact(
    contact_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_admin),
):
    contact = db.query(CRMContact).filter(CRMContact.id == contact_id).first()
    if not contact:
        raise HTTPException(status_code=404, detail="Kontakt nicht gefunden")
    db.delete(contact)
    db.commit()


@router.get("/crm/meta")
def crm_meta(db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    """Distinct industries and statuses for filter dropdowns."""
    industries = [
        r[0] for r in db.query(IJPBetrieb.industry).filter(IJPBetrieb.industry.isnot(None)).distinct().all()
    ]
    statuses = [
        r[0] for r in db.query(IJPBetrieb.status).filter(IJPBetrieb.status.isnot(None)).distinct().all()
    ]
    return {"industries": sorted(industries), "statuses": sorted(statuses)}


# ── CRM: Pipeline / Deals (Vertrieb & Akquise) ────────────────────────────────

class DealCreate(BaseModel):
    company_id: int
    title: str
    stage: Optional[str] = "lead"
    value: Optional[int] = None
    person_count: Optional[int] = None
    position_type: Optional[str] = None
    expected_close_date: Optional[str] = None  # YYYY-MM-DD
    next_action: Optional[str] = None
    next_action_date: Optional[str] = None     # YYYY-MM-DD
    notes: Optional[str] = None


class DealUpdate(BaseModel):
    title: Optional[str] = None
    stage: Optional[str] = None
    value: Optional[int] = None
    person_count: Optional[int] = None
    position_type: Optional[str] = None
    expected_close_date: Optional[str] = None
    next_action: Optional[str] = None
    next_action_date: Optional[str] = None
    notes: Optional[str] = None
    clear_close_date: bool = False
    clear_next_action_date: bool = False


def _parse_iso_date(val: Optional[str]):
    if not val:
        return None
    try:
        return datetime.fromisoformat(str(val)[:19])
    except ValueError:
        try:
            return datetime.strptime(str(val)[:10], "%Y-%m-%d")
        except ValueError:
            return None


DEAL_POSITION_LABELS = {
    "studentenferienjob": "Studentenferienjob",
    "saisonjob": "Saisonjob",
    "fachkraft": "Fachkraft",
    "ausbildung": "Ausbildung",
    "workandholiday": "Work & Holiday",
}


def _deal_dict(d: CRMDeal, company_name: Optional[str] = None) -> dict:
    return {
        "id": d.id,
        "company_id": d.company_id,
        "company_name": company_name,
        "title": d.title,
        "stage": d.stage,
        "stage_label": DEAL_STAGE_LABELS.get(d.stage, d.stage),
        "value": d.value,
        "person_count": d.person_count,
        "position_type": d.position_type,
        "position_type_label": DEAL_POSITION_LABELS.get(d.position_type) if d.position_type else None,
        "expected_close_date": d.expected_close_date.date().isoformat() if d.expected_close_date else None,
        "next_action": d.next_action,
        "next_action_date": d.next_action_date.date().isoformat() if d.next_action_date else None,
        "notes": d.notes,
        "created_at": d.created_at.isoformat() if d.created_at else None,
        "updated_at": d.updated_at.isoformat() if d.updated_at else None,
    }


@router.get("/crm/pipeline")
def crm_pipeline(db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    """Alle Deals nach Stufe gruppiert (für das Kanban-Board) + Kennzahlen je Stufe."""
    deals = db.query(CRMDeal).order_by(CRMDeal.sort_order.asc(), CRMDeal.updated_at.desc()).all()
    name_by_id = {b.id: b.name for b in db.query(IJPBetrieb.id, IJPBetrieb.name).all()}
    columns = []
    for st in DEAL_STAGES:
        items = [_deal_dict(d, name_by_id.get(d.company_id)) for d in deals if d.stage == st]
        total_value = sum((d.value or 0) for d in deals if d.stage == st)
        columns.append({
            "stage": st,
            "label": DEAL_STAGE_LABELS.get(st, st),
            "count": len(items),
            "total_value": total_value,
            "deals": items,
        })
    return {"columns": columns}


@router.get("/crm/stats")
def crm_stats(db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    """Vertriebs-Kennzahlen fürs Dashboard: Pipeline-Wert, Conversion, Deals/Monat, Stellenarten."""
    deals = db.query(CRMDeal).all()
    open_stages = {"lead", "contacted", "offer", "negotiation"}
    open_value = sum((d.value or 0) for d in deals if d.stage in open_stages)
    open_persons = sum((d.person_count or 0) for d in deals if d.stage in open_stages)
    open_count = sum(1 for d in deals if d.stage in open_stages)
    won = [d for d in deals if d.stage == "won"]
    lost = [d for d in deals if d.stage == "lost"]
    won_value = sum((d.value or 0) for d in won)
    decided = len(won) + len(lost)
    conversion = round(len(won) / decided * 100) if decided else 0

    # Deals pro Monat (letzte 6 Monate, nach Erstellung)
    from collections import OrderedDict
    months = OrderedDict()
    now = datetime.utcnow()
    for i in range(5, -1, -1):
        y = now.year
        m = now.month - i
        while m <= 0:
            m += 12
            y -= 1
        months[f"{y}-{m:02d}"] = 0
    for d in deals:
        if d.created_at:
            key = f"{d.created_at.year}-{d.created_at.month:02d}"
            if key in months:
                months[key] += 1
    labels_de = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
    deals_per_month = [
        {"month": k, "label": labels_de[int(k.split("-")[1]) - 1], "count": v}
        for k, v in months.items()
    ]

    # Nach Stellenart (nur offene + gewonnene = relevante)
    by_pos = {}
    for d in deals:
        if d.stage == "lost":
            continue
        pt = d.position_type or "—"
        label = DEAL_POSITION_LABELS.get(pt, "Keine Angabe")
        e = by_pos.setdefault(pt, {"label": label, "count": 0, "persons": 0})
        e["count"] += 1
        e["persons"] += (d.person_count or 0)
    by_position = sorted(by_pos.values(), key=lambda x: -x["count"])

    return {
        "open_count": open_count,
        "open_value": open_value,
        "open_persons": open_persons,
        "won_count": len(won),
        "won_value": won_value,
        "lost_count": len(lost),
        "conversion": conversion,
        "deals_per_month": deals_per_month,
        "by_position": by_position,
        "total_deals": len(deals),
    }


@router.post("/crm/deals", status_code=201)
def crm_create_deal(data: DealCreate, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    company = db.query(IJPBetrieb).filter(IJPBetrieb.id == data.company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Firma nicht gefunden")
    stage = data.stage if data.stage in DEAL_STAGES else "lead"
    deal = CRMDeal(
        company_id=data.company_id,
        title=(data.title or "").strip() or "Neuer Deal",
        stage=stage,
        value=data.value,
        person_count=data.person_count,
        position_type=(data.position_type or None) if (data.position_type in DEAL_POSITION_LABELS) else None,
        expected_close_date=_parse_iso_date(data.expected_close_date),
        next_action=(data.next_action or "").strip() or None,
        next_action_date=_parse_iso_date(data.next_action_date),
        notes=data.notes,
    )
    db.add(deal)
    db.commit()
    db.refresh(deal)
    return _deal_dict(deal, company.name)


@router.put("/crm/deals/{deal_id}")
def crm_update_deal(deal_id: int, data: DealUpdate, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    deal = db.query(CRMDeal).filter(CRMDeal.id == deal_id).first()
    if not deal:
        raise HTTPException(status_code=404, detail="Deal nicht gefunden")
    if data.title is not None:
        deal.title = data.title.strip() or deal.title
    if data.stage is not None and data.stage in DEAL_STAGES:
        deal.stage = data.stage
    if data.value is not None:
        deal.value = data.value
    if data.person_count is not None:
        deal.person_count = data.person_count
    if data.position_type is not None:
        deal.position_type = data.position_type if data.position_type in DEAL_POSITION_LABELS else None
    if data.next_action is not None:
        deal.next_action = data.next_action.strip() or None
    if data.notes is not None:
        deal.notes = data.notes
    if data.clear_close_date:
        deal.expected_close_date = None
    elif data.expected_close_date is not None:
        deal.expected_close_date = _parse_iso_date(data.expected_close_date)
    if data.clear_next_action_date:
        deal.next_action_date = None
    elif data.next_action_date is not None:
        deal.next_action_date = _parse_iso_date(data.next_action_date)
    deal.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(deal)
    company = db.query(IJPBetrieb).filter(IJPBetrieb.id == deal.company_id).first()
    return _deal_dict(deal, company.name if company else None)


@router.delete("/crm/deals/{deal_id}", status_code=204)
def crm_delete_deal(deal_id: int, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    deal = db.query(CRMDeal).filter(CRMDeal.id == deal_id).first()
    if not deal:
        raise HTTPException(status_code=404, detail="Deal nicht gefunden")
    db.delete(deal)
    db.commit()


# ── CRM: Aktivitäten / Timeline / Aufgaben (Phase 2) ──────────────────────────

class ActivityCreate(BaseModel):
    type: str = "note"
    title: str
    due_date: Optional[str] = None   # YYYY-MM-DD
    deal_id: Optional[int] = None


class ActivityUpdate(BaseModel):
    type: Optional[str] = None
    title: Optional[str] = None
    due_date: Optional[str] = None
    clear_due_date: bool = False
    done: Optional[bool] = None
    deal_id: Optional[int] = None


def _activity_dict(a: CRMActivity, company_name: Optional[str] = None) -> dict:
    return {
        "id": a.id,
        "company_id": a.company_id,
        "company_name": company_name,
        "deal_id": a.deal_id,
        "type": a.type,
        "type_label": ACTIVITY_TYPE_LABELS.get(a.type, a.type),
        "title": a.title,
        "due_date": a.due_date.date().isoformat() if a.due_date else None,
        "done": bool(a.done),
        "done_at": a.done_at.isoformat() if a.done_at else None,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


@router.get("/crm/companies/{company_id}/activities")
def crm_list_activities(company_id: int, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    """Timeline eines Betriebs – neueste zuerst."""
    acts = (
        db.query(CRMActivity)
        .filter(CRMActivity.company_id == company_id)
        .order_by(CRMActivity.created_at.desc())
        .all()
    )
    return {"activities": [_activity_dict(a) for a in acts]}


@router.post("/crm/companies/{company_id}/activities", status_code=201)
def crm_create_activity(company_id: int, data: ActivityCreate, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    company = db.query(IJPBetrieb).filter(IJPBetrieb.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Firma nicht gefunden")
    atype = data.type if data.type in ACTIVITY_TYPES else "note"
    act = CRMActivity(
        company_id=company_id,
        deal_id=data.deal_id,
        type=atype,
        title=(data.title or "").strip() or "(ohne Titel)",
        due_date=_parse_iso_date(data.due_date),
        created_by_user_id=current_user.id,
    )
    db.add(act)
    db.commit()
    db.refresh(act)
    return _activity_dict(act, company.name)


@router.put("/crm/activities/{activity_id}")
def crm_update_activity(activity_id: int, data: ActivityUpdate, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    act = db.query(CRMActivity).filter(CRMActivity.id == activity_id).first()
    if not act:
        raise HTTPException(status_code=404, detail="Aktivität nicht gefunden")
    if data.type is not None and data.type in ACTIVITY_TYPES:
        act.type = data.type
    if data.title is not None:
        act.title = data.title.strip() or act.title
    if data.deal_id is not None:
        act.deal_id = data.deal_id or None
    if data.clear_due_date:
        act.due_date = None
    elif data.due_date is not None:
        act.due_date = _parse_iso_date(data.due_date)
    if data.done is not None:
        act.done = bool(data.done)
        act.done_at = datetime.utcnow() if data.done else None
    act.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(act)
    return _activity_dict(act)


@router.delete("/crm/activities/{activity_id}", status_code=204)
def crm_delete_activity(activity_id: int, db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    act = db.query(CRMActivity).filter(CRMActivity.id == activity_id).first()
    if not act:
        raise HTTPException(status_code=404, detail="Aktivität nicht gefunden")
    db.delete(act)
    db.commit()


@router.get("/crm/tasks")
def crm_open_tasks(db: Session = Depends(get_db), current_user: User = Depends(_require_admin)):
    """Offene Aufgaben mit Fälligkeit über alle Betriebe – für die Aufgaben-/Erinnerungsansicht."""
    acts = (
        db.query(CRMActivity)
        .filter(CRMActivity.done == False, CRMActivity.due_date.isnot(None))  # noqa: E712
        .order_by(CRMActivity.due_date.asc())
        .all()
    )
    name_by_id = {b.id: b.name for b in db.query(IJPBetrieb.id, IJPBetrieb.name).all()}
    today = datetime.utcnow().date()
    items = []
    overdue = 0
    for a in acts:
        d = _activity_dict(a, name_by_id.get(a.company_id))
        is_overdue = a.due_date is not None and a.due_date.date() < today
        d["overdue"] = is_overdue
        if is_overdue:
            overdue += 1
        items.append(d)
    return {"tasks": items, "overdue_count": overdue, "open_count": len(items)}


# ── CRM: Company Documents ────────────────────────────────────────────────────

class CompanyDocumentResponse(BaseModel):
    id: int
    company_id: int
    company_name: Optional[str] = None  # Firmenname (für selbsterklärendes Dropdown)
    name: str
    original_filename: str
    kind: str = "template"
    created_at: datetime
    class Config:
        from_attributes = True


def _applicant_context(applicant: Applicant, db: Session) -> dict:
    from app.models.user import User as UserModel
    user = db.query(UserModel).filter(UserModel.id == applicant.user_id).first()
    dob = applicant.date_of_birth.strftime("%d.%m.%Y") if applicant.date_of_birth else ""
    sb_start = applicant.semester_break_start.strftime("%d.%m.%Y") if applicant.semester_break_start else ""
    sb_end = applicant.semester_break_end.strftime("%d.%m.%Y") if applicant.semester_break_end else ""
    study_since = applicant.studying_since.strftime("%d.%m.%Y") if getattr(applicant, "studying_since", None) else ""
    gender_val = applicant.gender.value if applicant.gender else ""
    return {
        "VORNAME":             applicant.first_name or "",
        "NACHNAME":            applicant.last_name or "",
        "NAME":                f"{applicant.first_name or ''} {applicant.last_name or ''}".strip(),
        "GEBURTSDATUM":        dob,
        "GEBURTSORT":          applicant.place_of_birth or "",
        "NATIONALITAET":       _resolve_nationality(applicant.nationality or ""),
        "STRASSE":             f"{applicant.street or ''} {applicant.house_number or ''}".strip(),
        "PLZ":                 applicant.postal_code or "",
        "ORT":                 applicant.city or "",
        "LAND":                applicant.country or "",
        "TELEFON":             applicant.phone or "",
        "EMAIL":               user.email if user else "",
        "UNI_NAME":            applicant.university_name or "",
        "UNI_STRASSE":         f"{applicant.university_street or ''} {applicant.university_house_number or ''}".strip(),
        "UNI_PLZ":             applicant.university_postal_code or "",
        "UNI_ORT":             applicant.university_city or "",
        "UNI_LAND":            applicant.university_country or "",
        "STUDIENGANG":         applicant.field_of_study or "",
        "SEMESTER":            str(applicant.current_semester) if applicant.current_semester else "",
        "STUDIUM_SEIT":        study_since,
        "SEMESTERFERIEN_VON":  sb_start,
        "SEMESTERFERIEN_BIS":  sb_end,
        "GESCHLECHT":          "weiblich" if gender_val == "female" else ("männlich" if gender_val == "male" else ""),
        "LEBENSUNTERHALT":     "Unterstützung durch die Eltern",
        # Rohwerte für Formulare mit Ankreuzfeldern (nicht als Platzhalter gedacht)
        "SPRACHE_DE":          (applicant.german_level.value if hasattr(applicant.german_level, "value") else (applicant.german_level or "")),
        "SPRACHE_EN":          (applicant.english_level.value if hasattr(applicant.english_level, "value") else (applicant.english_level or "")),
        "SEMESTERFERIEN_TAGE": (str((applicant.semester_break_end - applicant.semester_break_start).days + 1)
                                if applicant.semester_break_start and applicant.semester_break_end else ""),
    }


# keyword → (context_key, underline, exclude_if_contains)
# Deutsche Nationalitäten — Index entspricht dem Wert der CustomSelect-Dropdown im Frontend
_NATIONALITIES_DE = [
    'Afghanisch','Ägyptisch','Albanisch','Algerisch','Amerikanisch','Andorranisch','Angolanisch','Antiguanisch','Äquatorialguineisch','Argentinisch','Armenisch','Aserbaidschanisch','Äthiopisch','Australisch',
    'Bahamaisch','Bahrainisch','Bangladeschisch','Barbadisch','Belarussisch','Belgisch','Belizisch','Beninisch','Bhutanisch','Bolivianisch','Bosnisch-Herzegowinisch','Botsuanisch','Brasilianisch','Britisch','Bruneiisch','Bulgarisch','Burkinisch','Burundisch',
    'Chilenisch','Chinesisch','Costa-ricanisch','Dänisch','Deutsch','Dominikanisch','Dschibutisch',
    'Ecuadorianisch','Salvadorianisch','Eritreisch','Estnisch','Eswatinisch',
    'Fidschi','Finnisch','Französisch',
    'Gabunisch','Gambisch','Georgisch','Ghanaisch','Grenadisch','Griechisch','Guatemaltekisch','Guineisch','Guinea-bissauisch','Guyanisch',
    'Haitianisch','Honduranisch',
    'Indisch','Indonesisch','Irakisch','Iranisch','Irisch','Isländisch','Israelisch','Italienisch','Ivorisch',
    'Jamaikanisch','Japanisch','Jemenitisch','Jordanisch',
    'Kambodschanisch','Kamerunisch','Kanadisch','Kapverdisch','Kasachisch','Katarisch','Kenianisch','Kirgisisch','Kiribatisch','Kolumbianisch','Komorisch','Kongolesisch','Kosovarisch','Kroatisch','Kubanisch','Kuwaitisch',
    'Laotisch','Lesothisch','Lettisch','Libanesisch','Liberianisch','Libysch','Liechtensteinisch','Litauisch','Luxemburgisch',
    'Madagassisch','Malawisch','Malaysisch','Maledivisch','Malisch','Maltesisch','Marokkanisch','Marshallisch','Mauretanisch','Mauritisch','Mazedonisch','Mexikanisch','Mikronesisch','Moldauisch','Monegassisch','Mongolisch','Montenegrinisch','Mosambikanisch','Myanmarisch',
    'Namibisch','Nauruisch','Nepalesisch','Neuseeländisch','Nicaraguanisch','Niederländisch','Nigerianisch','Nigrisch','Nordkoreanisch','Norwegisch',
    'Omanisch','Österreichisch',
    'Pakistanisch','Palauisch','Palästinensisch','Panamaisch','Papua-neuguineisch','Paraguayisch','Peruanisch','Philippinisch','Polnisch','Portugiesisch',
    'Ruandisch','Rumänisch','Russisch',
    'Salomonisch','Sambisch','Samoanisch','San-marinesisch','São-toméisch','Saudi-arabisch','Schwedisch','Schweizerisch','Senegalesisch','Serbisch','Seychellisch','Sierra-leonisch','Simbabwisch','Singapurisch','Slowakisch','Slowenisch','Somalisch','Spanisch','Sri-lankisch','Südafrikanisch','Sudanesisch','Südkoreanisch','Südsudanesisch','Surinamisch','Syrisch',
    'Tadschikisch','Tansanisch','Thailändisch','Timoresisch','Togoisch','Tongaisch','Trinidadisch','Tschadisch','Tschechisch','Tunesisch','Türkisch','Turkmenisch','Tuvaluisch',
    'Ugandisch','Ukrainisch','Ungarisch','Uruguayisch','Usbekisch',
    'Vanuatuisch','Vatikanisch','Venezolanisch','Vietnamesisch','Zentralafrikanisch','Zyprisch',
]


def _resolve_nationality(raw: str) -> str:
    """Wandelt numerischen Nationalitäts-Index in deutschen Text um."""
    if not raw:
        return ""
    stripped = raw.strip()
    if stripped.lstrip("-").isdigit():
        idx = int(stripped)
        if 0 <= idx < len(_NATIONALITIES_DE):
            return _NATIONALITIES_DE[idx]
        return stripped
    return stripped


_KEYWORD_MAP = [
    ("Name, Anschrift der Einrichtung",  "UNI_FULL",       False, []),
    ("Schulferien/Semesterferien",       "SEMESTER_RANGE",  False, []),
    ("Ende des Studiums",               "SCHULENTLASSUNG", False, []),
    ("Seit / З якого",                  "SEIT_STUDIUM",    False, []),
    ("Staatsangehörigkeit",             "NATIONALITAET",   False, []),
    ("Geburtsname",                     "NACHNAME",        False, []),  # Geburtsname = Nachname
    ("Geburtsort",                      "GEBURTSORT",      False, []),
    ("Derzeitige Adresse",              "STRASSE",         False, []),
    ("Geburtsdatum",                    "GEBURTSDATUM",    False, []),
    ("Postleitzahl",                    "PLZ",             False, []),
    ("Wohnort",                         "ORT",             False, []),
    ("Name /",                          "NACHNAME",        False, ["geburt"]),
    ("Vorname",                         "VORNAME",         True,  []),
]

_DRV_SKIP_KW   = ["bestätigung", "підтвердження", "подтвердження", "erklärung", "заява", "unterschrift"]
_DRV_SCHULE_KW = ["schule", "hochschule", "universität", "studium", "bildungseinrichtung", "besuchen sie"]


def _is_drv_form(doc) -> bool:
    for p in doc.paragraphs:
        if "versicherungspflicht" in p.text.lower() or "versicherungsfreiheit" in p.text.lower():
            return True
    return False


def _remove_para(para) -> None:
    """Entfernt einen Absatz aus dem XML (Zelle muss min. 1 Absatz behalten)."""
    parent = para._element.getparent()
    # Nur entfernen wenn noch mindestens 1 anderer Absatz übrig bleibt
    siblings = parent.findall(para._element.tag)
    if len(siblings) > 1:
        parent.remove(para._element)
    else:
        # Letzten Absatz nur leeren, nicht entfernen
        for run in para.runs:
            run.text = ""


_WNS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_CHECKBOX_CHARS = {"", "☐", "□", "☐", "□"}


def _check_para(para) -> None:
    """
    Markiert einen Absatz als angehakt (X) und entfernt das Kästchen-Symbol.

    Das □ kann auf drei Arten vorliegen:
    1. w:numPr (List-Bullet) — häufigste Form in DRV-/BA-Formularen: numPr entfernen
    2. w:sym (Wingdings-Symbol) — XML-Element entfernen
    3. Unicode-Zeichen in einem Run — aus run.text löschen
    """
    pPr = para._element.find(f"{{{_WNS}}}pPr")

    # 1. List-Bullet (numPr) entfernen → □ aus Listenstil verschwindet
    if pPr is not None:
        numPr = pPr.find(f"{{{_WNS}}}numPr")
        if numPr is not None:
            pPr.remove(numPr)

    # 2. w:sym-Elemente (Wingdings-Checkbox) entfernen
    for sym in para._element.findall(f".//{{{_WNS}}}sym"):
        sym.getparent().remove(sym)

    # 3. Unicode-Checkbox-Zeichen aus Runs entfernen
    for run in para.runs:
        for ch in _CHECKBOX_CHARS:
            if ch in run.text:
                run.text = run.text.replace(ch, "").lstrip()

    # 4. X vor den ersten textführenden Run setzen
    for run in para.runs:
        if run.text.strip() and not run.text.startswith("X   "):
            run.text = "X   " + run.text
            run.bold = True
            break


def _mark_nein_ja(cell, mark: str) -> None:
    """Gewählte Option anhaken und Kästchen entfernen, alle anderen stehen lassen."""
    target = "nein" if mark == "nein" else "ja"
    for para in cell.paragraphs:
        if para.text.strip().lower().startswith(target):
            _check_para(para)


def _apply_drv_nein_ja(doc) -> None:
    """Mark nein/ja checkboxes in DRV-style government forms."""
    if not _is_drv_form(doc):
        return

    seen_refs: list = []
    seen_ids: set = set()

    for table in doc.tables:
        header_text = " ".join(c.text.lower() for c in (table.rows[0].cells if table.rows else []))

        # Skip personal data / signature / confirmation tables
        if any(kw in header_text for kw in _DRV_SKIP_KW):
            continue
        if "name /" in header_text or "vorname" in header_text or "geburtsdatum" in header_text:
            continue

        is_schulbesuch = any(kw in header_text for kw in _DRV_SCHULE_KW)

        for row in table.rows:
            row_text = " ".join(c.text.lower() for c in row.cells)

            for cell in row.cells:
                elem = cell._element
                eid = id(elem)
                if eid in seen_ids:
                    continue
                seen_ids.add(eid)
                seen_refs.append(elem)

                if not cell.paragraphs:
                    continue

                first_text = cell.paragraphs[0].text.strip().lower()

                if first_text.startswith("nein"):
                    # Standard nein/ja cell (separate paragraphs)
                    if is_schulbesuch and ("ende des studiums" in row_text or "schulentlassung" in row_text):
                        continue  # date field, no checkbox here
                    _mark_nein_ja(cell, "ja" if is_schulbesuch else "nein")
                else:
                    # Inline format: einzelner Absatz mit "nein" als erstem Textelement
                    if is_schulbesuch:
                        continue
                    for para in cell.paragraphs:
                        pt = para.text.strip().lower()
                        if pt.startswith("nein") and not pt.startswith("x   nein"):
                            _check_para(para)


def _smart_fill_docx_bytes(file_bytes: bytes, context: dict) -> bytes:
    """
    Füllt ein .docx automatisch aus (aus bytes).
    - Hat das Dokument {{Platzhalter}} → docxtpl
    - Andernfalls → Keyword-Scan aller Tabellenzellen, Daten als neuen Absatz einfügen
    """
    from docx import Document as DocxDocument

    source = io.BytesIO(file_bytes)

    # Prüfe ob Platzhalter im Dokument vorhanden sind
    probe = DocxDocument(io.BytesIO(file_bytes))
    all_text = " ".join(p.text for p in probe.paragraphs)
    for tbl in probe.tables:
        for row in tbl.rows:
            for cell in row.cells:
                all_text += cell.text
    del probe

    if "{{" in all_text:
        from docxtpl import DocxTemplate
        tpl = DocxTemplate(io.BytesIO(file_bytes))
        tpl.render(context)
        buf = io.BytesIO()
        tpl.save(buf)
        buf.seek(0)
        return buf.read()

    # ── Keyword-basierter Filler ──────────────────────────────────────────────
    from docx.shared import Pt
    doc = DocxDocument(io.BytesIO(file_bytes))

    # Erweiterte Kontextwerte
    XX = "XX.XX.XXXX"
    uni_lines = [x for x in [
        context.get("UNI_NAME"), context.get("UNI_STRASSE"),
        f"{context.get('UNI_PLZ','')} {context.get('UNI_ORT','')}".strip() or None,
        context.get("UNI_LAND"),
    ] if x]
    context["UNI_FULL"] = "\n".join(uni_lines)

    sf_von = context.get("SEMESTERFERIEN_VON") or XX
    sf_bis = context.get("SEMESTERFERIEN_BIS") or XX
    context["SEMESTER_RANGE"] = f"vom {sf_von} bis {sf_bis}"
    context["SCHULENTLASSUNG"] = context.get("SEMESTERFERIEN_BIS") or XX
    # Studienbeginn aus dem Profil (applicant.studying_since). Fallback XX, falls (noch) leer.
    context["SEIT_STUDIUM"] = context.get("STUDIUM_SEIT") or XX

    gender = context.get("GESCHLECHT", "")

    seen_refs: list = []
    seen_ids: set = set()

    for table in doc.tables:
        # Tabellenkontext: ist das die Schulbesuch/Studium-Tabelle?
        table_header = " ".join(c.text.lower() for c in table.rows[0].cells) if table.rows else ""
        is_schulbesuch_table = any(kw in table_header for kw in _DRV_SCHULE_KW)

        for row in table.rows:
            for cell in row.cells:
                elem = cell._element
                eid = id(elem)
                if eid in seen_ids:
                    continue
                seen_ids.add(eid)
                seen_refs.append(elem)

                cell_text = cell.text.strip()
                first_line = cell_text.split("\n")[0].strip()

                # Geschlecht: gewählte Option anhaken + Kästchen entfernen, andere stehen lassen
                if "Geschlecht" in first_line or "Стать" in first_line:
                    if gender:
                        options = ["männlich", "weiblich", "divers"]
                        for para in cell.paragraphs:
                            pt = para.text.strip()
                            if any(o in pt.lower() for o in options) and gender.lower() in pt.lower():
                                _check_para(para)
                    continue

                # Keyword-Match → Wert als neuen Absatz mit leichtem Abstand
                for keyword, data_key, underline, excludes in _KEYWORD_MAP:
                    if keyword.lower() not in first_line.lower():
                        continue
                    if any(e in first_line.lower() for e in excludes):
                        continue
                    # "Seit" nur in der Schulbesuch-Tabelle füllen
                    if data_key == "SEIT_STUDIUM" and not is_schulbesuch_table:
                        continue
                    value = context.get(data_key, "")
                    if not value:
                        break
                    first_added = True
                    for line in str(value).split("\n"):
                        line = line.strip()
                        if not line:
                            continue
                        new_para = cell.add_paragraph(line)
                        if first_added:
                            new_para.paragraph_format.space_before = Pt(4)
                            first_added = False
                        if new_para.runs:
                            new_para.runs[0].bold = True
                            new_para.runs[0].underline = underline
                    break

    # ── DRV Nein/Ja-Checkboxen ───────────────────────────────────────────────
    _apply_drv_nein_ja(doc)

    # ── Freitext-Absätze im Body (außerhalb von Tabellen) ────────────────────
    _fill_body_paragraphs(doc, context)

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf.read()


def _fill_body_paragraphs(doc, context: dict) -> None:
    """
    Füllt spezielle Paragraphen im Body (inkl. floating Shapes / Textboxen):
    - Punkt 6 (Hausfrau/Hausmann): "nein" in der Textbox markieren
    - Punkt 7 (Sonstiges / Wovon): Antwort-Text einfügen (context["LEBENSUNTERHALT"])
    Durchsucht direkt die Body-XML-Kinder, da doc.paragraphs nur Außentext liefert.
    """
    from docx.oxml import OxmlElement

    lebensunterhalt = context.get("LEBENSUNTERHALT", "")
    body = doc.element.body

    for child in body:
        if child.tag.split("}")[-1] != "p":
            continue

        # Gesamten Text inkl. Textboxen sammeln
        all_text = "".join(t.text or "" for t in child.findall(f".//{{{_WNS}}}t"))

        # Punkt 6: Hausfrau/Hausmann → erstes "nein" markieren + numPr entfernen
        if "Sind Sie Hausfrau" in all_text or "домашньою господаркою" in all_text:
            for r_el in child.findall(f".//{{{_WNS}}}r"):
                t_el = r_el.find(f"{{{_WNS}}}t")
                if t_el is not None and t_el.text and t_el.text.strip().lower() == "nein":
                    if not t_el.text.startswith("X   "):
                        t_el.text = "X   " + t_el.text
                        rpr = r_el.find(f"{{{_WNS}}}rPr")
                        if rpr is None:
                            rpr = OxmlElement("w:rPr")
                            r_el.insert(0, rpr)
                        b_el = OxmlElement("w:b")
                        rpr.insert(0, b_el)
                    # numPr aus dem Parent-Absatz entfernen → □ verschwindet
                    parent_p = r_el.getparent()
                    while parent_p is not None and parent_p.tag.split("}")[-1] != "p":
                        parent_p = parent_p.getparent()
                    if parent_p is not None:
                        pPr = parent_p.find(f"{{{_WNS}}}pPr")
                        if pPr is not None:
                            numPr = pPr.find(f"{{{_WNS}}}numPr")
                            if numPr is not None:
                                pPr.remove(numPr)
                    break

        # Punkt 7: Wovon bestreiten Sie → Antwort als neuen Absatz nach der Frage
        if lebensunterhalt and ("Wovon bestreiten" in all_text or "Звідки Ви отримуєте" in all_text):
            if lebensunterhalt not in all_text:
                # Ersten w:p (mc:Choice) finden und danach neuen Absatz einfügen
                all_p = child.findall(f".//{{{_WNS}}}p")
                target_p = all_p[0] if all_p else None
                if target_p is not None:
                    # Neuen Absatz mit Antworttext erstellen
                    new_p = OxmlElement("w:p")
                    new_r = OxmlElement("w:r")
                    new_rpr = OxmlElement("w:rPr")
                    new_b = OxmlElement("w:b")
                    new_sz = OxmlElement("w:sz")
                    new_sz.set(f"{{{_WNS}}}val", "20")
                    new_rpr.append(new_b)
                    new_rpr.append(new_sz)
                    new_r.append(new_rpr)
                    new_t = OxmlElement("w:t")
                    new_t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                    new_t.text = lebensunterhalt
                    new_r.append(new_t)
                    new_p.append(new_r)
                    # Nach dem Frage-Absatz einfügen
                    parent = target_p.getparent()
                    idx = list(parent).index(target_p)
                    parent.insert(idx + 1, new_p)


@router.get("/crm/companies/{company_id}/documents", response_model=List[CompanyDocumentResponse])
def list_company_documents(
    company_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_admin),
):
    company = db.query(IJPBetrieb).filter(IJPBetrieb.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Firma nicht gefunden")
    return company.company_documents


@router.post("/crm/companies/{company_id}/documents", response_model=CompanyDocumentResponse, status_code=201)
async def upload_company_document(
    company_id: int,
    file: UploadFile = File(...),
    name: str = Form(...),
    kind: str = Form("template"),
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_admin),
):
    company = db.query(IJPBetrieb).filter(IJPBetrieb.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Firma nicht gefunden")
    if kind not in ("template", "attachment"):
        raise HTTPException(status_code=400, detail="Ungültige Dokumentart")
    # Vorlagen für den Dokumentenservice müssen befüllbar sein → nur .docx/.pdf.
    # Anhänge dürfen beliebige Dateitypen sein.
    if kind == "template" and not (file.filename.lower().endswith(".docx") or file.filename.lower().endswith(".pdf")):
        raise HTTPException(status_code=400, detail="Vorlagen müssen .docx- oder .pdf-Dateien sein")

    contents = await file.read()

    doc = CompanyDocument(
        company_id=company_id,
        name=name,
        original_filename=file.filename,
        file_content=contents,
        kind=kind,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


@router.get("/crm/companies/{company_id}/documents/{doc_id}/download")
def download_company_document(
    company_id: int,
    doc_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_admin),
):
    doc = db.query(CompanyDocument).filter(
        CompanyDocument.id == doc_id,
        CompanyDocument.company_id == company_id,
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Dokument nicht gefunden")
    fname = doc.original_filename.lower()
    if fname.endswith(".pdf"):
        media_type = "application/pdf"
    elif fname.endswith(".docx"):
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        import mimetypes
        media_type = mimetypes.guess_type(doc.original_filename)[0] or "application/octet-stream"
    return StreamingResponse(
        io.BytesIO(doc.file_content),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{doc.original_filename}"'},
    )


@router.delete("/crm/companies/{company_id}/documents/{doc_id}", status_code=204)
def delete_company_document(
    company_id: int,
    doc_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_admin),
):
    doc = db.query(CompanyDocument).filter(
        CompanyDocument.id == doc_id,
        CompanyDocument.company_id == company_id,
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Dokument nicht gefunden")
    try:
        Path(doc.file_path).unlink(missing_ok=True)
    except Exception:
        pass
    db.delete(doc)
    db.commit()


@router.post("/crm/companies/{company_id}/documents/{doc_id}/fill")
def fill_company_document(
    company_id: int,
    doc_id: int,
    applicant_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_admin),
):
    from docxtpl import DocxTemplate

    doc = db.query(CompanyDocument).filter(
        CompanyDocument.id == doc_id,
        CompanyDocument.company_id == company_id,
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Dokument nicht gefunden")

    applicant = db.query(Applicant).filter(Applicant.id == applicant_id).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Bewerber nicht gefunden")

    context = _applicant_context(applicant, db)
    safe_name = f"{applicant.first_name}_{applicant.last_name}".replace(" ", "_")

    if _is_pdf(doc.original_filename):
        filled_bytes = _fill_pdf_template(doc.file_content, context, _applicant_photo_bytes(applicant, db))
        filename = f"{doc.name}_{safe_name}.pdf"
        media_type = "application/pdf"
    else:
        filled_bytes = _smart_fill_docx_bytes(doc.file_content, context)
        filename = f"{doc.name}_{safe_name}.docx"
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    return StreamingResponse(
        io.BytesIO(filled_bytes),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _fill_pdf_fragebogen_englisch(pdf_bytes: bytes, context: dict) -> bytes:
    """
    Füllt den 'Fragebogen englisch' (6-seitiges DRV-Formular für internationale Saisonarbeiter)
    mit Bewerberdaten per Koordinaten-Overlay aus.
    Alle Kästchen werden von grün auf schwarz umgefärbt.
    """
    import fitz

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    BLUE  = (0, 0, 0.8)
    WHITE = (1.0, 1.0, 1.0)

    def blacken_checkboxes(page):
        for d in page.get_drawings():
            r = d.get("rect")
            if r and 5 < r.width < 25 and 5 < r.height < 25 and d.get("fill") == WHITE:
                page.draw_rect(r, color=(0, 0, 0), fill=WHITE, width=0.8)

    def X(page, cx, cy, size=9):
        page.insert_text((cx - 3, cy + 3.5), "X", fontsize=size, color=BLUE, fontname="Helvetica-Bold")

    def T(page, px, py, text, size=10, underline=False):
        if not text:
            return
        page.insert_text((px, py), str(text), fontsize=size, color=BLUE, fontname="Helvetica")
        if underline:
            w = fitz.get_text_length(str(text), fontname="Helvetica", fontsize=size)
            page.draw_line((px, py + 1.5), (px + w, py + 1.5), color=BLUE, width=0.7)

    for pg in doc:
        blacken_checkboxes(pg)

    gender = context.get("GESCHLECHT", "").lower()

    # ── S.1: Persönliche Daten ────────────────────────────────────────────────
    p = doc[0]
    T(p, 78,  400, context.get("NACHNAME", ""))
    T(p, 338, 400, context.get("VORNAME", ""), underline=True)
    T(p, 78,  487, context.get("NACHNAME", ""))           # Geburtsname
    T(p, 84,  548, context.get("GEBURTSDATUM", ""))
    if "weiblich" in gender or "female" in gender:
        X(p, 216.4, 565.7)
    else:
        X(p, 215.2, 541.7)
    T(p, 338, 570, context.get("NATIONALITAET", ""), 9)
    T(p, 78,  624, context.get("GEBURTSORT", ""))
    T(p, 78,  670, context.get("STRASSE", ""))
    T(p, 83,  722, context.get("PLZ", ""))
    T(p, 350, 722, context.get("ORT", ""))

    # ── S.2: P1 Beschäftigung Nein + Unterfelder + P2 Selbständigkeit Nein ────
    p = doc[1]
    X(p,  79, 243)    # P1 Nein
    X(p, 148, 232)    # bezahlter Urlaub Nein
    X(p, 150, 302)    # unbezahlter Urlaub Nein
    X(p, 145, 392)    # freigestellt Nein
    X(p,  84, 715)    # P2 Selbständigkeit Nein

    # ── S.3: P3 Arbeitslosigkeit Nein ─────────────────────────────────────────
    p = doc[2]
    X(p, 84, 397)

    # ── S.4: P4 Schulbesuch Ja + Details ─────────────────────────────────────
    p = doc[3]
    X(p, 163, 190)                                              # P4 Ja
    T(p, 225, 208, context.get("STUDIUM_SEIT") or context.get("UNI_SEIT", ""), 8)  # seit dem (Studienbeginn)
    T(p, 365, 208, context.get("UNI_NAME", ""), 7)             # Uni-Name
    T(p, 290, 308, context.get("SEMESTERFERIEN_BIS", ""), 8)   # Schulentlassung
    X(p, 332, 408)                                              # Semesterferien Ja
    sf_von = context.get("SEMESTERFERIEN_VON", "")
    sf_bis = context.get("SEMESTERFERIEN_BIS", "")
    if sf_von and sf_bis:
        T(p, 403, 415, f"{sf_von} - {sf_bis}", 7)

    # ── S.5: P5 Rente Nein + P6 Hausfrau Nein + P7 Lebensunterhalt ───────────
    p = doc[4]
    X(p, 76,  170)    # P5 Rente Nein
    X(p, 85,  558)    # P6 Hausfrau Nein
    T(p, 72,  710, context.get("LEBENSUNTERHALT", ""), 10)

    # ── S.6: P8 Bisherige Beschäftigungen Nein + Unterschrift Arbeitnehmer ────
    p = doc[5]
    X(p, 84, 164)
    # "Ort, Datum / Place, Date" an der Erklärung/Unterschrift des Arbeitnehmers.
    # Robuste Platzierung: Label im PDF suchen und den Wert knapp über die
    # darunterliegende Unterschriftslinie setzen (keine festen Koordinaten nötig).
    ort = context.get("UNTERSCHRIFT_ORT", "")
    datum = context.get("UNTERSCHRIFT_DATUM", "")
    if ort or datum:
        place_date = ", ".join([x for x in [ort, datum] if x])
        try:
            hits = p.search_for("Ort, Datum")
        except Exception:
            hits = []
        if hits:
            r = hits[-1]  # auf der letzten Seite gibt es genau diese eine Instanz
            T(p, r.x0, r.y1 + 26, place_date, 10)
        else:
            T(p, 110, 1035, place_date, 10)  # Fallback, falls Textsuche scheitert

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf.read()


def _fill_pdf_stangl_saisonarbeit(pdf_bytes: bytes, context: dict, photo_bytes: Optional[bytes] = None) -> bytes:
    """Füllt die Stangl-„Bewerbung für Saisonarbeit“ (1 Seite Formular + 1 Seite Anleitung).
    Positionen werden an den gedruckten Beschriftungen ausgerichtet (search_for), damit auch
    eine Folgeversion (anderes Jahr) passt; Fallback sind die gemessenen Koordinaten.
    Nicht erfasste Angaben (Führerschein, Arbeitsnummer, Fähigkeiten, Unterschrift) bleiben leer."""
    import fitz

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    p = doc[0]
    BLUE = (0, 0, 0.8)

    def anchor(label: str, fallback: tuple) -> "fitz.Rect":
        try:
            hits = p.search_for(label)
        except Exception:
            hits = []
        return hits[0] if hits else fitz.Rect(*fallback)

    def T(x, y, text, size=11):
        if text:
            p.insert_text((x, y), str(text), fontsize=size, color=BLUE, fontname="Helvetica")

    def circle(r: "fitz.Rect"):
        p.draw_oval(fitz.Rect(r.x0 - 3, r.y0 - 1, r.x1 + 3, r.y1 + 1), color=BLUE, width=1.2)

    def after(label, fallback, text, dx=4, size=11):
        r = anchor(label, fallback)
        T(r.x1 + dx, r.y1 - 5.5, text, size)  # knapp über der Punktlinie

    after("Name:", (45.4, 123.2, 78.7, 136.5), context.get("NACHNAME", ""))
    after("Vorname:", (45.4, 150.8, 92.0, 164.1), context.get("VORNAME", ""))
    after("Hausnummer:", (95.0, 178.4, 162.0, 191.7), context.get("STRASSE", ""))
    plz_ort = " ".join(x for x in [context.get("PLZ", ""), context.get("ORT", "")] if x)
    land = context.get("LAND", "")
    if land and land.lower() not in plz_ort.lower():
        plz_ort = f"{plz_ort}, {land}" if plz_ort else land
    after("Ort:", (92.7, 206.0, 113.0, 219.3), plz_ort)

    # Telefon: Das Formular hat die slowakische Vorwahl „00421-“ + 2 Kästchen vorgedruckt.
    # Unsere Bewerber kommen aus anderen Ländern -> Vordruck weiß überdecken, volle Nummer eintragen.
    phone = context.get("TELEFON", "")
    if phone:
        tel = anchor("Telefon:", (45.4, 233.6, 86.0, 246.9))
        p.draw_rect(fitz.Rect(tel.x1 + 1, tel.y0 - 7, tel.x1 + 160, tel.y1 + 3), color=None, fill=(1, 1, 1))
        T(tel.x1 + 4, tel.y1 - 3, phone)

    after("Geburtsdatum:", (45.4, 261.2, 118.0, 274.5), context.get("GEBURTSDATUM", ""))
    after("Geburtsort", (293.2, 261.2, 350.0, 274.5), context.get("GEBURTSORT", ""), size=10)

    # Sprache (Vorgabe IJP): Englisch „ja“ ab B1, Deutsch „ja“ ab A2, darunter „nein“;
    # nicht angegeben -> leer lassen.
    _ORDER = ["none", "a1", "a2", "b1", "b2", "c1", "c2", "native"]

    def lang_yes(level: str, minimum: str) -> Optional[bool]:
        level = (level or "").lower()
        if level == "not_required":
            level = "none"
        if level not in _ORDER:
            return None
        return _ORDER.index(level) >= _ORDER.index(minimum)

    yn = p.search_for("ja/nein")  # [Englisch, Deutsch, 2 Monate]
    def mark_yn(r: "fitz.Rect", yes: Optional[bool]):
        if yes is None:
            return
        w = r.width
        if yes:
            circle(fitz.Rect(r.x0, r.y0, r.x0 + w * 0.30, r.y1))
        else:
            circle(fitz.Rect(r.x0 + w * 0.42, r.y0, r.x1, r.y1))

    if len(yn) >= 3:
        mark_yn(yn[0], lang_yes(context.get("SPRACHE_EN", ""), "b1"))
        mark_yn(yn[1], lang_yes(context.get("SPRACHE_DE", ""), "a2"))
        mark_yn(yn[2], True)  # „2 Monate in Deutschland arbeiten“: immer ja (Vorgabe IJP)

    after("Unterlagen von", (107.0, 426.8, 181.3, 440.1), "IJP International Job Placement", dx=8, size=10)

    # „Student ab 21 Jahre“ einkreisen (Teil eines langen Wortes -> Breite aus Zeichenanteil)
    st = p.search_for("Student ab 21 Jahre")
    if st:
        circle(fitz.Rect(st[0].x0, st[0].y0, st[-1].x1, st[-1].y1))
    else:
        circle(fitz.Rect(278.0, 454.4, 371.0, 467.7))

    # Bewerbungsfoto ins FOTO-Feld (falls hochgeladen und lesbar)
    if photo_bytes:
        box = None
        for d in p.get_drawings():
            r = d.get("rect")
            if r and 80 < r.width < 160 and 90 < r.height < 180 and r.y0 < 250:
                box = r
                break
        box = box or fitz.Rect(448.2, 73.2, 562.1, 198.4)
        try:
            p.draw_rect(fitz.Rect(box.x0 + 1, box.y0 + 1, box.x1 - 1, box.y1 - 1), color=None, fill=(1, 1, 1))
            p.insert_image(fitz.Rect(box.x0 + 2, box.y0 + 2, box.x1 - 2, box.y1 - 2), stream=photo_bytes, keep_proportion=True)
        except Exception as exc:
            logger.warning(f"Stangl-Formular: Foto konnte nicht eingesetzt werden: {exc}")

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf.read()


def _fill_pdf_template(pdf_bytes: bytes, context: dict, photo_bytes: Optional[bytes] = None) -> bytes:
    """Wählt den passenden PDF-Füller anhand des Formularinhalts. Mehrere Vorlagen je
    Betrieb sind möglich; jede PDF wird an ihrem Text erkannt."""
    import fitz
    try:
        d = fitz.open(stream=pdf_bytes, filetype="pdf")
        first_text = d[0].get_text() if len(d) else ""
        pages = len(d)
    except Exception:
        raise HTTPException(status_code=400, detail="PDF-Vorlage konnte nicht gelesen werden")
    if "Bewerbung für Saisonarbeit" in first_text or "Bewerbung fur Saisonarbeit" in first_text:
        return _fill_pdf_stangl_saisonarbeit(pdf_bytes, context, photo_bytes)
    if pages >= 6:
        return _fill_pdf_fragebogen_englisch(pdf_bytes, context)
    raise HTTPException(
        status_code=400,
        detail="Für diese PDF-Vorlage gibt es noch keine automatische Ausfüllung. "
               "Bitte als .docx hochladen oder IJP-Technik Bescheid geben.",
    )


def _applicant_photo_bytes(applicant: Applicant, db: Session) -> Optional[bytes]:
    """Neuestes Bewerbungsfoto (JPG/PNG) des Bewerbers – für Formulare mit Fotofeld."""
    import asyncio
    from app.models.document import Document, DocumentType
    from app.services.storage_service import storage_service
    doc = (db.query(Document)
           .filter(Document.applicant_id == applicant.id, Document.document_type == DocumentType.PHOTO)
           .order_by(Document.uploaded_at.desc()).first())
    if not doc or not (doc.mime_type or "").lower().startswith("image/") or "heic" in (doc.mime_type or "").lower():
        return None
    try:
        ok, content, _ = asyncio.run(storage_service.download_file(doc.file_path))
        return content if ok else None
    except Exception as exc:
        logger.warning(f"Bewerbungsfoto {doc.id} nicht ladbar: {exc}")
        return None


def _is_pdf(filename: str) -> bool:
    return filename.lower().endswith(".pdf")


# ── IJP-Tab: Alle Firmendokumente auflisten + ausfüllen ───────────────────────

@router.get("/employer-docs", response_model=List[CompanyDocumentResponse])
def list_all_employer_docs(
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_admin),
):
    """Alle befüllbaren Dokumentenservice-Vorlagen für den IJP-Dokumente-Tab (ohne reine Anhänge).
    Inkl. Firmenname, damit das Formular-Dropdown selbsterklärend ist."""
    docs = (
        db.query(CompanyDocument)
        .filter(CompanyDocument.kind == "template")
        .order_by(CompanyDocument.company_id, CompanyDocument.name)
        .all()
    )
    return [
        CompanyDocumentResponse(
            id=d.id,
            company_id=d.company_id,
            company_name=d.company.name if d.company else None,
            name=d.name,
            original_filename=d.original_filename,
            kind=d.kind,
            created_at=d.created_at,
        )
        for d in docs
    ]


@router.post("/employer-docs/{doc_id}/fill")
def fill_employer_doc(
    doc_id: int,
    applicant_id: int,
    sign_date: Optional[str] = None,
    sign_place: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_admin),
):
    doc = db.query(CompanyDocument).filter(CompanyDocument.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Dokument nicht gefunden")

    applicant = db.query(Applicant).filter(Applicant.id == applicant_id).first()
    if not applicant:
        raise HTTPException(status_code=404, detail="Bewerber nicht gefunden")

    context = _applicant_context(applicant, db)
    # Unterschreibdatum: wird vom Admin eingegeben und an der Unterschrift platziert.
    # In der Word-Vorlage per Platzhalter {{ UNTERSCHRIFT_DATUM }} bzw. {{ DATUM }}.
    # Eingabe "YYYY-MM-DD" (Date-Input) -> "DD.MM.YYYY"; Freitext wird 1:1 uebernommen.
    sign_date_fmt = ""
    if sign_date:
        try:
            sign_date_fmt = datetime.fromisoformat(sign_date).strftime("%d.%m.%Y")
        except ValueError:
            sign_date_fmt = sign_date.strip()
    context["UNTERSCHRIFT_DATUM"] = sign_date_fmt
    context["DATUM"] = sign_date_fmt
    # Unterschrift-Ort: Eingabe des Admins, sonst Herkunftsort des Bewerbers (Wohnort, sonst Land).
    sign_place_val = (sign_place or "").strip() or (applicant.city or "").strip() or (applicant.country or "").strip()
    context["UNTERSCHRIFT_ORT"] = sign_place_val
    safe_name = f"{applicant.first_name}_{applicant.last_name}".replace(" ", "_")

    if _is_pdf(doc.original_filename):
        filled_bytes = _fill_pdf_template(doc.file_content, context, _applicant_photo_bytes(applicant, db))
        filename = f"{doc.name}_{safe_name}.pdf"
        media_type = "application/pdf"
    else:
        filled_bytes = _smart_fill_docx_bytes(doc.file_content, context)
        filename = f"{doc.name}_{safe_name}.docx"
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    return StreamingResponse(
        io.BytesIO(filled_bytes),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
