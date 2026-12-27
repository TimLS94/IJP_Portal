"""Test für den Partner-Dokument-Import (ZIP). Ausführen (aus backend/):

    SECRET_KEY=... DEBUG=true ./venv/bin/python scripts/test_document_import.py <TestOrdner.zip>

Prüft ZIP-Parsing, Typ-Erkennung, Zuordnung über partner_ref (inkl. Partner-Scoping),
Nur-PDF-Filter, Dedup und das tatsächliche Speichern (commit, Storage gemockt).
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core.database import Base  # noqa: E402
from app.models import user, applicant, partner_link, document  # noqa: E402,F401
from app.models.user import User, UserRole  # noqa: E402
from app.models.applicant import Applicant  # noqa: E402
from app.models.document import Document, DocumentType  # noqa: E402
from app.services import document_import_service as dis  # noqa: E402
from app.services import document_service as dsvc  # noqa: E402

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


class FakeLink:
    partner_source = "Mongolei"


def add_student(ref, source="Mongolei", first="Vorname", last="Nachname"):
    u = User(email=f"{ref}@test.local", role=UserRole.APPLICANT, is_active=True)
    db.add(u); db.flush()
    a = Applicant(user_id=u.id, first_name=first, last_name=last,
                  invite_source=source, partner_ref=ref)
    db.add(a); db.commit(); db.refresh(a)
    return a


zip_path = sys.argv[1]
data = open(zip_path, "rb").read()

print("\n[1] parse_zip")
parsed = dis.parse_zip(data)
check(parsed["ok"], "ZIP gelesen")
check(len(parsed["entries"]) == 260, f"260 Dateien erkannt ({len(parsed['entries'])})")
check(all(e["ref_display"] for e in parsed["entries"]), "jede Datei hat eine Personen-ID")

print("\n[2] Typ-Erkennung (Stichproben)")
types = {}
for e in parsed["entries"]:
    dt, label = dis.detect_doc_type(e["label"])
    types.setdefault(label, 0)
    types[label] += 1
check(types.get("Reisepass", 0) >= 30, f"Reisepass erkannt ({types.get('Reisepass')})")
check(types.get("Passfoto", 0) >= 25, f"Passfoto erkannt ({types.get('Passfoto')})")
check(types.get("BA-Erklärung", 0) >= 35, f"BA-Erklärung erkannt ({types.get('BA-Erklärung')})")
check("Sonstiges: Führerschein" in types, "Führerschein als Sonstiges erkannt")

print("\n[3] classify + Partner-Scoping")
a1 = add_student("FJ27-001")
a2 = add_student("FJ27-002")
a40 = add_student("FJ27-040")
a13 = add_student("FJ27-013")
# Fremder Partner: gleicher ID-Stil, aber andere invite_source -> darf NICHT matchen
add_student("FJ27-005", source="AndererPartner")

cl = dis.classify(db, FakeLink(), parsed)
s = cl["summary"]
print("   summary:", s)
check(s["students_matched"] == 4, f"genau 4 Studenten gematcht ({s['students_matched']})")
check("FJ27-005" in cl["unmatched_refs"], "FJ27-005 (fremder Partner) NICHT gematcht -> unmatched")
check(s["unmatched"] > 0, "nicht zuordenbare Dateien vorhanden")
check(s["skipped_nonpdf"] > 0, "Nicht-PDF werden übersprungen")
check(s["new"] > 0, "neue PDF-Dateien gefunden")
# Alle Zeilen der 4 gematchten Studenten: new + duplicate + skipped_nonpdf == deren Dateien
matched_rows = [r for r in cl["rows"] if r["applicant_id"] in {a1.id, a2.id, a40.id, a13.id}]
check(all(r["status"] in ("new", "duplicate", "skipped_nonpdf") for r in matched_rows),
      "gematchte Dateien sind new/duplicate/skipped_nonpdf (nie unmatched)")
new_pdf = [r for r in cl["rows"] if r["status"] == "new"]
check(all(r["is_pdf"] for r in new_pdf), "nur PDF wird als 'new' eingestuft")

print("\n[4] commit (Storage gemockt)")
saved = []


async def fake_save_bytes(file_content, original_name, applicant_id, document_type, description, db):
    d = Document(applicant_id=applicant_id, document_type=document_type,
                 file_name="x.pdf", original_name=original_name, file_path="mock",
                 file_size=len(file_content), mime_type="application/pdf", description=description)
    db.add(d); db.commit(); db.refresh(d)
    saved.append(original_name)
    return d

dsvc.DocumentService.save_bytes = staticmethod(fake_save_bytes)

res = asyncio.run(dis.commit(db, FakeLink(), data))
print("   commit:", {k: v for k, v in res.items() if k != "created_rows"})
check(res["ok"], "commit ok")
check(res["created"] == s["new"], f"created == new ({res['created']} == {s['new']})")
check(res["failed"] == 0, "keine Fehler beim Speichern")

print("\n[5] Idempotenz: erneut classify -> jetzt Duplikate")
cl2 = dis.classify(db, FakeLink(), parsed)
print("   summary:", cl2["summary"])
check(cl2["summary"]["new"] == 0, "nach commit keine 'new' mehr")
check(cl2["summary"]["duplicate"] == s["new"], "vormals neue Dateien sind jetzt Duplikate")

print(f"\nALLE {ok} CHECKS OK")
