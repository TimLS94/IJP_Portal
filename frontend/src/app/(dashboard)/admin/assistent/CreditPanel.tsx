"use client";

import { useState } from "react";
import { aiAssistantAPI } from "@/lib/api";
import { Loader2, Plus, Trash2, Wallet, Info, AlertTriangle } from "lucide-react";
import toast from "react-hot-toast";

export interface CreditInfo {
  topups: { id: number; amount_usd: number; topped_up_on: string; note?: string | null }[];
  total_topped_up_usd: number;
  since: string | null;
  admin_key_configured: boolean;
  api_spend: { available: boolean; reason?: string; detail?: string; usd?: number; refreshed_at?: string | null };
  assistant_spend_usd: number | null;
  remaining_usd: number | null;
  remaining_basis: "api" | "assistant" | null;
}

export function money(v: number | null | undefined) {
  if (v === null || v === undefined) return "–";
  return `${v.toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} $`;
}

function fmtDate(iso?: string | null) {
  if (!iso) return "";
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  return d.toLocaleString("de-DE", iso.length === 10 ? { dateStyle: "medium" } : { dateStyle: "short", timeStyle: "short" });
}

export default function CreditPanel({ credit, loading, reload }: { credit: CreditInfo | null; loading: boolean; reload: () => void }) {
  const [amount, setAmount] = useState("");
  const [day, setDay] = useState(() => new Date().toISOString().slice(0, 10));
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);

  const add = async () => {
    const value = parseFloat(amount.replace(",", "."));
    if (!value || value <= 0) { toast.error("Bitte einen Betrag eingeben"); return; }
    setSaving(true);
    try {
      await aiAssistantAPI.addTopUp(value, day, note);
      setAmount(""); setNote("");
      toast.success("Aufladung gespeichert");
      reload();
    } catch {
      toast.error("Konnte nicht gespeichert werden");
    } finally {
      setSaving(false);
    }
  };

  const remove = async (id: number) => {
    if (!confirm("Diesen Eintrag entfernen? (nur für vertippte Einträge)")) return;
    try {
      await aiAssistantAPI.removeTopUp(id);
      reload();
    } catch {
      toast.error("Konnte nicht entfernt werden");
    }
  };

  const spend = credit?.api_spend;
  const low = credit?.remaining_usd !== null && credit?.remaining_usd !== undefined && credit.remaining_usd < 5;

  return (
    <section className="bg-white rounded-xl border border-gray-200 p-4 h-[75vh] overflow-y-auto">
      <div className="flex items-center justify-between mb-4">
        <h2 className="font-semibold text-gray-900 flex items-center gap-2"><Wallet className="h-5 w-5 text-primary-600" /> Anthropic-Guthaben</h2>
        <button onClick={reload} className="text-sm text-primary-600 hover:underline">Aktualisieren</button>
      </div>

      {loading && !credit ? (
        <div className="flex items-center gap-2 text-sm text-gray-500"><Loader2 className="h-4 w-4 animate-spin" /> Lädt …</div>
      ) : credit && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 mb-4">
            <div className="rounded-lg border border-gray-200 p-3">
              <div className="text-xs text-gray-500">Aufgeladen{credit.since ? ` seit ${fmtDate(credit.since)}` : ""}</div>
              <div className="text-xl font-semibold text-gray-900">{money(credit.total_topped_up_usd)}</div>
            </div>
            <div className="rounded-lg border border-gray-200 p-3">
              <div className="text-xs text-gray-500">
                Verbraucht {credit.remaining_basis === "api" ? "(alle KI-Funktionen)" : "(nur Assistent)"}
              </div>
              <div className="text-xl font-semibold text-gray-900">
                {money(credit.remaining_basis === "api" ? spend?.usd : credit.assistant_spend_usd)}
              </div>
              {credit.remaining_basis === "api" && (
                <div className="text-[11px] text-gray-400">davon Assistent: {money(credit.assistant_spend_usd)}</div>
              )}
            </div>
            <div className={`rounded-lg border p-3 ${low ? "border-red-300 bg-red-50" : "border-green-200 bg-green-50"}`}>
              <div className="text-xs text-gray-500">Noch übrig (geschätzt)</div>
              <div className={`text-xl font-semibold ${low ? "text-red-700" : "text-green-700"}`}>
                {credit.remaining_usd === null ? "–" : `ca. ${money(credit.remaining_usd)}`}
              </div>
              {low && <div className="text-[11px] text-red-600">Bald aufladen – sonst fallen alle KI-Funktionen aus.</div>}
            </div>
          </div>

          <div className="text-xs text-gray-500 space-y-1 mb-5">
            {credit.remaining_basis === "api" && (
              <p className="flex gap-1"><Info className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                Ausgaben laut Anthropic für die ganze Organisation (Assistent, Lebenslauf-Parser, Stellen-Import, Texte).
                Die Daten hängen bis zu ~24 h hinterher{spend?.refreshed_at ? ` – Stand ${fmtDate(spend.refreshed_at)}` : ""}.
              </p>
            )}
            {credit.remaining_basis === "assistant" && (
              <p className="flex gap-1"><AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-amber-500" />
                Nur die Kosten des Assistenten sind abgezogen – andere KI-Funktionen fehlen, der echte Rest ist also niedriger.
                {!credit.admin_key_configured && " Für echte Gesamtausgaben in Render die Variable ANTHROPIC_ADMIN_KEY (sk-ant-admin…) setzen."}
                {credit.admin_key_configured && spend?.detail && ` Abfrage bei Anthropic fehlgeschlagen: ${spend.detail}`}
              </p>
            )}
            <p className="flex gap-1"><Info className="h-3.5 w-3.5 shrink-0 mt-0.5" />
              Den exakten Kontostand zeigt nur die Anthropic Console (Settings → Billing); Anthropic gibt ihn nicht über die Schnittstelle heraus.
            </p>
          </div>

          <h3 className="text-sm font-semibold text-gray-800 mb-2">Aufladung eintragen</h3>
          <div className="flex flex-wrap items-end gap-2 mb-5">
            <label className="text-xs text-gray-500">Betrag ($)
              <input value={amount} onChange={(e) => setAmount(e.target.value)} inputMode="decimal" placeholder="z. B. 25"
                className="block w-28 mt-0.5 px-2 py-1.5 border border-gray-300 rounded-lg text-sm text-gray-900" />
            </label>
            <label className="text-xs text-gray-500">Datum
              <input type="date" value={day} onChange={(e) => setDay(e.target.value)}
                className="block mt-0.5 px-2 py-1.5 border border-gray-300 rounded-lg text-sm text-gray-900" />
            </label>
            <label className="text-xs text-gray-500 flex-1 min-w-[160px]">Notiz (optional)
              <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={255}
                className="block w-full mt-0.5 px-2 py-1.5 border border-gray-300 rounded-lg text-sm text-gray-900" />
            </label>
            <button onClick={add} disabled={saving}
              className="flex items-center gap-1 px-3 py-2 rounded-lg bg-primary-600 text-white text-sm hover:bg-primary-700 disabled:opacity-50">
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />} Speichern
            </button>
          </div>
          <p className="text-[11px] text-gray-400 -mt-3 mb-4">
            Tipp: Beim ersten Mal das aktuelle Console-Guthaben mit heutigem Datum eintragen – dann stimmt die Rechnung ab heute.
          </p>

          {credit.topups.length > 0 && (
            <table className="text-sm min-w-full border-collapse">
              <thead>
                <tr className="text-left text-xs text-gray-500 border-b border-gray-200">
                  <th className="py-1.5 pr-3">Datum</th><th className="py-1.5 pr-3">Betrag</th><th className="py-1.5 pr-3">Notiz</th><th />
                </tr>
              </thead>
              <tbody>
                {credit.topups.map((t) => (
                  <tr key={t.id} className="border-b border-gray-100">
                    <td className="py-1.5 pr-3">{fmtDate(t.topped_up_on)}</td>
                    <td className="py-1.5 pr-3 font-medium">{money(t.amount_usd)}</td>
                    <td className="py-1.5 pr-3 text-gray-600">{t.note}</td>
                    <td className="py-1.5 text-right">
                      <button onClick={() => remove(t.id)} title="Vertippten Eintrag entfernen" className="text-gray-400 hover:text-red-600">
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </section>
  );
}
