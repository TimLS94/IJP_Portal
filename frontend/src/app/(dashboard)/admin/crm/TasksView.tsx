"use client";

import { useState, useEffect, useCallback } from "react";
import { crmAPI } from "@/lib/api";
import { Loader2, CheckSquare, Square, AlertCircle, Building2, CalendarClock } from "lucide-react";
import toast from "react-hot-toast";

interface Task {
  id: number; company_id: number; company_name: string | null;
  type: string; type_label: string; title: string;
  due_date: string | null; done: boolean; overdue: boolean;
}

const fmtDate = (d: string | null) => (d ? new Date(d).toLocaleDateString("de-DE", { weekday: "short", day: "2-digit", month: "2-digit", year: "numeric" }) : "");

export default function TasksView({ onChanged }: { onChanged?: () => void }) {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(true);
  const [overdueCount, setOverdueCount] = useState(0);

  const load = useCallback(async () => {
    try {
      const r = await crmAPI.getOpenTasks();
      setTasks(r.data.tasks || []);
      setOverdueCount(r.data.overdue_count || 0);
    } catch { /* ignore */ }
    finally { setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  const complete = async (t: Task) => {
    try {
      await crmAPI.updateActivity(t.id, { done: true });
      toast.success("Erledigt");
      load();
      onChanged?.();
    } catch { toast.error("Fehlgeschlagen"); }
  };

  if (loading) {
    return <div className="flex justify-center py-16"><Loader2 className="h-8 w-8 text-blue-600 animate-spin" /></div>;
  }

  return (
    <div className="max-w-2xl">
      <div className="flex items-center gap-3 mb-4">
        <h2 className="font-semibold text-gray-900">Offene Aufgaben</h2>
        {overdueCount > 0 && (
          <span className="inline-flex items-center gap-1 text-xs font-medium text-red-600 bg-red-50 border border-red-200 rounded-full px-2.5 py-1">
            <AlertCircle className="h-3.5 w-3.5" /> {overdueCount} überfällig
          </span>
        )}
      </div>

      {tasks.length === 0 ? (
        <div className="bg-white rounded-xl border border-gray-200 p-10 text-center text-gray-400">
          <CalendarClock className="h-10 w-10 mx-auto mb-2 text-gray-200" />
          <p className="text-sm">Keine offenen Aufgaben mit Fälligkeit. 🎉</p>
        </div>
      ) : (
        <div className="space-y-2">
          {tasks.map((t) => (
            <div key={t.id} className={`flex items-start gap-3 p-3 bg-white rounded-xl border ${t.overdue ? "border-red-200" : "border-gray-200"}`}>
              <button onClick={() => complete(t)} className="mt-0.5 text-gray-300 hover:text-green-600" title="Als erledigt markieren">
                <Square className="h-5 w-5" />
              </button>
              <div className="min-w-0 flex-1">
                <p className="text-sm text-gray-900 break-words">{t.title}</p>
                <div className="flex items-center gap-2 mt-1 text-xs flex-wrap">
                  <span className="inline-flex items-center gap-1 text-gray-500"><Building2 className="h-3.5 w-3.5" />{t.company_name || "—"}</span>
                  <span className={`inline-flex items-center gap-1 ${t.overdue ? "text-red-600 font-medium" : "text-gray-500"}`}>
                    {t.overdue && <AlertCircle className="h-3.5 w-3.5" />}
                    fällig {fmtDate(t.due_date)}
                  </span>
                  <span className="text-gray-400">· {t.type_label}</span>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
