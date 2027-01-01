"use client";

import { useState, useEffect, useCallback, Fragment } from "react";
import { useParams } from "next/navigation";
import { betriebPortalAPI } from "@/lib/api";
import { getNationalityLabel } from "@/data/nationalities";
import { Lock, Loader2, FileText, Download, Users, AlertCircle, ShieldCheck, ChevronDown, FileDown, FileSpreadsheet, ArrowUp, ArrowDown, ArrowUpDown, Search, Upload, Building2, Trash2 } from "lucide-react";

interface PortalDoc { id: number; type: string | null; name: string; size: number | null; uploaded_by_betrieb?: boolean; }
interface UploadType { value: string; label: string; }
interface Student {
  request_id: number;
  name: string;
  nationality: string | null;
  address: string | null;
  has_drivers_license: boolean | null;
  drivers_license_classes: string | null;
  worked_here_before: boolean;
  status: string | null;
  status_label: string;
  position_type: string | null;
  preferred_location: string | null;
  semester_break_start: string | null;
  semester_break_end: string | null;
  available_from: string | null;
  travel_date: string | null;
  available_until: string | null;
  date_of_birth: string | null;
  field_of_study: string | null;
  current_semester: number | null;
  studying_since: string | null;
  profession: string | null;
  work_experience_years: number | null;
  german_level: string | null;
  english_level: string | null;
  documents: PortalDoc[];
}

const POSITION_LABELS: Record<string, string> = {
  studentenferienjob: "Studentenferienjob",
  saisonjob: "Saisonjob",
  fachkraft: "Fachkraft",
  ausbildung: "Ausbildung",
  workandholiday: "Work & Holiday",
  general: "Stelle",
};

// Kandidaten werden nach Art gruppiert, damit der Arbeitgeber Saisonkräfte
// (8 Monate) und Studenten getrennt sieht. Unbekannte Arten landen in "Weitere".
const POS_GROUP_ORDER = ["student", "saison", "other"] as const;
const POS_GROUP_LABELS: Record<string, string> = {
  student: "Studenten",
  saison: "Saisonkraft (8 Monate)",
  other: "Weitere",
};
function posGroupKey(pt: string | null): string {
  if (pt === "studentenferienjob") return "student";
  if (pt === "saisonjob") return "saison";
  return "other";
}
// Dokumenttyp → deutsche Bezeichnung (spiegelt DOCUMENT_TYPE_LABELS im Backend),
// damit der Arbeitgeber sieht, WAS ein Dokument ist und nicht nur den Dateinamen.
const DOC_TYPE_LABELS: Record<string, string> = {
  passport: "Reisepass",
  cv: "Lebenslauf",
  photo: "Bewerbungsfoto",
  enrollment_cert: "Immatrikulationsbescheinigung (Original)",
  enrollment_trans: "Immatrikulation (Übersetzung DE/EN)",
  ba_declaration: "Erklärung zur Immatrikulation (BA)",
  language_cert: "Sprachzertifikat",
  diploma: "Studienzeugnis/Abschluss",
  school_cert: "Schulzeugnis",
  work_reference: "Arbeitszeugnis",
  visa: "Visum / Aufenthaltstitel",
  cover_letter: "Anschreiben",
  employment_contract: "Arbeitsvertrag",
  housing_confirmation: "Wohnungsbestätigung",
  contract_and_housing: "Arbeitsvertrag + Wohnbestätigung",
  other: "Sonstiges",
};
function docTypeLabel(t: string | null): string | null {
  if (!t) return null;
  return DOC_TYPE_LABELS[t] || null;
}
function langLabel(v: string | null): string | null {
  if (!v) return null;
  if (v === "native") return "Muttersprachlich";
  return v.toUpperCase();
}
function ageFrom(iso: string | null): number | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (isNaN(d.getTime())) return null;
  const now = new Date();
  let age = now.getFullYear() - d.getFullYear();
  const m = now.getMonth() - d.getMonth();
  if (m < 0 || (m === 0 && now.getDate() < d.getDate())) age--;
  return age >= 0 && age < 120 ? age : null;
}
interface PortalData {
  betrieb_name: string | null;
  students: Student[];
  can_upload_documents?: boolean;
  upload_types?: UploadType[];
}

// Jede Pipeline-Phase bekommt eine eigene Farbe, damit Status auf einen Blick
// unterscheidbar sind (nicht alles blau). Unbekannte Status fallen auf Grau zurück.
const STATUS_COLORS: Record<string, string> = {
  // Eingang / Prüfung – neutral
  pending: "bg-slate-100 text-slate-700 border-slate-200",
  ijp_review: "bg-slate-100 text-slate-700 border-slate-200",
  // Freigegeben / in Vermittlung – indigo
  ijp_approved: "bg-indigo-100 text-indigo-800 border-indigo-200",
  searching: "bg-indigo-100 text-indigo-800 border-indigo-200",
  matched: "bg-indigo-100 text-indigo-800 border-indigo-200",
  // Beim Betrieb / Gespräch – amber
  sent_to_company: "bg-amber-100 text-amber-800 border-amber-200",
  company_review: "bg-amber-100 text-amber-800 border-amber-200",
  interview_scheduled: "bg-amber-100 text-amber-800 border-amber-200",
  interview_done: "bg-amber-100 text-amber-800 border-amber-200",
  // Zusage / Vertrag – teal
  accepted: "bg-teal-100 text-teal-800 border-teal-200",
  contract_sent: "bg-teal-100 text-teal-800 border-teal-200",
  contract_signed: "bg-teal-100 text-teal-800 border-teal-200",
  // Behörden-Vorgänge laufen (beantragt/eingereicht) – sky
  work_permit_requested: "bg-sky-100 text-sky-800 border-sky-200",
  embassy_appointment_requested: "bg-sky-100 text-sky-800 border-sky-200",
  zav_requested: "bg-sky-100 text-sky-800 border-sky-200",
  zav_info_pending: "bg-amber-100 text-amber-800 border-amber-200",
  documents_in_germany: "bg-sky-100 text-sky-800 border-sky-200",
  // Behörden-Meilenstein erreicht – violet
  work_permit_received: "bg-violet-100 text-violet-800 border-violet-200",
  embassy_appointment_received: "bg-violet-100 text-violet-800 border-violet-200",
  zav_completed: "bg-violet-100 text-violet-800 border-violet-200",
  visa_received: "bg-violet-100 text-violet-800 border-violet-200",
  travel_dates_set: "bg-violet-100 text-violet-800 border-violet-200",
  // Erfolgreich abgeschlossen – grün
  placed: "bg-green-100 text-green-800 border-green-200",
  arrived: "bg-green-100 text-green-800 border-green-200",
  completed: "bg-green-100 text-green-800 border-green-200",
  // Pausiert – orange
  on_hold: "bg-orange-100 text-orange-700 border-orange-200",
  // Abgelehnt / abgebrochen – rot
  rejected: "bg-red-100 text-red-700 border-red-200",
  ijp_rejected: "bg-red-100 text-red-700 border-red-200",
  work_permit_rejected: "bg-red-100 text-red-700 border-red-200",
  cancelled: "bg-red-100 text-red-700 border-red-200",
  withdrawn: "bg-red-100 text-red-700 border-red-200",
};

function statusPill(status: string | null): string {
  const s = (status || "").toLowerCase();
  return STATUS_COLORS[s] || "bg-gray-100 text-gray-700 border-gray-200";
}

// Pipeline-Reihenfolge für die Status-Sortierung (unbekannte ans Ende).
const STATUS_ORDER = [
  "pending", "ijp_review", "ijp_approved", "ijp_rejected",
  "searching", "matched", "sent_to_company", "company_review",
  "interview_scheduled", "interview_done", "accepted", "rejected",
  "contract_sent", "contract_signed",
  "work_permit_requested", "work_permit_received", "work_permit_rejected",
  "embassy_appointment_requested", "embassy_appointment_received",
  "visa_received", "travel_dates_set",
  "documents_in_germany", "zav_requested", "zav_info_pending", "zav_completed", "arrived",
  "placed", "completed", "on_hold", "cancelled", "withdrawn",
];
function statusRank(s: string | null): number {
  const i = STATUS_ORDER.indexOf((s || "").toLowerCase());
  return i === -1 ? 999 : i;
}

function fmtDate(iso: string | null): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (isNaN(d.getTime())) return null;
  return d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" });
}
function fmtRange(from: string | null, to: string | null): string | null {
  const a = fmtDate(from), b = fmtDate(to);
  if (a && b) return `${a} – ${b}`;
  if (a) return `ab ${a}`;
  if (b) return `bis ${b}`;
  return null;
}
function InfoRow({ label, value, highlight }: { label: string; value: string | null; highlight?: boolean }) {
  if (!value) return null;
  return (
    <div className="flex gap-2 text-sm">
      <span className="text-gray-400 shrink-0">{label}:</span>
      <span className={highlight ? "text-gray-900 font-medium" : "text-gray-700"}>{value}</span>
    </div>
  );
}

export default function BetriebPortalPage() {
  const params = useParams();
  const token = String(params.token || "");
  const storageKey = `betrieb_token_${token}`;

  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [betriebName, setBetriebName] = useState<string | null>(null);

  const [password, setPassword] = useState("");
  const [authing, setAuthing] = useState(false);
  const [authError, setAuthError] = useState("");
  const [betriebToken, setBetriebToken] = useState<string | null>(null);

  const [data, setData] = useState<PortalData | null>(null);

  const loadData = useCallback(async (bt: string) => {
    try {
      const d = await betriebPortalAPI.me(bt);
      setData(d);
      setBetriebName(d.betrieb_name);
    } catch {
      // Token abgelaufen/ungültig -> zurück zum Passwort
      try { sessionStorage.removeItem(storageKey); } catch {}
      setBetriebToken(null);
      setData(null);
    }
  }, [storageKey]);

  // Link prüfen + evtl. bestehende Session wiederherstellen
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const info = await betriebPortalAPI.info(token);
        if (!active) return;
        setBetriebName(info.betrieb_name);
        let existing: string | null = null;
        try { existing = sessionStorage.getItem(storageKey); } catch {}
        if (existing) { setBetriebToken(existing); await loadData(existing); }
      } catch {
        if (active) setNotFound(true);
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => { active = false; };
  }, [token, storageKey, loadData]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthing(true);
    setAuthError("");
    try {
      const res = await betriebPortalAPI.login(token, password);
      const bt = res.access_token as string;
      try { sessionStorage.setItem(storageKey, bt); } catch {}
      setBetriebToken(bt);
      setPassword("");
      await loadData(bt);
    } catch (err: unknown) {
      setAuthError("Falsches Passwort oder Zugang gesperrt.");
    } finally {
      setAuthing(false);
    }
  };

  const openDoc = async (docId: number) => {
    if (!betriebToken) return;
    try {
      const r = await betriebPortalAPI.downloadDocument(docId, betriebToken);
      if (!r.ok) throw new Error();
      const blob = await r.blob();
      const url = URL.createObjectURL(blob);
      window.open(url, "_blank");
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch {
      alert("Dokument konnte nicht geladen werden.");
    }
  };

  // Karten ein-/ausklappen (standardmäßig eingeklappt)
  const [expanded, setExpanded] = useState<Set<number>>(new Set());
  type SortKey = "name" | "nationality" | "status" | "position" | "semester" | "travel" | "german" | "docs";
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: "status", dir: 1 });
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [posTab, setPosTab] = useState(""); // "" = Alle Arten; sonst Gruppen-Key (student/saison/other)
  const toggleSort = (key: SortKey) =>
    setSort((s) => (s.key === key ? { key, dir: (s.dir === 1 ? -1 : 1) as 1 | -1 } : { key, dir: 1 }));
  const toggleStudent = (id: number) =>
    setExpanded((prev) => {
      const n = new Set(prev);
      if (n.has(id)) n.delete(id); else n.add(id);
      return n;
    });

  // Alle freigegebenen Dokumente eines Studenten als ZIP herunterladen
  const [zipLoading, setZipLoading] = useState<Set<number>>(new Set());
  const downloadStudentZip = async (s: Student) => {
    if (!betriebToken) return;
    setZipLoading((prev) => new Set(prev).add(s.request_id));
    try {
      const r = await betriebPortalAPI.downloadStudentZip(s.request_id, betriebToken);
      if (!r.ok) throw new Error();
      const blob = await r.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${s.name}_dokumente.zip`.replace(/\s+/g, "_");
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch {
      alert("Download fehlgeschlagen.");
    } finally {
      setZipLoading((prev) => { const n = new Set(prev); n.delete(s.request_id); return n; });
    }
  };

  // Betrieb lädt pro Student eine Unterlage hoch (Arbeitsvertrag/Wohnungsbestätigung)
  const [uploading, setUploading] = useState<string | null>(null); // `${request_id}:${type}`
  const uploadDoc = async (requestId: number, documentType: string, file: File) => {
    if (!betriebToken) return;
    if (!file.name.toLowerCase().endsWith(".pdf")) { alert("Bitte eine PDF-Datei hochladen."); return; }
    const key = `${requestId}:${documentType}`;
    setUploading(key);
    try {
      const r = await betriebPortalAPI.uploadDocument(requestId, documentType, file, betriebToken);
      if (!r.ok) {
        const body = await r.json().catch(() => ({}));
        throw new Error(body.detail || "Upload fehlgeschlagen.");
      }
      await loadData(betriebToken);
    } catch (e: unknown) {
      alert((e as Error)?.message || "Upload fehlgeschlagen.");
    } finally {
      setUploading(null);
    }
  };

  // Betrieb löscht eine selbst hochgeladene Unterlage wieder
  const [deleting, setDeleting] = useState<number | null>(null);
  const deleteDoc = async (requestId: number, docId: number, docName: string) => {
    if (!betriebToken) return;
    if (!confirm(`„${docName}" wirklich löschen?`)) return;
    setDeleting(docId);
    try {
      const r = await betriebPortalAPI.deleteDocument(requestId, docId, betriebToken);
      if (!r.ok) {
        const body = await r.json().catch(() => ({}));
        throw new Error(body.detail || "Löschen fehlgeschlagen.");
      }
      await loadData(betriebToken);
    } catch (e: unknown) {
      alert((e as Error)?.message || "Löschen fehlgeschlagen.");
    } finally {
      setDeleting(null);
    }
  };

  // CSV-Export der Kandidatenliste (clientseitig aus den geladenen Daten)
  const exportCsv = () => {
    const rows = data?.students || [];
    if (rows.length === 0) return;
    const headers = ["Name", "Staatsangehörigkeit", "Alter", "Adresse", "Status", "Stellenart", "Studium seit", "Beruf/Qualifikation", "Berufserfahrung (Jahre)", "Deutsch", "Englisch", "Semesterferien", "Verfügbar", "Reisedatum", "Dokumente"];
    const esc = (v: string | null | undefined) => {
      const s = (v ?? "").toString().replace(/"/g, '""');
      return /[";\n]/.test(s) ? `"${s}"` : s;
    };
    const lines = rows.map((s) => {
      const age = ageFrom(s.date_of_birth);
      return [
        s.name,
        s.nationality != null ? (getNationalityLabel(s.nationality, "de") || s.nationality) : "",
        age != null ? String(age) : "",
        s.address || "",
        s.status_label || "",
        s.position_type ? (POSITION_LABELS[s.position_type] || s.position_type) : "",
        fmtDate(s.studying_since) || "",
        s.profession || "",
        s.work_experience_years != null ? String(s.work_experience_years) : "",
        langLabel(s.german_level) || "",
        langLabel(s.english_level) || "",
        fmtRange(s.semester_break_start, s.semester_break_end) || "",
        fmtRange(s.available_from, s.available_until) || "",
        fmtDate(s.travel_date) || "",
        String(s.documents.length),
      ].map(esc).join(";");
    });
    // BOM, damit Excel UTF-8 korrekt erkennt
    const csv = "﻿" + [headers.join(";"), ...lines].join("\r\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `kandidaten_${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  };

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-50">
        <Loader2 className="h-6 w-6 animate-spin text-gray-400" />
      </div>
    );
  }

  if (notFound) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-50 p-4">
        <div className="bg-white rounded-2xl shadow p-8 max-w-sm text-center">
          <AlertCircle className="h-10 w-10 text-red-400 mx-auto mb-3" />
          <h1 className="text-lg font-semibold text-gray-900">Zugang nicht gefunden</h1>
          <p className="text-gray-500 text-sm mt-1">Dieser Link ist ungültig oder wurde deaktiviert.</p>
        </div>
      </div>
    );
  }

  // Passwort-Ansicht
  if (!betriebToken) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-50 p-4">
        <div className="bg-white rounded-2xl shadow-lg p-8 max-w-sm w-full">
          <div className="text-center mb-6">
            <div className="h-12 w-12 rounded-full bg-primary-100 flex items-center justify-center mx-auto mb-3">
              <Lock className="h-6 w-6 text-primary-600" />
            </div>
            <h1 className="text-xl font-bold text-gray-900">{betriebName || "Betrieb-Portal"}</h1>
            <p className="text-gray-500 text-sm mt-1">Bitte Passwort eingeben, um Ihre Kandidaten zu sehen.</p>
          </div>
          <form onSubmit={submit} className="space-y-3">
            <input
              type="password"
              autoFocus
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Passwort"
              className="input-field w-full"
            />
            {authError && <p className="text-sm text-red-600">{authError}</p>}
            <button type="submit" disabled={authing || !password} className="btn-primary w-full disabled:opacity-50">
              {authing ? <Loader2 className="h-5 w-5 animate-spin mx-auto" /> : "Anmelden"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  // Daten-Ansicht
  const GERMAN_RANK: Record<string, number> = { a1: 1, a2: 2, b1: 3, b2: 4, c1: 5, c2: 6, native: 7 };
  const tsOf = (iso: string | null) => (iso ? new Date(iso).getTime() || 0 : 0);
  const natLabel = (s: Student) => (s.nationality != null ? getNationalityLabel(s.nationality, "de") || "" : "");
  const posLabel = (s: Student) => (s.position_type ? POSITION_LABELS[s.position_type] || s.position_type : "");

  const allStudents = data?.students || [];
  const statusOptions = Array.from(
    new Map(allStudents.filter((s) => s.status).map((s) => [s.status as string, s.status_label || (s.status as string)])).entries()
  ).sort((a, b) => statusRank(a[0]) - statusRank(b[0]));

  // Vorhandene Arten-Gruppen (mit Anzahl) für die Tab-Leiste.
  const groupCounts = allStudents.reduce<Record<string, number>>((acc, s) => {
    const k = posGroupKey(s.position_type);
    acc[k] = (acc[k] || 0) + 1;
    return acc;
  }, {});
  const presentGroups = POS_GROUP_ORDER.filter((k) => groupCounts[k] > 0);
  // Falls der aktive Tab keine Kandidaten (mehr) hat, auf "Alle" zurückfallen.
  const activePosTab = posTab && groupCounts[posTab] > 0 ? posTab : "";

  const q = query.trim().toLowerCase();
  const students = allStudents
    .filter((s) => !activePosTab || posGroupKey(s.position_type) === activePosTab)
    .filter((s) => !statusFilter || s.status === statusFilter)
    .filter((s) => !q || `${s.name} ${natLabel(s)} ${s.field_of_study || ""} ${s.profession || ""}`.toLowerCase().includes(q))
    .sort((a, b) => {
      const d = sort.dir;
      // Fehlende Werte immer ans Ende
      const cmpNum = (x: number, y: number, missX: boolean, missY: boolean) =>
        missX && missY ? 0 : missX ? 1 : missY ? -1 : (x - y) * d;
      let r = 0;
      switch (sort.key) {
        case "name": r = (a.name || "").localeCompare(b.name || "") * d; break;
        case "nationality": r = natLabel(a).localeCompare(natLabel(b)) * d; break;
        case "status": r = (statusRank(a.status) - statusRank(b.status)) * d; break;
        case "position": r = posLabel(a).localeCompare(posLabel(b)) * d; break;
        case "semester": r = cmpNum(tsOf(a.semester_break_start), tsOf(b.semester_break_start), !a.semester_break_start, !b.semester_break_start); break;
        case "travel": r = cmpNum(tsOf(a.travel_date), tsOf(b.travel_date), !a.travel_date, !b.travel_date); break;
        case "german": r = cmpNum(GERMAN_RANK[a.german_level || ""] || 0, GERMAN_RANK[b.german_level || ""] || 0, !a.german_level, !b.german_level); break;
        case "docs": r = (a.documents.length - b.documents.length) * d; break;
      }
      return r !== 0 ? r : (a.name || "").localeCompare(b.name || "");
    });

  const renderTh = ({ k, label, className = "" }: { k: SortKey; label: string; className?: string }) => (
    <th className={`px-3 py-2.5 text-left text-xs font-semibold text-gray-600 uppercase tracking-wide whitespace-nowrap ${className}`}>
      <button onClick={() => toggleSort(k)} className="inline-flex items-center gap-1 hover:text-primary-700">
        {label}
        {sort.key === k
          ? (sort.dir === 1 ? <ArrowUp className="h-3.5 w-3.5" /> : <ArrowDown className="h-3.5 w-3.5" />)
          : <ArrowUpDown className="h-3.5 w-3.5 text-gray-300" />}
      </button>
    </th>
  );

  // Aufgeklappter Detail-Inhalt (Infos + Unterlagen + Upload) – von Tabelle (Desktop)
  // und Karte (Mobil) gemeinsam genutzt.
  const licenseLabel = (s: Student): string | null => {
    if (s.has_drivers_license) return s.drivers_license_classes ? `Ja (${s.drivers_license_classes})` : "Ja";
    if (s.has_drivers_license === false) return "Nein";
    return null;
  };

  const renderStudentDetails = (s: Student) => {
    const age = ageFrom(s.date_of_birth);
    const rows: { label: string; value: string | null; highlight?: boolean }[] = [
      { label: "Alter", value: age != null ? `${age} Jahre` : null },
      { label: "Adresse", value: s.address, highlight: true },
      { label: "Führerschein", value: licenseLabel(s) },
      { label: "Studium seit", value: fmtDate(s.studying_since) },
      { label: "Beruf/Qualifikation", value: s.profession },
      { label: "Berufserfahrung", value: s.work_experience_years ? `${s.work_experience_years} Jahre` : null },
      { label: "Deutsch", value: langLabel(s.german_level) },
      { label: "Englisch", value: langLabel(s.english_level) },
      { label: "Semesterferien", value: fmtRange(s.semester_break_start, s.semester_break_end), highlight: true },
      { label: "Verfügbar", value: fmtRange(s.available_from, s.available_until) },
      { label: "Reisedatum", value: fmtDate(s.travel_date), highlight: true },
    ];
    const hasAny = rows.some((r) => r.value);
    return (
      <div className="grid md:grid-cols-2 gap-6 pt-3">
        <div>
          <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-2">Infos</p>
          {hasAny ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1.5">
              {rows.map((r) => <InfoRow key={r.label} label={r.label} value={r.value} highlight={r.highlight} />)}
            </div>
          ) : (
            <p className="text-sm text-gray-400">Keine weiteren Angaben hinterlegt.</p>
          )}
        </div>
        <div>
          <div className="flex items-center justify-between gap-2 mb-2">
            <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide">Freigegebene Unterlagen</p>
            {s.documents.length > 0 && (
              <button
                onClick={(e) => { e.stopPropagation(); downloadStudentZip(s); }}
                disabled={zipLoading.has(s.request_id)}
                className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-lg border border-gray-200 bg-white hover:border-primary-400 hover:bg-primary-50 transition text-gray-700 disabled:opacity-50"
              >
                {zipLoading.has(s.request_id) ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileDown className="h-3.5 w-3.5" />}
                Alle als ZIP
              </button>
            )}
          </div>
          {s.documents.length === 0 ? (
            <p className="text-sm text-gray-400">Noch keine Unterlagen freigegeben.</p>
          ) : (
            <div className="divide-y divide-gray-100 border border-gray-200 rounded-lg bg-white">
              {s.documents.map((d) => (
                <div key={d.id} className="w-full flex items-center gap-2 px-3 py-2 hover:bg-primary-50 transition">
                  <button
                    onClick={(e) => { e.stopPropagation(); openDoc(d.id); }}
                    className="flex items-center gap-2 flex-1 min-w-0 text-left"
                  >
                    <FileText className="h-4 w-4 text-gray-400 shrink-0" />
                    <span className="flex flex-col min-w-0 flex-1">
                      <span className="truncate font-medium text-gray-800">{docTypeLabel(d.type) || d.name}</span>
                      {docTypeLabel(d.type) && (
                        <span className="truncate text-xs text-gray-400">{d.name}</span>
                      )}
                    </span>
                    <Download className="h-4 w-4 text-gray-400 shrink-0" />
                  </button>
                  {d.uploaded_by_betrieb && (
                    <>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-600 border border-indigo-100 shrink-0 inline-flex items-center gap-1">
                        <Building2 className="h-3 w-3" /> von Ihnen
                      </span>
                      <button
                        onClick={(e) => { e.stopPropagation(); deleteDoc(s.request_id, d.id, d.name); }}
                        disabled={deleting === d.id}
                        title="Löschen"
                        className="shrink-0 p-1 rounded text-gray-400 hover:text-red-600 hover:bg-red-50 transition disabled:opacity-50"
                      >
                        {deleting === d.id ? <Loader2 className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />}
                      </button>
                    </>
                  )}
                </div>
              ))}
            </div>
          )}

          {data?.can_upload_documents && (
            <div className="mt-3 border-t border-gray-100 pt-3">
              <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-2 flex items-center gap-1.5">
                <Upload className="h-3.5 w-3.5" /> Unterlagen hochladen
              </p>
              <div className="flex flex-wrap gap-2">
                {(data.upload_types || []).map((ut) => {
                  const key = `${s.request_id}:${ut.value}`;
                  const busy = uploading === key;
                  const done = s.documents.some((d) => d.uploaded_by_betrieb && d.type === ut.value);
                  return (
                    <label
                      key={ut.value}
                      onClick={(e) => e.stopPropagation()}
                      className={`inline-flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg border transition text-gray-700 ${busy ? "opacity-60 cursor-wait border-gray-200 bg-white" : "cursor-pointer border-gray-200 bg-white hover:border-primary-400 hover:bg-primary-50"}`}
                    >
                      {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5 text-gray-400" />}
                      {done ? `${ut.label} ersetzen` : ut.label}
                      <input
                        type="file"
                        accept="application/pdf,.pdf"
                        className="hidden"
                        disabled={busy}
                        onClick={(e) => e.stopPropagation()}
                        onChange={(e) => {
                          const f = e.target.files?.[0];
                          if (f) uploadDoc(s.request_id, ut.value, f);
                          e.target.value = "";
                        }}
                      />
                    </label>
                  );
                })}
              </div>
              <p className="mt-1.5 text-[11px] text-gray-400">Nur PDF. Arbeitsvertrag und Wohnungsbestätigung einzeln – oder beides zusammen in einem Dokument.</p>
            </div>
          )}
        </div>
      </div>
    );
  };

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b">
        <div className="max-w-7xl mx-auto px-4 py-4 flex items-center gap-3">
          <ShieldCheck className="h-6 w-6 text-primary-600" />
          <div>
            <h1 className="font-bold text-gray-900 leading-tight">{betriebName || "Betrieb-Portal"}</h1>
            <p className="text-xs text-gray-500">Ihre vermittelten Kandidaten</p>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 py-6">
        <div className="flex items-center justify-between gap-3 mb-4 flex-wrap">
          <div className="flex items-center gap-2 text-sm text-gray-500">
            <Users className="h-4 w-4" />
            {students.length === allStudents.length
              ? `${allStudents.length} ${allStudents.length === 1 ? "Kandidat" : "Kandidaten"}`
              : `${students.length} von ${allStudents.length} Kandidaten`}
          </div>
          {allStudents.length > 0 && (
            <div className="flex items-center gap-2 flex-wrap w-full sm:w-auto">
              <div className="relative flex-1 min-w-[140px] sm:flex-none">
                <Search className="h-4 w-4 text-gray-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Suchen…"
                  className="text-sm border border-gray-200 rounded-lg pl-8 pr-3 py-1.5 bg-white w-full sm:w-44 focus:ring-2 focus:ring-primary-500 outline-none"
                />
              </div>
              <div className="relative">
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="appearance-none text-sm border border-gray-200 rounded-lg pl-2.5 pr-8 py-1.5 bg-white cursor-pointer focus:ring-2 focus:ring-primary-500 outline-none"
                >
                  <option value="">Alle Status</option>
                  {statusOptions.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
                <ChevronDown className="h-4 w-4 text-gray-400 absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none" />
              </div>
              <button
                onClick={() => setExpanded(expanded.size > 0 ? new Set() : new Set(students.map((s) => s.request_id)))}
                className="text-sm px-3 py-1.5 rounded-lg border border-gray-200 bg-white hover:bg-gray-50 text-gray-700"
              >
                {expanded.size > 0 ? "Alle zuklappen" : "Alle aufklappen"}
              </button>
              <button
                onClick={exportCsv}
                className="inline-flex items-center gap-2 text-sm px-3 py-1.5 rounded-lg border border-gray-200 bg-white hover:border-primary-400 hover:bg-primary-50 transition text-gray-700"
              >
                <FileSpreadsheet className="h-4 w-4 text-green-600" />
                CSV-Export
              </button>
            </div>
          )}
        </div>

        {presentGroups.length > 1 && (
          <div className="flex items-center gap-1 mb-4 border-b border-gray-200 overflow-x-auto">
            <button
              onClick={() => setPosTab("")}
              className={`px-4 py-2 text-sm font-medium whitespace-nowrap border-b-2 -mb-px transition ${
                activePosTab === ""
                  ? "border-primary-600 text-primary-700"
                  : "border-transparent text-gray-500 hover:text-gray-700"
              }`}
            >
              Alle <span className="text-xs text-gray-400">({allStudents.length})</span>
            </button>
            {presentGroups.map((k) => (
              <button
                key={k}
                onClick={() => setPosTab(k)}
                className={`px-4 py-2 text-sm font-medium whitespace-nowrap border-b-2 -mb-px transition ${
                  activePosTab === k
                    ? "border-primary-600 text-primary-700"
                    : "border-transparent text-gray-500 hover:text-gray-700"
                }`}
              >
                {POS_GROUP_LABELS[k]} <span className="text-xs text-gray-400">({groupCounts[k]})</span>
              </button>
            ))}
          </div>
        )}

        {allStudents.length === 0 ? (
          <div className="bg-white rounded-xl border p-8 text-center text-gray-500">
            Aktuell sind Ihnen keine Kandidaten zugeordnet.
          </div>
        ) : (
          <>
          {/* Desktop/Tablet: Tabelle */}
          <div className="hidden md:block bg-white rounded-xl border overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="w-8" />
                  {renderTh({ k: "name", label: "Name" })}
                  {renderTh({ k: "nationality", label: "Nationalität" })}
                  {renderTh({ k: "position", label: "Stellenart" })}
                  {renderTh({ k: "german", label: "Deutsch" })}
                  {renderTh({ k: "semester", label: "Semesterferien" })}
                  {renderTh({ k: "travel", label: "Reisedatum" })}
                  {renderTh({ k: "docs", label: "Unterlagen" })}
                  {renderTh({ k: "status", label: "Status" })}
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {students.length === 0 && (
                  <tr><td colSpan={9} className="px-3 py-8 text-center text-gray-400">Keine Treffer für Suche/Filter.</td></tr>
                )}
                {students.map((s) => {
                  const isOpen = expanded.has(s.request_id);
                  return (
                    <Fragment key={s.request_id}>
                      <tr
                        onClick={() => toggleStudent(s.request_id)}
                        className={`cursor-pointer hover:bg-gray-50 ${isOpen ? "bg-primary-50/40" : ""}`}
                      >
                        <td className="pl-3 py-3">
                          <ChevronDown className={`h-4 w-4 text-gray-400 transition-transform ${isOpen ? "" : "-rotate-90"}`} />
                        </td>
                        <td className="px-3 py-3 font-medium text-gray-900 whitespace-nowrap">
                          {s.name}
                          {s.worked_here_before && (
                            <span className="ml-2 text-[10px] px-1.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 align-middle">War bereits bei Ihnen</span>
                          )}
                        </td>
                        <td className="px-3 py-3 text-gray-600 whitespace-nowrap">{natLabel(s) || "—"}</td>
                        <td className="px-3 py-3 text-gray-600 whitespace-nowrap">{posLabel(s) || "—"}</td>
                        <td className="px-3 py-3 text-gray-600">{langLabel(s.german_level) || "—"}</td>
                        <td className="px-3 py-3 text-gray-600 whitespace-nowrap">{fmtRange(s.semester_break_start, s.semester_break_end) || "—"}</td>
                        <td className="px-3 py-3 text-gray-600 whitespace-nowrap">{fmtDate(s.travel_date) || "—"}</td>
                        <td className="px-3 py-3 text-gray-600">
                          {s.documents.length > 0 ? (
                            <span className="inline-flex items-center gap-1"><FileText className="h-3.5 w-3.5 text-gray-400" />{s.documents.length}</span>
                          ) : "—"}
                        </td>
                        <td className="px-3 py-3">
                          <span className={`text-xs px-2.5 py-1 rounded-full border whitespace-nowrap ${statusPill(s.status)}`}>
                            {s.status_label || "—"}
                          </span>
                        </td>
                      </tr>
                      {isOpen && (
                        <tr className="bg-gray-50/60">
                          <td />
                          <td colSpan={8} className="px-3 pt-0 pb-5">
                            {renderStudentDetails(s)}
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Mobil: Karten (intuitiver als eine breite Tabelle) */}
          <div className="md:hidden space-y-3">
            {students.length === 0 ? (
              <div className="bg-white rounded-xl border p-6 text-center text-gray-400 text-sm">Keine Treffer für Suche/Filter.</div>
            ) : students.map((s) => {
              const isOpen = expanded.has(s.request_id);
              return (
                <div key={s.request_id} className="bg-white rounded-xl border overflow-hidden">
                  <button
                    onClick={() => toggleStudent(s.request_id)}
                    className="w-full flex items-start gap-2 p-3 text-left"
                  >
                    <ChevronDown className={`h-4 w-4 text-gray-400 mt-0.5 shrink-0 transition-transform ${isOpen ? "" : "-rotate-90"}`} />
                    <div className="flex-1 min-w-0">
                      <div className="flex items-start justify-between gap-2">
                        <span className="font-semibold text-gray-900 break-words">{s.name}</span>
                        <span className={`text-[11px] px-2 py-0.5 rounded-full border whitespace-nowrap shrink-0 ${statusPill(s.status)}`}>
                          {s.status_label || "—"}
                        </span>
                      </div>
                      {s.worked_here_before && (
                        <div className="mt-1">
                          <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">War bereits bei Ihnen</span>
                        </div>
                      )}
                      <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-gray-500">
                        {natLabel(s) && <span>{natLabel(s)}</span>}
                        {posLabel(s) && <span>{posLabel(s)}</span>}
                        {langLabel(s.german_level) && <span>Deutsch {langLabel(s.german_level)}</span>}
                        {fmtRange(s.semester_break_start, s.semester_break_end) && <span>{fmtRange(s.semester_break_start, s.semester_break_end)}</span>}
                        {s.documents.length > 0 && (
                          <span className="inline-flex items-center gap-1"><FileText className="h-3 w-3 text-gray-400" />{s.documents.length} Unterlagen</span>
                        )}
                      </div>
                    </div>
                  </button>
                  {isOpen && (
                    <div className="px-3 pb-4 border-t border-gray-100">
                      {renderStudentDetails(s)}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
          </>
        )}
      </main>
    </div>
  );
}
