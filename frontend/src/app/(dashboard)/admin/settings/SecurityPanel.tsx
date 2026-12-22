"use client";

import { useCallback, useEffect, useState } from "react";
import toast from "react-hot-toast";
import { ShieldCheck, ShieldAlert, Loader2, Trash2, KeyRound, Download, Copy, Check } from "lucide-react";
import { adminSecurityAPI, authAPI } from "@/lib/api";
import { getErrorMessage } from "@/lib/errors";

interface Overview {
  mfa_required: boolean;
  admin_session_hours: number;
  download_alert_per_hour: number;
  admins: { email: string; is_active: boolean; mfa_enabled: boolean; backup_codes_left: number; last_login_at: string | null }[];
  downloads_7d: { actor: string; label: string | null; role: string | null; files: number; applicants: number; last_at: string }[];
  passport_retention: {
    enabled: boolean; months: number; due_count: number; total_passports: number; cutoff: string;
    oldest_due_uploaded_at: string | null;
    last_run: { at?: string; passports_deleted?: number; passports_failed?: number; triggered_by?: string } | null;
  };
}

const fmt = (d?: string | null) => (d ? new Date(d).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" }) : "–");
const ROLE: Record<string, string> = { admin: "Admin", company: "Firma", applicant: "Bewerber", partner: "Partner", betrieb: "Betrieb-Portal" };

export default function SecurityPanel() {
  const [data, setData] = useState<Overview | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [regenCode, setRegenCode] = useState("");
  const [newCodes, setNewCodes] = useState<string[] | null>(null);
  const [copied, setCopied] = useState(false);

  const load = useCallback(async () => {
    try { setData((await adminSecurityAPI.overview()).data); } catch (e) { toast.error(getErrorMessage(e, "Datensicherheit konnte nicht geladen werden")); }
  }, []);
  useEffect(() => { load(); }, [load]);

  if (!data) return <div className="card mb-8 flex justify-center py-8"><Loader2 className="h-6 w-6 animate-spin text-primary-600" /></div>;
  const r = data.passport_retention;

  const toggleRetention = async () => {
    const next = !r.enabled;
    if (next && !confirm(
      `Löschfrist für Reisepässe einschalten?\n\nAb dann werden Pass-Kopien ${r.months} Monate nach dem Hochladen automatisch und endgültig gelöscht (täglich um 4 Uhr).` +
      (r.due_count ? `\n\nBeim nächsten Lauf betrifft das ${r.due_count} Pass-Kopie(n), hochgeladen vor dem ${new Date(r.cutoff).toLocaleDateString("de-DE")}.` : "")
    )) return;
    setBusy("ret");
    try { await adminSecurityAPI.setPassportRetention(next); await load(); toast.success(next ? "Löschfrist eingeschaltet" : "Löschfrist ausgeschaltet"); }
    catch (e) { toast.error(getErrorMessage(e, "Speichern fehlgeschlagen")); }
    finally { setBusy(null); }
  };

  const runNow = async () => {
    if (!confirm(`Jetzt ${r.due_count} Pass-Kopie(n) endgültig löschen? Das kann nicht rückgängig gemacht werden.`)) return;
    setBusy("run");
    try {
      const res = await adminSecurityAPI.runPassportRetention();
      toast.success(`${res.data.result.passports_deleted} Pass-Kopie(n) gelöscht`);
      await load();
    } catch (e) { toast.error(getErrorMessage(e, "Löschen fehlgeschlagen")); }
    finally { setBusy(null); }
  };

  const regenerate = async () => {
    setBusy("codes");
    try {
      const res = await authAPI.mfaRegenerateBackupCodes(regenCode);
      setNewCodes(res.data.backup_codes); setRegenCode(""); await load();
    } catch (e) { toast.error(getErrorMessage(e, "Code ist falsch")); }
    finally { setBusy(null); }
  };

  return (
    <div className="card mb-8">
      <div className="flex items-center gap-3 mb-6">
        <div className="p-2 bg-green-100 rounded-lg"><ShieldCheck className="h-6 w-6 text-green-700" /></div>
        <div>
          <h2 className="text-xl font-semibold text-gray-900">Datensicherheit</h2>
          <p className="text-sm text-gray-500">Zwei-Faktor-Anmeldung, Dokument-Zugriffe und Löschfristen</p>
        </div>
      </div>

      {/* 2FA */}
      <h3 className="font-semibold text-gray-900 mb-2">Zwei-Faktor-Anmeldung (Admins)</h3>
      <p className="text-sm text-gray-600 mb-3">
        {data.mfa_required
          ? `Pflicht für alle Admins. Admin-Sitzungen laufen nach ${data.admin_session_hours} Stunden ab. Jede Admin-Anmeldung wird per Telegram gemeldet.`
          : "Achtung: 2FA ist per Notschalter (ADMIN_MFA_REQUIRED=false) ausgeschaltet."}
      </p>
      <div className="overflow-x-auto mb-3">
        <table className="text-sm min-w-full">
          <thead><tr className="text-left text-gray-500"><th className="py-1 pr-4">Admin</th><th className="py-1 pr-4">2FA</th><th className="py-1 pr-4">Notfall-Codes</th><th className="py-1">Letzte Anmeldung</th></tr></thead>
          <tbody>
            {data.admins.map((a) => (
              <tr key={a.email} className="border-t border-gray-100">
                <td className="py-1.5 pr-4">{a.email}{!a.is_active && <span className="ml-1 text-xs text-gray-400">(deaktiviert)</span>}</td>
                <td className="py-1.5 pr-4">{a.mfa_enabled
                  ? <span className="inline-flex items-center gap-1 text-green-700"><ShieldCheck className="h-4 w-4" /> aktiv</span>
                  : <span className="inline-flex items-center gap-1 text-amber-700"><ShieldAlert className="h-4 w-4" /> beim nächsten Login</span>}</td>
                <td className={`py-1.5 pr-4 ${a.mfa_enabled && a.backup_codes_left < 3 ? "text-red-600 font-medium" : ""}`}>{a.mfa_enabled ? a.backup_codes_left : "–"}</td>
                <td className="py-1.5">{fmt(a.last_login_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center gap-2 mb-2">
        <KeyRound className="h-4 w-4 text-gray-500" />
        <span className="text-sm text-gray-700">Neue Notfall-Codes für dich:</span>
        <input value={regenCode} onChange={(e) => setRegenCode(e.target.value.replace(/\D/g, ""))} maxLength={6} inputMode="numeric"
          placeholder="App-Code" className="input-styled w-28 py-1.5 text-center font-mono" />
        <button onClick={regenerate} disabled={regenCode.length !== 6 || busy === "codes"} className="btn-secondary py-1.5 text-sm disabled:opacity-50">
          {busy === "codes" ? <Loader2 className="h-4 w-4 animate-spin" /> : "Erzeugen"}
        </button>
      </div>
      {newCodes && (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm">
          <p className="font-medium text-amber-900 mb-2">Neue Notfall-Codes (alte sind ungültig) – nur jetzt sichtbar, bitte sicher speichern:</p>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-1 font-mono">{newCodes.map((c) => <span key={c}>{c}</span>)}</div>
          <button onClick={async () => { try { await navigator.clipboard.writeText(newCodes.join("\n")); setCopied(true); } catch { /* ignore */ } }}
            className="mt-2 inline-flex items-center gap-1 text-primary-700">{copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />} Kopieren</button>
        </div>
      )}

      {/* Downloads */}
      <h3 className="font-semibold text-gray-900 mt-6 mb-2 flex items-center gap-2"><Download className="h-4 w-4" /> Dokument-Downloads (letzte 7 Tage)</h3>
      <p className="text-sm text-gray-600 mb-3">
        Alle Downloads von Bewerber-Dokumenten werden protokolliert (12 Monate). Lädt ein Zugang mehr als {data.download_alert_per_hour} Dateien pro Stunde, kommt ein Telegram-Alarm.
      </p>
      {data.downloads_7d.length === 0 ? <p className="text-sm text-gray-400 mb-4">Keine Downloads.</p> : (
        <div className="overflow-x-auto mb-4">
          <table className="text-sm min-w-full">
            <thead><tr className="text-left text-gray-500"><th className="py-1 pr-4">Zugang</th><th className="py-1 pr-4">Art</th><th className="py-1 pr-4">Dateien</th><th className="py-1 pr-4">Bewerber</th><th className="py-1">Zuletzt</th></tr></thead>
            <tbody>
              {data.downloads_7d.map((d) => (
                <tr key={d.actor} className="border-t border-gray-100">
                  <td className="py-1.5 pr-4">{d.label || d.actor}</td>
                  <td className="py-1.5 pr-4">{ROLE[d.role || ""] || d.role || "–"}</td>
                  <td className="py-1.5 pr-4">{d.files}</td>
                  <td className="py-1.5 pr-4">{d.applicants}</td>
                  <td className="py-1.5">{fmt(d.last_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Löschfrist */}
      <h3 className="font-semibold text-gray-900 mt-6 mb-2 flex items-center gap-2"><Trash2 className="h-4 w-4" /> Löschfrist Reisepässe</h3>
      <div className="flex items-start justify-between gap-4 p-4 rounded-xl border border-gray-200 bg-gray-50">
        <div className="text-sm text-gray-700 space-y-1">
          <p>Pass-Kopien werden <strong>{r.months} Monate nach dem Hochladen</strong> automatisch und endgültig gelöscht (täglicher Lauf).</p>
          <p>Gespeichert: <strong>{r.total_passports}</strong> Pass-Kopien · davon älter als {r.months} Monate: <strong className={r.due_count ? "text-red-700" : ""}>{r.due_count}</strong>
            {r.oldest_due_uploaded_at && <> (älteste vom {new Date(r.oldest_due_uploaded_at).toLocaleDateString("de-DE")})</>}</p>
          {r.last_run?.at && <p className="text-gray-500">Letzter Lauf: {fmt(r.last_run.at)} – {r.last_run.passports_deleted ?? 0} gelöscht ({r.last_run.triggered_by})</p>}
          {!r.enabled && <p className="text-amber-700">Derzeit ausgeschaltet – es wird nichts gelöscht.</p>}
        </div>
        <button onClick={toggleRetention} disabled={busy === "ret"}
          className={`shrink-0 px-4 py-2 rounded-lg text-sm font-medium ${r.enabled ? "bg-green-600 text-white hover:bg-green-700" : "bg-white border border-gray-300 text-gray-700 hover:bg-gray-100"}`}>
          {busy === "ret" ? <Loader2 className="h-4 w-4 animate-spin" /> : r.enabled ? "Eingeschaltet" : "Einschalten"}
        </button>
      </div>
      {r.enabled && r.due_count > 0 && (
        <button onClick={runNow} disabled={busy === "run"} className="mt-3 inline-flex items-center gap-2 px-3 py-2 rounded-lg border border-red-300 text-red-700 text-sm hover:bg-red-50 disabled:opacity-50">
          {busy === "run" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />} Jetzt {r.due_count} löschen (statt auf den nächsten Lauf zu warten)
        </button>
      )}
      <p className="text-xs text-gray-500 mt-3">Details: Löschkonzept (docs/datenschutz/loeschkonzept.md im Projekt).</p>
    </div>
  );
}
