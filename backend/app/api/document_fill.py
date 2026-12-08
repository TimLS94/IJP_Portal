"""
Dokumentenservice – befüllbare Word-Vorlagen (Verträge).

Admin wählt eine Vorlage (Sprache), wählt eine bestehende Person ODER gibt die
Daten manuell ein, trägt Beträge/Raten ein und erhält den fertigen Vertrag als
Word-Datei (.docx). Die Vorlagen liegen fest im Repo (app/document_templates/)
und enthalten {{Platzhalter}}, die via docxtpl gefüllt werden.
"""
import io
import os
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User, UserRole
from app.models.applicant import Applicant
from app.api.ijp import _smart_fill_docx_bytes, _resolve_nationality

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/document-service", tags=["document-service"])

TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), "..", "document_templates")

# Feste Vorlagen (Sprache wählbar). Betrag/Raten sind reine Zahlen – Währung
# (€ / евро) steht fest in der jeweiligen Vorlage.
DOC_TEMPLATES = {
    "vermittlung_de": {
        "label": "Vermittlungsvertrag Saisonkraft (Deutsch)",
        "lang": "de",
        "file": "vermittlung_de.docx",
    },
    "vermittlung_de_ru": {
        "label": "Vermittlungsvertrag Saisonkraft (Deutsch/Russisch)",
        "lang": "de_ru",
        "file": "vermittlung_de_ru.docx",
    },
}


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin-Rechte erforderlich")
    return current_user


class PersonData(BaseModel):
    vorname: str = ""
    nachname: str = ""
    geburtsdatum: str = ""
    nationalitaet: str = ""
    strasse: str = ""
    hausnummer: str = ""
    plz: str = ""
    ort: str = ""
    email: str = ""
    telefon: str = ""


class GenerateRequest(BaseModel):
    person: PersonData
    betrag: str = "600,00"
    rate1: str = "200,00"
    rate_folge: str = "100,00"
    rate_anzahl: str = "4"


@router.get("/templates")
def list_templates(current_user: User = Depends(require_admin)):
    return {
        "templates": [
            {"id": tid, "label": t["label"], "lang": t["lang"]}
            for tid, t in DOC_TEMPLATES.items()
        ]
    }


@router.get("/applicants")
def search_applicants(
    q: str = Query("", description="Name/E-Mail-Suche"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Bewerber zum Vorbefüllen suchen. Liefert die für den Vertrag nötigen Felder."""
    query = db.query(Applicant)
    term = (q or "").strip()
    if term:
        like = f"%{term}%"
        query = query.filter(
            (Applicant.first_name.ilike(like)) | (Applicant.last_name.ilike(like))
        )
    rows = query.order_by(Applicant.created_at.desc()).limit(20).all()
    out = []
    for a in rows:
        user = db.query(User).filter(User.id == a.user_id).first()
        out.append({
            "applicant_id": a.id,
            "label": f"{a.first_name or ''} {a.last_name or ''}".strip() or f"Bewerber #{a.id}",
            "person": {
                "vorname": a.first_name or "",
                "nachname": a.last_name or "",
                "geburtsdatum": a.date_of_birth.strftime("%d.%m.%Y") if a.date_of_birth else "",
                "nationalitaet": _resolve_nationality(a.nationality or ""),
                "strasse": a.street or "",
                "hausnummer": a.house_number or "",
                "plz": a.postal_code or "",
                "ort": a.city or "",
                "email": user.email if user else "",
                "telefon": a.phone or "",
            },
        })
    return {"applicants": out}


def _build_context(data: GenerateRequest) -> dict:
    p = data.person
    name = f"{p.vorname or ''} {p.nachname or ''}".strip()
    strasse = f"{p.strasse or ''} {p.hausnummer or ''}".strip()
    ort_zeile = f"{p.plz or ''} {p.ort or ''}".strip()
    anschrift = ", ".join([x for x in [strasse, ort_zeile] if x])
    return {
        "NAME": name,
        "VORNAME": p.vorname or "",
        "NACHNAME": p.nachname or "",
        "GEBURTSDATUM": p.geburtsdatum or "",
        # Falls doch ein numerischer Index übergeben wird, auflösen; sonst Text.
        "NATIONALITAET": _resolve_nationality(p.nationalitaet or "") if (p.nationalitaet or "").strip().lstrip("-").isdigit() else (p.nationalitaet or ""),
        "ANSCHRIFT": anschrift,
        "STRASSE": strasse,
        "PLZ": p.plz or "",
        "ORT": p.ort or "",
        "EMAIL": p.email or "",
        "TELEFON": p.telefon or "",
        "BETRAG": data.betrag or "",
        "RATE1": data.rate1 or "",
        "RATE_FOLGE": data.rate_folge or "",
        "RATE_ANZAHL": data.rate_anzahl or "",
    }


@router.post("/templates/{template_id}/generate")
def generate_document(
    template_id: str,
    data: GenerateRequest,
    current_user: User = Depends(require_admin),
):
    tmpl = DOC_TEMPLATES.get(template_id)
    if not tmpl:
        raise HTTPException(status_code=404, detail="Vorlage nicht gefunden")

    path = os.path.join(TEMPLATE_DIR, tmpl["file"])
    if not os.path.exists(path):
        raise HTTPException(status_code=500, detail="Vorlagendatei fehlt")

    with open(path, "rb") as fh:
        template_bytes = fh.read()

    context = _build_context(data)
    try:
        filled = _smart_fill_docx_bytes(template_bytes, context)
    except Exception as exc:
        logger.error(f"Dokument konnte nicht erzeugt werden: {exc}")
        raise HTTPException(status_code=500, detail="Dokument konnte nicht erzeugt werden")

    name = context["NAME"].replace(" ", "_") or "Vertrag"
    filename = f"Vermittlungsvertrag_{name}_{tmpl['lang']}.docx"

    return StreamingResponse(
        io.BytesIO(filled),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
