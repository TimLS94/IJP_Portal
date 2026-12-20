"use client";

import { useState, useEffect, useRef, Fragment, ReactNode } from "react";
import { aiAssistantAPI, documentServiceAPI } from "@/lib/api";
import { Sparkles, Send, Loader2, Plus, Download, MessageSquare, Wrench, ShieldCheck, CheckCircle2, XCircle, Mail, Info, ScrollText, Coins, Wallet } from "lucide-react";
import CreditPanel, { CreditInfo, money } from "./CreditPanel";
import toast from "react-hot-toast";

interface ContractAction {
  type: "contract_download";
  label: string;
  template_id: string;
  body: Record<string, unknown>;
}
interface StatusRow {
  job_request_id: number; name: string; old_status: string | null; new_status: string;
  old_public_status: string | null; new_public_status: string | null; student_notified: boolean; unchanged: boolean;
}
interface StatusAction {
  type: "confirm_status_change";
  action_id: number;
  summary: string;
  rows: StatusRow[];
  state: "pending" | "running" | "confirmed" | "cancelled" | "failed" | "expired";
  result?: { done: number[]; failed: { job_request_id: number; error: string }[] } | null;
}
type Action = ContractAction | StatusAction;
interface ToolUse { tool: string; input: Record<string, unknown>; error: boolean; }
interface TurnCost { model: string; model_label: string; served_by: string[]; usd: number; tokens: Record<string, number>; }
interface Costs { today_usd: number; month_usd: number; my_month_usd: number; conversation_usd?: number; }
interface ChatMsg { role: "user" | "assistant" | "note"; text: string; actions?: Action[]; tools?: ToolUse[]; cost?: TurnCost; }

function usd(v: number | undefined) {
  if (v === undefined || v === null) return "–";
  if (v > 0 && v < 0.01) return "< 0,01 $";
  return `${v.toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} $`;
}
interface AuditEntry {
  id: number; created_at: string; user_email: string | null; conversation_id: number | null;
  tool: string; input: Record<string, unknown> | null; result: string | null; is_error: boolean;
}
interface ConvSummary { id: number; title: string; updated_at: string; }

const TOOL_LABELS: Record<string, string> = {
  search_applicants: "Bewerber gesucht",
  get_applicant: "Bewerberprofil gelesen",
  list_job_requests: "Bewerberaufträge gefiltert",
  job_request_stats: "Statistik berechnet",
  search_crm_companies: "CRM-Firmen gesucht",
  crm_overview: "Pipeline gelesen",
  platform_stats: "Kennzahlen gelesen",
  search_job_postings: "Stellen gesucht",
  prepare_contract: "Vertrag vorbereitet",
  confirm_status_change: "Statusänderung bestätigt",
  chat_turn: "KI-Antwort (Kosten)",
  propose_status_change: "Statusänderung vorgeschlagen",
};

const EXAMPLES = [
  "Wie viele Bewerberaufträge haben wir je Status?",
  "Welche Studenten aus Usbekistan haben Semesterferien im Juli und noch keinen Betrieb?",
  "Zeig mir die offenen CRM-Aufgaben, überfällige zuerst.",
  "Erstelle einen deutschen Vermittlungsvertrag für …",
  "Setze für … den Status auf Visum erhalten",
];

// --- Minimaler, sicherer Markdown-Renderer (nur React-Elemente, kein HTML) ---
function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`|_[^_]+_)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const tok = m[0];
    if (tok.startsWith("**")) out.push(<strong key={i++}>{tok.slice(2, -2)}</strong>);
    else if (tok.startsWith("`")) out.push(<code key={i++} className="px-1 rounded bg-gray-100 text-[0.9em]">{tok.slice(1, -1)}</code>);
    else out.push(<em key={i++}>{tok.slice(1, -1)}</em>);
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function Markdown({ text }: { text: string }) {
  const lines = text.split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;
  let k = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (line.trim().startsWith("|")) {
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        const cells = lines[i].trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
        if (!cells.every((c) => /^:?-{2,}:?$/.test(c))) rows.push(cells);
        i++;
      }
      const [head, ...body] = rows;
      blocks.push(
        <div key={k++} className="overflow-x-auto my-2">
          <table className="text-sm border-collapse min-w-full">
            <thead><tr>{head?.map((c, j) => <th key={j} className="border border-gray-200 bg-gray-50 px-2 py-1 text-left font-semibold">{inline(c)}</th>)}</tr></thead>
            <tbody>{body.map((r, ri) => <tr key={ri}>{r.map((c, j) => <td key={j} className="border border-gray-200 px-2 py-1 align-top">{inline(c)}</td>)}</tr>)}</tbody>
          </table>
        </div>
      );
      continue;
    }
    if (/^\s*([-*]|\d+\.)\s+/.test(line)) {
      const ordered = /^\s*\d+\./.test(line);
      const items: string[] = [];
      while (i < lines.length && /^\s*([-*]|\d+\.)\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*([-*]|\d+\.)\s+/, ""));
        i++;
      }
      const Tag = ordered ? "ol" : "ul";
      blocks.push(<Tag key={k++} className={`${ordered ? "list-decimal" : "list-disc"} pl-5 my-1 space-y-0.5`}>{items.map((it, j) => <li key={j}>{inline(it)}</li>)}</Tag>);
      continue;
    }
    const h = /^(#{1,4})\s+(.*)$/.exec(line);
    if (h) {
      blocks.push(<p key={k++} className="font-semibold mt-2">{inline(h[2])}</p>);
      i++;
      continue;
    }
    if (line.trim()) blocks.push(<p key={k++} className="my-1">{inline(line)}</p>);
    i++;
  }
  return <>{blocks}</>;
}

const STATE_BADGE: Record<StatusAction["state"], { label: string; cls: string }> = {
  pending: { label: "Wartet auf Bestätigung", cls: "bg-amber-100 text-amber-800" },
  running: { label: "Wird ausgeführt …", cls: "bg-blue-100 text-blue-800" },
  confirmed: { label: "Ausgeführt", cls: "bg-green-100 text-green-800" },
  cancelled: { label: "Verworfen", cls: "bg-gray-100 text-gray-600" },
  failed: { label: "Fehlgeschlagen", cls: "bg-red-100 text-red-700" },
  expired: { label: "Abgelaufen", cls: "bg-gray-100 text-gray-600" },
};

function StatusCard({ action, onConfirm, onCancel, busy }: {
  action: StatusAction; onConfirm: () => void; onCancel: () => void; busy: boolean;
}) {
  const notified = action.rows.filter((r) => r.student_notified).length;
  const badge = STATE_BADGE[action.state] || STATE_BADGE.pending;
  const failed = new Map((action.result?.failed || []).map((f) => [f.job_request_id, f.error]));
  return (
    <div className="mt-3 rounded-xl border border-amber-200 bg-white p-3">
      <div className="flex items-center justify-between gap-2 mb-2">
        <p className="font-semibold text-gray-900">Statusänderung: {action.summary}</p>
        <span className={`text-xs px-2 py-0.5 rounded-full whitespace-nowrap ${badge.cls}`}>{badge.label}</span>
      </div>
      <div className="overflow-x-auto">
        <table className="text-xs min-w-full border-collapse">
          <thead>
            <tr className="text-left text-gray-500">
              <th className="py-1 pr-3">Auftrag</th><th className="py-1 pr-3">Name</th>
              <th className="py-1 pr-3">Bisher</th><th className="py-1 pr-3">Neu</th><th className="py-1">E-Mail</th>
            </tr>
          </thead>
          <tbody>
            {action.rows.map((r) => (
              <tr key={r.job_request_id} className="border-t border-gray-100">
                <td className="py-1 pr-3">#{r.job_request_id}</td>
                <td className="py-1 pr-3">{r.name}</td>
                <td className="py-1 pr-3 text-gray-500">{r.old_status || "–"}{r.old_public_status ? ` (sichtbar: ${r.old_public_status})` : ""}</td>
                <td className="py-1 pr-3 font-medium">
                  {r.new_status}{r.new_public_status ? ` (sichtbar: ${r.new_public_status})` : ""}
                  {r.unchanged && <span className="ml-1 text-gray-400">(unverändert)</span>}
                  {failed.has(r.job_request_id) && <span className="ml-1 text-red-600">– {failed.get(r.job_request_id)}</span>}
                </td>
                <td className="py-1">{r.student_notified ? <Mail className="h-3.5 w-3.5 text-blue-600" /> : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {action.state === "pending" && (
        <>
          <p className="mt-2 text-xs text-gray-500 flex items-center gap-1">
            <Info className="h-3.5 w-3.5" />
            {notified > 0
              ? `${notified} Student(en) bekommen eine E-Mail (und ggf. der Partner), wie bei manueller Änderung.`
              : "Keine E-Mail an Studenten (interner Status)."}
          </p>
          <div className="mt-2 flex gap-2">
            <button onClick={onConfirm} disabled={busy}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-green-600 text-white text-sm hover:bg-green-700 disabled:opacity-60">
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />} Bestätigen & ausführen
            </button>
            <button onClick={onCancel} disabled={busy}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-gray-300 text-gray-700 text-sm hover:bg-gray-50 disabled:opacity-60">
              <XCircle className="h-4 w-4" /> Verwerfen
            </button>
          </div>
        </>
      )}
    </div>
  );
}

export default function KIAssistent() {
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [conversations, setConversations] = useState<ConvSummary[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [downloading, setDownloading] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState<number | null>(null);
  const [userEmail, setUserEmail] = useState<string>("");
  const [model, setModel] = useState<"sonnet" | "opus">("sonnet");
  const [costs, setCosts] = useState<Costs | null>(null);
  const loadCosts = (convId?: number | null) =>
    aiAssistantAPI.getCosts(convId || undefined).then((r) => setCosts(r.data)).catch(() => {});
  const [view, setView] = useState<"chat" | "audit" | "credit">("chat");
  const [credit, setCredit] = useState<CreditInfo | null>(null);
  const [creditLoading, setCreditLoading] = useState(false);
  const loadCredit = () => {
    setCreditLoading(true);
    return aiAssistantAPI.getCredit().then((r) => setCredit(r.data)).catch(() => {}).finally(() => setCreditLoading(false));
  };
  const showCredit = () => { setView("credit"); loadCredit(); };
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [auditLoading, setAuditLoading] = useState(false);

  const showAudit = async () => {
    setView("audit");
    setAuditLoading(true);
    try {
      const r = await aiAssistantAPI.getAudit();
      setAudit(r.data.entries || []);
    } catch {
      toast.error("Protokoll konnte nicht geladen werden");
    } finally {
      setAuditLoading(false);
    }
  };
  const endRef = useRef<HTMLDivElement>(null);

  const loadConversations = () =>
    aiAssistantAPI.listConversations().then((r) => setConversations(r.data.conversations || [])).catch(() => {});

  useEffect(() => { loadConversations(); loadCosts(); loadCredit(); }, []);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, sending]);

  const openConversation = async (id: number) => {
    try {
      const r = await aiAssistantAPI.getConversation(id);
      setConversationId(id);
      setView("chat");
      loadCosts(id);
      if (r.data.user_email) setUserEmail(r.data.user_email);
      const msgs: ChatMsg[] = r.data.messages || [];
      const acts: StatusAction[] = r.data.actions || [];
      if (acts.length) msgs.push({ role: "assistant", text: "**Vorschläge in diesem Chat:**", actions: acts });
      setMessages(msgs);
    } catch {
      toast.error("Gespräch konnte nicht geladen werden");
    }
  };

  const newChat = () => { setView("chat"); loadCosts(); setConversationId(null); setMessages([]); setInput(""); };

  const send = async (text?: string) => {
    const msg = (text ?? input).trim();
    if (!msg || sending) return;
    setInput("");
    setMessages((m) => [...m, { role: "user", text: msg }]);
    setSending(true);
    try {
      const r = await aiAssistantAPI.chat(msg, conversationId, model);
      const d = r.data;
      if (d.user_email) setUserEmail(d.user_email);
      if (!conversationId) { setConversationId(d.conversation_id); loadConversations(); }
      setMessages((m) => [...m, { role: "assistant", text: d.reply || "(keine Antwort)", actions: d.actions, tools: d.tools_used, cost: d.cost }]);
      loadCosts(d.conversation_id);
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      toast.error(detail || "Assistent nicht erreichbar");
      setMessages((m) => [...m, { role: "assistant", text: `_Fehler: ${detail || "Anfrage fehlgeschlagen"}_` }]);
    } finally {
      setSending(false);
    }
  };

  const updateStatusAction = (updated: StatusAction) =>
    setMessages((ms) => ms.map((m) => ({
      ...m,
      actions: m.actions?.map((a) => (a.type === "confirm_status_change" && a.action_id === updated.action_id ? updated : a)),
    })));

  const resolveAction = async (a: StatusAction, confirm: boolean) => {
    setActionBusy(a.action_id);
    if (confirm) updateStatusAction({ ...a, state: "running" });
    try {
      const r = confirm ? await aiAssistantAPI.confirmAction(a.action_id) : await aiAssistantAPI.cancelAction(a.action_id);
      updateStatusAction(r.data);
      if (confirm) {
        const failedCount = r.data.result?.failed?.length || 0;
        if (failedCount) toast.error(`${failedCount} Änderung(en) fehlgeschlagen`);
        else toast.success("Status geändert");
      } else {
        toast("Vorschlag verworfen");
      }
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      toast.error(detail || "Aktion fehlgeschlagen");
      updateStatusAction({ ...a, state: detail?.includes("abgelaufen") ? "expired" : a.state });
    } finally {
      setActionBusy(null);
    }
  };

  const downloadContract = async (a: ContractAction) => {
    setDownloading(a.label);
    try {
      const r = await documentServiceAPI.generate(a.template_id, a.body);
      const url = URL.createObjectURL(new Blob([r.data]));
      const link = document.createElement("a");
      link.href = url;
      link.download = `${a.label.replace(/[^\wÄÖÜäöüß-]+/g, "_")}.docx`;
      link.click();
      URL.revokeObjectURL(url);
    } catch {
      toast.error("Vertrag konnte nicht erzeugt werden");
    } finally {
      setDownloading(null);
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-4 py-6">
      <div className="flex items-center gap-3 mb-4">
        <Sparkles className="h-7 w-7 text-primary-600" />
        <div>
          <h1 className="text-2xl font-bold text-gray-900">KI-Assistent</h1>
          <p className="text-sm text-gray-500 flex items-center gap-1">
            <ShieldCheck className="h-4 w-4 text-green-600" />
            Lesen, Verträge vorbereiten, Status ändern nur nach deiner Bestätigung. Löschen und Benutzerverwaltung sind technisch ausgeschlossen. Alles wird protokolliert.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-[240px_1fr] gap-4">
        <aside className="bg-white rounded-xl border border-gray-200 p-3 h-fit">
          <button onClick={newChat} className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-lg bg-primary-600 text-white text-sm font-medium hover:bg-primary-700">
            <Plus className="h-4 w-4" /> Neuer Chat
          </button>
          <div className="mt-3 space-y-1 max-h-[60vh] overflow-y-auto">
            {conversations.length === 0 && <p className="text-xs text-gray-400 px-1">Noch keine Gespräche</p>}
            {conversations.map((c) => (
              <button key={c.id} onClick={() => openConversation(c.id)}
                className={`w-full text-left px-2 py-1.5 rounded-lg text-sm flex items-start gap-2 hover:bg-gray-50 ${c.id === conversationId ? "bg-primary-50 text-primary-700" : "text-gray-700"}`}>
                <MessageSquare className="h-4 w-4 mt-0.5 shrink-0" />
                <span className="line-clamp-2">{c.title || `Chat #${c.id}`}</span>
              </button>
            ))}
          </div>
          <button onClick={showAudit}
            className={`mt-3 w-full flex items-center justify-center gap-2 px-3 py-2 rounded-lg border text-sm ${view === "audit" ? "border-primary-300 bg-primary-50 text-primary-700" : "border-gray-200 text-gray-700 hover:bg-gray-50"}`}>
            <ScrollText className="h-4 w-4" /> Protokoll
          </button>
          <button onClick={showCredit}
            className={`mt-2 w-full flex items-center justify-center gap-2 px-3 py-2 rounded-lg border text-sm ${view === "credit" ? "border-primary-300 bg-primary-50 text-primary-700" : "border-gray-200 text-gray-700 hover:bg-gray-50"}`}>
            <Wallet className="h-4 w-4" /> Guthaben
            {credit?.remaining_usd !== null && credit?.remaining_usd !== undefined && (
              <span className={`text-xs ${credit.remaining_usd < 5 ? "text-red-600 font-semibold" : "text-gray-500"}`}>ca. {money(credit.remaining_usd)}</span>
            )}
          </button>
        </aside>

        {view === "credit" ? (
          <CreditPanel credit={credit} loading={creditLoading} reload={loadCredit} />
        ) : view === "audit" ? (
        <section className="bg-white rounded-xl border border-gray-200 p-4 h-[75vh] overflow-y-auto">
          <div className="flex items-center justify-between mb-3">
            <h2 className="font-semibold text-gray-900">Protokoll aller KI-Aktionen (alle Admins)</h2>
            <button onClick={showAudit} className="text-sm text-primary-600 hover:underline">Aktualisieren</button>
          </div>
          {auditLoading ? (
            <div className="flex items-center gap-2 text-sm text-gray-500"><Loader2 className="h-4 w-4 animate-spin" /> Lädt …</div>
          ) : audit.length === 0 ? (
            <p className="text-sm text-gray-500">Noch keine Einträge.</p>
          ) : (
            <table className="text-xs min-w-full border-collapse">
              <thead>
                <tr className="text-left text-gray-500 border-b border-gray-200">
                  <th className="py-1.5 pr-3">Zeit</th><th className="py-1.5 pr-3">Admin</th>
                  <th className="py-1.5 pr-3">Aktion</th><th className="py-1.5 pr-3">Details</th><th className="py-1.5">Chat</th>
                </tr>
              </thead>
              <tbody>
                {audit.map((e) => (
                  <tr key={e.id} className={`border-b border-gray-100 align-top ${e.is_error ? "bg-red-50" : ""} ${e.tool === "confirm_status_change" ? "bg-green-50" : ""}`}>
                    <td className="py-1.5 pr-3 whitespace-nowrap">{e.created_at ? new Date(e.created_at).toLocaleString("de-DE") : "–"}</td>
                    <td className="py-1.5 pr-3">{e.user_email || "–"}</td>
                    <td className="py-1.5 pr-3 whitespace-nowrap font-medium">{TOOL_LABELS[e.tool] || e.tool}</td>
                    <td className="py-1.5 pr-3 text-gray-600 break-all max-w-md">
                      {e.tool === "chat_turn" && e.input ? (
                        <span>ca. {usd(Number((e.input as { usd?: number }).usd || 0))} · {String((e.input as { model_label?: string }).model_label || (e.input as { model?: string }).model || "")}</span>
                      ) : (
                        <code className="text-[11px]">{e.input ? JSON.stringify(e.input) : ""}</code>
                      )}
                    </td>
                    <td className="py-1.5">
                      {e.conversation_id && e.user_email === userEmail ? (
                        <button onClick={() => openConversation(e.conversation_id!)} className="text-primary-600 hover:underline">#{e.conversation_id}</button>
                      ) : e.conversation_id ? `#${e.conversation_id}` : "–"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
        ) : (

        <section className="bg-white rounded-xl border border-gray-200 flex flex-col h-[75vh]">
          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {messages.length === 0 && (
              <div className="text-center text-gray-500 mt-10">
                <Sparkles className="h-10 w-10 mx-auto text-primary-300 mb-3" />
                <p className="mb-4">Frag mich etwas zu Bewerbern, Aufträgen, Partnern, CRM oder Kennzahlen.</p>
                <div className="flex flex-wrap justify-center gap-2">
                  {EXAMPLES.map((e) => (
                    <button key={e} onClick={() => (e.endsWith("…") ? setInput(e.replace("…", "")) : send(e))}
                      className="text-sm px-3 py-1.5 rounded-full border border-gray-200 hover:border-primary-300 hover:bg-primary-50">
                      {e}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m, idx) => m.role === "note" ? (
              <div key={idx} className="text-center text-xs text-gray-500 italic">{m.text}</div>
            ) : (
              <div key={idx} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
                <div className={`max-w-[90%] ${m.role === "user" ? "text-right" : ""}`}>
                {m.role === "user" && userEmail && <p className="text-[11px] text-gray-400 mb-0.5 mr-1">{userEmail}</p>}
                <div className={`text-left rounded-2xl px-4 py-2.5 text-sm ${m.role === "user" ? "bg-primary-600 text-white whitespace-pre-wrap" : "bg-gray-50 text-gray-800 border border-gray-100"}`}>
                  {m.role === "user" ? m.text : <Markdown text={m.text} />}
                  {m.tools && m.tools.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1">
                      {m.tools.map((t, j) => (
                        <span key={j} className={`inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full ${t.error ? "bg-red-50 text-red-600" : "bg-white text-gray-500 border border-gray-200"}`}>
                          <Wrench className="h-3 w-3" /> {TOOL_LABELS[t.tool] || t.tool}
                        </span>
                      ))}
                    </div>
                  )}
                  {m.cost && (
                    <p className="mt-1.5 text-[11px] text-gray-400 flex items-center gap-1"
                      title={`Tokens: ${m.cost.tokens.input} Eingabe, ${m.cost.tokens.cache_read} aus Cache, ${m.cost.tokens.output} Ausgabe`}>
                      <Coins className="h-3 w-3" /> ca. {usd(m.cost.usd)} · {m.cost.model_label}
                      {m.cost.served_by.some((x) => x !== m.cost!.model) && " (Fallback-Modell)"}
                    </p>
                  )}
                  {m.actions?.map((a, j) => (
                    <Fragment key={j}>
                      {a.type === "confirm_status_change" && (
                        <StatusCard action={a} busy={actionBusy === a.action_id}
                          onConfirm={() => resolveAction(a, true)} onCancel={() => resolveAction(a, false)} />
                      )}
                      {a.type === "contract_download" && (
                        <button onClick={() => downloadContract(a)} disabled={downloading === a.label}
                          className="mt-3 flex items-center gap-2 px-3 py-2 rounded-lg bg-green-600 text-white text-sm hover:bg-green-700 disabled:opacity-60">
                          {downloading === a.label ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
                          {a.label} (Word)
                        </button>
                      )}
                    </Fragment>
                  ))}
                </div>
                </div>
              </div>
            ))}
            {sending && (
              <div className="flex items-center gap-2 text-sm text-gray-500">
                <Loader2 className="h-4 w-4 animate-spin" /> Assistent denkt nach und fragt die Datenbank ab …
              </div>
            )}
            <div ref={endRef} />
          </div>
          <div className="border-t border-gray-200 px-3 pt-2 flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-1 rounded-lg bg-gray-100 p-0.5">
              <button type="button" onClick={() => setModel("sonnet")}
                className={`px-2.5 py-1 rounded-md ${model === "sonnet" ? "bg-white shadow text-gray-900" : "text-gray-500"}`}>
                Sonnet 5.5 <span className="text-gray-400">· Standard</span>
              </button>
              <button type="button" onClick={() => setModel("opus")}
                className={`px-2.5 py-1 rounded-md ${model === "opus" ? "bg-white shadow text-amber-700" : "text-gray-500"}`}>
                Opus 5.5 <span className="text-gray-400">· komplex, ca. 2× Kosten</span>
              </button>
            </div>
            {costs && (
              <div className="flex items-center gap-1 text-gray-500">
                <Coins className="h-3.5 w-3.5" />
                {costs.conversation_usd !== undefined && conversationId ? <>Dieser Chat: <b className="text-gray-700">{usd(costs.conversation_usd)}</b> · </> : null}
                Heute: <b className="text-gray-700">{usd(costs.today_usd)}</b> · Monat (alle Admins): <b className="text-gray-700">{usd(costs.month_usd)}</b>
              </div>
            )}
          </div>
          <form onSubmit={(e) => { e.preventDefault(); send(); }} className="p-3 pt-2 flex gap-2">
            <textarea value={input} onChange={(e) => setInput(e.target.value)} rows={2}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
              placeholder="Frage stellen … (Enter = senden, Shift+Enter = neue Zeile)"
              className="flex-1 resize-none rounded-lg border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500" />
            <button type="submit" disabled={sending || !input.trim()}
              className="px-4 rounded-lg bg-primary-600 text-white hover:bg-primary-700 disabled:opacity-50">
              {sending ? <Loader2 className="h-5 w-5 animate-spin" /> : <Send className="h-5 w-5" />}
            </button>
          </form>
        </section>
        )}
      </div>
    </div>
  );
}
