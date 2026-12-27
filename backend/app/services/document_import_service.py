"""
Dokument-Import für Partner: Studenten-Unterlagen aus einer hochgeladenen ZIP
anlegen. Pro Student ein Ordner, die Dateien tragen die Personen-ID im Namen
(z.B. "FJ27-001_01_Гадаад-паспорт.pdf").

Zuordnung (Anker): Die Personen-ID (FJ27-xxx) aus dem Datei-/Ordnernamen wird
gegen Applicant.partner_ref gematcht – aber NUR unter den Studenten dieses
Partners (invite_source == link.partner_source). So kann ein Partner keine
Dokumente an fremde Studenten hängen.

Dokumenttyp wird am (mongolischen) Namensbaustein erkannt, nicht an der Nummer –
die Nummerierung ist in der Praxis uneinheitlich. Unbekanntes -> "Sonstiges".

Nur PDF wird importiert. Andere Dateien (Bilder etc.) werden in der Vorschau als
"übersprungen (kein PDF)" ausgewiesen, damit nichts stillschweigend verloren geht.

Ablauf wie beim Excel-Import: parse_zip() -> classify() liefert die Vorschau;
commit() speichert nur die als "new" erkannten PDF-Dateien. Zustandslos – Preview
und Commit lesen die ZIP jeweils neu.
"""
from __future__ import annotations

import io
import re
import zipfile
from typing import Optional

from sqlalchemy.orm import Session

from app.models.applicant import Applicant
from app.models.document import Document, DocumentType


# Schutzgrenzen gegen entpackte Riesen-/Zip-Bomben.
MAX_FILES = 3000
MAX_TOTAL_UNCOMPRESSED = 500 * 1024 * 1024   # 500 MB entpackt gesamt

# Personen-ID im Pfad, z.B. "FJ27-001". Das Präfix (FJ27) = Jahrgang/Saison, ist
# Teil der ID -> ein Re-Import im Folgejahr (FJ28-...) kollidiert nicht.
_REF_RE = re.compile(r"[A-Za-z]{2,6}\d{0,4}-\d+")
# Buchstaben-Läufe (lateinisch + kyrillisch) für den Namens-Fallback
_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


def _norm_ref(s: str) -> str:
    return re.sub(r"\s+", "", (s or "")).upper()


def _name_tokens(s: str) -> frozenset:
    """Namen in eine reihenfolge-unabhängige Token-Menge zerlegen (klein, ab 2 Zeichen)."""
    return frozenset(t.lower() for t in _WORD_RE.findall(s or "") if len(t) >= 2)


def _decode_name(info: "zipfile.ZipInfo") -> str:
    """Dateinamen korrekt dekodieren. Viele ZIP-Tools (u.a. macOS-`zip`) setzen das
    UTF-8-Flag (Bit 11) nicht -> Python dekodiert mit CP437 und kyrillische/mongolische
    Namen werden zu Buchstabensalat. Dann die echten UTF-8-Bytes rekonstruieren."""
    name = info.filename
    if info.flag_bits & 0x800:
        return name  # Flag gesetzt -> bereits korrektes UTF-8
    try:
        return name.encode("cp437").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return name


# --------------------------------------------------------------------------
# Dokumenttyp-Erkennung am Namen (mongolisch/deutsch), Reihenfolge = Priorität.
# Jeder Eintrag: (Prüf-Funktion über klein-normalisierten Namen) -> (Typ, Label)
# --------------------------------------------------------------------------
def _contains(hay: str, *needles: str) -> bool:
    return any(n in hay for n in needles)


def detect_doc_type(label: str) -> tuple[DocumentType, str]:
    """Liefert (DocumentType, deutsches Label) für einen Dateinamen-Baustein."""
    s = (label or "").lower()

    # Passfoto zuerst prüfen (enthält ebenfalls "паспорт")
    if _contains(s, "паспортын зураг", "паспортын-зураг", "зураг", "passfoto", "photo", "foto"):
        return DocumentType.PHOTO, "Passfoto"
    if _contains(s, "гадаад", "паспорт", "passport", "reisepass"):
        return DocumentType.PASSPORT, "Reisepass"
    if _contains(s, "герман", "сертификат", "zertifikat", "certificate", "language"):
        return DocumentType.LANGUAGE_CERT, "Sprachzertifikat"
    # Studien-/Immatrikulationsbescheinigung
    if _contains(s, "сургууль", "сургуул", "суралцдаг", "тодорхойлолт", "immatrik", "enrol", "studienbesch"):
        return DocumentType.ENROLLMENT_CERT, "Studienbescheinigung"
    if _contains(s, "намтар", "lebenslauf", "resume", "cv"):
        return DocumentType.CV, "Lebenslauf"
    # BA-Erklärung / BA-Formular (eigenes Label-Schema, oft ohne Nummer)
    if _contains(s, "ba-formular", "ba_formular", "ba formular") or re.search(r"\bba\b", s):
        return DocumentType.BA_DECLARATION, "BA-Erklärung"
    # Als "Sonstiges" mit sprechendem Label (kein eigener Enum-Wert nötig)
    if _contains(s, "оюутны", "student"):
        return DocumentType.OTHER, "Sonstiges: Studentenausweis"
    if _contains(s, "иргэний", "personalausweis"):
        return DocumentType.OTHER, "Sonstiges: Personalausweis"
    if _contains(s, "жолооны", "führerschein", "fuhrerschein", "driver"):
        return DocumentType.OTHER, "Sonstiges: Führerschein"
    if _contains(s, "zav"):
        return DocumentType.OTHER, "Sonstiges: ZAV-Fragebogen"
    if _contains(s, "бусад", "sonstig", "other"):
        return DocumentType.OTHER, "Sonstiges"
    return DocumentType.OTHER, "Sonstiges"


def _is_pdf_name(name: str) -> bool:
    return name.lower().rsplit(".", 1)[-1] == "pdf" if "." in name else False


def _clean_label(filename: str, ref_display: str) -> str:
    """Namensbaustein hinter 'FJ27-xxx_NN_' extrahieren (für Typ-Erkennung/Anzeige)."""
    base = filename.rsplit(".", 1)[0]
    # führende Personen-ID + optionale Nummer entfernen
    base = re.sub(r"^" + re.escape(ref_display) + r"[ _-]*\d*[ _-]*", "", base, flags=re.I)
    base = re.sub(r"\(\d+\)$", "", base).strip(" _-")
    return base or filename


# --------------------------------------------------------------------------
# ZIP lesen
# --------------------------------------------------------------------------
def parse_zip(file_bytes: bytes) -> dict:
    """Liest die ZIP und liefert je Datei einen Eintrag (ohne Inhalt).
    Rückgabe: {ok, error?, entries:[{path, filename, ref_display, label, is_pdf, size}]}."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(file_bytes))
    except Exception:
        return {"ok": False, "error": "Datei konnte nicht gelesen werden. Bitte eine gültige .zip-Datei hochladen."}

    entries = []
    total = 0
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_FILES:
            return {"ok": False, "error": f"Zu viele Dateien im Archiv (max. {MAX_FILES})."}
        for info in infos:
            if info.is_dir():
                continue
            raw = info.filename          # Original aus dem Zip-Index -> für zf.read()
            name = _decode_name(info)    # lesbar dekodiert -> für Anzeige/Erkennung
            base = name.replace("\\", "/").split("/")[-1]
            # System-/versteckte Dateien überspringen
            if not base or base.startswith(".") or "__MACOSX" in name:
                continue
            total += info.file_size
            if total > MAX_TOTAL_UNCOMPRESSED:
                return {"ok": False, "error": "Archiv zu groß (entpackt über 500 MB)."}

            m = _REF_RE.search(name)
            ref_display = m.group(0) if m else ""
            label = _clean_label(base, ref_display) if ref_display else base.rsplit(".", 1)[0]
            parts = name.replace("\\", "/").split("/")
            folder = parts[-2] if len(parts) >= 2 else ""  # Studentenordner (dekodiert)
            entries.append({
                "path": raw,            # zum Lesen aus der ZIP (Originalname)
                "filename": base,       # dekodiert (Anzeige + original_name in der DB)
                "folder": folder,       # für den Namens-Fallback
                "ref_display": ref_display,
                "label": label,
                "is_pdf": _is_pdf_name(base),
                "size": info.file_size,
            })

    if not entries:
        return {"ok": False, "error": "Das Archiv enthält keine Dateien."}
    return {"ok": True, "entries": entries}


# --------------------------------------------------------------------------
# Zuordnen / Klassifizieren (Vorschau)
# --------------------------------------------------------------------------
def _partner_applicants(db: Session, link):
    return db.query(Applicant).filter(Applicant.invite_source == link.partner_source).all()


def _ref_map(db: Session, link, applicants=None):
    """partner_ref -> Applicant (nur Studenten dieses Partners). Kommt dieselbe ID
    bei mehreren Studenten vor (z.B. im Folgejahr neu vergeben), ist sie mehrdeutig
    und wird NICHT gematcht (keine Raterei) – stattdessen in 'ambiguous' gemeldet.
    Rückgabe: (ref->applicant, ambiguous_refs)."""
    if applicants is None:
        applicants = _partner_applicants(db, link)
    seen: dict[str, Applicant] = {}
    ambiguous: set[str] = set()
    for appl in applicants:
        key = _norm_ref(appl.partner_ref or "")
        if not key:
            continue
        if key in seen and seen[key].id != appl.id:
            ambiguous.add(key)
        else:
            seen[key] = appl
    for k in ambiguous:
        seen.pop(k, None)
    return seen, ambiguous


def _name_map(db: Session, link, applicants=None) -> dict:
    """Namens-Token-Menge -> Applicant, für den Fallback ohne ID. Mehrdeutige Namen
    (mehrere Studenten mit identischem Namen) werden ausgeschlossen, um keine
    falsche Zuordnung zu erzwingen."""
    if applicants is None:
        applicants = _partner_applicants(db, link)
    seen: dict = {}
    dup: set = set()
    for appl in applicants:
        key = _name_tokens(f"{appl.first_name or ''} {appl.last_name or ''}")
        if not key:
            continue
        if key in seen and seen[key].id != appl.id:
            dup.add(key)
        else:
            seen[key] = appl
    for k in dup:
        seen.pop(k, None)
    return seen


def classify(db: Session, link, parsed: dict) -> dict:
    """Ordnet jede Datei einem Status zu:
    'new' | 'duplicate' | 'skipped_nonpdf' | 'unmatched'."""
    entries = parsed.get("entries", [])
    applicants = _partner_applicants(db, link)
    refs, ambiguous_refs = _ref_map(db, link, applicants)
    names = _name_map(db, link, applicants)

    # Vorhandene Dokumente je Student (Typ+Originalname) für Dedup
    appl_ids = {a.id for a in applicants}
    existing: set[tuple[int, str]] = set()
    if appl_ids:
        for aid, oname in (db.query(Document.applicant_id, Document.original_name)
                           .filter(Document.applicant_id.in_(appl_ids)).all()):
            existing.add((aid, oname or ""))

    rows = []
    counts = {"new": 0, "duplicate": 0, "skipped_nonpdf": 0, "unmatched": 0}
    name_matched = 0
    for e in entries:
        key = _norm_ref(e["ref_display"]) if e["ref_display"] else ""
        appl = refs.get(key) if key else None
        matched_by = "id" if appl else ""

        # Backup ohne (eindeutige) ID: Namens-Abgleich über den Ordnernamen
        # (ID entfernt). Nur bei EINDEUTIGEM Namenstreffer – sonst nicht raten.
        if appl is None:
            hint = _REF_RE.sub(" ", e.get("folder") or "")
            tk = _name_tokens(hint)
            cand = names.get(tk) if tk else None
            if cand is not None:
                appl = cand
                matched_by = "name"
                name_matched += 1

        doc_type, type_label = detect_doc_type(e["label"])

        if appl is None:
            status = "unmatched"
        elif not e["is_pdf"]:
            status = "skipped_nonpdf"
        elif (appl.id, e["filename"]) in existing:
            status = "duplicate"
        else:
            status = "new"

        counts[status] += 1
        rows.append({
            "path": e["path"],
            "filename": e["filename"],
            "ref": e["ref_display"],
            "student": (f"{appl.first_name} {appl.last_name}".strip() if appl else ""),
            "applicant_id": appl.id if appl else None,
            "matched_by": matched_by,
            "doc_type": doc_type.value,
            "type_label": type_label,
            "is_pdf": e["is_pdf"],
            "status": status,
        })

    rows.sort(key=lambda r: (r["ref"] or "~", r["filename"]))
    # Nicht zugeordnete Personen-IDs (für einen klaren Hinweis an den Partner)
    unmatched_refs = sorted({r["ref"] for r in rows if r["status"] == "unmatched" and r["ref"]})
    return {
        "ok": True,
        "summary": {
            "total": len(rows),
            "new": counts["new"],
            "duplicate": counts["duplicate"],
            "skipped_nonpdf": counts["skipped_nonpdf"],
            "unmatched": counts["unmatched"],
            "students_matched": len({r["applicant_id"] for r in rows if r["applicant_id"]}),
            "name_matched": name_matched,
        },
        "unmatched_refs": unmatched_refs,
        "ambiguous_refs": sorted(ambiguous_refs),
        "rows": rows,
    }


# --------------------------------------------------------------------------
# Speichern (Commit)
# --------------------------------------------------------------------------
async def commit(db: Session, link, file_bytes: bytes) -> dict:
    """Speichert alle als 'new' klassifizierten PDF-Dateien über den DocumentService.
    Liest die ZIP neu (zustandslos) und ignoriert Duplikate/Nicht-PDF/Unmatched."""
    import logging
    from app.services.document_service import DocumentService

    log = logging.getLogger(__name__)
    parsed = parse_zip(file_bytes)
    if not parsed.get("ok"):
        return {"ok": False, "error": parsed.get("error")}

    classified = classify(db, link, parsed)
    todo = [r for r in classified["rows"] if r["status"] == "new"]

    created = 0
    failed = 0
    created_rows = []

    zf = zipfile.ZipFile(io.BytesIO(file_bytes))
    with zf:
        for r in todo:
            try:
                content = zf.read(r["path"])
                await DocumentService.save_bytes(
                    file_content=content,
                    original_name=r["filename"],
                    applicant_id=r["applicant_id"],
                    document_type=DocumentType(r["doc_type"]),
                    description=r["type_label"],
                    db=db,
                )
                created += 1
                created_rows.append({"filename": r["filename"], "ref": r["ref"],
                                     "student": r["student"], "type_label": r["type_label"]})
            except Exception as ex:
                failed += 1
                log.error(f"Dokument-Import: {r['filename']} fehlgeschlagen: {ex}")

    return {
        "ok": True,
        "created": created,
        "failed": failed,
        "skipped_duplicate": classified["summary"]["duplicate"],
        "skipped_nonpdf": classified["summary"]["skipped_nonpdf"],
        "unmatched": classified["summary"]["unmatched"],
        "created_rows": created_rows,
    }
