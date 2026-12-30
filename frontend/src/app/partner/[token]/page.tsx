"use client";

import { useState, useEffect, useCallback, useMemo, useRef, type MouseEvent as ReactMouseEvent } from "react";
import { useParams } from "next/navigation";
import { useTranslation } from "react-i18next";
import { partnerAPI } from "@/lib/api";
import ExcelImportPanel from "./ExcelImportPanel";
import DocumentImportPanel from "./DocumentImportPanel";
import {
  CheckCircle2, XCircle, Clock, Users, FileText,
  Filter, Loader2, AlertCircle, ChevronDown, ChevronUp,
  ClipboardList, Shield, Lock, Calendar, Plus, Trash2, Pencil, Save, X, Upload,
  Search, Download
} from "lucide-react";
import {
  PartnerLang, PartnerLangProvider, usePartnerT, makePartnerT,
  dateLocale, posLabel,
} from "./i18n";

interface DocCheck {
  type: string;
  label: string;
  uploaded: boolean;
}

interface ApplicantEntry {
  applicant_id: number;
  first_name: string;
  last_name: string;
  email: string | null;
  editable_by_partner?: boolean;
  has_password?: boolean;
  position_type: string | null;
  position_type_label: string | null;
  registered_at: string | null;
  gender?: string | null;
  gender_label?: string | null;
  salutation?: string | null;
  date_of_birth?: string | null;
  place_of_birth?: string | null;
  studying_since?: string | null;
  address?: string | null;
  street?: string | null;
  house_number?: string | null;
  postal_code?: string | null;
  city?: string | null;
  country?: string | null;
  semester_break_start?: string | null;
  semester_break_end?: string | null;
  has_drivers_license?: boolean | null;
  drivers_license_classes?: string | null;
  has_job_request: boolean;
  job_request_id: number | null;
  job_request_created_at: string | null;
  job_request_status: string | null;
  job_request_status_label: string | null;
  job_request_status_color: string | null;
  public_status?: string | null;
  travel_date?: string | null;
  docs_required_total: number;
  docs_required_uploaded: number;
  docs_complete: boolean;
  doc_checklist_required: DocCheck[];
  doc_checklist_optional: DocCheck[];
  total_docs_uploaded: number;
  shared_documents?: SharedDoc[];
  employer_wish_id?: number | null;
  employer_wish_name?: string | null;
}

interface EmployerOption { id: number; name: string; }

interface SharedDoc {
  id: number;
  label: string;
  original_name: string;
  uploaded_at: string | null;
}

interface PartnerData {
  partner_name: string;
  total_applicants: number;
  commissioned_count: number;
  docs_complete_count: number;
  can_add_students?: boolean;
  can_edit_students?: boolean;
  can_add_interview_candidates?: boolean;
  can_import_students?: boolean;
  import_template?: string;
  import_template_label?: string;
  can_import_documents?: boolean;
  employer_options?: EmployerOption[];
  applicants: ApplicantEntry[];
}

interface InterviewCandidate {
  id: number;
  first_name: string;
  last_name: string;
  german_level?: string | null;
  english_level?: string | null;
  notes?: string | null;
  interview_done: boolean;
  interview_date?: string | null;
  has_cv?: boolean;
  cv_filename?: string | null;
}

const statusColors: Record<string, string> = {
  yellow: "bg-yellow-100 text-yellow-800 border-yellow-200",
  blue: "bg-blue-100 text-blue-800 border-blue-200",
  green: "bg-green-100 text-green-800 border-green-200",
  red: "bg-red-100 text-red-800 border-red-200",
  purple: "bg-purple-100 text-purple-800 border-purple-200",
  indigo: "bg-indigo-100 text-indigo-800 border-indigo-200",
  orange: "bg-orange-100 text-orange-800 border-orange-200",
  gray: "bg-gray-100 text-gray-800 border-gray-200",
};

// DE/EN-Sprachumschalter (seitenlokal).
function LangToggle({ lang, setLang }: { lang: PartnerLang; setLang: (l: PartnerLang) => void }) {
  return (
    <div className="inline-flex rounded-lg border border-gray-200 overflow-hidden text-xs font-semibold">
      {(["de", "en"] as PartnerLang[]).map((l) => (
        <button
          key={l}
          type="button"
          onClick={() => setLang(l)}
          className={`px-2.5 py-1 transition-colors ${
            lang === l ? "bg-blue-600 text-white" : "bg-white text-gray-600 hover:bg-gray-50"
          }`}
          aria-pressed={lang === l}
        >
          {l.toUpperCase()}
        </button>
      ))}
    </div>
  );
}

function DocBadge({ doc }: { doc: DocCheck }) {
  return (
    <span
      className={`inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full border ${
        doc.uploaded
          ? "bg-green-50 text-green-700 border-green-200"
          : "bg-red-50 text-red-600 border-red-200"
      }`}
    >
      {doc.uploaded ? (
        <CheckCircle2 className="h-3 w-3" />
      ) : (
        <XCircle className="h-3 w-3" />
      )}
      {doc.label}
    </span>
  );
}

function ApplicantRow({ entry, onFillProfile, canEditStudents, token, settableStatuses, onStatusChanged, employerOptions, onWishChanged }: { entry: ApplicantEntry; onFillProfile: (id: number) => void; canEditStudents?: boolean; token: string; settableStatuses?: { value: string; label: string; color: string }[]; onStatusChanged?: () => void; employerOptions?: EmployerOption[]; onWishChanged?: (applicantId: number, id: number | null, name: string | null) => void }) {
  const { t, lang } = usePartnerT();
  const [expanded, setExpanded] = useState(false);
  const sharedDocsRef = useRef<HTMLDivElement>(null);
  const jumpToSharedDocs = (e: ReactMouseEvent) => {
    e.stopPropagation();
    setExpanded(true);
    // nach dem Aufklappen zum Abschnitt scrollen
    setTimeout(() => sharedDocsRef.current?.scrollIntoView({ behavior: "smooth", block: "center" }), 50);
  };
  const [savingStatus, setSavingStatus] = useState(false);
  const [travelDate, setTravelDate] = useState(entry.travel_date || "");

  const [wishId, setWishId] = useState<number | null>(entry.employer_wish_id ?? null);
  const [wishName, setWishName] = useState<string | null>(entry.employer_wish_name ?? null);
  const [savingWish, setSavingWish] = useState(false);
  const changeWish = async (value: string) => {
    const id = value ? Number(value) : null;
    setSavingWish(true);
    try {
      const r = await partnerAPI.setEmployerWish(token, entry.applicant_id, id);
      setWishId(r.data.employer_wish_id ?? null);
      setWishName(r.data.employer_wish_name ?? null);
      onWishChanged?.(entry.applicant_id, r.data.employer_wish_id ?? null, r.data.employer_wish_name ?? null);
    } catch {
      alert(t("employerWishSaveError"));
    } finally {
      setSavingWish(false);
    }
  };
  // Aktueller Wunsch, auch falls IJP ihn inzwischen aus der Liste genommen hat
  const wishOptions = [...(employerOptions || [])];
  if (wishId && !wishOptions.some((o) => o.id === wishId)) wishOptions.push({ id: wishId, name: wishName || `#${wishId}` });

  const settableValues = (settableStatuses || []).map((s) => s.value);
  const currentStatus = entry.public_status && settableValues.includes(entry.public_status) ? entry.public_status : "";
  const changeStatus = async (value: string, td?: string) => {
    setSavingStatus(true);
    try {
      await partnerAPI.setApplicantStatus(token, entry.applicant_id, value, td);
      onStatusChanged?.();
    } catch {
      alert(t("statusSaveError"));
    } finally {
      setSavingStatus(false);
    }
  };

  // Von IJP für den Partner bereitgestellte Unterlagen herunterladen.
  const downloadSharedDoc = async (doc: SharedDoc) => {
    try {
      const res = await partnerAPI.downloadSharedDocument(token, doc.id);
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = doc.original_name || "dokument.pdf";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch { alert(t("docLoadFailed")); }
  };

  const formatDate = (d: string | null) => {
    if (!d) return "–";
    return new Date(d).toLocaleDateString(dateLocale(lang), {
      day: "2-digit", month: "2-digit", year: "numeric",
    });
  };

  return (
    <div className="border border-gray-200 rounded-xl overflow-hidden">
      {/* Hauptzeile */}
      <div
        className="flex items-center gap-4 p-4 bg-white hover:bg-gray-50 cursor-pointer transition-colors"
        onClick={() => setExpanded(!expanded)}
      >
        {/* Name */}
        <div className="w-40 shrink-0">
          <p className="font-semibold text-gray-900">
            {entry.first_name} {entry.last_name}
          </p>
          {entry.email && (
            <p className="text-xs text-gray-500 truncate" title={entry.email}>{entry.email}</p>
          )}
          {entry.position_type_label && (
            <p className="text-xs text-gray-500">{posLabel(t, entry.position_type, entry.position_type_label)}</p>
          )}
          {entry.editable_by_partner ? (
            <button
              type="button"
              onClick={(e) => { e.stopPropagation(); onFillProfile(entry.applicant_id); }}
              className="mt-1 text-xs text-blue-600 hover:underline font-medium"
            >
              {t("fillProfile")}
            </button>
          ) : (
            <p className="mt-1 text-xs text-gray-400">
              {canEditStudents === false
                ? t("editNotEnabled")
                : t("hasOwnPassword")}
            </p>
          )}
        </div>

        {/* IJP Auftrag */}
        <div className="w-44 shrink-0">
          {entry.has_job_request ? (
            <div>
              <p className="text-xs text-gray-500">{t("commissionedOn")}</p>
              <p className="text-sm font-medium text-gray-800">
                {formatDate(entry.job_request_created_at)}
              </p>
            </div>
          ) : (
            <span className="inline-flex items-center gap-1 text-xs text-gray-400 bg-gray-100 px-2 py-1 rounded-full">
              <Clock className="h-3 w-3" />
              {t("notCommissioned")}
            </span>
          )}
        </div>

        {/* Status */}
        <div className="w-44 shrink-0">
          {entry.job_request_status_label ? (
            <span
              className={`inline-block max-w-full text-xs leading-snug px-2.5 py-1 rounded-xl border font-medium hyphens-none break-words ${
                statusColors[entry.job_request_status_color ?? "gray"] ?? statusColors.gray
              }`}
            >
              {entry.job_request_status_label}
            </span>
          ) : (
            <span className="text-xs text-gray-400">–</span>
          )}
        </div>

        {/* Wunsch-Arbeitgeber (direkt in der Zeile wählbar) */}
        {(employerOptions?.length ?? 0) > 0 && (
          <div className="w-52 shrink-0" onClick={(e) => e.stopPropagation()}>
            <p className="md:hidden text-xs text-gray-500 mb-0.5">{t("employerWish")}</p>
            <div className="relative">
              <select
                value={wishId ?? ""}
                disabled={savingWish}
                onChange={(e) => changeWish(e.target.value)}
                title={wishName || t("employerWishHint")}
                className={`appearance-none w-full truncate border rounded-lg pl-2.5 pr-7 py-1.5 text-xs cursor-pointer focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none disabled:opacity-50 ${wishId ? "bg-blue-50 border-blue-200 text-blue-800 font-medium" : "bg-white border-gray-300 text-gray-500"}`}
              >
                <option value="">{t("employerWishNone")}</option>
                {wishOptions.map((o) => (
                  <option key={o.id} value={o.id}>{o.name}</option>
                ))}
              </select>
              {savingWish ? (
                <Loader2 className="h-3.5 w-3.5 text-blue-600 animate-spin absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none" />
              ) : (
                <ChevronDown className={`h-3.5 w-3.5 absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none ${wishId ? "text-blue-500" : "text-gray-400"}`} />
              )}
            </div>
          </div>
        )}

        {/* Dokumente */}
        <div className="flex-1">
          <div className="flex items-center gap-2">
            {entry.docs_required_total === 0 ? (
              <span className="text-xs text-gray-400">{t("noRequirements")}</span>
            ) : (
              <>
                <div className="flex-1 max-w-32 h-2 bg-gray-200 rounded-full overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all ${
                      entry.docs_complete ? "bg-green-500" : "bg-amber-400"
                    }`}
                    style={{
                      width: `${(entry.docs_required_uploaded / entry.docs_required_total) * 100}%`,
                    }}
                  />
                </div>
                <span className="text-xs text-gray-600 whitespace-nowrap">
                  {t("requiredShort", { done: entry.docs_required_uploaded, total: entry.docs_required_total })}
                </span>
                {entry.docs_complete ? (
                  <CheckCircle2 className="h-4 w-4 text-green-500 shrink-0" />
                ) : (
                  <XCircle className="h-4 w-4 text-red-400 shrink-0" />
                )}
              </>
            )}
            {entry.shared_documents && entry.shared_documents.length > 0 && (
              <button
                type="button"
                onClick={jumpToSharedDocs}
                title={t("ijpProvidedDocs")}
                className="ml-1 inline-flex items-center gap-1 text-[11px] font-medium text-blue-700 bg-blue-50 border border-blue-100 hover:bg-blue-100 hover:border-blue-300 rounded-full px-2 py-0.5 whitespace-nowrap cursor-pointer"
              >
                <Download className="h-3 w-3" />
                {t("fromIjp", { count: entry.shared_documents.length })}
              </button>
            )}
          </div>
        </div>

        {/* Expand Icon */}
        <div className="shrink-0 text-gray-400">
          {expanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </div>
      </div>

      {/* Detail-Dokumente */}
      {expanded && (
        <div className="border-t border-gray-100 bg-gray-50 p-4">
          {entry.has_drivers_license != null && (
            <div className="mb-4 pb-4 border-b border-gray-100">
              <p className="text-xs font-semibold text-gray-600 mb-1">{t("driversLicense")}</p>
              <p className="text-sm text-gray-800">
                {entry.has_drivers_license
                  ? `${t("driversLicenseYes")}${entry.drivers_license_classes ? ` (${entry.drivers_license_classes})` : ""}`
                  : t("driversLicenseNo")}
              </p>
            </div>
          )}
          {/* Status an IJP melden (Botschaft/Visum/Reise) */}
          {entry.has_job_request && settableStatuses && settableStatuses.length > 0 && (
            <div className="mb-4 pb-4 border-b border-gray-100">
              <p className="text-xs font-semibold text-gray-600 mb-1">{t("reportStatus")}</p>
              <p className="text-xs text-gray-400 mb-2">{t("reportStatusHint")}</p>
              <div className="flex items-center gap-2">
                <div className="relative">
                  <select
                    value={currentStatus}
                    disabled={savingStatus}
                    onChange={(e) => changeStatus(e.target.value, e.target.value === "travel_dates_set" ? (travelDate || undefined) : undefined)}
                    className="appearance-none border border-gray-300 rounded-lg pl-3 pr-8 py-1.5 text-sm bg-white cursor-pointer focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none disabled:opacity-50"
                  >
                    <option value="">{t("statusNone")}</option>
                    {settableStatuses.map((s) => (
                      <option key={s.value} value={s.value}>{s.label}</option>
                    ))}
                  </select>
                  <ChevronDown className="h-4 w-4 text-gray-400 absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none" />
                </div>
                {savingStatus && <Loader2 className="h-4 w-4 text-blue-600 animate-spin" />}
              </div>
              {currentStatus === "travel_dates_set" && (
                <div className="mt-2 flex items-center gap-2">
                  <label className="text-xs text-gray-500">{t("travelDateLabel")}:</label>
                  <input
                    type="date"
                    value={travelDate ? travelDate.slice(0, 10) : ""}
                    disabled={savingStatus}
                    onChange={(e) => { setTravelDate(e.target.value); changeStatus("travel_dates_set", e.target.value || undefined); }}
                    className="border border-gray-300 rounded-lg px-2.5 py-1 text-sm bg-white focus:ring-2 focus:ring-blue-500 outline-none disabled:opacity-50"
                  />
                </div>
              )}
            </div>
          )}
          {entry.doc_checklist_required.length > 0 && (
            <div className="mb-3">
              <p className="text-xs font-semibold text-gray-600 mb-2">{t("requiredDocuments")}</p>
              <div className="flex flex-wrap gap-2">
                {entry.doc_checklist_required.map((doc) => (
                  <DocBadge key={doc.type} doc={doc} />
                ))}
              </div>
            </div>
          )}
          {entry.doc_checklist_optional.length > 0 && (
            <div>
              <p className="text-xs font-semibold text-gray-600 mb-2">{t("optionalDocuments")}</p>
              <div className="flex flex-wrap gap-2">
                {entry.doc_checklist_optional.map((doc) => (
                  <DocBadge key={doc.type} doc={doc} />
                ))}
              </div>
            </div>
          )}
          {entry.doc_checklist_required.length === 0 &&
            entry.doc_checklist_optional.length === 0 && (
              <p className="text-sm text-gray-400">
                {t("noDocRequirements")}
              </p>
            )}

          {/* Von IJP bereitgestellte Unterlagen (Download) */}
          {entry.shared_documents && entry.shared_documents.length > 0 && (
            <div ref={sharedDocsRef} className="mt-4 pt-4 border-t border-gray-100 scroll-mt-24">
              <p className="text-xs font-semibold text-gray-600 mb-2">{t("ijpProvidedDocs")}</p>
              <div className="space-y-1.5">
                {entry.shared_documents.map((doc) => (
                  <div key={doc.id} className="flex items-center justify-between gap-2 p-2 bg-blue-50 border border-blue-100 rounded-lg">
                    <div className="min-w-0">
                      <p className="text-sm text-gray-800 truncate">{doc.label}</p>
                      <p className="text-xs text-gray-500 truncate">{doc.original_name}</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => downloadSharedDoc(doc)}
                      className="shrink-0 inline-flex items-center gap-1 text-xs font-medium text-white bg-blue-600 hover:bg-blue-700 px-2.5 py-1.5 rounded-lg"
                    >
                      {t("download")}
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

const LANG_LEVELS = ["", "A1", "A2", "B1", "B2", "C1", "C2", "Muttersprache"];
const EMPTY_CAND = { first_name: "", last_name: "", german_level: "", english_level: "", notes: "", interview_done: false, interview_date: "" };

function InterviewCandidatesSection({ token }: { token: string }) {
  const { t, lang } = usePartnerT();
  const [list, setList] = useState<InterviewCandidate[]>([]);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [editId, setEditId] = useState<number | null>(null);
  const [form, setForm] = useState({ ...EMPTY_CAND });
  const [cvFile, setCvFile] = useState<File | null>(null);

  // Sprachniveau-Label (Wert bleibt unverändert, nur Anzeige übersetzt).
  const lvl = (l: string) => (l === "Muttersprache" ? t("native") : l);

  const load = useCallback(async () => {
    try {
      const res = await partnerAPI.listInterviewCandidates(token);
      setList(res.data.candidates || []);
    } catch {
      /* Freigabe evtl. entzogen – Abschnitt bleibt leer */
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => { load(); }, [load]);

  const resetForm = () => { setForm({ ...EMPTY_CAND }); setEditId(null); setShowForm(false); setCvFile(null); };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.first_name.trim() || !form.last_name.trim()) { alert(t("nameRequired")); return; }
    setSaving(true);
    try {
      const payload = { ...form, interview_date: form.interview_date || "" };
      if (editId) {
        await partnerAPI.updateInterviewCandidate(token, editId, payload);
        if (cvFile) await uploadCvFor(editId, cvFile);
      } else {
        const res = await partnerAPI.createInterviewCandidate(token, payload);
        if (cvFile && res?.data?.id) await uploadCvFor(res.data.id, cvFile);
      }
      resetForm();
      load();
    } catch (err: unknown) {
      alert((err as { response?: { data?: { detail?: string } } })?.response?.data?.detail || t("couldNotSave"));
    } finally {
      setSaving(false);
    }
  };

  const openCv = async (id: number) => {
    try {
      const res = await partnerAPI.downloadInterviewCandidateCv(token, id);
      const url = URL.createObjectURL(res.data);
      window.open(url, "_blank");
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch { alert(t("cvLoadFailed")); }
  };

  const uploadCvFor = async (id: number, file: File) => {
    if (!file.name.toLowerCase().endsWith(".pdf")) { alert(t("onlyPdf")); return; }
    const fd = new FormData();
    fd.append("file", file);
    try { await partnerAPI.uploadInterviewCandidateCv(token, id, fd); load(); }
    catch (err: unknown) { alert((err as { response?: { data?: { detail?: string } } })?.response?.data?.detail || t("uploadFailed")); }
  };

  const removeCv = async (id: number) => {
    if (!confirm(t("removeCvConfirm"))) return;
    try { await partnerAPI.deleteInterviewCandidateCv(token, id); load(); } catch { /* ignore */ }
  };

  const startEdit = (c: InterviewCandidate) => {
    setEditId(c.id);
    setForm({
      first_name: c.first_name, last_name: c.last_name,
      german_level: c.german_level || "", english_level: c.english_level || "",
      notes: c.notes || "", interview_done: c.interview_done, interview_date: c.interview_date || "",
    });
    setShowForm(true);
  };

  const toggleDone = async (c: InterviewCandidate) => {
    const next = !c.interview_done;
    try {
      await partnerAPI.updateInterviewCandidate(token, c.id, {
        interview_done: next,
        interview_date: next && !c.interview_date ? new Date().toISOString().slice(0, 10) : (c.interview_date || ""),
      });
      load();
    } catch { /* ignore */ }
  };

  const remove = async (c: InterviewCandidate) => {
    if (!confirm(t("deleteCandidateConfirm", { name: `${c.first_name} ${c.last_name}` }))) return;
    try { await partnerAPI.deleteInterviewCandidate(token, c.id); load(); } catch { /* ignore */ }
  };

  const fmt = (d?: string | null) => d ? new Date(d).toLocaleDateString(dateLocale(lang), { day: "2-digit", month: "2-digit", year: "numeric" }) : "";

  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4 mb-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <p className="font-semibold text-gray-900 flex items-center gap-2">
            <Calendar className="h-5 w-5 text-blue-600" /> {t("interviewTitle")}
          </p>
          <p className="text-sm text-gray-500 mt-0.5">
            {t("interviewSubtitle")}
          </p>
        </div>
        <button type="button" onClick={() => (showForm ? resetForm() : setShowForm(true))}
          className="bg-blue-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-blue-700 shrink-0 inline-flex items-center gap-2">
          {showForm ? <><X className="h-4 w-4" /> {t("close")}</> : <><Plus className="h-4 w-4" /> {t("addCandidate")}</>}
        </button>
      </div>

      {showForm && (
        <form onSubmit={submit} className="mt-4 grid grid-cols-1 sm:grid-cols-2 gap-3 border-t border-gray-100 pt-4">
          <input required placeholder={t("firstName")} value={form.first_name}
            onChange={(e) => setForm({ ...form, first_name: e.target.value })}
            className="border border-gray-300 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500 outline-none" />
          <input required placeholder={t("lastName")} value={form.last_name}
            onChange={(e) => setForm({ ...form, last_name: e.target.value })}
            className="border border-gray-300 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500 outline-none" />
          <select value={form.german_level} onChange={(e) => setForm({ ...form, german_level: e.target.value })}
            className="border border-gray-300 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500 outline-none">
            {LANG_LEVELS.map((l) => <option key={l} value={l}>{l ? `${t("german")}: ${lvl(l)}` : `${t("german")}: ${t("notSpecified")}`}</option>)}
          </select>
          <select value={form.english_level} onChange={(e) => setForm({ ...form, english_level: e.target.value })}
            className="border border-gray-300 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500 outline-none">
            {LANG_LEVELS.map((l) => <option key={l} value={l}>{l ? `${t("english")}: ${lvl(l)}` : `${t("english")}: ${t("notSpecified")}`}</option>)}
          </select>
          <textarea placeholder={t("notes")} rows={2} value={form.notes}
            onChange={(e) => setForm({ ...form, notes: e.target.value })}
            className="sm:col-span-2 border border-gray-300 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500 outline-none" />
          <label className="flex items-center gap-2 text-sm text-gray-700">
            <input type="checkbox" className="h-4 w-4" checked={form.interview_done}
              onChange={(e) => setForm({ ...form, interview_done: e.target.checked })} />
            {t("interviewDone")}
          </label>
          <div>
            <label className="text-xs text-gray-500 block mb-1">{t("interviewDate")}</label>
            <input type="date" value={form.interview_date}
              onChange={(e) => setForm({ ...form, interview_date: e.target.value })}
              className="border border-gray-300 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500 outline-none" />
          </div>
          <div className="sm:col-span-2">
            <label className="text-xs text-gray-500 block mb-1">{t("cvOptional")}</label>
            <input type="file" accept="application/pdf"
              onChange={(e) => setCvFile(e.target.files?.[0] || null)}
              className="block text-sm text-gray-600 file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:bg-blue-100 file:text-blue-700 hover:file:bg-blue-200" />
            {cvFile && <p className="text-xs text-gray-500 mt-1">{t("selectedFile", { name: cvFile.name })}</p>}
          </div>
          <div className="sm:col-span-2">
            <button type="submit" disabled={saving}
              className="bg-blue-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-blue-700 disabled:opacity-50 inline-flex items-center gap-2">
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
              {editId ? t("save") : t("createCandidate")}
            </button>
          </div>
        </form>
      )}

      {/* Liste */}
      <div className="mt-4">
        {loading ? (
          <div className="flex justify-center py-6"><Loader2 className="h-6 w-6 text-blue-600 animate-spin" /></div>
        ) : list.length === 0 ? (
          <p className="text-sm text-gray-400 py-2">{t("noCandidates")}</p>
        ) : (
          <div className="space-y-2">
            {list.map((c) => (
              <div key={c.id} className="flex items-start justify-between gap-3 border border-gray-100 rounded-lg p-3">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <p className="font-semibold text-gray-900">{c.first_name} {c.last_name}</p>
                    {c.interview_done ? (
                      <span className="inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full bg-green-100 text-green-700 font-medium">
                        <CheckCircle2 className="h-3.5 w-3.5" /> {c.interview_date ? t("doneOn", { date: fmt(c.interview_date) }) : t("done")}
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full bg-amber-100 text-amber-700 font-medium">
                        <Clock className="h-3.5 w-3.5" /> {t("open")}
                      </span>
                    )}
                  </div>
                  <div className="flex gap-4 mt-0.5 text-xs text-gray-500">
                    <span>{t("german")}: <strong>{c.german_level ? lvl(c.german_level) : "–"}</strong></span>
                    <span>{t("english")}: <strong>{c.english_level ? lvl(c.english_level) : "–"}</strong></span>
                  </div>
                  {c.notes && <p className="text-xs text-gray-500 mt-1 whitespace-pre-wrap">{c.notes}</p>}
                  <div className="mt-1.5">
                    {c.has_cv ? (
                      <span className="inline-flex items-center gap-3 text-xs">
                        <button onClick={() => openCv(c.id)} className="text-blue-600 hover:underline inline-flex items-center gap-1">
                          <FileText className="h-3.5 w-3.5" /> {t("viewCv")}
                        </button>
                        <button onClick={() => removeCv(c.id)} className="text-red-400 hover:text-red-600 inline-flex items-center gap-1" title={t("removeCvConfirm")}>
                          <X className="h-3 w-3" /> {t("removeShort")}
                        </button>
                      </span>
                    ) : (
                      <label className="inline-flex items-center gap-1 text-xs text-gray-500 hover:text-blue-700 cursor-pointer">
                        <Upload className="h-3.5 w-3.5" /> {t("attachCv")}
                        <input type="file" accept="application/pdf" className="hidden"
                          onChange={(e) => { const f = e.target.files?.[0]; if (f) uploadCvFor(c.id, f); e.target.value = ""; }} />
                      </label>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  <button onClick={() => toggleDone(c)} title={c.interview_done ? t("markOpen") : t("markDone")}
                    className={`p-1.5 rounded-lg ${c.interview_done ? "text-green-600 hover:bg-green-50" : "text-gray-400 hover:bg-gray-100"}`}>
                    <CheckCircle2 className="h-4 w-4" />
                  </button>
                  <button onClick={() => startEdit(c)} className="p-1.5 rounded-lg text-gray-500 hover:bg-gray-100" title={t("edit")}>
                    <Pencil className="h-4 w-4" />
                  </button>
                  <button onClick={() => remove(c)} className="p-1.5 rounded-lg text-red-400 hover:text-red-600 hover:bg-red-50" title={t("del")}>
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export default function PartnerViewPage() {
  const { token } = useParams<{ token: string }>();
  const { i18n } = useTranslation();
  const [data, setData] = useState<PartnerData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Seitenlokale Sprache (DE/EN) mit Umschalter; Default aus der App-Sprache.
  const [lang, setLang] = useState<PartnerLang>("de");
  useEffect(() => {
    try {
      const l = (i18n.language || "").toLowerCase();
      setLang(l.startsWith("en") ? "en" : "de");
    } catch { /* ignore */ }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const t = useMemo(() => makePartnerT(lang), [lang]);
  useEffect(() => {
    try { document.documentElement.lang = lang; } catch { /* ignore */ }
  }, [lang]);

  // Passwortschutz (vom Admin pro Link gesetzt)
  const [needPassword, setNeedPassword] = useState(false);
  const [pwInput, setPwInput] = useState("");
  const [loggingIn, setLoggingIn] = useState(false);
  const [metaName, setMetaName] = useState<string | null>(null);

  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [filtering, setFiltering] = useState(false);

  // Tabellensuche + Filter (clientseitig, sofort)
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [posFilter, setPosFilter] = useState("all");
  const [docsFilter, setDocsFilter] = useState("all"); // all | complete | incomplete
  const [ijpDocsOnly, setIjpDocsOnly] = useState(false);
  const [wishFilter, setWishFilter] = useState("all"); // all | none | <betrieb_id>
  const [exportingZip, setExportingZip] = useState(false);
  const [settableStatuses, setSettableStatuses] = useState<{ value: string; label: string; color: string }[]>([]);
  useEffect(() => {
    if (!data) return;
    let cancelled = false;
    partnerAPI.getSettableStatuses(token)
      .then((r) => { if (!cancelled) setSettableStatuses(r.data.statuses || []); })
      .catch(() => {});
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, data?.partner_name]);

  // Student selbst eintragen (Partner)
  const [showAdd, setShowAdd] = useState(false);
  const [form, setForm] = useState({ first_name: "", last_name: "", email: "", phone: "" });
  const [consent, setConsent] = useState(false);
  const [saving, setSaving] = useState(false);

  // Öffnet in einem NEUEN Tab das ECHTE Studenten-Profil-Formular (inkl. Dokument-Upload).
  // Der Token geht nur per URL an den Tab, der ihn isoliert im sessionStorage nutzt –
  // die eigene Login-Session (localStorage) des Partners/Admins bleibt unberührt.
  const profileSessionUrl = (accessToken: string, user: unknown) => {
    let u = "";
    try { u = btoa(unescape(encodeURIComponent(JSON.stringify(user ?? {})))); } catch {}
    const qs = new URLSearchParams({ onbehalf: accessToken });
    if (u) qs.set("u", u);
    return `/applicant/profile?${qs.toString()}`;
  };

  // Der neue Tab wird SYNCHRON im Klick geöffnet (about:blank), sonst blockt der
  // Browser das window.open, das erst nach dem await käme. Nach dem API-Call wird
  // nur noch die URL des bereits offenen Tabs gesetzt.
  const addStudent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!consent) { alert(t("consentRequired")); return; }
    const tab = window.open("about:blank", "_blank");
    setSaving(true);
    try {
      const res = await partnerAPI.addApplicant(token, { ...form, consent });
      setForm({ first_name: "", last_name: "", email: "", phone: "" });
      setConsent(false);
      setShowAdd(false);
      fetchData(dateFrom || undefined, dateTo || undefined);
      if (res.data?.access_token && tab) {
        tab.location.href = profileSessionUrl(res.data.access_token, res.data.user);
      } else if (tab) {
        tab.close();
      }
    } catch (err: unknown) {
      if (tab) tab.close();
      alert((err as { response?: { data?: { detail?: string } } })?.response?.data?.detail || t("couldNotSave"));
    } finally {
      setSaving(false);
    }
  };

  const fillProfile = async (applicantId: number) => {
    const tab = window.open("about:blank", "_blank");
    try {
      const res = await partnerAPI.getApplicantAccess(token, applicantId);
      if (tab) tab.location.href = profileSessionUrl(res.data.access_token, res.data.user);
    } catch (err: unknown) {
      if (tab) tab.close();
      alert((err as { response?: { data?: { detail?: string } } })?.response?.data?.detail || t("profileOpenFailed"));
    }
  };

  const fetchData = useCallback(
    async (from?: string, to?: string) => {
      try {
        const params: Record<string, string> = {};
        if (from) params.date_from = from;
        if (to) params.date_to = to;
        const res = await partnerAPI.getView(token, params);
        setData(res.data);
        setError(null);
      } catch (err: unknown) {
        const status = (err as { response?: { status?: number } })?.response?.status;
        if (status === 404) setError("__errLinkNotFound__");
        else if (status === 403) setError("__errLinkDisabled__");
        else if (status === 401) {
          // Passwort fehlt/abgelaufen -> Gate zeigen
          try { window.sessionStorage.removeItem(`partner_token_${token}`); } catch { /* ignore */ }
          setNeedPassword(true);
        } else setError("__errLoad__");
      } finally {
        setLoading(false);
        setFiltering(false);
      }
    },
    [token]
  );

  // Beim Start: erst Meta prüfen (braucht der Link ein Passwort?).
  useEffect(() => {
    (async () => {
      try {
        const res = await partnerAPI.getMeta(token);
        setMetaName(res.data?.partner_name || null);
        if (res.data?.is_active === false) { setError("__errLinkDisabled__"); setLoading(false); return; }
        let hasToken = false;
        try { hasToken = !!window.sessionStorage.getItem(`partner_token_${token}`); } catch { /* ignore */ }
        if (res.data?.requires_password && !hasToken) {
          setNeedPassword(true);
          setLoading(false);
          return;
        }
        fetchData();
      } catch (err: unknown) {
        const status = (err as { response?: { status?: number } })?.response?.status;
        if (status === 404) setError("__errLinkNotFound__");
        else setError("__errLoad__");
        setLoading(false);
      }
    })();
  }, [token, fetchData]);

  const handlePartnerLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoggingIn(true);
    try {
      const res = await partnerAPI.login(token, pwInput);
      try { window.sessionStorage.setItem(`partner_token_${token}`, res.data.partner_token); } catch { /* ignore */ }
      setPwInput("");
      setNeedPassword(false);
      setLoading(true);
      fetchData();
    } catch (err: unknown) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      alert(status === 403 ? t("wrongPassword") : t("loginFailed"));
    } finally {
      setLoggingIn(false);
    }
  };

  const handleFilter = (e: React.FormEvent) => {
    e.preventDefault();
    setFiltering(true);
    fetchData(dateFrom || undefined, dateTo || undefined);
  };

  const resetFilter = () => {
    setDateFrom("");
    setDateTo("");
    setFiltering(true);
    fetchData();
  };

  // Fehler-Codes -> übersetzte Meldung.
  const errorText = (code: string | null): string => {
    if (!code) return "";
    if (code === "__errLinkNotFound__") return t("errLinkNotFound");
    if (code === "__errLinkDisabled__") return t("errLinkDisabled");
    if (code === "__errLoad__") return t("errLoad");
    return code;
  };

  // ── Tabellensuche + Filter (clientseitig) ───────────────────────────────
  const allApplicants = data?.applicants ?? [];
  const hasEmployerOptions = (data?.employer_options?.length ?? 0) > 0;
  // Wunsch im lokalen Datenstand nachziehen, damit Filter sofort stimmen
  const updateWishLocal = (applicantId: number, id: number | null, name: string | null) =>
    setData((d) => d ? { ...d, applicants: d.applicants.map((a) => a.applicant_id === applicantId ? { ...a, employer_wish_id: id, employer_wish_name: name } : a) } : d);
  // Filteroptionen: freigegebene Betriebe + ggf. noch gesetzte, inzwischen entfernte Wünsche
  const wishFilterOptions = (() => {
    const m = new Map<number, string>();
    (data?.employer_options || []).forEach((o) => m.set(o.id, o.name));
    allApplicants.forEach((a) => { if (a.employer_wish_id && !m.has(a.employer_wish_id)) m.set(a.employer_wish_id, a.employer_wish_name || `#${a.employer_wish_id}`); });
    return Array.from(m.entries()).sort((x, y) => x[1].localeCompare(y[1]));
  })();

  // Auswahllisten aus den vorhandenen Daten aufbauen
  const statusOptionsList = Array.from(
    new Map(
      allApplicants
        .filter((a) => a.job_request_status && a.job_request_status_label)
        .map((a) => [a.job_request_status as string, a.job_request_status_label as string])
    ).entries()
  );
  const posOptionsList = Array.from(
    new Map(
      allApplicants
        .filter((a) => a.position_type && a.position_type_label)
        .map((a) => [a.position_type as string, a.position_type_label as string])
    ).entries()
  );

  const filteredApplicants = allApplicants.filter((a) => {
    const q = search.trim().toLowerCase();
    if (q) {
      const hay = `${a.first_name} ${a.last_name} ${a.email ?? ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    if (statusFilter !== "all" && a.job_request_status !== statusFilter) return false;
    if (posFilter !== "all" && a.position_type !== posFilter) return false;
    if (docsFilter === "complete" && !a.docs_complete) return false;
    if (docsFilter === "incomplete" && a.docs_complete) return false;
    if (ijpDocsOnly && !(a.shared_documents && a.shared_documents.length > 0)) return false;
    if (wishFilter === "none" && a.employer_wish_id) return false;
    if (wishFilter !== "all" && wishFilter !== "none" && String(a.employer_wish_id ?? "") !== wishFilter) return false;
    return true;
  });

  const filtersActive = !!search.trim() || statusFilter !== "all" || posFilter !== "all" || docsFilter !== "all" || ijpDocsOnly || wishFilter !== "all";
  const resetTableFilters = () => {
    setSearch(""); setStatusFilter("all"); setPosFilter("all"); setDocsFilter("all"); setIjpDocsOnly(false); setWishFilter("all");
  };

  // CSV-Export (clientseitig, berücksichtigt Suche + Filter; inkl. Status).
  // Hinweis: Spaltenüberschriften bleiben bewusst deutsch (Datei-Artefakt).
  const exportCsv = () => {
    const header = [
      "Vorname", "Nachname", "E-Mail", "Geschlecht", "Adresse", "Stellenart",
      "Semesterferien von", "Semesterferien bis",
      "IJP beauftragt am", "Status", "Pflichtdokumente", "Dokumente vollständig",
      "Unterlagen von IJP",
      ...(hasEmployerOptions ? ["Wunsch-Arbeitgeber"] : []),
    ];
    const esc = (v: unknown) => {
      const s = v == null ? "" : String(v);
      return /[";\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const fmt = (d: string | null | undefined) => (d ? new Date(d).toLocaleDateString("de-DE") : "");
    const rows = filteredApplicants.map((a) => [
      a.first_name, a.last_name, a.email ?? "",
      a.gender_label ?? "",
      a.address ?? "",
      a.position_type_label ?? "",
      fmt(a.semester_break_start),
      fmt(a.semester_break_end),
      a.has_job_request ? fmt(a.job_request_created_at) : "",
      a.job_request_status_label ?? "",
      a.docs_required_total > 0 ? `${a.docs_required_uploaded}/${a.docs_required_total}` : "",
      a.docs_complete ? "Ja" : "Nein",
      a.shared_documents ? a.shared_documents.length : 0,
      ...(hasEmployerOptions ? [a.employer_wish_name ?? ""] : []),
    ]);
    const csv = [header, ...rows].map((r) => r.map(esc).join(";")).join("\r\n");
    const blob = new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `bewerber_${(data?.partner_name || "partner").replace(/\s+/g, "_")}_${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  };

  // Werks-Export (clientseitig): feste Spaltenvorlage für die Werks-/Studentenliste.
  // Spaltenüberschriften bleiben deutsch (feste Arbeitgeber-Vorlage). Felder, die
  // (noch) nicht im Profil erfasst werden, bleiben leer.
  const exportWerkCsv = () => {
    const header = [
      "Nr.", "Anrede", "Nachname", "Vorname", "Geb.Datum", "Geburtsort",
      "Ferien von", "Ferien bis", "Studium seit", "Studium bis",
      "wohnt in Straße", "Hausnr.", "PLZ", "Ort",
      "Führerschein", "Schuhgröße", "Konfektionsgröße", "Werk",
    ];
    const esc = (v: unknown) => {
      const s = v == null ? "" : String(v);
      return /[";\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const fmt = (d: string | null | undefined) => (d ? new Date(d).toLocaleDateString("de-DE") : "");
    const rows = filteredApplicants.map((a, i) => [
      i + 1,
      a.salutation ?? "",
      a.last_name,
      a.first_name,
      fmt(a.date_of_birth),
      a.place_of_birth ?? "",
      fmt(a.semester_break_start),
      fmt(a.semester_break_end),
      fmt(a.studying_since),
      "", // Studium bis – nicht erfasst
      a.street ?? "",
      a.house_number ?? "",
      a.postal_code ?? "",
      a.city ?? "",
      a.has_drivers_license == null
        ? ""
        : a.has_drivers_license
          ? `Ja${a.drivers_license_classes ? ` (${a.drivers_license_classes})` : ""}`
          : "Nein",
      "", // Schuhgröße – nicht erfasst
      "", // Konfektionsgröße – nicht erfasst
      a.employer_wish_name ?? "", // Werk = Wunsch-Arbeitgeber des Partners
    ]);
    const csv = [header, ...rows].map((r) => r.map(esc).join(";")).join("\r\n");
    const blob = new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `werksliste_${(data?.partner_name || "partner").replace(/\s+/g, "_")}_${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  };

  // Dokumenten-Export: ZIP aller von IJP bereitgestellten Unterlagen (Backend)
  const exportDocuments = async () => {
    setExportingZip(true);
    try {
      const res = await partnerAPI.exportDocuments(token);
      const url = URL.createObjectURL(res.data);
      const link = document.createElement("a");
      link.href = url;
      link.download = `unterlagen_${(data?.partner_name || "partner").replace(/\s+/g, "_")}_${new Date().toISOString().slice(0, 10)}.zip`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (err: unknown) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      alert(status === 404 ? t("exportNoDocs") : t("exportFailed"));
    } finally {
      setExportingZip(false);
    }
  };

  if (needPassword) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-50 p-4">
        <form onSubmit={handlePartnerLogin} className="bg-white rounded-2xl border border-gray-200 p-6 w-full max-w-sm">
          <div className="flex justify-end mb-2">
            <LangToggle lang={lang} setLang={setLang} />
          </div>
          <div className="text-center mb-4">
            <Lock className="h-10 w-10 text-blue-600 mx-auto mb-2" />
            <h1 className="text-xl font-bold text-gray-900">{metaName || t("passwordGateTitle")}</h1>
            <p className="text-sm text-gray-500 mt-1">{t("passwordGateHint")}</p>
          </div>
          <input
            type="password"
            value={pwInput}
            onChange={(e) => setPwInput(e.target.value)}
            placeholder={t("passwordPlaceholder")}
            autoFocus
            className="w-full border border-gray-300 rounded-lg px-3 py-2 mb-3"
          />
          <button type="submit" disabled={loggingIn || !pwInput}
            className="w-full bg-blue-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-blue-700 disabled:opacity-50 inline-flex items-center justify-center gap-2">
            {loggingIn ? <Loader2 className="h-4 w-4 animate-spin" /> : null} {t("openAccess")}
          </button>
        </form>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-50">
        <div className="text-center">
          <Loader2 className="h-12 w-12 text-blue-600 animate-spin mx-auto mb-4" />
          <p className="text-gray-600">{t("loadingApplicants")}</p>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-50">
        <div className="text-center max-w-md px-4">
          <AlertCircle className="h-16 w-16 text-red-400 mx-auto mb-4" />
          <h1 className="text-2xl font-bold text-gray-900 mb-2">{t("accessNotPossible")}</h1>
          <p className="text-gray-600">{errorText(error)}</p>
        </div>
      </div>
    );
  }

  if (!data) return null;

  return (
    <PartnerLangProvider value={{ lang, t }}>
    <div className="min-h-screen bg-gray-50">
      {/* Header */}
      <div className="bg-white border-b border-gray-200 shadow-sm">
        <div className="max-w-6xl mx-auto px-4 py-6">
          <div className="flex items-start justify-between gap-4">
            <div>
              <div className="flex items-center gap-2 mb-1">
                <Shield className="h-5 w-5 text-blue-600" />
                <span className="text-sm text-blue-600 font-medium">{t("partnerView")}</span>
              </div>
              <h1 className="text-3xl font-bold text-gray-900">{data.partner_name}</h1>
              <p className="text-gray-500 mt-1">
                {t("overviewSubtitle")}
              </p>
            </div>
            <div className="shrink-0 text-right">
              <LangToggle lang={lang} setLang={setLang} />
              <p className="text-xs text-gray-400 mt-2">
                {t("asOf", { date: new Date().toLocaleDateString(dateLocale(lang)) })}
              </p>
            </div>
          </div>

          {/* Stats */}
          <div className="grid grid-cols-3 gap-4 mt-6">
            <div className="bg-gray-50 rounded-xl p-4 text-center border border-gray-100">
              <div className="flex items-center justify-center gap-2 mb-1">
                <Users className="h-5 w-5 text-gray-400" />
              </div>
              <p className="text-3xl font-bold text-gray-900">{data.total_applicants}</p>
              <p className="text-sm text-gray-500 mt-0.5">{t("totalApplicants")}</p>
            </div>
            <div className="bg-blue-50 rounded-xl p-4 text-center border border-blue-100">
              <div className="flex items-center justify-center gap-2 mb-1">
                <ClipboardList className="h-5 w-5 text-blue-400" />
              </div>
              <p className="text-3xl font-bold text-blue-700">{data.commissioned_count}</p>
              <p className="text-sm text-blue-600 mt-0.5">{t("commissioned")}</p>
            </div>
            <div className="bg-green-50 rounded-xl p-4 text-center border border-green-100">
              <div className="flex items-center justify-center gap-2 mb-1">
                <FileText className="h-5 w-5 text-green-400" />
              </div>
              <p className="text-3xl font-bold text-green-700">{data.docs_complete_count}</p>
              <p className="text-sm text-green-600 mt-0.5">{t("docsComplete")}</p>
            </div>
          </div>
        </div>
      </div>

      <div className="max-w-6xl mx-auto px-4 py-8">
        {/* Datumsfilter */}
        <div className="bg-white rounded-xl border border-gray-200 p-4 mb-6">
          <form onSubmit={handleFilter} className="flex items-end gap-4 flex-wrap">
            <div className="flex items-center gap-2 text-sm font-medium text-gray-700 shrink-0">
              <Filter className="h-4 w-4" />
              {t("orderDate")}
            </div>
            <div>
              <label className="text-xs text-gray-500 block mb-1">{t("from")}</label>
              <input
                type="date"
                className="border border-gray-300 rounded-lg px-3 py-1.5 text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
              />
            </div>
            <div>
              <label className="text-xs text-gray-500 block mb-1">{t("to")}</label>
              <input
                type="date"
                className="border border-gray-300 rounded-lg px-3 py-1.5 text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
              />
            </div>
            <button
              type="submit"
              disabled={filtering}
              className="flex items-center gap-2 bg-blue-600 text-white px-4 py-1.5 rounded-lg text-sm font-medium hover:bg-blue-700 disabled:opacity-50 transition-colors"
            >
              {filtering ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Filter className="h-3.5 w-3.5" />}
              {t("filter")}
            </button>
            {(dateFrom || dateTo) && (
              <button
                type="button"
                onClick={resetFilter}
                className="text-sm text-gray-500 hover:text-gray-700 underline"
              >
                {t("resetFilter")}
              </button>
            )}
          </form>
        </div>

        {/* Student selbst eintragen (nur wenn der Admin es für diesen Link freigegeben hat) */}
        {data.can_add_students !== false && (
        <div className="bg-white rounded-xl border border-gray-200 p-4 mb-6">
          <div className="flex items-center justify-between gap-3 flex-wrap">
            <div>
              <p className="font-semibold text-gray-900 flex items-center gap-2">
                <Users className="h-5 w-5 text-blue-600" /> {t("addStudentsTitle")}
              </p>
              <p className="text-sm text-gray-500 mt-0.5">
                {t("addStudentsHintPre")}<strong>{t("addStudentsHintStrong")}</strong>{t("addStudentsHintPost")}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setShowAdd((v) => !v)}
              className="bg-blue-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-blue-700 shrink-0"
            >
              {showAdd ? t("close") : t("addStudent")}
            </button>
          </div>

          {showAdd && (
            <form onSubmit={addStudent} className="mt-4 grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input required placeholder={t("firstName")} value={form.first_name}
                onChange={(e) => setForm({ ...form, first_name: e.target.value })}
                className="border border-gray-300 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500 outline-none" />
              <input required placeholder={t("lastName")} value={form.last_name}
                onChange={(e) => setForm({ ...form, last_name: e.target.value })}
                className="border border-gray-300 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500 outline-none" />
              <input required type="email" placeholder={t("emailAddress")} value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                className="border border-gray-300 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500 outline-none" />
              <input placeholder={t("phoneOptional")} value={form.phone}
                onChange={(e) => setForm({ ...form, phone: e.target.value })}
                className="border border-gray-300 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500 outline-none" />
              <label className="sm:col-span-2 flex items-start gap-2 text-sm text-gray-700">
                <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-0.5 h-4 w-4" />
                <span>{t("studentConsent")}</span>
              </label>
              <div className="sm:col-span-2">
                <button type="submit" disabled={saving}
                  className="bg-blue-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-blue-700 disabled:opacity-50 inline-flex items-center gap-2">
                  {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                  {t("submitStudent")}
                </button>
              </div>
            </form>
          )}
        </div>
        )}

        {/* Studenten per Excel importieren (nur wenn der Admin eine Vorlage freigegeben hat) */}
        {data.can_import_students && (
          <ExcelImportPanel
            token={token}
            templateLabel={data.import_template_label}
            lang={lang}
            onImported={() => fetchData(dateFrom || undefined, dateTo || undefined)}
          />
        )}

        {/* Studenten-Dokumente per ZIP importieren (nur wenn der Admin es freigegeben hat) */}
        {data.can_import_documents && (
          <DocumentImportPanel
            token={token}
            lang={lang}
            onImported={() => fetchData(dateFrom || undefined, dateTo || undefined)}
          />
        )}

        {/* Bewerbungsgespräch-Kandidaten (nur wenn der Admin es freigegeben hat) */}
        {data.can_add_interview_candidates && <InterviewCandidatesSection token={token} />}

        {/* Tabelle */}
        {data.applicants.length === 0 ? (
          <div className="bg-white rounded-xl border border-gray-200 p-12 text-center">
            <Users className="h-16 w-16 text-gray-200 mx-auto mb-4" />
            <p className="text-gray-500 text-lg">
              {dateFrom || dateTo
                ? t("noApplicantsInPeriod")
                : t("noApplicantsYet")}
            </p>
          </div>
        ) : (
          <>
            {/* Suche, Filter & Export */}
            <div className="bg-white rounded-xl border border-gray-200 p-4 mb-4">
              <div className="flex flex-wrap items-center gap-3">
                <div className="relative flex-1 min-w-[200px]">
                  <Search className="h-4 w-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder={t("searchPlaceholder")}
                    className="w-full pl-9 pr-3 py-1.5 text-sm border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none"
                  />
                </div>
                <div className="relative">
                  <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}
                    className="appearance-none text-sm border border-gray-300 rounded-lg pl-2.5 pr-8 py-1.5 bg-white cursor-pointer focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none">
                    <option value="all">{t("allStatuses")}</option>
                    {statusOptionsList.map(([val, label]) => (
                      <option key={val} value={val}>{label}</option>
                    ))}
                  </select>
                  <ChevronDown className="h-4 w-4 text-gray-400 absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none" />
                </div>
                {posOptionsList.length > 0 && (
                  <div className="relative">
                    <select value={posFilter} onChange={(e) => setPosFilter(e.target.value)}
                      className="appearance-none text-sm border border-gray-300 rounded-lg pl-2.5 pr-8 py-1.5 bg-white cursor-pointer focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none">
                      <option value="all">{t("allJobTypes")}</option>
                      {posOptionsList.map(([val, label]) => (
                        <option key={val} value={val}>{posLabel(t, val, label)}</option>
                      ))}
                    </select>
                    <ChevronDown className="h-4 w-4 text-gray-400 absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none" />
                  </div>
                )}
                <div className="relative">
                  <select value={docsFilter} onChange={(e) => setDocsFilter(e.target.value)}
                    className="appearance-none text-sm border border-gray-300 rounded-lg pl-2.5 pr-8 py-1.5 bg-white cursor-pointer focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none">
                    <option value="all">{t("allDocuments")}</option>
                    <option value="complete">{t("docsCompleteOpt")}</option>
                    <option value="incomplete">{t("docsOpenOpt")}</option>
                  </select>
                  <ChevronDown className="h-4 w-4 text-gray-400 absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none" />
                </div>
                {(hasEmployerOptions || wishFilterOptions.length > 0) && (
                  <div className="relative">
                    <select value={wishFilter} onChange={(e) => setWishFilter(e.target.value)}
                      className="appearance-none text-sm border border-gray-300 rounded-lg pl-2.5 pr-8 py-1.5 bg-white cursor-pointer focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none">
                      <option value="all">{t("allEmployerWishes")}</option>
                      <option value="none">{t("noEmployerWish")}</option>
                      {wishFilterOptions.map(([id, name]) => (
                        <option key={id} value={String(id)}>{name}</option>
                      ))}
                    </select>
                    <ChevronDown className="h-4 w-4 text-gray-400 absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none" />
                  </div>
                )}
                <label className="flex items-center gap-1.5 text-sm text-gray-700 cursor-pointer">
                  <input type="checkbox" checked={ijpDocsOnly} onChange={(e) => setIjpDocsOnly(e.target.checked)} className="h-4 w-4 accent-blue-600" />
                  {t("onlyWithIjpDocs")}
                </label>
                {filtersActive && (
                  <button type="button" onClick={resetTableFilters} className="text-sm text-gray-500 hover:text-gray-700 underline">
                    {t("reset")}
                  </button>
                )}
                <div className="ml-auto flex items-center gap-2">
                  <button type="button" onClick={exportCsv}
                    className="inline-flex items-center gap-1.5 text-sm font-medium text-gray-700 border border-gray-300 rounded-lg px-3 py-1.5 hover:bg-gray-50">
                    <Download className="h-4 w-4" /> CSV
                  </button>
                  <button type="button" onClick={exportWerkCsv} title={t("exportWerkTitle")}
                    className="inline-flex items-center gap-1.5 text-sm font-medium text-gray-700 border border-gray-300 rounded-lg px-3 py-1.5 hover:bg-gray-50">
                    <Download className="h-4 w-4" /> {t("exportWerk")}
                  </button>
                  <button type="button" onClick={exportDocuments} disabled={exportingZip}
                    className="inline-flex items-center gap-1.5 text-sm font-medium text-white bg-blue-600 rounded-lg px-3 py-1.5 hover:bg-blue-700 disabled:opacity-50">
                    {exportingZip ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />} {t("documents")}
                  </button>
                </div>
              </div>
              <p className="text-xs text-gray-400 mt-2">
                {t("shownOf", { shown: filteredApplicants.length, total: allApplicants.length })}
              </p>
            </div>

            {filteredApplicants.length === 0 ? (
              <div className="bg-white rounded-xl border border-gray-200 p-10 text-center">
                <Search className="h-10 w-10 text-gray-200 mx-auto mb-3" />
                <p className="text-gray-500">{t("noMatches")}</p>
                <button type="button" onClick={resetTableFilters} className="mt-2 text-sm text-blue-600 hover:underline">{t("resetFilter")}</button>
              </div>
            ) : (
              <div className="space-y-2">
                {/* Spaltenüberschriften */}
                <div className="hidden md:flex items-center gap-4 px-4 pb-1 text-xs font-semibold text-gray-400 uppercase tracking-wide">
                  <div className="w-40 shrink-0">{t("colName")}</div>
                  <div className="w-44 shrink-0">{t("colCommissioned")}</div>
                  <div className="w-44 shrink-0">{t("colStatus")}</div>
                  {hasEmployerOptions && <div className="w-52 shrink-0" title={t("employerWishHint")}>{t("employerWish")}</div>}
                  <div className="flex-1">{t("colDocuments")}</div>
                  <div className="w-4 shrink-0" />
                </div>

                {filteredApplicants.map((entry) => (
                  <ApplicantRow key={entry.applicant_id} entry={entry} onFillProfile={fillProfile} canEditStudents={data.can_edit_students} token={token} settableStatuses={settableStatuses} onStatusChanged={() => fetchData(dateFrom || undefined, dateTo || undefined)} employerOptions={data.employer_options} onWishChanged={updateWishLocal} />
                ))}
              </div>
            )}
          </>
        )}

        {/* Footer */}
        <div className="mt-12 text-center text-xs text-gray-400 border-t border-gray-100 pt-6">
          <p>IJP International Job Placement UG (haftungsbeschränkt)</p>
          <p className="mt-0.5">
            {t("footerConfidential")}
          </p>
        </div>
      </div>
    </div>
    </PartnerLangProvider>
  );
}
