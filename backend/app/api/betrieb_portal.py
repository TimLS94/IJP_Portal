"""
Öffentliches, passwortgeschütztes Betrieb-Portal.

Eine IJP-Firma öffnet /betrieb/<token>, gibt das Passwort ein und sieht read-only
die ihr zugeteilten Studenten (JobRequest.assigned_betrieb_id), deren öffentlichen
Status und die vom Admin freigegebenen Dokumente. Kein Nutzer-Account.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status, Request, UploadFile, File, Form
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import verify_password, create_betrieb_token, get_current_betrieb
from app.core.rate_limiter import rate_limit_login
from app.models.betrieb_access import BetriebAccessLink
from app.models.ijp import IJPBetrieb
from app.models.job_request import JobRequest, JOB_REQUEST_STATUS_LABELS
from app.models.document import Document, DocumentType
from app.services.storage_service import storage_service

# Dokumenttypen, die ein Betrieb über das Portal hochladen darf (nur diese!).
BETRIEB_UPLOAD_TYPES = {
    DocumentType.EMPLOYMENT_CONTRACT: "Arbeitsvertrag",
    DocumentType.HOUSING_CONFIRMATION: "Wohnungsbestätigung",
    DocumentType.CONTRACT_AND_HOUSING: "Arbeitsvertrag + Wohnbestätigung",
}

router = APIRouter(prefix="/betrieb-portal", tags=["betrieb-portal"])


class BetriebLoginRequest(BaseModel):
    password: str


@router.get("/{token}/info")
def portal_info(token: str, db: Session = Depends(get_db)):
    """Öffentlich: Existiert/aktiv? Liefert den Firmennamen für die Login-Seite."""
    link = db.query(BetriebAccessLink).filter(BetriebAccessLink.token == token).first()
    if not link or not link.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zugang nicht gefunden")
    betrieb = db.query(IJPBetrieb).filter(IJPBetrieb.id == link.betrieb_id).first()
    return {"betrieb_name": betrieb.name if betrieb else None}


@router.post("/{token}/login")
async def portal_login(
    token: str,
    data: BetriebLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Passwort prüfen -> kurzlebigen, gescopeten Betrieb-Token ausstellen."""
    # Brute-Force-Schutz (per IP + Token)
    await rate_limit_login(request, email=f"betrieb:{token[:16]}")

    link = db.query(BetriebAccessLink).filter(BetriebAccessLink.token == token).first()
    if not link or not link.is_active or not verify_password(data.password, link.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Falsches Passwort oder Zugang gesperrt",
        )

    link.last_accessed_at = datetime.utcnow()
    db.commit()
    return {
        "access_token": create_betrieb_token(link.betrieb_id),
        "token_type": "bearer",
    }


def _iso(d) -> "str | None":
    return d.isoformat() if d else None


def _format_address(a) -> "str | None":
    """Wohn-/Heimatadresse des Studenten als einzeilige Angabe (für Arbeitsvertrag,
    Wohnungsbestätigung, ZAV). Leere Teile werden weggelassen."""
    parts = [
        " ".join(p for p in [a.street, a.house_number] if p),
        " ".join(p for p in [a.postal_code, a.city] if p),
        a.country,
    ]
    joined = ", ".join(p for p in parts if p)
    return joined or None


def _student_entry(req: JobRequest, db: Session) -> dict:
    a = req.applicant
    status_val = req.public_status or req.status
    docs = (
        db.query(Document)
        .filter(Document.applicant_id == a.id, Document.shared_with_betrieb == True)
        .all()
    )
    return {
        "request_id": req.id,
        "name": f"{a.first_name} {a.last_name}".strip(),
        "nationality": a.nationality,
        "address": _format_address(a),
        "has_drivers_license": getattr(a, "has_drivers_license", None),
        "drivers_license_classes": getattr(a, "drivers_license_classes", None) or None,
        # Admin-Flag: war dieser Kandidat bereits bei dieser Firma tätig?
        "worked_here_before": bool(getattr(req, "worked_at_employer_before", False)),
        "status": status_val.value if status_val else None,
        "status_label": JOB_REQUEST_STATUS_LABELS.get(
            status_val, status_val.value if status_val else ""
        ),
        "position_type": req.position_type.value if req.position_type else None,
        "preferred_location": req.preferred_location,
        "travel_date": _iso(req.travel_date),
        # Für Studentenferienjobs geschäftskritisch: wann kann der Student arbeiten?
        "semester_break_start": _iso(a.semester_break_start),
        "semester_break_end": _iso(a.semester_break_end),
        "available_from": _iso(a.available_from),
        "available_until": _iso(a.available_until),
        # Matching-relevante Angaben (keine Kontaktdaten – Vermittlung läuft über IJP)
        "date_of_birth": _iso(a.date_of_birth),
        "field_of_study": a.field_of_study,
        "current_semester": a.current_semester,
        "studying_since": _iso(a.studying_since),
        "profession": a.profession,
        "work_experience_years": a.work_experience_years,
        "german_level": a.german_level.value if a.german_level and a.german_level.value != "none" else None,
        "english_level": a.english_level.value if a.english_level and a.english_level.value != "none" else None,
        "documents": [
            {
                "id": d.id,
                "type": d.document_type.value if d.document_type else None,
                "name": d.original_name,
                "size": d.file_size,
                "uploaded_by_betrieb": bool(d.uploaded_by_betrieb),
            }
            for d in docs
        ],
    }


@router.get("/me")
def portal_me(
    betrieb_id: int = Depends(get_current_betrieb),
    db: Session = Depends(get_db),
):
    """Übersicht: zugeteilte Studenten + Status + freigegebene Dokumente.
    Zusätzlich: ob der Betrieb Unterlagen hochladen darf."""
    betrieb = db.query(IJPBetrieb).filter(IJPBetrieb.id == betrieb_id).first()
    link = db.query(BetriebAccessLink).filter(BetriebAccessLink.betrieb_id == betrieb_id).first()
    reqs = (
        db.query(JobRequest)
        .filter(JobRequest.assigned_betrieb_id == betrieb_id)
        .order_by(JobRequest.created_at.desc())
        .all()
    )
    return {
        "betrieb_name": betrieb.name if betrieb else None,
        "can_upload_documents": bool(link.can_upload_documents) if link else False,
        "upload_types": [
            {"value": dt.value, "label": label}
            for dt, label in BETRIEB_UPLOAD_TYPES.items()
        ],
        "students": [_student_entry(r, db) for r in reqs if r.applicant is not None],
    }


@router.get("/documents/{document_id}")
async def portal_download(
    document_id: int,
    request: Request,
    betrieb_id: int = Depends(get_current_betrieb),
    db: Session = Depends(get_db),
):
    """Sicherer Dokument-Download: nur freigegebene Dokumente von Studenten,
    die genau diesem Betrieb zugeteilt sind."""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc or not doc.shared_with_betrieb:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dokument nicht gefunden")

    assigned = (
        db.query(JobRequest)
        .filter(
            JobRequest.applicant_id == doc.applicant_id,
            JobRequest.assigned_betrieb_id == betrieb_id,
        )
        .first()
    )
    if not assigned:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dokument nicht gefunden")

    ok, content, _err = await storage_service.download_file(doc.file_path)
    if not ok or content is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Datei nicht verfügbar")
    from app.services import download_monitor
    download_monitor.record(f"betrieb:{betrieb_id}", f"Betrieb-Portal #{betrieb_id}", "betrieb",
                            applicant_id=doc.applicant_id, document_id=doc.id, request=request)

    safe_name = (doc.original_name or "dokument").replace('"', "").replace("\n", " ")
    return Response(
        content=content,
        media_type=doc.mime_type or "application/octet-stream",
        headers={"Content-Disposition": f'inline; filename="{safe_name}"'},
    )


@router.get("/students/{request_id}/documents.zip")
async def portal_download_all(
    request_id: int,
    request: Request,
    betrieb_id: int = Depends(get_current_betrieb),
    db: Session = Depends(get_db),
):
    """Alle freigegebenen Dokumente EINES zugeteilten Studenten als ZIP.
    Nur Studenten, die genau diesem Betrieb zugeteilt sind, und nur freigegebene Dokumente."""
    import io
    import zipfile

    req = (
        db.query(JobRequest)
        .filter(
            JobRequest.id == request_id,
            JobRequest.assigned_betrieb_id == betrieb_id,
        )
        .first()
    )
    if not req or req.applicant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student nicht gefunden")

    a = req.applicant
    docs = (
        db.query(Document)
        .filter(Document.applicant_id == a.id, Document.shared_with_betrieb == True)
        .all()
    )
    if not docs:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Keine freigegebenen Dokumente")

    zip_buffer = io.BytesIO()
    files_added = 0
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for d in docs:
            content = None
            try:
                ok, content, _err = await storage_service.download_file(d.file_path)
                if not ok:
                    content = None
            except Exception:
                content = None
            if content:
                dtype = d.document_type.value if d.document_type else "dok"
                archive_name = f"{d.id}_{dtype}_{d.original_name or 'dokument'}"
                zf.writestr(archive_name, content)
                files_added += 1

    if files_added == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Keine Dateien verfügbar")
    from app.services import download_monitor
    download_monitor.record(f"betrieb:{betrieb_id}", f"Betrieb-Portal #{betrieb_id}", "betrieb",
                            applicant_id=a.id, kind="zip", file_count=files_added, request=request)

    zip_buffer.seek(0)
    safe = (f"{a.first_name or ''}_{a.last_name or ''}".strip("_").replace(" ", "_").replace('"', "")) or "student"
    return Response(
        content=zip_buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe}_dokumente.zip"'},
    )


@router.post("/students/{request_id}/documents")
async def portal_upload_document(
    request_id: int,
    request: Request,
    document_type: str = Form(...),
    file: UploadFile = File(...),
    betrieb_id: int = Depends(get_current_betrieb),
    db: Session = Depends(get_db),
):
    """Betrieb lädt pro Student eine Unterlage hoch (nur Arbeitsvertrag oder
    Wohnungsbestätigung, nur PDF). Nur erlaubt, wenn der Admin den Upload für
    diesen Zugang freigegeben hat und der Student genau diesem Betrieb zugeteilt ist."""
    from app.core.rate_limiter import check_rate_limit, get_client_ip
    await check_rate_limit(f"ip:{get_client_ip(request)}", "betrieb_doc_upload",
                           max_requests=30, window_seconds=60)

    # Upload für diesen Zugang freigeschaltet?
    link = db.query(BetriebAccessLink).filter(BetriebAccessLink.betrieb_id == betrieb_id).first()
    if not link or not link.can_upload_documents:
        raise HTTPException(status_code=403,
                            detail="Das Hochladen von Unterlagen ist für diesen Zugang nicht freigegeben.")

    # Nur die beiden erlaubten Typen
    try:
        dt = DocumentType(document_type)
    except ValueError:
        dt = None
    if dt not in BETRIEB_UPLOAD_TYPES:
        raise HTTPException(status_code=400, detail="Ungültiger Dokumenttyp.")

    # Student muss genau diesem Betrieb zugeteilt sein
    req = (
        db.query(JobRequest)
        .filter(JobRequest.id == request_id, JobRequest.assigned_betrieb_id == betrieb_id)
        .first()
    )
    if not req or req.applicant is None:
        raise HTTPException(status_code=404, detail="Student nicht gefunden")
    applicant_id = req.applicant_id

    name = (file.filename or "").lower()
    if not name.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Bitte eine PDF-Datei hochladen.")
    content = await file.read()

    # Vorhandene, vom Betrieb hochgeladene Version desselben Typs merken (Replace-Semantik):
    # pro Student soll es nur EINEN Arbeitsvertrag / EINE Wohnungsbestätigung geben.
    old_versions = (
        db.query(Document)
        .filter(
            Document.applicant_id == applicant_id,
            Document.document_type == dt,
            Document.uploaded_by_betrieb == True,
        )
        .all()
    )

    from app.services.document_service import DocumentService
    doc = await DocumentService.save_bytes(
        file_content=content,
        original_name=file.filename or f"{dt.value}.pdf",
        applicant_id=applicant_id,
        document_type=dt,
        description=f"Vom Betrieb hochgeladen: {BETRIEB_UPLOAD_TYPES[dt]}",
        db=db,
    )
    # Für den Betrieb sichtbar machen, Herkunft markieren. Bewusst NICHT an Partner.
    doc.shared_with_betrieb = True
    doc.uploaded_by_betrieb = True
    db.commit()

    # Alte Version(en) erst nach erfolgreichem Speichern entfernen.
    for old in old_versions:
        try:
            await DocumentService.delete_file(old, db)
        except Exception:
            pass

    try:
        from app.services.alert_service import notify_text
        a = req.applicant
        bname = link and getattr(link, "betrieb", None) and link.betrieb.name
        notify_text(
            "betrieb_upload",
            f"🏢 Betrieb {bname or ('#' + str(betrieb_id))} hat „{BETRIEB_UPLOAD_TYPES[dt]}“ "
            f"für {a.first_name} {a.last_name} hochgeladen.",
        )
    except Exception:
        pass

    return {
        "ok": True,
        "document": {
            "id": doc.id,
            "type": dt.value,
            "name": doc.original_name,
            "size": doc.file_size,
            "uploaded_by_betrieb": True,
        },
    }


@router.delete("/students/{request_id}/documents/{document_id}")
async def portal_delete_document(
    request_id: int,
    document_id: int,
    request: Request,
    betrieb_id: int = Depends(get_current_betrieb),
    db: Session = Depends(get_db),
):
    """Betrieb löscht eine SELBST hochgeladene Unterlage wieder. Nur eigene
    Dokumente (uploaded_by_betrieb) von genau diesem Betrieb zugeteilten Studenten,
    und nur solange der Upload für den Zugang freigegeben ist. Vom IJP freigegebene
    Dokumente kann der Betrieb NICHT löschen."""
    from app.core.rate_limiter import check_rate_limit, get_client_ip
    await check_rate_limit(f"ip:{get_client_ip(request)}", "betrieb_doc_upload",
                           max_requests=30, window_seconds=60)

    link = db.query(BetriebAccessLink).filter(BetriebAccessLink.betrieb_id == betrieb_id).first()
    if not link or not link.can_upload_documents:
        raise HTTPException(status_code=403,
                            detail="Das Verwalten von Unterlagen ist für diesen Zugang nicht freigegeben.")

    req = (
        db.query(JobRequest)
        .filter(JobRequest.id == request_id, JobRequest.assigned_betrieb_id == betrieb_id)
        .first()
    )
    if not req or req.applicant is None:
        raise HTTPException(status_code=404, detail="Student nicht gefunden")

    doc = (
        db.query(Document)
        .filter(
            Document.id == document_id,
            Document.applicant_id == req.applicant_id,
            Document.uploaded_by_betrieb == True,
        )
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Dokument nicht gefunden")

    from app.services.document_service import DocumentService
    await DocumentService.delete_file(doc, db)
    return {"ok": True}
