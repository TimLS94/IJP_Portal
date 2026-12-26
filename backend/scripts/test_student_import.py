"""Test für den Partner-Excel-Import. Ausführen (aus backend/):

    ./venv/bin/python scripts/test_student_import.py [pfad/zur/ImportMongolei.xlsx]

Prüft Parsing der echten Vorlage, Klassifizierung (neu/Duplikat/Fehler),
Dedup gegen vorhandene Konten und das tatsächliche Anlegen (commit).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core.database import Base  # noqa: E402
from app.models import user, applicant, partner_link, password_reset  # noqa: E402,F401
from app.models.user import User, UserRole  # noqa: E402
from app.models.applicant import Applicant, Gender, LanguageLevel  # noqa: E402
from app.models.partner_link import PartnerLink  # noqa: E402
from app.services import student_import_service as sis  # noqa: E402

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


def build_sample_xlsx():
    """Kleine Test-Excel im Mongolei-Format (falls keine echte Datei da ist)."""
    import io, openpyxl
    wb = openpyxl.Workbook(); ws = wb.active
    ws.append(["ID", "Vorname *", "Nachname *", "E-Mail *", "Telefon *", "Geburtsdatum *",
               "Geschlecht *", "Deutsch *", "Englisch", "Weitere Sprachen", "Studienfach *",
               "Aktuelles Semester *", "Beginn Semesterferien *"])
    import datetime as dt
    ws.append(["A-1", "Khulan", "Enkhbayar", "KHULAN@Example.com", "+976 1", dt.datetime(2004, 3, 15),
               "Weiblich", "Keine", "B1", "Chinese (beginner); Japanese (N3)", "Architecture", 9,
               dt.datetime(2027, 5, 25)])
    ws.append(["A-2", "Temuulen", "Narangerel", "temuulen@example.com", "+976 2", "11/04/2006",
               "Männlich", "A1", "A2", "", "Accounting", 5, "06/15/2027"])
    ws.append(["A-3", "Fehlt", "", "", "", "", "", "", "", "", "", "", ""])  # Fehlerzeile
    ws.append(["A-4", "Doppelt", "InDatei", "temuulen@example.com", "", "", "", "", "", "", "", "", ""])  # Dublette in Datei
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()


print("=== 1) Parsen ===")
path = sys.argv[1] if len(sys.argv) > 1 else None
if path and os.path.exists(path):
    with open(path, "rb") as f:
        content = f.read()
    print("  echte Datei:", path)
else:
    content = build_sample_xlsx()
    print("  synthetische Test-Datei")

parsed = sis.parse_upload(content, "mongolei")
check(parsed["ok"], "Datei geparst")
check(len(parsed["rows"]) >= 2, f"mind. 2 Datenzeilen ({len(parsed['rows'])})")

# Feld-Mapping an der ersten Zeile prüfen
r0 = parsed["rows"][0]["data"]
check(r0.get("first_name") and r0.get("last_name"), "Vor-/Nachname gemappt")
check("@" in (r0.get("email") or ""), "E-Mail gemappt")

print("=== 2) Klassifizierung (alles neu) ===")
cl = sis.classify(db, parsed)
check(cl["summary"]["new"] >= 1, f"neue Zeilen: {cl['summary']['new']}")
print("  Zusammenfassung:", cl["summary"])

print("=== 3) Dedup gegen vorhandenes Konto ===")
# E-Mail der ersten gültigen Zeile vorab als Konto anlegen
first_email = next(r["raw_email"] for r in parsed["rows"] if r["raw_email"] and "@" in r["raw_email"])
u = User(email=first_email, password_hash=None, role=UserRole.APPLICANT, is_active=True)
db.add(u); db.commit()
cl2 = sis.classify(db, parsed)
check(cl2["summary"]["duplicate"] >= 1, f"Duplikate erkannt: {cl2['summary']['duplicate']}")
dup_row = next(r for r in cl2["rows"] if r["email"] == first_email)
check(dup_row["status"] == "duplicate", "vorab angelegte E-Mail -> status duplicate")

print("=== 4) Commit legt nur neue an ===")
link = PartnerLink(name="Mongolei-Partner", partner_source="mongolei_partner",
                   token="tok-mongolei", is_active=True, can_import_students=True,
                   import_template="mongolei")
db.add(link); db.commit()

before = db.query(Applicant).count()
res = sis.commit(db, link, parsed, send_email=False)
after = db.query(Applicant).count()
print("  Ergebnis:", {k: res[k] for k in ("created", "skipped_duplicate", "skipped_error", "failed")})
check(res["created"] == after - before, "created-Zähler stimmt mit DB überein")
check(res["created"] >= 1, "mind. 1 Student angelegt")
check(res["skipped_duplicate"] >= 1, "Duplikat übersprungen")

# Angelegte Studenten korrekt verknüpft?
new_apps = db.query(Applicant).all()
check(all(a.invite_source == "mongolei_partner" for a in new_apps), "invite_source gesetzt")
check(all(a.portal == "ijp" for a in new_apps), "portal=ijp gesetzt")
check(all("studentenferienjob" in (a.position_types or []) for a in new_apps), "position_types gesetzt")
check(all(a.privacy_accepted for a in new_apps), "privacy_accepted=True")

print("=== 5) Zweiter Commit -> alles Duplikat ===")
res2 = sis.commit(db, link, parsed, send_email=False)
check(res2["created"] == 0, "zweiter Lauf legt nichts neu an")
check(res2["skipped_duplicate"] >= res["created"], "alle bereits vorhanden")

print("=== 6) Fehlerzeilen ===")
# In der synthetischen Datei: Zeile ohne Name/E-Mail + Dublette in Datei
if not (path and os.path.exists(path)):
    check(cl["summary"]["error"] >= 1, f"Fehlerzeile(n) erkannt: {cl['summary']['error']}")

print("=== 7) Vorlagen-Download erzeugbar & wieder parsebar ===")
tpl_bytes = sis.build_template_xlsx("mongolei")
check(tpl_bytes and len(tpl_bytes) > 100, "Vorlagen-xlsx erzeugt")
reparsed = sis.parse_upload(tpl_bytes, "mongolei")
check(reparsed["ok"] and reparsed["rows"] == [], "leere Vorlage parsebar (0 Datenzeilen)")

print("=== 8) Unbekannte Vorlage ===")
bad = sis.parse_upload(content, "gibtsnicht")
check(not bad["ok"], "unbekannte Vorlage -> ok=False")

print(f"\nALLE TESTS OK ({ok} Checks)")
