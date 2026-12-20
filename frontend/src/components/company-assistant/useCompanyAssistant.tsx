"use client";

import { useState, useCallback } from "react";
import Link from "next/link";
import { companyAssistantAPI } from "@/lib/api";
import { sanitizeHtml } from "@/lib/sanitize";
import { Gauge, Briefcase, MapPin, CalendarDays, Euro, Languages, Home, Loader2, CheckCircle2, XCircle, Rocket, FileEdit } from "lucide-react";
import toast from "react-hot-toast";

export interface Quota {
  enabled: boolean; premium: boolean; remaining_percent: number; exhausted: boolean; resets_at: string; intro_seen?: boolean; widget_hidden?: boolean;
}

export interface JobPreview {
  title: string; location: string; country: string; position_types: string[]; employment_type: string | null;
  start_date: string | null; end_date: string | null; deadline: string | null;
  salary_min: number | null; salary_max: number | null; salary_type: string | null;
  german_required: string; english_required: string; accommodation_provided: boolean;
  description: string; tasks: string | null; requirements: string | null; benefits: string | null;
}

export interface AssistantAction {
  action_id: number; type: string; summary: string; preview: JobPreview;
  state: "pending" | "running" | "confirmed" | "cancelled" | "failed" | "expired";
  result?: { job_id?: number; published?: boolean; error?: string } | null;
}

export type ChatItem =
  | { role: "user" | "assistant" | "note"; text: string }
  | { role: "action"; action: AssistantAction };

export interface ConvSummary { id: number; title: string; updated_at: string; }

type ApiError = { response?: { status?: number; data?: { detail?: string } } };

export function useCompanyAssistant() {
  const [quota, setQuota] = useState<Quota | null>(null);
  const [items, setItems] = useState<ChatItem[]>([]);
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [conversations, setConversations] = useState<ConvSummary[]>([]);
  const [sending, setSending] = useState(false);

  const loadQuota = useCallback(() =>
    companyAssistantAPI.getQuota().then((r) => { setQuota(r.data); return r.data as Quota; }).catch(() => null), []);
  const loadConversations = useCallback(() =>
    companyAssistantAPI.listConversations().then((r) => setConversations(r.data.conversations || [])).catch(() => {}), []);

  const openConversation = async (id: number) => {
    try {
      const r = await companyAssistantAPI.getConversation(id);
      setConversationId(id);
      const actions: ChatItem[] = (r.data.actions || []).map((a: AssistantAction) => ({ role: "action", action: a }));
      setItems([...(r.data.messages || []), ...actions]);
    } catch {
      toast.error("Gespräch konnte nicht geladen werden");
    }
  };

  const newChat = () => { setConversationId(null); setItems([]); };

  const send = async (msg: string) => {
    msg = msg.trim();
    if (!msg || sending) return;
    setItems((m) => [...m, { role: "user", text: msg }]);
    setSending(true);
    try {
      const r = await companyAssistantAPI.chat(msg, conversationId);
      const d = r.data;
      if (!conversationId) { setConversationId(d.conversation_id); loadConversations(); }
      const actions: ChatItem[] = (d.actions || []).map((a: AssistantAction) => ({ role: "action", action: a }));
      setItems((m) => [...m, ...(d.reply ? [{ role: "assistant" as const, text: d.reply }] : []), ...actions]);
      if (d.quota) setQuota((q) => ({ ...q, ...d.quota }));
    } catch (err: unknown) {
      const e = err as ApiError;
      const detail = e?.response?.data?.detail;
      if (e?.response?.status === 429) loadQuota();
      toast.error(detail || "Assistent nicht erreichbar");
      setItems((m) => [...m, { role: "assistant", text: `_${detail || "Anfrage fehlgeschlagen"}_` }]);
    } finally {
      setSending(false);
    }
  };

  const replaceAction = (a: AssistantAction) =>
    setItems((m) => m.map((it) => (it.role === "action" && it.action.action_id === a.action_id ? { role: "action", action: a } : it)));

  const confirmAction = async (a: AssistantAction, publish: boolean) => {
    replaceAction({ ...a, state: "running" });
    try {
      const r = await companyAssistantAPI.confirmAction(a.action_id, publish);
      replaceAction(r.data);
      if (r.data.state === "confirmed") toast.success(publish ? "Stelle ist online!" : "Entwurf gespeichert");
      else toast.error(r.data.result?.error || "Stelle konnte nicht angelegt werden");
    } catch (err: unknown) {
      const e = err as ApiError;
      toast.error(e?.response?.data?.detail || "Bestätigung fehlgeschlagen");
      replaceAction({ ...a, state: e?.response?.status === 410 ? "expired" : e?.response?.status === 409 ? "failed" : "pending" });
    }
  };

  const cancelAction = async (a: AssistantAction) => {
    try {
      const r = await companyAssistantAPI.cancelAction(a.action_id);
      replaceAction(r.data);
    } catch (err: unknown) {
      toast.error((err as ApiError)?.response?.data?.detail || "Verwerfen fehlgeschlagen");
    }
  };

  return {
    quota, setQuota, loadQuota, items, conversationId, conversations, loadConversations,
    openConversation, newChat, send, sending, confirmAction, cancelAction,
  };
}

export function QuotaBar({ quota }: { quota: Quota }) {
  const pct = quota.remaining_percent;
  const color = pct > 40 ? "bg-green-500" : pct > 15 ? "bg-amber-500" : "bg-red-500";
  const reset = new Date(quota.resets_at).toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "numeric" });
  return (
    <div className="flex items-center gap-2 text-xs text-gray-500" title={`Setzt sich am ${reset} zurück`}>
      <Gauge className="h-3.5 w-3.5" />
      <span>Wochenkontingent:</span>
      <div className="w-20 h-1.5 rounded-full bg-gray-200 overflow-hidden">
        <div className={`h-full ${color}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="font-medium text-gray-700">{pct} %</span>
    </div>
  );
}

const POS_LABELS: Record<string, string> = {
  studentenferienjob: "Studentenferienjob", saisonjob: "Saisonjob", workandholiday: "Work & Holiday",
  fachkraft: "Fachkraft", ausbildung: "Ausbildung", general: "Allgemein",
};
const EMP_LABELS: Record<string, string> = {
  fulltime: "Vollzeit", parttime: "Teilzeit", both: "Voll-/Teilzeit", mini_job: "Minijob", seasonal: "Saison", internship: "Praktikum",
};
const SAL_LABELS: Record<string, string> = { hourly: "/ Std.", monthly: "/ Monat", yearly: "/ Jahr" };
const fmtDate = (d: string | null) => (d ? new Date(d).toLocaleDateString("de-DE") : null);
const lvl = (l: string) => (l && l !== "not_required" ? l.toUpperCase() : null);

function HtmlBlock({ label, html }: { label?: string; html: string | null }) {
  if (!html) return null;
  return (
    <div className="mt-2">
      {label && <p className="text-[11px] font-semibold uppercase tracking-wide text-gray-500">{label}</p>}
      <div className="prose prose-sm max-w-none text-gray-700 [&_ul]:list-disc [&_ul]:pl-5 [&_p]:my-1"
        dangerouslySetInnerHTML={{ __html: sanitizeHtml(html) }} />
    </div>
  );
}

export function JobProposalCard({ action, onConfirm, onCancel, compact = false }: {
  action: AssistantAction; onConfirm: (publish: boolean) => void; onCancel: () => void; compact?: boolean;
}) {
  const p = action.preview;
  const [expanded, setExpanded] = useState(!compact);
  const salary = p.salary_min || p.salary_max
    ? `${[p.salary_min, p.salary_max].filter(Boolean).map((n) => `${Number(n).toLocaleString("de-DE")} €`).join(" – ")} ${SAL_LABELS[p.salary_type || ""] || ""}`
    : null;
  const period = [fmtDate(p.start_date), fmtDate(p.end_date)].filter(Boolean).join(" – ");
  const langs = [lvl(p.german_required) && `Deutsch ${lvl(p.german_required)}`, lvl(p.english_required) && `Englisch ${lvl(p.english_required)}`].filter(Boolean).join(", ");
  const done = action.state === "confirmed";

  return (
    <div className={`rounded-xl border text-sm ${done ? "border-green-200 bg-green-50/40" : action.state === "pending" || action.state === "running" ? "border-primary-200 bg-white shadow-sm" : "border-gray-200 bg-gray-50"}`}>
      <div className="px-4 pt-3 pb-2 border-b border-gray-100">
        <p className="text-[11px] font-semibold uppercase tracking-wide text-primary-600 flex items-center gap-1">
          <Briefcase className="h-3.5 w-3.5" /> Stellenvorschlag – noch nicht gespeichert
        </p>
        <h3 className="mt-1 text-base font-semibold text-gray-900">{p.title}</h3>
        <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-600">
          <span className="flex items-center gap-1"><MapPin className="h-3.5 w-3.5" />{p.location}{p.country !== "DE" ? `, ${p.country}` : ""}</span>
          <span>{p.position_types.map((t) => POS_LABELS[t] || t).join(", ")}{p.employment_type ? ` · ${EMP_LABELS[p.employment_type] || p.employment_type}` : ""}</span>
          {period && <span className="flex items-center gap-1"><CalendarDays className="h-3.5 w-3.5" />{period}</span>}
          {salary && <span className="flex items-center gap-1"><Euro className="h-3.5 w-3.5" />{salary}</span>}
          {langs && <span className="flex items-center gap-1"><Languages className="h-3.5 w-3.5" />{langs}</span>}
          {p.accommodation_provided && <span className="flex items-center gap-1"><Home className="h-3.5 w-3.5" />Unterkunft</span>}
          {p.deadline && <span>Bewerbungsschluss {fmtDate(p.deadline)}</span>}
        </div>
      </div>
      <div className="px-4 py-2">
        {expanded ? (
          <>
            <HtmlBlock html={p.description} />
            <HtmlBlock label="Aufgaben" html={p.tasks} />
            <HtmlBlock label="Anforderungen" html={p.requirements} />
            <HtmlBlock label="Wir bieten" html={p.benefits} />
          </>
        ) : (
          <button onClick={() => setExpanded(true)} className="text-xs text-primary-600 hover:underline">Text anzeigen</button>
        )}
      </div>
      <div className="px-4 pb-3 pt-1">
        {(action.state === "pending" || action.state === "running") && (
          <div className="flex flex-wrap gap-2">
            <button onClick={() => onConfirm(true)} disabled={action.state === "running"}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-primary-600 text-white text-xs font-medium hover:bg-primary-700 disabled:opacity-50">
              {action.state === "running" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Rocket className="h-3.5 w-3.5" />} Veröffentlichen
            </button>
            <button onClick={() => onConfirm(false)} disabled={action.state === "running"}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-gray-300 bg-white text-gray-700 text-xs font-medium hover:bg-gray-50 disabled:opacity-50">
              <FileEdit className="h-3.5 w-3.5" /> Als Entwurf speichern
            </button>
            <button onClick={onCancel} disabled={action.state === "running"}
              className="px-3 py-1.5 rounded-lg text-gray-500 text-xs hover:text-red-600 disabled:opacity-50">
              Verwerfen
            </button>
          </div>
        )}
        {done && action.result?.job_id && (
          <p className="flex flex-wrap items-center gap-2 text-xs text-green-700">
            <CheckCircle2 className="h-4 w-4" />
            {action.result.published ? "Veröffentlicht." : "Als Entwurf gespeichert."}
            <Link href={`/company/jobs/${action.result.job_id}/edit`} className="font-medium underline">Bearbeiten</Link>
          </p>
        )}
        {action.state === "cancelled" && <p className="text-xs text-gray-500">Verworfen – nichts gespeichert.</p>}
        {action.state === "expired" && <p className="text-xs text-gray-500">Abgelaufen – bitte neu anfragen.</p>}
        {action.state === "failed" && (
          <p className="flex items-center gap-1 text-xs text-red-600"><XCircle className="h-4 w-4" />{action.result?.error || "Fehlgeschlagen"}</p>
        )}
      </div>
    </div>
  );
}
