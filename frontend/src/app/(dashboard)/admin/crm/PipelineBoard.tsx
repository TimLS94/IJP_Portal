"use client";

import { useState, useEffect, useCallback } from "react";
import { crmAPI } from "@/lib/api";
import { Plus, Loader2, Trash2, Pencil, X, Save, AlertCircle } from "lucide-react";
import toast from "react-hot-toast";

interface Deal {
  id: number; company_id: number; company_name: string | null; title: string;
  stage: string; stage_label: string; value: number | null;
  person_count: number | null; position_type: string | null; position_type_label: string | null;
  expected_close_date: string | null; next_action: string | null;
  next_action_date: string | null; notes: string | null;
}

const POSITION_TYPES = [
  { value: "", label: "— Stellenart —" },
  { value: "studentenferienjob", label: "Studentenferienjob" },
  { value: "saisonjob", label: "Saisonjob" },
  { value: "fachkraft", label: "Fachkraft" },
  { value: "ausbildung", label: "Ausbildung" },
  { value: "workandholiday", label: "Work & Holiday" },
];
interface Column { stage: string; label: string; count: number; total_value: number; deals: Deal[]; }
interface CompanyOpt { id: number; name: string; }

const STAGE_HEAD: Record<string, string> = {
  lead: "border-gray-300", contacted: "border-blue-400", offer: "border-amber-400",
  negotiation: "border-violet-400", won: "border-green-500", lost: "border-red-400",
};
const STAGE_ORDER = ["lead", "contacted", "offer", "negotiation", "won", "lost"];

const fmtEur = (v: number | null) => (v || v === 0 ? `${Number(v).toLocaleString("de-DE")} €` : "");
const fmtDate = (d: string | null) => (d ? new Date(d).toLocaleDateString("de-DE") : "");
const isOverdue = (d: string | null) => {
  if (!d) return false;
  const today = new Date(); today.setHours(0, 0, 0, 0);
  return new Date(d) < today;
};

const EMPTY = { company_id: "", title: "", stage: "lead", value: "", person_count: "", position_type: "", expected_close_date: "", next_action: "", next_action_date: "", notes: "" };

export default function PipelineBoard() {
  const [columns, setColumns] = useState<Column[]>([]);
  const [companies, setCompanies] = useState<CompanyOpt[]>([]);
  const [loading, setLoading] = useState(true);
  const [modal, setModal] = useState<Deal | "new" | null>(null);

  const load = useCallback(async () => {
    try {
      const [p, c] = await Promise.all([crmAPI.getPipeline(), crmAPI.getCompanies()]);
      setColumns(p.data.columns || []);
      setCompanies((c.data || []).map((x: { id: number; name: string }) => ({ id: x.id, name: x.name })));
    } catch {
      toast.error("Pipeline konnte nicht geladen werden");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const moveStage = async (deal: Deal, stage: string) => {
    try { await crmAPI.updateDeal(deal.id, { stage }); load(); }
    catch { toast.error("Verschieben fehlgeschlagen"); }
  };

  const removeDeal = async (deal: Deal) => {
    if (!confirm(`Deal "${deal.title}" löschen?`)) return;
    try { await crmAPI.deleteDeal(deal.id); toast.success("Deal gelöscht"); load(); }
    catch { toast.error("Löschen fehlgeschlagen"); }
  };

  if (loading) {
    return <div className="flex justify-center py-16"><Loader2 className="h-8 w-8 text-blue-600 animate-spin" /></div>;
  }

  return (
    <div>
      <div className="flex items-center justify-between mb-4">
        <p className="text-sm text-gray-500">Vertriebs-Pipeline – Deals je Stufe. Klicke auf einen Deal zum Bearbeiten.</p>
        <button onClick={() => setModal("new")}
          className="inline-flex items-center gap-2 bg-blue-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-blue-700">
          <Plus className="h-4 w-4" /> Neuer Deal
        </button>
      </div>

      <div className="flex gap-4 overflow-x-auto pb-4">
        {columns.map((col) => (
          <div key={col.stage} className="w-72 shrink-0">
            <div className={`bg-white rounded-xl border-t-4 ${STAGE_HEAD[col.stage] || "border-gray-300"} border border-gray-200 px-3 py-2 mb-2`}>
              <div className="flex items-center justify-between">
                <span className="font-semibold text-gray-800 text-sm">{col.label}</span>
                <span className="text-xs text-gray-400">{col.count}</span>
              </div>
              {col.total_value > 0 && <p className="text-xs text-gray-500 mt-0.5">{fmtEur(col.total_value)}</p>}
            </div>

            <div className="space-y-2 min-h-[40px]">
              {col.deals.map((deal) => (
                <div key={deal.id} className="bg-white rounded-lg border border-gray-200 p-3 shadow-sm hover:shadow-md transition-shadow">
                  <div className="flex items-start justify-between gap-2">
                    <button onClick={() => setModal(deal)} className="text-left min-w-0 flex-1">
                      <p className="font-medium text-gray-900 text-sm leading-snug break-words">{deal.title}</p>
                      {deal.company_name && <p className="text-xs text-gray-500 truncate">{deal.company_name}</p>}
                    </button>
                    <div className="flex items-center gap-1 shrink-0">
                      <button onClick={() => setModal(deal)} className="p-1 text-gray-400 hover:text-blue-600" title="Bearbeiten"><Pencil className="h-3.5 w-3.5" /></button>
                      <button onClick={() => removeDeal(deal)} className="p-1 text-gray-400 hover:text-red-600" title="Löschen"><Trash2 className="h-3.5 w-3.5" /></button>
                    </div>
                  </div>

                  {(deal.value != null || deal.person_count != null || deal.position_type_label) && (
                    <div className="mt-1 flex items-center gap-2 flex-wrap text-xs">
                      {deal.value != null && <span className="font-semibold text-gray-700">{fmtEur(deal.value)}</span>}
                      {deal.person_count != null && <span className="text-gray-600">👤 {deal.person_count}</span>}
                      {deal.position_type_label && <span className="px-1.5 py-0.5 bg-gray-100 text-gray-600 rounded">{deal.position_type_label}</span>}
                    </div>
                  )}

                  {(deal.next_action || deal.next_action_date) && (
                    <div className={`mt-1.5 text-xs flex items-start gap-1 ${isOverdue(deal.next_action_date) ? "text-red-600" : "text-gray-500"}`}>
                      {isOverdue(deal.next_action_date) && <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />}
                      <span className="break-words">
                        {deal.next_action_date && <strong>{fmtDate(deal.next_action_date)}: </strong>}
                        {deal.next_action}
                      </span>
                    </div>
                  )}

                  <select
                    value={deal.stage}
                    onChange={(e) => moveStage(deal, e.target.value)}
                    className="mt-2 w-full text-xs border border-gray-200 rounded-md px-2 py-1 bg-gray-50 cursor-pointer focus:ring-2 focus:ring-blue-500 outline-none"
                  >
                    {STAGE_ORDER.map((s) => (
                      <option key={s} value={s}>→ {columns.find((c) => c.stage === s)?.label || s}</option>
                    ))}
                  </select>
                </div>
              ))}
              {col.deals.length === 0 && <p className="text-xs text-gray-300 text-center py-3">—</p>}
            </div>
          </div>
        ))}
      </div>

      {modal && (
        <DealModal
          deal={modal === "new" ? null : modal}
          companies={companies}
          onClose={() => setModal(null)}
          onSaved={() => { setModal(null); load(); }}
        />
      )}
    </div>
  );
}

function DealModal({ deal, companies, onClose, onSaved }: { deal: Deal | null; companies: CompanyOpt[]; onClose: () => void; onSaved: () => void; }) {
  const [form, setForm] = useState({
    company_id: deal ? String(deal.company_id) : "",
    title: deal?.title || "",
    stage: deal?.stage || "lead",
    value: deal?.value != null ? String(deal.value) : "",
    person_count: deal?.person_count != null ? String(deal.person_count) : "",
    position_type: deal?.position_type || "",
    expected_close_date: deal?.expected_close_date || "",
    next_action: deal?.next_action || "",
    next_action_date: deal?.next_action_date || "",
    notes: deal?.notes || "",
  });
  const [saving, setSaving] = useState(false);
  const set = (k: keyof typeof EMPTY, v: string) => setForm((f) => ({ ...f, [k]: v }));

  const save = async () => {
    if (!deal && !form.company_id) { toast.error("Bitte eine Firma wählen"); return; }
    if (!form.title.trim()) { toast.error("Bitte einen Titel angeben"); return; }
    setSaving(true);
    try {
      const payload = {
        title: form.title.trim(),
        stage: form.stage,
        value: form.value.trim() ? Number(form.value.replace(/[^0-9]/g, "")) : null,
        person_count: form.person_count.trim() ? Number(form.person_count.replace(/[^0-9]/g, "")) : null,
        position_type: form.position_type || null,
        expected_close_date: form.expected_close_date || null,
        next_action: form.next_action.trim() || null,
        next_action_date: form.next_action_date || null,
        notes: form.notes,
        clear_close_date: !form.expected_close_date,
        clear_next_action_date: !form.next_action_date,
      };
      if (deal) {
        await crmAPI.updateDeal(deal.id, payload);
      } else {
        await crmAPI.createDeal({ ...payload, company_id: Number(form.company_id) });
      }
      toast.success(deal ? "Deal aktualisiert" : "Deal angelegt");
      onSaved();
    } catch {
      toast.error("Speichern fehlgeschlagen");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div className="bg-white rounded-2xl w-full max-w-lg p-5 max-h-[90vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between mb-4">
          <h3 className="font-bold text-gray-900">{deal ? "Deal bearbeiten" : "Neuer Deal"}</h3>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600"><X className="h-5 w-5" /></button>
        </div>
        <div className="space-y-3">
          {!deal && (
            <div>
              <label className="text-xs text-gray-500 block mb-1">Firma *</label>
              <select className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm bg-white" value={form.company_id} onChange={(e) => set("company_id", e.target.value)}>
                <option value="">— Firma wählen —</option>
                {companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </div>
          )}
          {deal?.company_name && <p className="text-sm text-gray-500">Firma: <strong>{deal.company_name}</strong></p>}
          <div>
            <label className="text-xs text-gray-500 block mb-1">Titel *</label>
            <input className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm" value={form.title} onChange={(e) => set("title", e.target.value)} placeholder="z. B. Saisonkräfte Sommer 2027" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-xs text-gray-500 block mb-1">Stufe</label>
              <select className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm bg-white" value={form.stage} onChange={(e) => set("stage", e.target.value)}>
                {STAGE_ORDER.map((s) => <option key={s} value={s}>{({ lead: "Lead", contacted: "Kontaktiert", offer: "Angebot", negotiation: "Verhandlung", won: "Gewonnen", lost: "Verloren" } as Record<string, string>)[s]}</option>)}
              </select>
            </div>
            <div>
              <label className="text-xs text-gray-500 block mb-1">Wert (€)</label>
              <input className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm" value={form.value} onChange={(e) => set("value", e.target.value)} placeholder="z. B. 3000" inputMode="numeric" />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-xs text-gray-500 block mb-1">Anzahl Personen</label>
              <input className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm" value={form.person_count} onChange={(e) => set("person_count", e.target.value)} placeholder="z. B. 5" inputMode="numeric" />
            </div>
            <div>
              <label className="text-xs text-gray-500 block mb-1">Stellenart</label>
              <select className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm bg-white" value={form.position_type} onChange={(e) => set("position_type", e.target.value)}>
                {POSITION_TYPES.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
              </select>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-xs text-gray-500 block mb-1">Nächster Schritt</label>
              <input className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm" value={form.next_action} onChange={(e) => set("next_action", e.target.value)} placeholder="z. B. Angebot nachfassen" />
            </div>
            <div>
              <label className="text-xs text-gray-500 block mb-1">Follow-up am</label>
              <input type="date" className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm" value={form.next_action_date ? form.next_action_date.slice(0, 10) : ""} onChange={(e) => set("next_action_date", e.target.value)} />
            </div>
          </div>
          <div>
            <label className="text-xs text-gray-500 block mb-1">Voraussichtlicher Abschluss</label>
            <input type="date" className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm" value={form.expected_close_date ? form.expected_close_date.slice(0, 10) : ""} onChange={(e) => set("expected_close_date", e.target.value)} />
          </div>
          <div>
            <label className="text-xs text-gray-500 block mb-1">Notizen</label>
            <textarea rows={2} className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm" value={form.notes} onChange={(e) => set("notes", e.target.value)} />
          </div>
          <button onClick={save} disabled={saving} className="w-full inline-flex items-center justify-center gap-2 bg-blue-600 text-white px-4 py-2.5 rounded-lg text-sm font-semibold hover:bg-blue-700 disabled:opacity-50">
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {deal ? "Speichern" : "Deal anlegen"}
          </button>
        </div>
      </div>
    </div>
  );
}
