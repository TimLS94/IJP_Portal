"""
Excel-Import für Partner: legt Studenten (Bewerber) aus einer hochgeladenen
Excel-Datei an. Die Spalten werden anhand ihrer Überschrift erkannt (Reihenfolge
egal). Dedup über die E-Mail-Adresse – vorhandene Konten werden übersprungen.

Ablauf: parse_upload() -> classify() liefert eine Vorschau (neu/Duplikat/Fehler);
commit() legt nur die als "new" erkannten Zeilen an. Preview und Commit parsen
beide die Datei neu (zustandslos – kein serverseitiges Zwischenspeichern).

Vorlagen sind fest im Code definiert (aktuell: "mongolei"). Weitere Formate lassen
sich als zusätzlicher Eintrag in TEMPLATES ergänzen, ohne die Endpunkte zu ändern.
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime
from typing import Any, Callable, Optional

from sqlalchemy.orm import Session

from app.models.applicant import Applicant, Gender, LanguageLevel, PositionType
from app.models.user import User, UserRole


# --------------------------------------------------------------------------
# Parser für einzelne Zellwerte (geben None zurück, wenn leer/unlesbar)
# --------------------------------------------------------------------------
def _clean(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return str(v).strip()


def p_str(v: Any) -> Optional[str]:
    s = _clean(v)
    return s or None


# Jeden Buchstaben-Lauf (lateinisch + kyrillisch) als "Xxxx" schreiben:
# erster Buchstabe groß, Rest klein. "SHUREN" -> "Shuren", "ENKH-AMGALAN" ->
# "Enkh-Amgalan", "ЖАНИБЕК" -> "Жанибек". Bindestriche/Leerzeichen bleiben.
_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


def titlecase_name(s: str) -> str:
    return _WORD_RE.sub(lambda m: m.group(0)[:1].upper() + m.group(0)[1:].lower(), s)


def is_allcaps(s: Optional[str]) -> bool:
    """True, wenn der Wert Buchstaben enthält und komplett groß geschrieben ist
    (z.B. roher Excel-Import). Dient als Schutz, nur solche Namen zu normalisieren."""
    if not s:
        return False
    return any(c.isalpha() for c in s) and s == s.upper()


def p_name(v: Any) -> Optional[str]:
    """Wie p_str, aber Namen auf 'nur Anfangsbuchstabe groß' normalisieren."""
    s = _clean(v)
    return titlecase_name(s) if s else None


def p_int(v: Any) -> Optional[int]:
    s = _clean(v)
    if not s:
        return None
    m = re.search(r"-?\d+", s.replace(",", "."))
    return int(m.group()) if m else None


def p_date(v: Any) -> Optional[date]:
    """Akzeptiert echte Excel-Datumswerte sowie Strings in gängigen Formaten.
    Gibt None zurück, wenn leer oder nicht eindeutig lesbar (kein Fehler)."""
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    if not s:
        return None
    # ISO zuerst (openpyxl liefert meist datetime, dies ist der String-Fallback)
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%m/%d/%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:10] if fmt == "%Y-%m-%d" else s, fmt).date()
        except ValueError:
            continue
    return None


def p_gender(v: Any) -> Optional[Gender]:
    s = _clean(v).lower()
    if not s:
        return None
    if s.startswith(("w", "f")):      # Weiblich / Female / Frau
        return Gender.FEMALE
    if s.startswith(("m", "h")):      # Männlich / Male / Mann / Herr
        return Gender.MALE
    if s.startswith(("d", "o")):      # Divers / Other
        return Gender.DIVERSE
    return None


_LEVELS = {"a1": LanguageLevel.A1, "a2": LanguageLevel.A2, "b1": LanguageLevel.B1,
           "b2": LanguageLevel.B2, "c1": LanguageLevel.C1, "c2": LanguageLevel.C2}


def p_language(v: Any) -> Optional[LanguageLevel]:
    s = _clean(v).lower()
    if not s:
        return None
    if s in ("keine", "none", "-", "0"):
        return LanguageLevel.NONE
    if s in ("muttersprache", "native", "mother tongue", "c2 (muttersprache)"):
        return LanguageLevel.NATIVE
    m = re.search(r"[abc][12]", s)
    if m:
        return _LEVELS.get(m.group())
    return None  # unlesbar (z.B. "mittel") -> nicht setzen, Warnung in classify


def p_bool_janein(v: Any) -> Optional[bool]:
    s = _clean(v).lower()
    if not s:
        return None
    if s.startswith(("ja", "yes", "y", "true", "1")):
        return True
    if s.startswith(("nein", "no", "n", "false", "0")):
        return False
    return None


def p_other_languages(v: Any) -> Optional[list]:
    """'Chinese (beginner); Japanese (N3)' -> [{language, level}, ...]"""
    s = _clean(v)
    if not s:
        return None
    out = []
    for part in re.split(r"[;\n]+", s):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(.*?)\s*\(([^)]*)\)\s*$", part)
        if m:
            out.append({"language": m.group(1).strip(), "level": m.group(2).strip()})
        else:
            out.append({"language": part, "level": ""})
    return out or None


# --------------------------------------------------------------------------
# Vorlagen-Definition: Feld -> (Überschriften-Aliase, Parser)
# Überschriften werden vor dem Vergleich normalisiert (klein, ohne *, ohne (…)).
# --------------------------------------------------------------------------
class Col:
    def __init__(self, field: str, aliases: list[str], parser: Callable[[Any], Any]):
        self.field = field
        self.label = aliases[0]              # erste Schreibweise = Anzeige-Überschrift
        self.aliases = [_norm(a) for a in aliases]
        self.parser = parser


def _norm(h: Any) -> str:
    s = _clean(h).lower()
    s = re.sub(r"\([^)]*\)", "", s)      # Klammer-Hinweise entfernen
    s = s.replace("*", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s


MONGOLEI_COLS: list[Col] = [
    Col("first_name", ["Vorname"], p_name),
    Col("last_name", ["Nachname"], p_name),
    Col("email", ["E-Mail", "Email", "E-Mail-Adresse"], p_str),
    Col("phone", ["Telefon", "Telefonnummer", "Handy"], p_str),
    Col("date_of_birth", ["Geburtsdatum"], p_date),
    Col("place_of_birth", ["Geburtsort"], p_str),
    Col("gender", ["Geschlecht"], p_gender),
    Col("nationality", ["Nationalität"], p_str),
    Col("street", ["Straße"], p_str),
    Col("house_number", ["Hausnummer"], p_str),
    Col("postal_code", ["PLZ"], p_str),
    Col("city", ["Stadt"], p_str),
    Col("country", ["Land"], p_str),
    Col("german_level", ["Deutsch"], p_language),
    Col("english_level", ["Englisch"], p_language),
    Col("other_languages", ["Weitere Sprachen"], p_other_languages),
    Col("work_experience", ["Berufserfahrung"], p_str),
    Col("work_experience_years", ["Jahre Berufserfahrung"], p_int),
    Col("been_to_germany", ["Schon in Deutschland?"], p_bool_janein),
    Col("university_name", ["Name der Universität", "Universität"], p_str),
    Col("university_street", ["Straße (Uni)"], p_str),
    Col("university_house_number", ["Hausnummer (Uni)"], p_str),
    Col("university_postal_code", ["PLZ (Uni)"], p_str),
    Col("university_city", ["Stadt (Uni)"], p_str),
    Col("university_country", ["Land (Uni)"], p_str),
    Col("field_of_study", ["Studienfach"], p_str),
    Col("current_semester", ["Aktuelles Semester"], p_int),
    Col("studying_since", ["Studienbeginn"], p_date),
    Col("semester_break_start", ["Beginn Semesterferien"], p_date),
    Col("semester_break_end", ["Ende Semesterferien"], p_date),
    Col("continue_studying", ["Studium fortsetzen?"], p_bool_janein),
]

TEMPLATES: dict[str, dict] = {
    "mongolei": {
        "key": "mongolei",
        "label": "Mongolei – Studenten (Semesterferien)",
        "columns": MONGOLEI_COLS,
        # Diese Felder werden den importierten Studenten fest gesetzt:
        "position_types": [PositionType.STUDENTENFERIENJOB.value],
    },
}

# Nur diese Felder sind zum Anlegen zwingend – der Rest ist optional (Best Effort),
# analog zum Einzel-Anlegen durch den Partner.
REQUIRED_FIELDS = ("first_name", "last_name", "email")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Spaltenlängen aus dem Applicant-Modell (Postgres erzwingt sie – SQLite nicht).
# Zu lange Werte würden sonst beim Insert fehlschlagen. Lazy, damit der Import
# der Modelle nicht beim Modulimport nötig ist.
_COL_LIMITS: Optional[dict[str, int]] = None

# Felder, deren überlange Werte in das zugehörige Straßenfeld gefaltet werden,
# statt sie abzuschneiden (mongolische Adressen schreiben "Building X, Apt. Y"
# oft in die Hausnummer – das würde VARCHAR(20) sprengen).
_HOUSE_TO_STREET = {
    "house_number": "street",
    "university_house_number": "university_street",
}


def _col_limits() -> dict[str, int]:
    global _COL_LIMITS
    if _COL_LIMITS is None:
        _COL_LIMITS = {
            c.name: c.type.length
            for c in Applicant.__table__.columns
            if getattr(c.type, "length", None)
        }
    return _COL_LIMITS


def row_length_warnings(data: dict) -> list[str]:
    """Nicht-blockierende Hinweise, wenn Werte für die Vorschau angepasst würden."""
    limits = _col_limits()
    out = []
    for hn, _street in _HOUSE_TO_STREET.items():
        v = data.get(hn)
        if isinstance(v, str) and hn in limits and len(v) > limits[hn]:
            label = "Hausnummer" if hn == "house_number" else "Hausnummer (Uni)"
            out.append(f"{label} zu lang – wird in die Straße übernommen")
    return out


def fit_lengths(data: dict) -> dict:
    """Passt Werte an die Spaltenlängen an, damit der Insert nie an zu langen
    Strings scheitert. Überlange Hausnummern werden in die Straße gefaltet,
    alle übrigen Textfelder auf ihre Maximallänge gekürzt."""
    limits = _col_limits()
    data = dict(data)

    for hn, street in _HOUSE_TO_STREET.items():
        v = data.get(hn)
        lim = limits.get(hn)
        if isinstance(v, str) and lim and len(v) > lim:
            base = (data.get(street) or "").strip()
            merged = f"{base}, {v}".strip(", ").strip() if base else v
            data[street] = merged
            del data[hn]  # Hausnummer leeren – Inhalt steckt jetzt in der Straße

    for field, value in list(data.items()):
        lim = limits.get(field)
        if lim and isinstance(value, str) and len(value) > lim:
            data[field] = value[:lim]
    return data


def _header_label(col: Col) -> str:
    """Anzeige-Überschrift inkl. '*' bei Pflichtfeldern."""
    return col.label + (" *" if col.field in REQUIRED_FIELDS else "")


def list_templates() -> list[dict]:
    return [{"key": t["key"], "label": t["label"],
             "headers": [_header_label(c) for c in t["columns"]]}
            for t in TEMPLATES.values()]


def get_template(key: str) -> Optional[dict]:
    return TEMPLATES.get((key or "").strip().lower())


def build_template_xlsx(template_key: str) -> Optional[bytes]:
    """Erzeugt eine leere Vorlagen-Excel mit ID-Spalte + allen Überschriften,
    damit der Partner genau das erwartete Format ausfüllen kann."""
    tpl = get_template(template_key)
    if not tpl:
        return None
    try:
        import openpyxl
    except ImportError:
        return None
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Studenten"
    headers = ["ID"] + [_header_label(c) for c in tpl["columns"]]
    ws.append(headers)
    # Überschriften fett
    from openpyxl.styles import Font
    for cell in ws[1]:
        cell.font = Font(bold=True)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# --------------------------------------------------------------------------
# Datei einlesen
# --------------------------------------------------------------------------
def parse_upload(file_bytes: bytes, template_key: str) -> dict:
    """Liest die Excel-Datei. Gibt dict mit 'ok', ggf. 'error', 'missing_headers'
    und 'rows' (je Zeile: row_number, external_id, data, raw_email) zurück."""
    tpl = get_template(template_key)
    if not tpl:
        return {"ok": False, "error": f"Unbekannte Vorlage '{template_key}'."}

    try:
        import openpyxl
    except ImportError:
        return {"ok": False, "error": "Excel-Unterstützung ist auf dem Server nicht installiert (openpyxl fehlt)."}

    try:
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
    except Exception:
        return {"ok": False, "error": "Datei konnte nicht gelesen werden. Bitte eine gültige .xlsx-Datei hochladen."}

    ws = wb.worksheets[0]
    raw_rows = list(ws.iter_rows(values_only=True))
    wb.close()
    if not raw_rows:
        return {"ok": False, "error": "Die Datei ist leer."}

    # Header-Zeile finden: die Zeile unter den ersten ~6, die 'vorname' UND 'e-mail' enthält.
    header_idx = None
    for i, row in enumerate(raw_rows[:6]):
        norm_cells = {_norm(c) for c in row if c is not None}
        if "vorname" in norm_cells and "e-mail" in norm_cells:
            header_idx = i
            break
    if header_idx is None:
        return {"ok": False, "error": "Keine passende Kopfzeile gefunden. Stimmt die Vorlage? (Spalten 'Vorname', 'Nachname', 'E-Mail' werden erwartet.)"}

    headers = [_norm(c) for c in raw_rows[header_idx]]

    # Spaltenindex je Feld bestimmen
    field_col: dict[str, int] = {}
    for col in tpl["columns"]:
        for ci, h in enumerate(headers):
            if h and h in col.aliases and col.field not in field_col:
                field_col[col.field] = ci
    # ID-Spalte (nur für Meldungen)
    id_col = next((ci for ci, h in enumerate(headers) if h in ("id", "nr", "nummer")), None)

    missing = [f for f in REQUIRED_FIELDS if f not in field_col]
    if missing:
        labels = {"first_name": "Vorname", "last_name": "Nachname", "email": "E-Mail"}
        return {"ok": False, "error": "Pflichtspalten fehlen: " + ", ".join(labels[m] for m in missing),
                "missing_headers": missing}

    parsers = {col.field: col.parser for col in tpl["columns"]}
    rows = []
    for ri in range(header_idx + 1, len(raw_rows)):
        raw = raw_rows[ri]
        if not any(c is not None and str(c).strip() for c in raw):
            continue  # Leerzeile überspringen
        data: dict[str, Any] = {}
        for field, ci in field_col.items():
            if ci < len(raw):
                try:
                    val = parsers[field](raw[ci])
                except Exception:
                    val = None
                if val is not None:
                    data[field] = val
        external_id = _clean(raw[id_col]) if (id_col is not None and id_col < len(raw)) else ""
        rows.append({
            "row_number": ri + 1,  # 1-basiert wie in Excel sichtbar
            "external_id": external_id,
            "raw_email": (data.get("email") or "").lower(),
            "data": data,
        })

    return {"ok": True, "template": tpl["key"], "rows": rows}


# --------------------------------------------------------------------------
# Klassifizieren (Vorschau)
# --------------------------------------------------------------------------
def classify(db: Session, parsed: dict) -> dict:
    """Ordnet jede Zeile einem Status zu: 'new' | 'duplicate' | 'error'.
    Liefert Zusammenfassung + Zeilenliste (ohne personenbezogene Daten über das
    nötige Minimum hinaus: Name, E-Mail, Status, Hinweise)."""
    rows = parsed.get("rows", [])

    emails = [r["raw_email"] for r in rows if r["raw_email"]]
    existing = set()
    if emails:
        for (mail,) in db.query(User.email).filter(User.email.in_(emails)).all():
            existing.add((mail or "").lower())

    seen_in_file: dict[str, int] = {}
    result_rows = []
    counts = {"new": 0, "duplicate": 0, "error": 0}

    for r in rows:
        data = r["data"]
        errors: list[str] = []
        warnings: list[str] = []
        email = r["raw_email"]

        if not data.get("first_name") or not data.get("last_name"):
            errors.append("Vor- oder Nachname fehlt")
        if not email:
            errors.append("E-Mail fehlt")
        elif not EMAIL_RE.match(email):
            errors.append("E-Mail ungültig")

        status = None
        if errors:
            status = "error"
        elif email in seen_in_file:
            status = "error"
            errors.append(f"E-Mail doppelt in der Datei (auch Zeile {seen_in_file[email]})")
        elif email in existing:
            status = "duplicate"
        else:
            status = "new"

        if email and not errors:
            seen_in_file[email] = r["row_number"]

        # Nicht-blockierende Hinweise auf fehlende/weiche Angaben
        if status in ("new", "duplicate"):
            if "date_of_birth" not in data:
                warnings.append("Geburtsdatum fehlt/unlesbar")
            if "german_level" not in data:
                warnings.append("Deutsch-Niveau fehlt/unlesbar")
            warnings.extend(row_length_warnings(data))

        counts[status] += 1
        result_rows.append({
            "row_number": r["row_number"],
            "external_id": r["external_id"],
            "name": f"{data.get('first_name','')} {data.get('last_name','')}".strip(),
            "email": email,
            "status": status,
            "errors": errors,
            "warnings": warnings,
        })

    return {
        "ok": True,
        "template": parsed.get("template"),
        "summary": {
            "total": len(rows),
            "new": counts["new"],
            "duplicate": counts["duplicate"],
            "error": counts["error"],
        },
        "rows": result_rows,
    }


# --------------------------------------------------------------------------
# Anlegen (Commit)
# --------------------------------------------------------------------------
def commit(db: Session, link, parsed: dict, send_email: bool = False) -> dict:
    """Legt alle als 'new' klassifizierten Zeilen als Student (User+Applicant) an.
    Duplikate und Fehlerzeilen werden übersprungen. Jede Zeile wird einzeln
    committet, damit ein Fehler nicht den ganzen Import verwirft."""
    from datetime import date as _date, timedelta
    import logging
    log = logging.getLogger(__name__)

    tpl = get_template(parsed.get("template") or "")
    position_types = (tpl or {}).get("position_types", [])

    classified = classify(db, parsed)
    by_number = {r["row_number"]: r for r in classified["rows"]}

    created = 0
    skipped_duplicate = 0
    skipped_error = 0
    failed = 0
    backfilled_ref = 0   # vorhandene Studenten, deren partner_ref nachgetragen wurde
    renamed = 0          # vorhandene Studenten, deren GROSS-Namen normalisiert wurden
    created_rows = []

    for r in parsed.get("rows", []):
        c = by_number.get(r["row_number"])
        if not c:
            continue
        ref = (r.get("external_id") or "").strip() or None
        if c["status"] == "duplicate":
            skipped_duplicate += 1
            # Bei schon vorhandenem Studenten nachpflegen: partner_ref (Anker für
            # den Dokument-Import) ergänzen und GROSS-geschriebene Namen auf
            # "nur Anfangsbuchstabe groß" korrigieren. Namen nur anfassen, wenn
            # sie noch komplett groß sind (nicht von Hand bearbeitet).
            try:
                u = db.query(User).filter(User.email == r["raw_email"]).first()
                appl = (db.query(Applicant).filter(Applicant.user_id == u.id).first()
                        if u else None)
                if appl:
                    changed = False
                    if ref and not (appl.partner_ref or "").strip():
                        appl.partner_ref = ref[:50]
                        backfilled_ref += 1
                        changed = True
                    name_fixed = False
                    for field in ("first_name", "last_name"):
                        if is_allcaps(getattr(appl, field, None)):
                            setattr(appl, field, titlecase_name(getattr(appl, field)))
                            changed = name_fixed = True
                    if name_fixed:
                        renamed += 1
                    if changed:
                        db.commit()
            except Exception:
                db.rollback()
            continue
        if c["status"] == "error":
            skipped_error += 1
            continue

        data = r["data"]
        email = r["raw_email"]
        try:
            # Doppel-Check unmittelbar vor dem Insert (Race-Condition zwischen Preview/Commit)
            if db.query(User).filter(User.email == email).first():
                skipped_duplicate += 1
                continue

            user = User(email=email, password_hash=None, role=UserRole.APPLICANT, is_active=True)
            db.add(user)
            db.flush()

            applicant = Applicant(
                user_id=user.id,
                invite_source=link.partner_source,
                privacy_accepted=True,          # Partner bestätigt die Einwilligung des Studenten
                privacy_accepted_at=_date.today(),
                portal="ijp",
                position_types=list(position_types),
                partner_ref=ref[:50] if ref else None,  # Anker für den Dokument-Import
            )
            # Werte an die Spaltenlängen anpassen (sonst scheitert der Insert in
            # Postgres an zu langen Strings – z.B. "Building X, Apt. Y" als Hausnummer).
            fitted = fit_lengths(data)
            # Alle geparsten Felder übernehmen (nur bekannte Applicant-Spalten)
            for field, value in fitted.items():
                if field == "email":
                    continue
                if hasattr(applicant, field):
                    setattr(applicant, field, value)
            db.add(applicant)
            db.commit()
            db.refresh(applicant)
            created += 1
            created_rows.append({"row_number": r["row_number"], "email": email,
                                 "name": c["name"], "applicant_id": applicant.id})

            if send_email:
                try:
                    from app.models.password_reset import PasswordResetToken
                    from app.services.email_service import email_service
                    from app.core.database import utc_now
                    reset = PasswordResetToken(
                        user_id=user.id,
                        token=PasswordResetToken.generate_token(),
                        expires_at=utc_now() + timedelta(days=7),
                    )
                    db.add(reset)
                    db.commit()
                    email_service.send_student_onboarding_email(
                        email, c["name"], reset.token)
                except Exception:
                    db.rollback()
        except Exception as e:
            db.rollback()
            failed += 1
            log.error(f"Excel-Import: Student {email} konnte nicht angelegt werden: {e}")

    return {
        "ok": True,
        "created": created,
        "skipped_duplicate": skipped_duplicate,
        "skipped_error": skipped_error,
        "failed": failed,
        "backfilled_ref": backfilled_ref,
        "renamed": renamed,
        "created_rows": created_rows,
    }
