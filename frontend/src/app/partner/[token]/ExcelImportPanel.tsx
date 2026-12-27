"use client";

import { useRef, useState } from "react";
import { Upload, Download, Loader2, CheckCircle, AlertTriangle, FileSpreadsheet } from "lucide-react";
import { partnerAPI } from "@/lib/api";

type Lang = "de" | "en";

interface PreviewRow {
  row_number: number;
  external_id?: string;
  name: string;
  email: string;
  status: "new" | "duplicate" | "error";
  errors: string[];
  warnings: string[];
}
interface Preview {
  summary: { total: number; new: number; duplicate: number; error: number };
  rows: PreviewRow[];
}
interface CommitResult {
  created: number;
  skipped_duplicate: number;
  skipped_error: number;
  failed: number;
  backfilled_ref?: number;
}

const T = {
  de: {
    title: "Studenten per Excel importieren",
    hint: "Lade eine Excel-Datei im vorgegebenen Format hoch. Bereits vorhandene Studenten (gleiche E-Mail) werden übersprungen.",
    format: "Erwartetes Format",
    downloadTpl: "Leere Vorlage herunterladen",
    choose: "Excel-Datei wählen (.xlsx)",
    checking: "Datei wird geprüft …",
    previewTitle: "Vorschau",
    newLabel: "neu",
    dupLabel: "Duplikate (übersprungen)",
    errLabel: "Fehler (übersprungen)",
    willCreate: "Es werden angelegt:",
    willBackfill: "Keine neuen Studenten – aber bei vorhandenen wird die ID (Spalte A) nachgetragen, falls sie noch fehlt.",
    create: "Jetzt anlegen",
    backfill: "IDs nachtragen",
    creating: "Wird gespeichert …",
    cancel: "Abbrechen",
    done: "Import abgeschlossen",
    createdN: "angelegt",
    backfilledN: "IDs nachgetragen",
    dupN: "Duplikate übersprungen",
    errN: "Fehlerzeilen übersprungen",
    failN: "fehlgeschlagen",
    another: "Weitere Datei importieren",
    row: "Zeile",
    name: "Name",
    email: "E-Mail",
    status: "Status",
    note: "Hinweis",
    stNew: "neu",
    stDup: "Duplikat",
    stErr: "Fehler",
    nothingNew: "Keine neuen Studenten in dieser Datei (alles Duplikate oder Fehler).",
    readFail: "Datei konnte nicht gelesen werden.",
  },
  en: {
    title: "Import students via Excel",
    hint: "Upload an Excel file in the required format. Students that already exist (same email) are skipped.",
    format: "Expected format",
    downloadTpl: "Download empty template",
    choose: "Choose Excel file (.xlsx)",
    checking: "Checking file …",
    previewTitle: "Preview",
    newLabel: "new",
    dupLabel: "duplicates (skipped)",
    errLabel: "errors (skipped)",
    willCreate: "Will be created:",
    willBackfill: "No new students – but the ID (column A) is added to existing ones where missing.",
    create: "Create now",
    backfill: "Add IDs",
    creating: "Saving …",
    cancel: "Cancel",
    done: "Import finished",
    createdN: "created",
    backfilledN: "IDs added",
    dupN: "duplicates skipped",
    errN: "error rows skipped",
    failN: "failed",
    another: "Import another file",
    row: "Row",
    name: "Name",
    email: "Email",
    status: "Status",
    note: "Note",
    stNew: "new",
    stDup: "duplicate",
    stErr: "error",
    nothingNew: "No new students in this file (all duplicates or errors).",
    readFail: "The file could not be read.",
  },
};

export default function ExcelImportPanel({
  token,
  templateLabel,
  lang = "de",
  onImported,
}: {
  token: string;
  templateLabel?: string;
  lang?: Lang;
  onImported: () => void;
}) {
  const t = T[lang] || T.de;
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [checking, setChecking] = useState(false);
  const [creating, setCreating] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [result, setResult] = useState<CommitResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const reset = () => {
    setFile(null); setPreview(null); setResult(null); setErr(null);
    if (fileInput.current) fileInput.current.value = "";
  };

  const downloadTemplate = async () => {
    try {
      const res = await partnerAPI.downloadImportTemplate(token);
      const url = URL.createObjectURL(new Blob([res.data]));
      const a = document.createElement("a");
      a.href = url;
      a.download = "Import-Vorlage.xlsx";
      document.body.appendChild(a); a.click(); a.remove();
      URL.revokeObjectURL(url);
    } catch { /* ignore */ }
  };

  const onPick = async (f: File | null) => {
    setErr(null); setResult(null); setPreview(null); setFile(f);
    if (!f) return;
    setChecking(true);
    try {
      const res = await partnerAPI.importPreview(token, f);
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
    setCreating(true); setErr(null);
    try {
      const res = await partnerAPI.importCommit(token, file, false);
      setResult(res.data);
      setPreview(null);
      onImported();
    } catch (e: unknown) {
      const detail = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
      setErr(typeof detail === "string" ? detail : t.readFail);
    } finally {
      setCreating(false);
    }
  };

  const badge = (s: PreviewRow["status"]) => {
    const map = {
      new: ["bg-green-100 text-green-700", t.stNew],
      duplicate: ["bg-amber-100 text-amber-700", t.stDup],
      error: ["bg-red-100 text-red-700", t.stErr],
    } as const;
    const [cls, label] = map[s];
    return <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${cls}`}>{label}</span>;
  };

  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4 mb-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <p className="font-semibold text-gray-900 flex items-center gap-2">
            <FileSpreadsheet className="h-5 w-5 text-emerald-600" /> {t.title}
          </p>
          <p className="text-sm text-gray-500 mt-0.5">{t.hint}</p>
          {templateLabel && (
            <p className="text-xs text-gray-400 mt-0.5">{t.format}: {templateLabel}</p>
          )}
        </div>
        <button
          type="button"
          onClick={() => { setOpen((v) => !v); if (open) reset(); }}
          className="bg-emerald-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-emerald-700 shrink-0 inline-flex items-center gap-2"
        >
          <Upload className="h-4 w-4" /> {open ? t.cancel : t.title}
        </button>
      </div>

      {open && (
        <div className="mt-4 space-y-4">
          <button
            type="button"
            onClick={downloadTemplate}
            className="inline-flex items-center gap-2 text-sm font-medium text-emerald-700 hover:text-emerald-800"
          >
            <Download className="h-4 w-4" /> {t.downloadTpl}
          </button>

          {!result && (
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">{t.choose}</label>
              <input
                ref={fileInput}
                type="file"
                accept=".xlsx"
                onChange={(e) => onPick(e.target.files?.[0] || null)}
                className="block w-full text-sm text-gray-700 file:mr-3 file:py-2 file:px-4 file:rounded-lg file:border-0 file:bg-emerald-50 file:text-emerald-700 hover:file:bg-emerald-100"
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
                <span className="px-3 py-1 rounded-lg bg-red-50 text-red-700">{preview.summary.error} {t.errLabel}</span>
              </div>

              <div className="max-h-80 overflow-auto border border-gray-200 rounded-lg">
                <table className="w-full text-sm">
                  <thead className="bg-gray-50 sticky top-0">
                    <tr className="text-left text-gray-600">
                      <th className="px-3 py-2">{t.row}</th>
                      <th className="px-3 py-2">{t.name}</th>
                      <th className="px-3 py-2">{t.email}</th>
                      <th className="px-3 py-2">{t.status}</th>
                      <th className="px-3 py-2">{t.note}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.rows.map((r) => (
                      <tr key={r.row_number} className="border-t border-gray-100">
                        <td className="px-3 py-1.5 text-gray-400">{r.external_id || r.row_number}</td>
                        <td className="px-3 py-1.5">{r.name || "—"}</td>
                        <td className="px-3 py-1.5 text-gray-600">{r.email || "—"}</td>
                        <td className="px-3 py-1.5">{badge(r.status)}</td>
                        <td className="px-3 py-1.5 text-xs text-gray-500">
                          {[...r.errors, ...r.warnings].join(" · ")}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {(preview.summary.new > 0 || preview.summary.duplicate > 0) ? (
                <div className="flex items-center gap-3">
                  <span className="text-sm text-gray-700">
                    {preview.summary.new > 0
                      ? <>{t.willCreate} <strong>{preview.summary.new}</strong></>
                      : t.willBackfill}
                  </span>
                  <button
                    type="button"
                    onClick={doCommit}
                    disabled={creating}
                    className="bg-emerald-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-emerald-700 disabled:opacity-50 inline-flex items-center gap-2"
                  >
                    {creating ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle className="h-4 w-4" />}
                    {creating ? t.creating : (preview.summary.new > 0 ? t.create : t.backfill)}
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
                {!!result.backfilled_ref && result.backfilled_ref > 0 && (
                  <span className="px-3 py-1 rounded-lg bg-blue-50 text-blue-700">{result.backfilled_ref} {t.backfilledN}</span>
                )}
                <span className="px-3 py-1 rounded-lg bg-amber-50 text-amber-700">{result.skipped_duplicate} {t.dupN}</span>
                <span className="px-3 py-1 rounded-lg bg-gray-100 text-gray-600">{result.skipped_error} {t.errN}</span>
                {result.failed > 0 && (
                  <span className="px-3 py-1 rounded-lg bg-red-50 text-red-700">{result.failed} {t.failN}</span>
                )}
              </div>
              <button type="button" onClick={reset} className="text-sm font-medium text-emerald-700 hover:text-emerald-800">
                {t.another}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
