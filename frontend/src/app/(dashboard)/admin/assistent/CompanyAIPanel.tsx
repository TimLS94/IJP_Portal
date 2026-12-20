"use client";

import { useEffect, useState } from "react";
import { aiAssistantAPI } from "@/lib/api";
import { Loader2, Power, FlaskConical, Building2 } from "lucide-react";
import toast from "react-hot-toast";

type Mode = "on" | "off" | "pilot";
interface ModeInfo { mode: Mode; pilot_company_ids: string[]; premium_companies: number; budget_eur_per_week: number; }
interface UsageRow { company_id: number; company_name: string | null; week_usd: number; month_usd: number; month_questions: number; }
interface Usage { budget_usd_per_week: number; companies: UsageRow[]; month_total_usd: number; }

const OPTIONS: { mode: Mode; label: string; hint: string; icon: typeof Power }[] = [
  { mode: "off", label: "Aus", hint: "Für keine Firma sichtbar (Not-Aus, auch Pilotfirmen).", icon: Power },
  { mode: "pilot", label: "Nur Pilotfirmen", hint: "Nur Firmen aus COMPANY_AI_PILOT_COMPANY_IDS (Render).", icon: FlaskConical },
  { mode: "on", label: "Alle Premium-Firmen", hint: "Chat-Blase + Seite für alle Firmen; nutzen können ihn Premium-Firmen.", icon: Building2 },
];

const usd = (n: number) => `${n.toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} $`;

export default function CompanyAIPanel() {
  const [info, setInfo] = useState<ModeInfo | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [saving, setSaving] = useState<Mode | null>(null);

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
          Premium-Firmen: {info.premium_companies} · Pilotfirmen-IDs: {info.pilot_company_ids.length ? info.pilot_company_ids.join(", ") : "keine"} ·
          Kontingent: {info.budget_eur_per_week.toLocaleString("de-DE")} € pro Firma/Woche
        </p>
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
