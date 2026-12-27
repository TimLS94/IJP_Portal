"use client";

import { useState, useEffect } from "react";
import {
  Link2, Plus, Trash2, Copy, Check, X, Users,
  Loader2, ToggleLeft, ToggleRight, ExternalLink, Shield, Lock, Eye, EyeOff, Mail, Building2, Upload
} from "lucide-react";
import { adminPartnerLinksAPI, adminAPI, crmAPI } from "@/lib/api";
import toast from "react-hot-toast";

interface ApplicantInvite {
  id: number;
  source_name: string;
  source_country?: string;
  is_active: boolean;
}

interface PartnerLink {
  id: number;
  name: string;
  partner_source: string;
  token: string;
  is_active: boolean;
  notes?: string;
  can_add_students?: boolean;
  can_edit_students?: boolean;
  can_add_interview_candidates?: boolean;
  send_onboarding_email?: boolean;
  can_import_students?: boolean;
  import_template?: string;
  can_import_documents?: boolean;
  notification_emails?: string;
  documents_to_partner?: boolean;
  has_password?: boolean;
  password?: string | null;
  applicant_count: number;
  employer_option_ids?: number[];
  created_at: string;
  last_accessed_at?: string;
}

interface CrmBetrieb { id: number; name: string; city?: string | null; }

/** Auswahl der CRM-Betriebe, die der Partner im Wunsch-Arbeitgeber-Dropdown sieht. */
function EmployerOptionsEditor({ link, betriebe, onSaved, onClose }: {
  link: PartnerLink; betriebe: CrmBetrieb[]; onSaved: () => void; onClose: () => void;
}) {
  const [selected, setSelected] = useState<Set<number>>(new Set(link.employer_option_ids || []));
  const [q, setQ] = useState("");
  const [saving, setSaving] = useState(false);
  const shown = betriebe.filter((b) => !q.trim() || `${b.name} ${b.city || ""}`.toLowerCase().includes(q.toLowerCase()));
  const toggle = (id: number) => setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const save = async () => {
    setSaving(true);
    try {
      await adminPartnerLinksAPI.update(link.id, { employer_option_ids: Array.from(selected) });
      toast.success("Arbeitgeber-Auswahl gespeichert");
      onSaved();
      onClose();
    } catch {
      toast.error("Konnte nicht gespeichert werden");
    } finally {
      setSaving(false);
    }
  };
  return (
    <div className="mt-3 border border-gray-200 rounded-lg p-3 bg-gray-50">
      <p className="text-xs text-gray-600 mb-2">
        Diese Betriebe kann <b>{link.name}</b> im Partner-Portal je Student als <b>Wunsch-Arbeitgeber</b> vorschlagen.
        Die echte Zuordnung machst weiterhin du.
      </p>
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Betrieb suchen …"
        className="w-full mb-2 px-2 py-1.5 border border-gray-300 rounded text-sm" />
      <div className="max-h-56 overflow-y-auto bg-white border border-gray-200 rounded divide-y divide-gray-100">
        {shown.length === 0 && <p className="text-xs text-gray-400 p-2">Keine Betriebe gefunden</p>}
        {shown.map((b) => (
          <label key={b.id} className="flex items-center gap-2 px-2 py-1.5 text-sm cursor-pointer hover:bg-gray-50">
            <input type="checkbox" className="accent-primary-600" checked={selected.has(b.id)} onChange={() => toggle(b.id)} />
            <span>{b.name}</span>{b.city && <span className="text-xs text-gray-400">{b.city}</span>}
          </label>
        ))}
      </div>
      <div className="flex items-center justify-between mt-2">
        <span className="text-xs text-gray-500">{selected.size} ausgewählt</span>
        <div className="flex gap-2">
          <button onClick={onClose} className="px-3 py-1.5 text-sm rounded border border-gray-300 hover:bg-gray-100">Abbrechen</button>
          <button onClick={save} disabled={saving}
            className="px-3 py-1.5 text-sm rounded bg-primary-600 text-white hover:bg-primary-700 disabled:opacity-50">
            {saving ? "Speichert …" : "Speichern"}
          </button>
        </div>
      </div>
    </div>
  );
}

const FRONTEND_URL =
  process.env.NEXT_PUBLIC_FRONTEND_URL ||
  (typeof window !== "undefined" ? window.location.origin : "https://www.jobonportal.de");

export default function AdminPartnerLinksPage() {
  const [links, setLinks] = useState<PartnerLink[]>([]);
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [creating, setCreating] = useState(false);
  const [copiedToken, setCopiedToken] = useState<string | null>(null);
  const [revealedPwId, setRevealedPwId] = useState<number | null>(null);
  const [employerEditId, setEmployerEditId] = useState<number | null>(null);
  const [betriebe, setBetriebe] = useState<CrmBetrieb[]>([]);
  const openEmployerEditor = async (link: PartnerLink) => {
    if (employerEditId === link.id) { setEmployerEditId(null); return; }
    if (betriebe.length === 0) {
      try {
        const r = await crmAPI.getCompanies();
        setBetriebe((r.data || []).map((b: CrmBetrieb) => ({ id: b.id, name: b.name, city: b.city }))
          .sort((a: CrmBetrieb, b: CrmBetrieb) => a.name.localeCompare(b.name, "de")));
      } catch {
        toast.error("CRM-Betriebe konnten nicht geladen werden");
        return;
      }
    }
    setEmployerEditId(link.id);
  };
  const [inviteSources, setInviteSources] = useState<ApplicantInvite[]>([]);
  const [importTemplates, setImportTemplates] = useState<{ key: string; label: string }[]>([]);

  const [form, setForm] = useState({
    name: "",
    partner_source: "",
    notes: "",
    notification_emails: "",
  });

  const loadInviteSources = async () => {
    try {
      const res = await adminAPI.listApplicantInvites();
      setInviteSources(res.data.invites || []);
    } catch {
      // silent
    }
  };

  const loadLinks = async () => {
    try {
      const res = await adminPartnerLinksAPI.list();
      setLinks(res.data.links);
    } catch {
      toast.error("Fehler beim Laden der Partner-Links");
    } finally {
      setLoading(false);
    }
  };

  const setImportTemplate = async (link: PartnerLink, value: string) => {
    try {
      // Vorlage wählen = Import gleichzeitig an/aus: leere Auswahl schaltet ihn ab.
      await adminPartnerLinksAPI.update(link.id, {
        import_template: value,
        can_import_students: !!value,
      });
      toast.success(value ? "Excel-Import aktiviert" : "Excel-Import deaktiviert");
      loadLinks();
    } catch {
      toast.error("Fehler beim Aktualisieren");
    }
  };

  useEffect(() => {
    loadLinks();
    loadInviteSources();
    adminPartnerLinksAPI.importTemplates()
      .then((res) => setImportTemplates(res.data.templates || []))
      .catch(() => { /* Dropdown bleibt leer */ });
  }, []);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.name.trim() || !form.partner_source.trim()) {
      toast.error("Name und Partnerquelle sind Pflichtfelder");
      return;
    }
    setCreating(true);
    try {
      await adminPartnerLinksAPI.create({
        name: form.name.trim(),
        partner_source: form.partner_source.trim(),
        notes: form.notes.trim() || null,
        notification_emails: form.notification_emails.trim() || null,
      });
      toast.success("Partner-Link erstellt");
      setForm({ name: "", partner_source: "", notes: "", notification_emails: "" });
      setShowCreate(false);
      loadLinks();
    } catch {
      toast.error("Fehler beim Erstellen");
    } finally {
      setCreating(false);
    }
  };

  const toggleActive = async (link: PartnerLink) => {
    try {
      await adminPartnerLinksAPI.update(link.id, { is_active: !link.is_active });
      toast.success(link.is_active ? "Link deaktiviert" : "Link aktiviert");
      loadLinks();
    } catch {
      toast.error("Fehler beim Aktualisieren");
    }
  };

  const togglePermission = async (link: PartnerLink, field: "can_add_students" | "can_edit_students" | "can_add_interview_candidates" | "send_onboarding_email" | "documents_to_partner" | "can_import_documents") => {
    const current = field === "can_add_students" ? link.can_add_students
      : field === "can_edit_students" ? link.can_edit_students
      : field === "can_add_interview_candidates" ? link.can_add_interview_candidates
      : field === "documents_to_partner" ? link.documents_to_partner
      : field === "can_import_documents" ? link.can_import_documents
      : link.send_onboarding_email;
    const next = !current;
    try {
      await adminPartnerLinksAPI.update(link.id, { [field]: next });
      toast.success("Berechtigung aktualisiert");
      loadLinks();
    } catch {
      toast.error("Fehler beim Aktualisieren");
    }
  };

  const setLinkPassword = async (link: PartnerLink) => {
    const pw = window.prompt(
      link.has_password
        ? `Neues Passwort für "${link.name}" eingeben (leer lassen = Passwortschutz entfernen):`
        : `Passwort für "${link.name}" festlegen (der Partner muss es beim Öffnen des Links eingeben):`,
      ""
    );
    if (pw === null) return; // Abbrechen
    try {
      await adminPartnerLinksAPI.update(link.id, { password: pw });
      toast.success(pw.trim() ? "Passwort gesetzt" : "Passwortschutz entfernt");
      loadLinks();
    } catch {
      toast.error("Fehler beim Speichern des Passworts");
    }
  };

  const setNotificationEmails = async (link: PartnerLink) => {
    const current = link.notification_emails || "";
    const value = window.prompt(
      `Benachrichtigungs-E-Mails für "${link.name}" (durch Komma trennen, leer = keine).\n` +
      `Diese Adressen werden bei jeder Status-Änderung eines Bewerbers informiert:`,
      current
    );
    if (value === null) return; // Abbrechen
    try {
      await adminPartnerLinksAPI.update(link.id, { notification_emails: value.trim() });
      toast.success(value.trim() ? "Benachrichtigungs-E-Mails gespeichert" : "Benachrichtigungen entfernt");
      loadLinks();
    } catch {
      toast.error("Fehler beim Speichern der E-Mails");
    }
  };

  const handleDelete = async (link: PartnerLink) => {
    if (!confirm(`Partner-Link "${link.name}" wirklich löschen? Der Link wird sofort ungültig.`)) return;
    try {
      await adminPartnerLinksAPI.delete(link.id);
      toast.success("Link gelöscht");
      loadLinks();
    } catch {
      toast.error("Fehler beim Löschen");
    }
  };

  const copyLink = (token: string) => {
    const url = `${FRONTEND_URL}/partner/${token}`;
    navigator.clipboard.writeText(url);
    setCopiedToken(token);
    toast.success("Link kopiert");
    setTimeout(() => setCopiedToken(null), 2000);
  };

  const formatDate = (d?: string | null) => {
    if (!d) return "–";
    return new Date(d).toLocaleDateString("de-DE", {
      day: "2-digit", month: "2-digit", year: "numeric",
    });
  };

  return (
    <div className="max-w-5xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between mb-8">
        <div className="flex items-center gap-3">
          <Link2 className="h-8 w-8 text-primary-600" />
          <div>
            <h1 className="text-3xl font-bold text-gray-900">Partner-Links</h1>
            <p className="text-gray-600">
              Read-only Zugriff für externe Partner auf ihre eigenen Bewerber
            </p>
          </div>
        </div>
        <button
          onClick={() => setShowCreate(!showCreate)}
          className="btn-primary flex items-center gap-2"
        >
          <Plus className="h-5 w-5" />
          Neuer Link
        </button>
      </div>

      {/* Erklärungs-Box */}
      <div className="card mb-6 bg-blue-50 border border-blue-200">
        <div className="flex gap-3">
          <Shield className="h-5 w-5 text-blue-600 shrink-0 mt-0.5" />
          <div className="text-sm text-blue-800 space-y-1">
            <p className="font-semibold">So funktionieren Partner-Links:</p>
            <ul className="list-disc list-inside space-y-0.5 text-blue-700">
              <li>Jeder Link ist mit einer Bewerber-Einladung verknüpft und zeigt nur deren Bewerber</li>
              <li>Partner sehen Namen, Dokumentenstatus und IJP-Auftragsstatus – keine Dateien</li>
              <li>Kein Login nötig – Zugriff nur über den geheimen Link-Token</li>
              <li>Links können jederzeit deaktiviert oder gelöscht werden</li>
            </ul>
          </div>
        </div>
      </div>

      {/* Formular: Neuen Link erstellen */}
      {showCreate && (
        <div className="card mb-6 border-2 border-primary-200 bg-primary-50">
          <h2 className="text-lg font-bold text-gray-900 mb-4 flex items-center gap-2">
            <Plus className="h-5 w-5 text-primary-600" />
            Neuen Partner-Link erstellen
          </h2>
          <form onSubmit={handleCreate} className="grid md:grid-cols-2 gap-4">
            <div>
              <label className="label">Partnername (Anzeigename)</label>
              <input
                type="text"
                className="input-styled"
                placeholder="z.B. Janara Sprachschule"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                required
              />
              <p className="text-xs text-gray-500 mt-1">
                Wird dem Partner auf seiner Seite angezeigt
              </p>
            </div>
            <div>
              <label className="label">Partnerquelle (Bewerber-Einladung)</label>
              <select
                className="input-styled"
                value={form.partner_source}
                onChange={(e) => setForm({ ...form, partner_source: e.target.value })}
                required
              >
                <option value="">— Quelle auswählen —</option>
                {inviteSources.map((inv) => (
                  <option key={inv.id} value={inv.source_name}>
                    {inv.source_name}{inv.source_country ? ` (${inv.source_country})` : ""}
                    {!inv.is_active ? " [inaktiv]" : ""}
                  </option>
                ))}
              </select>
              <p className="text-xs text-gray-500 mt-1">
                Aus den angelegten Bewerber-Einladungen
              </p>
            </div>
            <div className="md:col-span-2">
              <label className="label">Interne Notiz (optional)</label>
              <input
                type="text"
                className="input-styled"
                placeholder="z.B. Vertrag gültig bis 12/2026"
                value={form.notes}
                onChange={(e) => setForm({ ...form, notes: e.target.value })}
              />
            </div>
            <div className="md:col-span-2">
              <label className="label">Benachrichtigungs-E-Mails (optional)</label>
              <textarea
                className="input-styled"
                rows={2}
                placeholder="E-Mails durch Komma oder Zeilenumbruch trennen – z.B. kontakt@sprachschule.de, leitung@sprachschule.de"
                value={form.notification_emails}
                onChange={(e) => setForm({ ...form, notification_emails: e.target.value })}
              />
              <p className="text-xs text-gray-500 mt-1">
                Diese Adressen bekommen eine E-Mail, sobald IJP den Status eines Bewerbers dieses Partners ändert.
              </p>
            </div>
            <div className="md:col-span-2 flex gap-3">
              <button type="submit" disabled={creating} className="btn-primary flex items-center gap-2">
                {creating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
                Link erstellen
              </button>
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="btn-secondary"
              >
                Abbrechen
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Liste */}
      {loading ? (
        <div className="flex justify-center py-16">
          <Loader2 className="h-10 w-10 text-primary-600 animate-spin" />
        </div>
      ) : links.length === 0 ? (
        <div className="card text-center py-16">
          <Link2 className="h-16 w-16 text-gray-300 mx-auto mb-4" />
          <p className="text-gray-500 text-lg">Noch keine Partner-Links</p>
          <p className="text-gray-400 text-sm mt-1">
            Erstelle den ersten Link über die Schaltfläche oben
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {links.map((link) => (
            <div
              key={link.id}
              className={`card border-2 transition-colors ${
                link.is_active ? "border-gray-200" : "border-gray-100 bg-gray-50 opacity-70"
              }`}
            >
              <div className="flex items-start justify-between gap-4">
                {/* Infos */}
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-3 flex-wrap">
                    <h3 className="font-bold text-gray-900 text-lg">{link.name}</h3>
                    <span
                      className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                        link.is_active
                          ? "bg-green-100 text-green-700"
                          : "bg-red-100 text-red-700"
                      }`}
                    >
                      {link.is_active ? "Aktiv" : "Deaktiviert"}
                    </span>
                    <span className="flex items-center gap-1 text-sm text-gray-500">
                      <Users className="h-4 w-4" />
                      {link.applicant_count} Bewerber
                    </span>
                  </div>

                  <p className="text-sm text-gray-500 mt-1">
                    Quelle:{" "}
                    <code className="bg-gray-100 px-1.5 py-0.5 rounded text-xs font-mono">
                      {link.partner_source}
                    </code>
                  </p>

                  {link.notes && (
                    <p className="text-sm text-gray-400 mt-1 italic">{link.notes}</p>
                  )}

                  <div className="flex gap-4 mt-2 text-xs text-gray-400">
                    <span>Erstellt: {formatDate(link.created_at)}</span>
                    <span>Letzter Zugriff: {formatDate(link.last_accessed_at)}</span>
                  </div>

                  {/* Admin-Rechte des Partners */}
                  <div className="mt-3 flex flex-wrap gap-4">
                    <label className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer">
                      <input
                        type="checkbox"
                        className="accent-primary-600"
                        checked={link.can_add_students !== false}
                        onChange={() => togglePermission(link, "can_add_students")}
                      />
                      Student selbst hinzufügen erlauben
                    </label>
                    <label className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer">
                      <input
                        type="checkbox"
                        className="accent-primary-600"
                        checked={!!link.can_edit_students}
                        onChange={() => togglePermission(link, "can_edit_students")}
                      />
                      Daten nachträglich bearbeiten erlauben
                    </label>
                    <label className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer">
                      <input
                        type="checkbox"
                        className="accent-primary-600"
                        checked={!!link.can_add_interview_candidates}
                        onChange={() => togglePermission(link, "can_add_interview_candidates")}
                      />
                      Gesprächs-Kandidaten anlegen erlauben
                    </label>
                    <label className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer">
                      <input
                        type="checkbox"
                        className="accent-primary-600"
                        checked={link.send_onboarding_email !== false}
                        onChange={() => togglePermission(link, "send_onboarding_email")}
                      />
                      Onboarding-Mail an Student senden
                    </label>
                    <label className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer" title="Standard: Von IJP hochgeladene Unterlagen gehen an den Partner (Partner-Portal-Download) statt an den Studenten. Pro Student übersteuerbar.">
                      <input
                        type="checkbox"
                        className="accent-primary-600"
                        checked={!!link.documents_to_partner}
                        onChange={() => togglePermission(link, "documents_to_partner")}
                      />
                      Unterlagen standardmäßig an Partner
                    </label>
                    <label className="flex items-center gap-2 text-sm text-gray-700" title="Der Partner kann im Partner-Portal eine Excel in diesem Format hochladen, um mehrere Studenten auf einmal anzulegen. Leer = Import aus.">
                      <Upload className="h-4 w-4 text-gray-500" />
                      Excel-Import:
                      <select
                        className="border border-gray-300 rounded px-2 py-1 text-sm"
                        value={link.import_template || ""}
                        onChange={(e) => setImportTemplate(link, e.target.value)}
                      >
                        <option value="">— aus —</option>
                        {importTemplates.map((t) => (
                          <option key={t.key} value={t.key}>{t.label}</option>
                        ))}
                      </select>
                    </label>
                    <label className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer" title="Der Partner kann im Partner-Portal eine ZIP mit Studenten-Unterlagen hochladen. Zuordnung über die Personen-ID (z.B. FJ27-001) im Datei-/Ordnernamen. Nur PDF wird gespeichert.">
                      <input
                        type="checkbox"
                        className="accent-primary-600"
                        checked={!!link.can_import_documents}
                        onChange={() => togglePermission(link, "can_import_documents")}
                      />
                      Dokument-Import (ZIP)
                    </label>
                    <button
                      type="button"
                      onClick={() => setNotificationEmails(link)}
                      className="flex items-center gap-1.5 text-sm font-medium text-gray-700 hover:text-primary-700"
                      title="E-Mails für Status-Benachrichtigungen verwalten"
                    >
                      <Mail className="h-4 w-4" />
                      {link.notification_emails && link.notification_emails.trim()
                        ? `Benachrichtigungen (${link.notification_emails.split(/[,;\n]/).filter((e) => e.trim()).length})`
                        : "Benachrichtigungs-E-Mails"}
                    </button>
                    <button
                      type="button"
                      onClick={() => openEmployerEditor(link)}
                      className="flex items-center gap-1.5 text-sm font-medium text-gray-700 hover:text-primary-700"
                      title="CRM-Betriebe, die der Partner als Wunsch-Arbeitgeber vorschlagen kann"
                    >
                      <Building2 className="h-4 w-4" />
                      Arbeitgeber-Auswahl ({(link.employer_option_ids || []).length})
                    </button>
                    <button
                      type="button"
                      onClick={() => setLinkPassword(link)}
                      className="flex items-center gap-1.5 text-sm font-medium text-gray-700 hover:text-primary-700"
                    >
                      <Lock className="h-4 w-4" />
                      {link.has_password ? "Passwort geschützt – ändern/entfernen" : "Passwort festlegen"}
                    </button>
                    {link.has_password && (
                      <button
                        type="button"
                        onClick={() => setRevealedPwId(revealedPwId === link.id ? null : link.id)}
                        className="flex items-center gap-1.5 text-sm font-medium text-gray-600 hover:text-primary-700"
                        title="Link-Passwort anzeigen"
                      >
                        {revealedPwId === link.id ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                        {revealedPwId === link.id
                          ? (link.password ? <code className="bg-gray-100 px-1.5 py-0.5 rounded font-mono text-xs">{link.password}</code> : <span className="text-xs text-gray-400">(nicht gespeichert)</span>)
                          : "Passwort anzeigen"}
                      </button>
                    )}
                  </div>

                  {employerEditId === link.id && (
                    <EmployerOptionsEditor link={link} betriebe={betriebe} onSaved={loadLinks} onClose={() => setEmployerEditId(null)} />
                  )}

                  {/* Link-URL */}
                  <div className="mt-3 flex items-center gap-2">
                    <code className="text-xs bg-gray-100 rounded px-2 py-1 truncate max-w-sm text-gray-600">
                      {FRONTEND_URL}/partner/{link.token}
                    </code>
                    <button
                      onClick={() => copyLink(link.token)}
                      className="p-1.5 hover:bg-gray-100 rounded text-gray-500 hover:text-gray-700 transition-colors shrink-0"
                      title="Link kopieren"
                    >
                      {copiedToken === link.token ? (
                        <Check className="h-4 w-4 text-green-600" />
                      ) : (
                        <Copy className="h-4 w-4" />
                      )}
                    </button>
                    <a
                      href={`/partner/${link.token}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="p-1.5 hover:bg-gray-100 rounded text-gray-500 hover:text-gray-700 transition-colors shrink-0"
                      title="Link öffnen"
                    >
                      <ExternalLink className="h-4 w-4" />
                    </a>
                  </div>
                </div>

                {/* Aktionen */}
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    onClick={() => toggleActive(link)}
                    className={`p-2 rounded-lg transition-colors ${
                      link.is_active
                        ? "text-green-600 hover:bg-green-50"
                        : "text-gray-400 hover:bg-gray-100"
                    }`}
                    title={link.is_active ? "Deaktivieren" : "Aktivieren"}
                  >
                    {link.is_active ? (
                      <ToggleRight className="h-6 w-6" />
                    ) : (
                      <ToggleLeft className="h-6 w-6" />
                    )}
                  </button>
                  <button
                    onClick={() => handleDelete(link)}
                    className="p-2 rounded-lg text-red-400 hover:text-red-600 hover:bg-red-50 transition-colors"
                    title="Link löschen"
                  >
                    <Trash2 className="h-5 w-5" />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
