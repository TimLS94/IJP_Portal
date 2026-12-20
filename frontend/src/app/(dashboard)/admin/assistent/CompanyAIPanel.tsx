"use client";

import { useEffect, useState } from "react";
import { aiAssistantAPI, documentServiceAPI } from "@/lib/api";
import { Loader2, Power, FlaskConical, Building2, Search, X, Crown, AlertTriangle } from "lucide-react";
import toast from "react-hot-toast";

type Mode = "on" | "off" | "pilot";
interface Pilot { company_id: number; company_name: string | null; is_premium: boolean; exists: boolean; from_env: boolean; }
interface ModeInfo { mode: Mode; pilot_company_ids: string[]; pilots: Pilot[]; premium_companies: number; budget_eur_per_week: number; }
interface CompanyHit { company_id: number; label: string; name_anschrift: string; }
interface UsageRow { company_id: number; company_name: string | null; week_usd: number; month_usd: number; month_questions: number; }
interface Usage { budget_usd_per_week: number; companies: UsageRow[]; month_total_usd: number; }

const OPTIONS: { mode: Mode; label: string; hint: string; icon: typeof Power }[] = [
  { mode: "off", label: "Aus", hint: "Für keine Firma sichtbar (Not-Aus, auch Pilotfirmen).", icon: Power },
  { mode: "pilot", label: "Nur Pilotfirmen", hint: "Nur die unten eingetragenen Pilotfirmen.", icon: FlaskConical },
  { mode: "on", label: "Alle Premium-Firmen", hint: "Chat-Blase + Seite für alle Firmen; nutzen können ihn Premium-Firmen.", icon: Building2 },
];

const usd = (n: number) => `${n.toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} $`;

export default function CompanyAIPanel() {
  const [info, setInfo] = useState<ModeInfo | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [saving, setSaving] = useState<Mode | null>(null);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<CompanyHit[]>([]);
  const [pilotBusy, setPilotBusy] = useState(false);

  useEffect(() => {
    if (q.trim().length < 2) { setHits([]); return; }
    const t = setTimeout(() => {
      documentServiceAPI.searchCompanies(q.trim()).then((r) => setHits(r.data.companies || [])).catch(() => setHits([]));
    }, 300);
    return () => clearTimeout(t);
  }, [q]);

  const savePilots = async (ids: number[]) => {
    setPilotBusy(true);
    try {
      const r = await aiAssistantAPI.setCompanyAIPilots(ids);
      setInfo(r.data);
      setQ(""); setHits([]);
    } catch (err: unknown) {
      toast.error((err as { response?: { data?: { detail?: string } } })?.response?.data?.detail || "Konnte nicht gespeichert werden");
    } finally {
      setPilotBusy(false);
    }
  };
  const dbPilotIds = (info?.pilots || []).filter((p) => !p.from_env).map((p) => p.company_id);

  const load = () => {
    aiAssistantAPI.getCompanyAI().then((r) => setInfo(r.data)).catch(() => toast.error("Status nicht ladbar"));
    aiAssistantAPI.getCompanyUsage().then((r) => setUsage(r.data)).catch(() => {});
  };
  useEffect(load, []);

  const setMode = async (mode: Mode) => {
    if (mode === info?.mode) return;
    if (mode === "on" && !window.confirm("KI-Assistent für alle Firmen einschalten? Bitte vorher Datenschutzerklärung/AVV angepasst haben.")) return;
    setSaving(mode);
    try {
      const r = await aiAssistantAPI.setCompanyAI(mode);
      setInfo(r.data);
      toast.success(mode === "off" ? "Firmen-Assistent ausgeschaltet" : mode === "on" ? "Für alle Premium-Firmen an" : "Nur Pilotfirmen");
    } catch {
      toast.error("Konnte nicht gespeichert werden");
    } finally {
      setSaving(null);
    }
  };

  return (
    <section className="bg-white rounded-xl border border-gray-200 p-5 h-[75vh] overflow-y-auto space-y-6">
      <div>
        <h2 className="font-semibold text-gray-900">KI-Assistent für Firmen</h2>
        <p className="text-sm text-gray-500">Wirkt sofort, ohne Deploy. Firmen sehen nur eigene Daten; Änderungen nur nach ihrem Klick.</p>
      </div>

      {!info ? (
        <div className="flex items-center gap-2 text-sm text-gray-500"><Loader2 className="h-4 w-4 animate-spin" /> Lädt …</div>
      ) : (
        <div className="grid sm:grid-cols-3 gap-3">
          {OPTIONS.map((o) => {
            const active = info.mode === o.mode;
            const Icon = o.icon;
            return (
              <button key={o.mode} onClick={() => setMode(o.mode)} disabled={!!saving}
                className={`text-left rounded-xl border p-3 transition ${active
                  ? o.mode === "off" ? "border-red-300 bg-red-50" : "border-green-300 bg-green-50"
                  : "border-gray-200 hover:border-gray-300 hover:bg-gray-50"}`}>
                <div className="flex items-center gap-2 font-medium text-gray-900">
                  {saving === o.mode ? <Loader2 className="h-4 w-4 animate-spin" /> : <Icon className="h-4 w-4" />}
                  {o.label}
                  {active && <span className="ml-auto text-[11px] font-semibold uppercase text-gray-600">aktiv</span>}
                </div>
                <p className="text-xs text-gray-500 mt-1">{o.hint}</p>
              </button>
            );
          })}
        </div>
      )}
      {info && (
        <p className="text-xs text-gray-500">
          Premium-Firmen: {info.premium_companies} ·
          Kontingent: {info.budget_eur_per_week.toLocaleString("de-DE")} € pro Firma/Woche
        </p>
      )}

      {info && (
        <div>
          <h3 className="font-semibold text-gray-900 mb-1">Pilotfirmen</h3>
          <p className="text-xs text-gray-500 mb-2">Gilt im Modus „Nur Pilotfirmen“. Die Firma braucht zusätzlich Premium (Premium-Schalter in der Nutzerverwaltung).</p>
          <div className="space-y-1.5 mb-3">
            {info.pilots.length === 0 && <p className="text-sm text-gray-400">Noch keine Pilotfirma.</p>}
            {info.pilots.map((p) => (
              <div key={p.company_id} className="flex items-center gap-2 text-sm border border-gray-100 rounded-lg px-3 py-1.5">
                <span className="font-medium text-gray-800">{p.company_name || `Firma #${p.company_id}`}</span>
                <span className="text-xs text-gray-400">ID {p.company_id}</span>
                {p.is_premium
                  ? <span className="text-xs text-amber-700 flex items-center gap-0.5"><Crown className="h-3 w-3" />Premium</span>
                  : <span className="text-xs text-red-600 flex items-center gap-0.5"><AlertTriangle className="h-3 w-3" />kein Premium – Assistent gesperrt</span>}
                {p.from_env
                  ? <span className="ml-auto text-[11px] text-gray-400">aus Render-Variable</span>
                  : <button onClick={() => savePilots(dbPilotIds.filter((i) => i !== p.company_id))} disabled={pilotBusy}
                      className="ml-auto p-1 text-gray-400 hover:text-red-600" title="Entfernen"><X className="h-4 w-4" /></button>}
              </div>
            ))}
          </div>
          <div className="relative max-w-md">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Firma suchen und als Pilot hinzufügen …"
              className="w-full pl-9 pr-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500" />
            {pilotBusy && <Loader2 className="absolute right-3 top-1/2 -translate-y-1/2 h-4 w-4 animate-spin text-gray-400" />}
            {hits.length > 0 && (
              <div className="absolute z-10 mt-1 w-full bg-white border border-gray-200 rounded-xl shadow-lg max-h-56 overflow-auto">
                {hits.map((h) => (
                  <button key={h.company_id} disabled={dbPilotIds.includes(h.company_id)}
                    onClick={() => savePilots([...dbPilotIds, h.company_id])}
                    className="w-full text-left px-3 py-2 text-sm hover:bg-primary-50 border-b border-gray-50 last:border-0 disabled:opacity-40">
                    <span className="font-medium">{h.label}</span>
                    <span className="block text-xs text-gray-400 truncate">{h.name_anschrift}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      <div>
        <h3 className="font-semibold text-gray-900 mb-2">Verbrauch je Firma</h3>
        {!usage ? (
          <p className="text-sm text-gray-400">Lädt …</p>
        ) : usage.companies.length === 0 ? (
          <p className="text-sm text-gray-400">Diesen Monat noch keine Nutzung.</p>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-gray-500 border-b">
                <th className="py-1.5">Firma</th><th>Fragen (Monat)</th><th>Woche</th><th>Monat</th>
              </tr>
            </thead>
            <tbody>
              {usage.companies.map((c) => (
                <tr key={c.company_id} className="border-b border-gray-50">
                  <td className="py-1.5">{c.company_name || `#${c.company_id}`}</td>
                  <td>{c.month_questions}</td>
                  <td className={c.week_usd >= usage.budget_usd_per_week ? "text-red-600 font-medium" : ""}>{usd(c.week_usd)}</td>
                  <td>{usd(c.month_usd)}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="text-xs text-gray-600"><td className="pt-2 font-medium" colSpan={3}>Summe Monat</td><td className="pt-2 font-medium">{usd(usage.month_total_usd)}</td></tr>
            </tfoot>
          </table>
        )}
      </div>
    </section>
  );
}
