"use client";

import { useRef, useState } from "react";
import { Upload, Loader2, CheckCircle, AlertTriangle, FileArchive } from "lucide-react";
import { partnerAPI } from "@/lib/api";

type Lang = "de" | "en";
type Status = "new" | "duplicate" | "skipped_nonpdf" | "unmatched";

interface PreviewRow {
  filename: string;
  ref: string;
  student: string;
  type_label: string;
  is_pdf: boolean;
  status: Status;
  matched_by?: string;
}
interface Preview {
  summary: {
    total: number; new: number; duplicate: number;
    skipped_nonpdf: number; unmatched: number; students_matched: number;
    name_matched?: number;
  };
  unmatched_refs: string[];
  ambiguous_refs?: string[];
  rows: PreviewRow[];
}
interface CommitResult {
  created: number; failed: number;
  skipped_duplicate: number; skipped_nonpdf: number; unmatched: number;
}

const T = {
  de: {
    title: "Dokumente per ZIP importieren",
    hint: "Lade eine ZIP mit einem Ordner pro Student hoch. Die Zuordnung erfolgt über die Personen-ID (z.B. FJ27-001) im Datei- oder Ordnernamen. Nur PDF wird gespeichert – andere Dateien (Bilder) werden übersprungen.",
    choose: "ZIP-Datei wählen (.zip)",
    checking: "Archiv wird geprüft …",
    previewTitle: "Vorschau",
    newLabel: "neu", dupLabel: "Duplikate", pdfLabel: "kein PDF (übersprungen)", unmLabel: "nicht zuordenbar",
    matched: "zugeordnete Studenten",
    nameMatch: "über Namen",
    nameMatchedN: "über Namen zugeordnet",
    ambiguousIds: "Mehrdeutige IDs (mehrfach vergeben – nicht automatisch zugeordnet)",
    unmatchedRefs: "Nicht zuordenbare IDs (kein Student mit dieser ID)",
    willCreate: "Es werden gespeichert:", create: "Jetzt speichern", creating: "Wird gespeichert …",
    cancel: "Abbrechen", done: "Import abgeschlossen",
    createdN: "gespeichert", dupN: "Duplikate", pdfN: "kein PDF", unmN: "nicht zuordenbar", failN: "fehlgeschlagen",
    another: "Weitere ZIP importieren",
    student: "Student", id: "ID", file: "Datei", type: "Typ", status: "Status",
    stNew: "neu", stDup: "Duplikat", stPdf: "kein PDF", stUnm: "kein Student",
    nothingNew: "Keine neuen PDF-Dokumente in diesem Archiv.",
    readFail: "Archiv konnte nicht gelesen werden.",
  },
  en: {
    title: "Import documents via ZIP",
    hint: "Upload a ZIP with one folder per student. Matching is done via the person ID (e.g. FJ27-001) in the file or folder name. Only PDF is stored – other files (images) are skipped.",
    choose: "Choose ZIP file (.zip)",
    checking: "Checking archive …",
    previewTitle: "Preview",
    newLabel: "new", dupLabel: "duplicates", pdfLabel: "not PDF (skipped)", unmLabel: "unmatched",
    matched: "matched students",
    nameMatch: "by name",
    nameMatchedN: "matched by name",
    ambiguousIds: "Ambiguous IDs (used more than once – not matched automatically)",
    unmatchedRefs: "Unmatched IDs (no student with this ID)",
    willCreate: "Will be stored:", create: "Store now", creating: "Storing …",
    cancel: "Cancel", done: "Import finished",
    createdN: "stored", dupN: "duplicates", pdfN: "not PDF", unmN: "unmatched", failN: "failed",
    another: "Import another ZIP",
    student: "Student", id: "ID", file: "File", type: "Type", status: "Status",
    stNew: "new", stDup: "duplicate", stPdf: "not PDF", stUnm: "no student",
    nothingNew: "No new PDF documents in this archive.",
    readFail: "The archive could not be read.",
  },
};

export default function DocumentImportPanel({
  token,
  lang = "de",
  onImported,
}: {
  token: string;
  lang?: Lang;
  onImported: () => void;
}) {
  const t = T[lang] || T.de;
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [checking, setChecking] = useState(false);
  const [saving, setSaving] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [result, setResult] = useState<CommitResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const reset = () => {
    setFile(null); setPreview(null); setResult(null); setErr(null);
    if (fileInput.current) fileInput.current.value = "";
  };

  const onPick = async (f: File | null) => {
    setErr(null); setResult(null); setPreview(null); setFile(f);
    if (!f) return;
    setChecking(true);
    try {
      const res = await partnerAPI.docImportPreview(token, f);
      setPreview(res.data);
    } catch (e: unknown) {
      const detail = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
      setErr(typeof detail === "string" ? detail : t.readFail);
    } finally {
      setChecking(false);
    }
  };

  const doCommit = async () => {
    if (!file) return;
    setSaving(true); setErr(null);
    try {
      const res = await partnerAPI.docImportCommit(token, file);
      setResult(res.data);
      setPreview(null);
      onImported();
    } catch (e: unknown) {
      const detail = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
      setErr(typeof detail === "string" ? detail : t.readFail);
    } finally {
      setSaving(false);
    }
  };

  const badge = (s: Status) => {
    const map = {
      new: ["bg-green-100 text-green-700", t.stNew],
      duplicate: ["bg-amber-100 text-amber-700", t.stDup],
      skipped_nonpdf: ["bg-gray-100 text-gray-500", t.stPdf],
      unmatched: ["bg-red-100 text-red-700", t.stUnm],
    } as const;
    const [cls, label] = map[s];
    return <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${cls}`}>{label}</span>;
  };

  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4 mb-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <p className="font-semibold text-gray-900 flex items-center gap-2">
            <FileArchive className="h-5 w-5 text-indigo-600" /> {t.title}
          </p>
          <p className="text-sm text-gray-500 mt-0.5 max-w-2xl">{t.hint}</p>
        </div>
        <button
          type="button"
          onClick={() => { setOpen((v) => !v); if (open) reset(); }}
          className="bg-indigo-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-indigo-700 shrink-0 inline-flex items-center gap-2"
        >
          <Upload className="h-4 w-4" /> {open ? t.cancel : t.title}
        </button>
      </div>

      {open && (
        <div className="mt-4 space-y-4">
          {!result && (
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">{t.choose}</label>
              <input
                ref={fileInput}
                type="file"
                accept=".zip"
                onChange={(e) => onPick(e.target.files?.[0] || null)}
                className="block w-full text-sm text-gray-700 file:mr-3 file:py-2 file:px-4 file:rounded-lg file:border-0 file:bg-indigo-50 file:text-indigo-700 hover:file:bg-indigo-100"
              />
            </div>
          )}

          {checking && (
            <p className="text-sm text-gray-500 flex items-center gap-2">
              <Loader2 className="h-4 w-4 animate-spin" /> {t.checking}
            </p>
          )}

          {err && (
            <p className="text-sm text-red-600 flex items-center gap-2">
              <AlertTriangle className="h-4 w-4" /> {err}
            </p>
          )}

          {preview && (
            <div className="space-y-3">
              <div className="flex flex-wrap gap-3 text-sm">
                <span className="px-3 py-1 rounded-lg bg-green-50 text-green-700 font-medium">{preview.summary.new} {t.newLabel}</span>
                <span className="px-3 py-1 rounded-lg bg-amber-50 text-amber-700">{preview.summary.duplicate} {t.dupLabel}</span>
                <span className="px-3 py-1 rounded-lg bg-gray-100 text-gray-500">{preview.summary.skipped_nonpdf} {t.pdfLabel}</span>
                <span className="px-3 py-1 rounded-lg bg-red-50 text-red-700">{preview.summary.unmatched} {t.unmLabel}</span>
                <span className="px-3 py-1 rounded-lg bg-indigo-50 text-indigo-700">{preview.summary.students_matched} {t.matched}</span>
                {!!preview.summary.name_matched && preview.summary.name_matched > 0 && (
                  <span className="px-3 py-1 rounded-lg bg-sky-50 text-sky-700">{preview.summary.name_matched} {t.nameMatchedN}</span>
                )}
              </div>

              {!!preview.ambiguous_refs?.length && (
                <p className="text-xs text-amber-700">
                  {t.ambiguousIds}: {preview.ambiguous_refs.join(", ")}
                </p>
              )}
              {preview.unmatched_refs?.length > 0 && (
                <p className="text-xs text-red-600">
                  {t.unmatchedRefs}: {preview.unmatched_refs.join(", ")}
                </p>
              )}

              <div className="max-h-96 overflow-auto border border-gray-200 rounded-lg">
                <table className="w-full text-sm">
                  <thead className="bg-gray-50 sticky top-0">
                    <tr className="text-left text-gray-600">
                      <th className="px-3 py-2">{t.id}</th>
                      <th className="px-3 py-2">{t.student}</th>
                      <th className="px-3 py-2">{t.file}</th>
                      <th className="px-3 py-2">{t.type}</th>
                      <th className="px-3 py-2">{t.status}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.rows.map((r, i) => (
                      <tr key={i} className="border-t border-gray-100">
                        <td className="px-3 py-1.5 text-gray-400 whitespace-nowrap">{r.ref || "—"}</td>
                        <td className="px-3 py-1.5">
                          {r.student || "—"}
                          {r.matched_by === "name" && <span className="ml-1 text-xs text-sky-600">({t.nameMatch})</span>}
                        </td>
                        <td className="px-3 py-1.5 text-gray-600 max-w-xs truncate" title={r.filename}>{r.filename}</td>
                        <td className="px-3 py-1.5 text-gray-600">{r.type_label}</td>
                        <td className="px-3 py-1.5">{badge(r.status)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {preview.summary.new > 0 ? (
                <div className="flex items-center gap-3">
                  <span className="text-sm text-gray-700">{t.willCreate} <strong>{preview.summary.new}</strong></span>
                  <button
                    type="button"
                    onClick={doCommit}
                    disabled={saving}
                    className="bg-indigo-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-indigo-700 disabled:opacity-50 inline-flex items-center gap-2"
                  >
                    {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle className="h-4 w-4" />}
                    {saving ? t.creating : t.create}
                  </button>
                  <button type="button" onClick={reset} className="text-sm text-gray-500 hover:text-gray-700">{t.cancel}</button>
                </div>
              ) : (
                <p className="text-sm text-gray-500">{t.nothingNew}</p>
              )}
            </div>
          )}

          {result && (
            <div className="space-y-3">
              <p className="font-semibold text-green-700 flex items-center gap-2">
                <CheckCircle className="h-5 w-5" /> {t.done}
              </p>
              <div className="flex flex-wrap gap-3 text-sm">
                <span className="px-3 py-1 rounded-lg bg-green-50 text-green-700 font-medium">{result.created} {t.createdN}</span>
                <span className="px-3 py-1 rounded-lg bg-amber-50 text-amber-700">{result.skipped_duplicate} {t.dupN}</span>
                <span className="px-3 py-1 rounded-lg bg-gray-100 text-gray-500">{result.skipped_nonpdf} {t.pdfN}</span>
                <span className="px-3 py-1 rounded-lg bg-red-50 text-red-700">{result.unmatched} {t.unmN}</span>
                {result.failed > 0 && (
                  <span className="px-3 py-1 rounded-lg bg-red-50 text-red-700">{result.failed} {t.failN}</span>
                )}
              </div>
              <button type="button" onClick={reset} className="text-sm font-medium text-indigo-700 hover:text-indigo-800">
                {t.another}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
