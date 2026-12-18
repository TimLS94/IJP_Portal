"use client";

import { useState, useEffect, useCallback } from "react";
import { crmAPI } from "@/lib/api";
import { Loader2, Plus, Trash2, StickyNote, Phone, Mail, Calendar, CheckSquare, Square, AlertCircle } from "lucide-react";
import toast from "react-hot-toast";

interface Activity {
  id: number; type: string; type_label: string; title: string;
  due_date: string | null; done: boolean; created_at: string | null;
}

const TYPES = [
  { value: "note", label: "Notiz" },
  { value: "call", label: "Anruf" },
  { value: "email", label: "E-Mail" },
  { value: "meeting", label: "Termin" },
  { value: "task", label: "Aufgabe" },
];
const typeIcon = (t: string) => {
  const cls = "h-4 w-4";
  switch (t) {
    case "call": return <Phone className={cls} />;
    case "email": return <Mail className={cls} />;
    case "meeting": return <Calendar className={cls} />;
    case "task": return <CheckSquare className={cls} />;
    default: return <StickyNote className={cls} />;
  }
};
const fmtDate = (d: string | null) => (d ? new Date(d).toLocaleDateString("de-DE") : "");
const fmtDateTime = (d: string | null) => (d ? new Date(d).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "");
const isOverdue = (d: string | null, done: boolean) => {
  if (!d || done) return false;
  const today = new Date(); today.setHours(0, 0, 0, 0);
  return new Date(d) < today;
};

export default function ActivitySection({ companyId, reloadKey }: { companyId: number; reloadKey?: number }) {
  const [items, setItems] = useState<Activity[]>([]);
  const [loading, setLoading] = useState(true);
  const [type, setType] = useState("note");
  const [title, setTitle] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    try { const r = await crmAPI.getActivities(companyId); setItems(r.data.activities || []); }
    catch { /* ignore */ }
    finally { setLoading(false); }
  }, [companyId]);

  useEffect(() => { setLoading(true); load(); }, [load, reloadKey]);

  const add = async () => {
    if (!title.trim()) { toast.error("Bitte einen Text eingeben"); return; }
    setSaving(true);
    try {
      await crmAPI.createActivity(companyId, { type, title: title.trim(), due_date: dueDate || null });
      setTitle(""); setDueDate(""); setType("note");
      load();
    } catch { toast.error("Konnte nicht gespeichert werden"); }
    finally { setSaving(false); }
  };

  const toggleDone = async (a: Activity) => {
    try { await crmAPI.updateActivity(a.id, { done: !a.done }); load(); }
    catch { toast.error("Fehlgeschlagen"); }
  };

  const remove = async (a: Activity) => {
    if (!confirm("Eintrag löschen?")) return;
    try { await crmAPI.deleteActivity(a.id); load(); }
    catch { toast.error("Löschen fehlgeschlagen"); }
  };

  return (
    <div>
      {/* Eingabe */}
      <div className="bg-gray-50 rounded-lg p-3 mb-3 border border-gray-100">
        <div className="flex gap-2 mb-2">
          <select value={type} onChange={(e) => setType(e.target.value)}
            className="text-sm border border-gray-300 rounded-lg px-2 py-1.5 bg-white">
            {TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
          </select>
          <input value={title} onChange={(e) => setTitle(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") add(); }}
            placeholder={type === "task" ? "Aufgabe, z. B. Angebot nachfassen" : "Was ist passiert / zu notieren?"}
            className="flex-1 text-sm border border-gray-300 rounded-lg px-3 py-1.5" />
        </div>
        <div className="flex items-center gap-2">
          {(type === "task" || type === "meeting") && (
            <div className="flex items-center gap-1.5">
              <label className="text-xs text-gray-500">{type === "task" ? "Fällig am" : "Termin am"}:</label>
              <input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)}
                className="text-sm border border-gray-300 rounded-lg px-2 py-1" />
            </div>
          )}
          <button onClick={add} disabled={saving}
            className="ml-auto inline-flex items-center gap-1.5 bg-blue-600 text-white px-3 py-1.5 rounded-lg text-sm font-medium hover:bg-blue-700 disabled:opacity-50">
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />} Hinzufügen
          </button>
        </div>
      </div>

      {/* Timeline */}
      {loading ? (
        <div className="flex justify-center py-6"><Loader2 className="h-5 w-5 text-blue-600 animate-spin" /></div>
      ) : items.length === 0 ? (
        <p className="text-sm text-gray-400 py-3 text-center">Noch keine Aktivitäten</p>
      ) : (
        <div className="space-y-2">
          {items.map((a) => {
            const overdue = isOverdue(a.due_date, a.done);
            const isTask = a.type === "task" || a.type === "meeting";
            return (
              <div key={a.id} className="flex items-start gap-2.5 p-2.5 rounded-lg border border-gray-100 hover:bg-gray-50">
                {isTask ? (
                  <button onClick={() => toggleDone(a)} className="mt-0.5 text-gray-400 hover:text-green-600" title={a.done ? "Als offen markieren" : "Als erledigt markieren"}>
                    {a.done ? <CheckSquare className="h-4 w-4 text-green-600" /> : <Square className="h-4 w-4" />}
                  </button>
                ) : (
                  <span className="mt-0.5 text-gray-400">{typeIcon(a.type)}</span>
                )}
                <div className="min-w-0 flex-1">
                  <p className={`text-sm ${a.done ? "line-through text-gray-400" : "text-gray-800"} break-words`}>{a.title}</p>
                  <div className="flex items-center gap-2 mt-0.5 text-xs text-gray-400 flex-wrap">
                    <span className="inline-flex items-center gap-1">{typeIcon(a.type)} {a.type_label}</span>
                    {a.due_date && (
                      <span className={`inline-flex items-center gap-1 ${overdue ? "text-red-600 font-medium" : ""}`}>
                        {overdue && <AlertCircle className="h-3 w-3" />}
                        {a.type === "task" ? "fällig " : ""}{fmtDate(a.due_date)}
                      </span>
                    )}
                    <span>· {fmtDateTime(a.created_at)}</span>
                  </div>
                </div>
                <button onClick={() => remove(a)} className="text-gray-300 hover:text-red-600 shrink-0" title="Löschen">
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
