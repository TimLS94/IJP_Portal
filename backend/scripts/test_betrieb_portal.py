"""Test für Betrieb-Portal: Unterlagen-Upload durch den Betrieb + manuelles
Status-Update per E-Mail.

Ausführen (aus backend/):
    SECRET_KEY=test-secret-key-min-32-chars-xxxxxxxx DEBUG=true ./venv/bin/python scripts/test_betrieb_portal.py

Prüft: Upload-Typ-Whitelist, PDF-Pflicht, Betrieb-Scoping, Upload-Freigabe-Flag,
Replace-Semantik, Flags (shared_with_betrieb / uploaded_by_betrieb) und das
gesammelte Status-Update (Status + seit letztem Versand neue Unterlagen).
"""
import asyncio
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime, timedelta  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402
from starlette.datastructures import UploadFile  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from app.core.database import Base  # noqa: E402
# Modelle importieren, damit create_all alle Tabellen kennt
from app.models import user, applicant, document, job_request, ijp, betrieb_access, application  # noqa: E402,F401
from app.models.user import User, UserRole  # noqa: E402
from app.models.applicant import Applicant  # noqa: E402
from app.models.document import Document, DocumentType  # noqa: E402
from app.models.job_request import JobRequest, JobRequestStatus  # noqa: E402
from app.models.ijp import IJPBetrieb  # noqa: E402
from app.models.betrieb_access import BetriebAccessLink  # noqa: E402

import app.services.storage_service as storage_mod  # noqa: E402
import app.core.rate_limiter as rl  # noqa: E402
import app.api.betrieb_portal as bp  # noqa: E402
import app.api.ijp as ijp_api  # noqa: E402
from app.services.email_service import email_service  # noqa: E402

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Base.metadata.create_all(engine)
S = sessionmaker(bind=engine)
db = S()

ok = 0


def check(cond, msg):
    global ok
    assert cond, "FEHLER: " + msg
    ok += 1
    print("  ok:", msg)


# ── Storage & Rate-Limit mocken ──────────────────────────────────────────────
async def _fake_upload(file_content, applicant_id, filename, content_type=None):
    return True, f"local/{applicant_id}/{filename}", None


async def _fake_delete(file_path_or_key):
    return True, ""


async def _noop_rate(*a, **k):
    return None


storage_mod.storage_service.upload_file = _fake_upload
storage_mod.storage_service.delete_file = _fake_delete
rl.check_rate_limit = _noop_rate
rl.get_client_ip = lambda req: "127.0.0.1"


class FakeRequest:
    client = type("C", (), {"host": "127.0.0.1"})()
    headers = {}


def make_upload(name, content=b"%PDF-1.4 fake pdf bytes"):
    return UploadFile(filename=name, file=io.BytesIO(content))


# ── Testdaten ────────────────────────────────────────────────────────────────
_seq = [0]


def add_user():
    _seq[0] += 1
    u = User(email=f"u{_seq[0]}@ex.com", password_hash="x", role=UserRole.APPLICANT, is_active=True)
    db.add(u)
    db.flush()
    return u


def add_applicant(first, last):
    u = add_user()
    a = Applicant(user_id=u.id, first_name=first, last_name=last)
    db.add(a)
    db.flush()
    return a


betrieb = IJPBetrieb(name="agero group")
db.add(betrieb)
db.flush()

other_betrieb = IJPBetrieb(name="Anderer Betrieb")
db.add(other_betrieb)
db.flush()

link = BetriebAccessLink(
    betrieb_id=betrieb.id, token="tok123", password_hash="x",
    is_active=True, can_upload_documents=True, notify_email="firma@ex.com",
)
db.add(link)

a1 = add_applicant("Alisher", "Aitmatov")
a2 = add_applicant("Tim", "Schäfer")
a_other = add_applicant("Fremder", "Student")

req1 = JobRequest(applicant_id=a1.id, status=JobRequestStatus.WORK_PERMIT_REQUESTED, assigned_betrieb_id=betrieb.id)
req2 = JobRequest(applicant_id=a2.id, status=JobRequestStatus.ZAV_COMPLETED, assigned_betrieb_id=betrieb.id)
req_other = JobRequest(applicant_id=a_other.id, status=JobRequestStatus.PENDING, assigned_betrieb_id=other_betrieb.id)
db.add_all([req1, req2, req_other])
db.commit()


async def main():
    print("[1] Upload: erlaubter Typ, PDF, zugeteilter Student")
    res = await bp.portal_upload_document(
        request_id=req1.id, request=FakeRequest(),
        document_type="employment_contract", file=make_upload("Arbeitsvertrag.pdf"),
        betrieb_id=betrieb.id, db=db,
    )
    check(res["ok"] is True, "Upload erfolgreich")
    doc = db.query(Document).filter(Document.applicant_id == a1.id).first()
    check(doc is not None, "Dokument angelegt")
    check(doc.document_type == DocumentType.EMPLOYMENT_CONTRACT, "Typ = Arbeitsvertrag")
    check(doc.shared_with_betrieb is True, "shared_with_betrieb gesetzt")
    check(doc.uploaded_by_betrieb is True, "uploaded_by_betrieb gesetzt")
    check(doc.shared_with_partner is False, "NICHT an Partner geteilt")

    print("[2] Replace-Semantik: zweiter Arbeitsvertrag ersetzt den ersten")
    old_id = doc.id
    await bp.portal_upload_document(
        request_id=req1.id, request=FakeRequest(),
        document_type="employment_contract", file=make_upload("Arbeitsvertrag_v2.pdf"),
        betrieb_id=betrieb.id, db=db,
    )
    contracts = db.query(Document).filter(
        Document.applicant_id == a1.id,
        Document.document_type == DocumentType.EMPLOYMENT_CONTRACT,
    ).all()
    check(len(contracts) == 1, "nur EIN Arbeitsvertrag nach Re-Upload")
    check(contracts[0].id != old_id, "alte Version entfernt, neue aktiv")

    print("[3] Zweiter Typ (Wohnungsbestätigung) wird zusätzlich gespeichert")
    await bp.portal_upload_document(
        request_id=req1.id, request=FakeRequest(),
        document_type="housing_confirmation", file=make_upload("Wohnung.pdf"),
        betrieb_id=betrieb.id, db=db,
    )
    all_docs = db.query(Document).filter(Document.applicant_id == a1.id).all()
    check(len(all_docs) == 2, "Arbeitsvertrag + Wohnungsbestätigung")

    print("[4] Ungültiger Typ -> 400")
    try:
        await bp.portal_upload_document(
            request_id=req1.id, request=FakeRequest(), document_type="passport",
            file=make_upload("x.pdf"), betrieb_id=betrieb.id, db=db,
        )
        check(False, "sollte 400 werfen")
    except HTTPException as e:
        check(e.status_code == 400, "unerlaubter Typ abgelehnt (400)")

    print("[5] Nicht-PDF -> 400")
    try:
        await bp.portal_upload_document(
            request_id=req1.id, request=FakeRequest(), document_type="employment_contract",
            file=make_upload("vertrag.docx"), betrieb_id=betrieb.id, db=db,
        )
        check(False, "sollte 400 werfen")
    except HTTPException as e:
        check(e.status_code == 400, "Nicht-PDF abgelehnt (400)")

    print("[6] Fremder Student (anderem Betrieb zugeteilt) -> 404")
    try:
        await bp.portal_upload_document(
            request_id=req_other.id, request=FakeRequest(), document_type="employment_contract",
            file=make_upload("x.pdf"), betrieb_id=betrieb.id, db=db,
        )
        check(False, "sollte 404 werfen")
    except HTTPException as e:
        check(e.status_code == 404, "fremder Student abgelehnt (404)")

    print("[7] Upload-Freigabe aus -> 403")
    link.can_upload_documents = False
    db.commit()
    try:
        await bp.portal_upload_document(
            request_id=req1.id, request=FakeRequest(), document_type="employment_contract",
            file=make_upload("x.pdf"), betrieb_id=betrieb.id, db=db,
        )
        check(False, "sollte 403 werfen")
    except HTTPException as e:
        check(e.status_code == 403, "Upload gesperrt -> 403")
    link.can_upload_documents = True
    db.commit()

    print("[8] /me liefert can_upload_documents + upload_types + Doc-Flag")
    me = bp.portal_me(betrieb_id=betrieb.id, db=db)
    check(me["can_upload_documents"] is True, "/me: can_upload_documents True")
    check(len(me["upload_types"]) == 3, "/me: drei Upload-Typen (inkl. kombiniert)")
    check(any(ut["value"] == "contract_and_housing" for ut in me["upload_types"]), "/me: kombinierter Typ vorhanden")
    s1 = next(s for s in me["students"] if s["name"].startswith("Alisher"))
    check(any(d.get("uploaded_by_betrieb") for d in s1["documents"]), "/me: Doc-Flag uploaded_by_betrieb sichtbar")

    print("[9] Status-Update-Mail: Inhalt + Zeitstempel")
    captured = {}

    def _capture(to_email, betrieb_name, students, since=None):
        captured.update(to=to_email, name=betrieb_name, students=students, since=since)
        return True

    orig = email_service.send_betrieb_status_update
    email_service.send_betrieb_status_update = _capture
    try:
        out = ijp_api.send_betrieb_status_update(betrieb_id=betrieb.id, db=db)
    finally:
        email_service.send_betrieb_status_update = orig
    check(out["ok"] is True, "Status-Update gesendet")
    check(out["sent_to"] == "firma@ex.com", "an hinterlegte E-Mail")
    check(out["student_count"] == 2, "2 zugeteilte Studenten (Fremder nicht dabei)")
    # a1 hat 2 neue Docs, a2 keine -> beim ERSTEN Versand (since=None) zählen alle
    check(out["new_documents"] == 2, "2 neue Unterlagen beim ersten Versand")
    names = {s["name"]: s for s in captured["students"]}
    check("Arbeitsvertrag" in names["Alisher Aitmatov"]["new_docs"], "Alisher: Arbeitsvertrag als neu")
    check(names["Alisher Aitmatov"]["status_label"] == "Arbeitsgenehmigung beantragt", "Status-Label korrekt")
    check(names["Tim Schäfer"]["new_docs"] == [], "Tim: keine neuen Docs")
    link_after = db.query(BetriebAccessLink).filter(BetriebAccessLink.betrieb_id == betrieb.id).first()
    check(link_after.last_status_email_at is not None, "last_status_email_at gesetzt")

    print("[10] Zweiter Versand ohne neue Uploads -> 0 neue Unterlagen")
    # Zeitstempel in die Zukunft der bestehenden Uploads -> nichts Neues
    link_after.last_status_email_at = datetime.utcnow() + timedelta(seconds=1)
    db.commit()
    captured.clear()
    email_service.send_betrieb_status_update = _capture
    try:
        out2 = ijp_api.send_betrieb_status_update(betrieb_id=betrieb.id, db=db)
    finally:
        email_service.send_betrieb_status_update = orig
    check(out2["new_documents"] == 0, "keine neuen Unterlagen seit letztem Versand")

    print("[11] Kein notify_email -> 400")
    link2 = BetriebAccessLink(betrieb_id=other_betrieb.id, token="tok999", password_hash="x", is_active=True)
    db.add(link2)
    db.commit()
    try:
        ijp_api.send_betrieb_status_update(betrieb_id=other_betrieb.id, db=db)
        check(False, "sollte 400 werfen")
    except HTTPException as e:
        check(e.status_code == 400, "ohne E-Mail -> 400")

    print("[12] Betrieb löscht eigene Unterlage; IJP-Doc bleibt geschützt")
    ijp_doc = Document(
        applicant_id=a1.id, document_type=DocumentType.PASSPORT,
        file_name="p.pdf", original_name="PASS.pdf", file_path="local/p.pdf",
        file_size=10, mime_type="application/pdf",
        shared_with_betrieb=True, uploaded_by_betrieb=False,
    )
    db.add(ijp_doc)
    db.commit()
    contract = db.query(Document).filter(
        Document.applicant_id == a1.id,
        Document.document_type == DocumentType.EMPLOYMENT_CONTRACT,
    ).first()
    await bp.portal_delete_document(
        request_id=req1.id, document_id=contract.id, request=FakeRequest(),
        betrieb_id=betrieb.id, db=db,
    )
    check(db.query(Document).filter(Document.id == contract.id).first() is None, "eigene Unterlage gelöscht")
    try:
        await bp.portal_delete_document(
            request_id=req1.id, document_id=ijp_doc.id, request=FakeRequest(),
            betrieb_id=betrieb.id, db=db,
        )
        check(False, "sollte 404 werfen")
    except HTTPException as e:
        check(e.status_code == 404, "IJP-Dokument nicht löschbar (404)")
    check(db.query(Document).filter(Document.id == ijp_doc.id).first() is not None, "IJP-Dokument bleibt bestehen")

    print("[13] Löschen bei gesperrtem Upload -> 403")
    housing = db.query(Document).filter(
        Document.applicant_id == a1.id,
        Document.document_type == DocumentType.HOUSING_CONFIRMATION,
    ).first()
    link.can_upload_documents = False
    db.commit()
    try:
        await bp.portal_delete_document(
            request_id=req1.id, document_id=housing.id, request=FakeRequest(),
            betrieb_id=betrieb.id, db=db,
        )
        check(False, "sollte 403 werfen")
    except HTTPException as e:
        check(e.status_code == 403, "Löschen gesperrt -> 403")
    link.can_upload_documents = True
    db.commit()

    print(f"\nALLE {ok} CHECKS BESTANDEN ✅")


asyncio.run(main())
