"use client";

import { useState, useEffect, useCallback } from "react";
import { betriebAccessAPI } from "@/lib/api";
import {
  Link2, Copy, Check, Loader2, KeyRound, RefreshCw, Trash2, ShieldCheck, ShieldOff, Info,
  Mail, Send, Upload,
} from "lucide-react";

interface AccessInfo {
  exists: boolean;
  token?: string;
  url?: string;
  is_active?: boolean;
  last_accessed_at?: string | null;
  notify_email?: string | null;
  can_upload_documents?: boolean;
  last_status_email_at?: string | null;
}

export default function BetriebAccessPanel({ companyId }: { companyId: number }) {
  const [access, setAccess] = useState<AccessInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [email, setEmail] = useState("");
  const [sending, setSending] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const a = await betriebAccessAPI.get(companyId);
      setAccess(a.data);
      setEmail(a.data?.notify_email || "");
    } finally {
      setLoading(false);
    }
  }, [companyId]);

  useEffect(() => { load(); }, [load]);

  const saveEmail = async () => {
    setBusy(true);
    try {
      await betriebAccessAPI.update(companyId, { notify_email: email.trim() });
      await load();
    } finally { setBusy(false); }
  };

  const toggleUpload = async () => {
    setBusy(true);
    try {
      await betriebAccessAPI.update(companyId, { can_upload_documents: !access?.can_upload_documents });
      await load();
    } finally { setBusy(false); }
  };

  const sendUpdate = async () => {
    if (!access?.notify_email) { alert("Bitte zuerst eine E-Mail-Adresse speichern."); return; }
    if (!confirm(`Status-Update jetzt an ${access.notify_email} senden?`)) return;
    setSending(true);
    try {
      const r = await betriebAccessAPI.sendStatusUpdate(companyId);
      const d = r.data || {};
      alert(`Status-Update gesendet an ${d.sent_to}.\n${d.student_count} Kandidat(en), ${d.new_documents} neue Unterlage(n).`);
      await load();
    } catch (e: unknown) {
      const msg = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail || "Versand fehlgeschlagen.";
      alert(msg);
    } finally { setSending(false); }
  };

  const fmtDateTime = (iso?: string | null) => {
    if (!iso) return null;
    const d = new Date(iso);
    if (isNaN(d.getTime())) return null;
    return d.toLocaleString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
  };

  const createOrReset = async (reset = false) => {
    if (!access?.exists && !pw) { alert("Bitte ein Passwort setzen."); return; }
    setBusy(true);
    try {
      await betriebAccessAPI.createOrReset(companyId, { password: pw || undefined });
      setPw("");
      await load();
      if (reset) alert("Neuer Link erzeugt – der alte Link funktioniert nicht mehr.");
    } finally { setBusy(false); }
  };

  const changePassword = async () => {
    if (!pw) { alert("Bitte neues Passwort eingeben."); return; }
    setBusy(true);
    try {
      await betriebAccessAPI.update(companyId, { password: pw });
      setPw("");
      alert("Passwort geändert.");
    } finally { setBusy(false); }
  };

  const toggleActive = async () => {
    setBusy(true);
    try {
      await betriebAccessAPI.update(companyId, { is_active: !access?.is_active });
      await load();
    } finally { setBusy(false); }
  };

  const remove = async () => {
    if (!confirm("Zugang wirklich löschen? Der Link wird ungültig.")) return;
    setBusy(true);
    try { await betriebAccessAPI.remove(companyId); await load(); }
    finally { setBusy(false); }
  };

  const copyUrl = () => {
    if (!access?.url) return;
    navigator.clipboard?.writeText(access.url);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  if (loading) {
    return <div className="py-4 text-gray-400"><Loader2 className="h-5 w-5 animate-spin" /></div>;
  }

  return (
    <div className="mt-6 border-t pt-5">
      <h3 className="text-sm font-semibold text-gray-900 flex items-center gap-2 mb-3">
        <Link2 className="h-4 w-4 text-primary-600" /> Firmen-Zugang (passwortgeschützt)
      </h3>

      {!access?.exists ? (
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={pw}
            onChange={(e) => setPw(e.target.value)}
            placeholder="Passwort für die Firma festlegen"
            className="input-field flex-1 min-w-[200px]"
          />
          <button onClick={() => createOrReset(false)} disabled={busy} className="btn-primary disabled:opacity-50">
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : "Zugang erstellen"}
          </button>
        </div>
      ) : (
        <div className="space-y-3">
          <div className="flex items-center gap-2 flex-wrap">
            <code className="text-xs bg-gray-100 rounded px-2 py-1 flex-1 min-w-[220px] truncate">{access.url}</code>
            <button onClick={copyUrl} className="btn-secondary inline-flex items-center gap-1 text-sm">
              {copied ? <Check className="h-4 w-4 text-green-600" /> : <Copy className="h-4 w-4" />}
              {copied ? "Kopiert" : "Link kopieren"}
            </button>
          </div>

          <div className="flex items-center gap-2 flex-wrap text-sm">
            <span className={`inline-flex items-center gap-1 px-2 py-1 rounded-full border text-xs ${access.is_active ? "bg-green-50 text-green-700 border-green-200" : "bg-gray-100 text-gray-500 border-gray-200"}`}>
              {access.is_active ? <ShieldCheck className="h-3 w-3" /> : <ShieldOff className="h-3 w-3" />}
              {access.is_active ? "Aktiv" : "Gesperrt"}
            </span>
            <button onClick={toggleActive} disabled={busy} className="btn-secondary text-sm disabled:opacity-50">
              {access.is_active ? "Sperren" : "Aktivieren"}
            </button>
            <button onClick={() => createOrReset(true)} disabled={busy} className="btn-secondary text-sm inline-flex items-center gap-1 disabled:opacity-50">
              <RefreshCw className="h-3.5 w-3.5" /> Neuer Link
            </button>
            <button onClick={remove} disabled={busy} className="text-sm text-red-600 inline-flex items-center gap-1 hover:underline disabled:opacity-50">
              <Trash2 className="h-3.5 w-3.5" /> Löschen
            </button>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <div className="relative flex-1 min-w-[200px]">
              <KeyRound className="h-4 w-4 text-gray-400 absolute left-2.5 top-2.5" />
              <input
                type="text"
                value={pw}
                onChange={(e) => setPw(e.target.value)}
                placeholder="Neues Passwort"
                className="input-field w-full pl-8"
              />
            </div>
            <button onClick={changePassword} disabled={busy || !pw} className="btn-secondary text-sm disabled:opacity-50">
              Passwort ändern
            </button>
          </div>

          {/* Unterlagen-Upload durch den Betrieb freigeben */}
          <div className="flex items-center gap-2 flex-wrap border-t pt-3">
            <label className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer">
              <input
                type="checkbox"
                checked={!!access.can_upload_documents}
                onChange={toggleUpload}
                disabled={busy}
                className="h-4 w-4 accent-primary-600"
              />
              <Upload className="h-4 w-4 text-gray-400" />
              Darf Unterlagen hochladen (Arbeitsvertrag, Wohnungsbestätigung)
            </label>
          </div>

          {/* Status-Update per E-Mail */}
          <div className="border-t pt-3 space-y-2">
            <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide">Status-Update per E-Mail</p>
            <div className="flex items-center gap-2 flex-wrap">
              <div className="relative flex-1 min-w-[220px]">
                <Mail className="h-4 w-4 text-gray-400 absolute left-2.5 top-2.5" />
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="E-Mail des Betriebs für Status-Updates"
                  className="input-field w-full pl-8"
                />
              </div>
              <button onClick={saveEmail} disabled={busy || email.trim() === (access.notify_email || "")} className="btn-secondary text-sm disabled:opacity-50">
                E-Mail speichern
              </button>
              <button
                onClick={sendUpdate}
                disabled={sending || !access.notify_email}
                className="btn-primary text-sm inline-flex items-center gap-1.5 disabled:opacity-50"
              >
                {sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
                Status-Update senden
              </button>
            </div>
            <p className="text-xs text-gray-500">
              {access.last_status_email_at
                ? `Zuletzt gesendet: ${fmtDateTime(access.last_status_email_at)}. Es werden Status + seit dann neue Unterlagen gesammelt.`
                : "Noch kein Status-Update gesendet. Beim ersten Versand gelten alle freigegebenen Unterlagen als neu."}
            </p>
          </div>
        </div>
      )}

      <p className="mt-3 text-xs text-gray-500 flex items-start gap-1.5">
        <Info className="h-3.5 w-3.5 mt-0.5 shrink-0" />
        Welche Dokumente die Firma sieht, gibst du direkt bei der Zuteilung frei
        (Bewerber-Anfragen → Kandidat öffnen → Dokumente → Auge).
      </p>
    </div>
  );
}
