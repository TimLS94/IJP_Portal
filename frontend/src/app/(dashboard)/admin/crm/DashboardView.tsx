"use client";

import { useState, useEffect } from "react";
import { crmAPI } from "@/lib/api";
import { Loader2, TrendingUp, Trophy, Target, Users as UsersIcon } from "lucide-react";

interface Stats {
  open_count: number; open_value: number; open_persons: number;
  won_count: number; won_value: number; lost_count: number;
  conversion: number; total_deals: number;
  deals_per_month: { month: string; label: string; count: number }[];
  by_position: { label: string; count: number; persons: number }[];
}

const fmtEur = (v: number) => `${Number(v || 0).toLocaleString("de-DE")} €`;

function Tile({ icon: Icon, label, value, sub, color }: { icon: React.ElementType; label: string; value: string; sub?: string; color: string }) {
  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4">
      <div className="flex items-center gap-2 mb-2">
        <span className={`h-8 w-8 rounded-lg flex items-center justify-center ${color}`}><Icon className="h-4 w-4" /></span>
        <span className="text-sm text-gray-500">{label}</span>
      </div>
      <p className="text-2xl font-bold text-gray-900">{value}</p>
      {sub && <p className="text-xs text-gray-400 mt-0.5">{sub}</p>}
    </div>
  );
}

export default function DashboardView() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    crmAPI.getStats().then((r) => setStats(r.data)).catch(() => {}).finally(() => setLoading(false));
  }, []);

  if (loading) return <div className="flex justify-center py-16"><Loader2 className="h-8 w-8 text-blue-600 animate-spin" /></div>;
  if (!stats) return <p className="text-gray-400">Keine Daten.</p>;

  const maxMonth = Math.max(1, ...stats.deals_per_month.map((m) => m.count));

  return (
    <div className="max-w-4xl space-y-6">
      {/* KPIs */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Tile icon={TrendingUp} label="Offene Pipeline" value={fmtEur(stats.open_value)} sub={`${stats.open_count} Deals · ${stats.open_persons} Personen`} color="bg-blue-50 text-blue-600" />
        <Tile icon={Trophy} label="Gewonnen" value={String(stats.won_count)} sub={fmtEur(stats.won_value)} color="bg-green-50 text-green-600" />
        <Tile icon={Target} label="Conversion" value={`${stats.conversion}%`} sub={`${stats.won_count} gewonnen / ${stats.lost_count} verloren`} color="bg-violet-50 text-violet-600" />
        <Tile icon={UsersIcon} label="Deals gesamt" value={String(stats.total_deals)} color="bg-gray-100 text-gray-600" />
      </div>

      {/* Deals pro Monat */}
      <div className="bg-white rounded-xl border border-gray-200 p-4">
        <h3 className="font-semibold text-gray-800 mb-4 text-sm">Neue Deals pro Monat</h3>
        <div className="flex items-end justify-between gap-2 h-40">
          {stats.deals_per_month.map((m) => (
            <div key={m.month} className="flex-1 flex flex-col items-center justify-end gap-1 h-full">
              <span className="text-xs font-semibold text-gray-700">{m.count}</span>
              <div className="w-full bg-blue-500 rounded-t" style={{ height: `${(m.count / maxMonth) * 100}%`, minHeight: m.count > 0 ? "4px" : "0" }} />
              <span className="text-xs text-gray-400">{m.label}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Nach Stellenart */}
      <div className="bg-white rounded-xl border border-gray-200 p-4">
        <h3 className="font-semibold text-gray-800 mb-3 text-sm">Nach Stellenart (offen &amp; gewonnen)</h3>
        {stats.by_position.length === 0 ? (
          <p className="text-sm text-gray-400">Noch keine Deals.</p>
        ) : (
          <div className="space-y-2">
            {stats.by_position.map((p) => (
              <div key={p.label} className="flex items-center justify-between text-sm">
                <span className="text-gray-700">{p.label}</span>
                <span className="text-gray-500">{p.count} Deals · {p.persons} Personen</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
