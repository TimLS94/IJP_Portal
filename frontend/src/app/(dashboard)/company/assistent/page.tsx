"use client";

import { useState, useEffect, useRef } from "react";
import Link from "next/link";
import { companyAssistantAPI } from "@/lib/api";
import ChatMarkdown from "@/components/ChatMarkdown";
import { Sparkles, Send, Loader2, Plus, MessageSquare, ShieldCheck, Crown, Lock, Gauge } from "lucide-react";
import toast from "react-hot-toast";

interface ChatMsg { role: "user" | "assistant" | "note"; text: string; }
interface ConvSummary { id: number; title: string; updated_at: string; }
interface Quota { enabled: boolean; premium: boolean; remaining_percent: number; exhausted: boolean; resets_at: string; }

const EXAMPLES = [
  "Welche neuen Bewerbungen sind diese Woche eingegangen?",
  "Zeig mir alle Bewerber mit mindestens Deutsch B1, die bis 1. Juni verfügbar sind.",
  "Wie viele Bewerbungen hat jede meiner Stellen, und wie viele pro 100 Aufrufe?",
  "Welche Bewerbungen warten noch auf eine Antwort, älteste zuerst?",
];

function QuotaBar({ quota }: { quota: Quota }) {
  const pct = quota.remaining_percent;
  const color = pct > 40 ? "bg-green-500" : pct > 15 ? "bg-amber-500" : "bg-red-500";
  const reset = new Date(quota.resets_at).toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "numeric" });
  return (
    <div className="flex items-center gap-2 text-xs text-gray-500" title={`Setzt sich am ${reset} zurück`}>
      <Gauge className="h-3.5 w-3.5" />
      <span>Wochenkontingent:</span>
      <div className="w-24 h-1.5 rounded-full bg-gray-200 overflow-hidden">
        <div className={`h-full ${color}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="font-medium text-gray-700">{pct} % übrig</span>
    </div>
  );
}

export default function FirmenKIAssistent() {
  const [quota, setQuota] = useState<Quota | null>(null);
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [conversations, setConversations] = useState<ConvSummary[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);

  const loadConversations = () =>
    companyAssistantAPI.listConversations().then((r) => setConversations(r.data.conversations || [])).catch(() => {});

  useEffect(() => {
    companyAssistantAPI.getQuota().then((r) => setQuota(r.data)).catch(() => {});
    loadConversations();
  }, []);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, sending]);

  const openConversation = async (id: number) => {
    try {
      const r = await companyAssistantAPI.getConversation(id);
      setConversationId(id);
      setMessages(r.data.messages || []);
    } catch {
      toast.error("Gespräch konnte nicht geladen werden");
    }
  };

  const newChat = () => { setConversationId(null); setMessages([]); setInput(""); };

  const send = async (text?: string) => {
    const msg = (text ?? input).trim();
    if (!msg || sending) return;
    setInput("");
    setMessages((m) => [...m, { role: "user", text: msg }]);
    setSending(true);
    try {
      const r = await companyAssistantAPI.chat(msg, conversationId);
      const d = r.data;
      if (!conversationId) { setConversationId(d.conversation_id); loadConversations(); }
      setMessages((m) => [...m, { role: "assistant", text: d.reply || "(keine Antwort)" }]);
      if (d.quota) setQuota(d.quota);
    } catch (err: unknown) {
      const e = err as { response?: { status?: number; data?: { detail?: string } } };
      const detail = e?.response?.data?.detail;
      if (e?.response?.status === 429) companyAssistantAPI.getQuota().then((r) => setQuota(r.data)).catch(() => {});
      toast.error(detail || "Assistent nicht erreichbar");
      setMessages((m) => [...m, { role: "assistant", text: `_${detail || "Anfrage fehlgeschlagen"}_` }]);
    } finally {
      setSending(false);
    }
  };

  const header = (
    <div className="flex items-center gap-3 mb-4">
      <Sparkles className="h-7 w-7 text-primary-600" />
      <div>
        <h1 className="text-2xl font-bold text-gray-900">KI-Assistent</h1>
        <p className="text-sm text-gray-500 flex items-center gap-1">
          <ShieldCheck className="h-4 w-4 text-green-600 shrink-0" />
          Wertet nur die Stellen und Bewerbungen eurer Firma aus – lesend, ohne Kontaktdaten. Entscheidungen trefft ihr.
        </p>
      </div>
    </div>
  );

  if (!quota) {
    return (
      <div className="max-w-6xl mx-auto px-4 py-6">
        {header}
        <div className="flex items-center gap-2 text-sm text-gray-500"><Loader2 className="h-4 w-4 animate-spin" /> Lädt …</div>
      </div>
    );
  }

  if (!quota.premium) {
    return (
      <div className="max-w-6xl mx-auto px-4 py-6">
        {header}
        <div className="bg-white rounded-xl border border-gray-200 p-8 text-center max-w-xl mx-auto">
          <Lock className="h-10 w-10 mx-auto text-amber-500 mb-3" />
          <h2 className="text-lg font-semibold text-gray-900 mb-2">Der KI-Assistent ist Teil von Premium</h2>
          <p className="text-sm text-gray-600 mb-5">
            Frag einfach in eigenen Worten: „Welche Bewerber haben Deutsch B1 und können ab Juni?“ oder
            „Welche Stelle bekommt die meisten Bewerbungen?“ – der Assistent wertet eure Daten in Sekunden aus.
          </p>
          <Link href="/company/premium" className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-primary-600 text-white text-sm font-medium hover:bg-primary-700">
            <Crown className="h-4 w-4" /> Premium ansehen
          </Link>
        </div>
      </div>
    );
  }

  const blocked = !quota.enabled || quota.exhausted;

  return (
    <div className="max-w-6xl mx-auto px-4 py-6">
      {header}
      <div className="grid grid-cols-1 lg:grid-cols-[220px_1fr] gap-4">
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
        </aside>

        <section className="bg-white rounded-xl border border-gray-200 flex flex-col h-[75vh]">
          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {messages.length === 0 && (
              <div className="text-center text-gray-500 mt-10">
                <Sparkles className="h-10 w-10 mx-auto text-primary-300 mb-3" />
                <p className="mb-4">Frag mich etwas zu euren Stellen und Bewerbungen.</p>
                <div className="flex flex-wrap justify-center gap-2">
                  {EXAMPLES.map((e) => (
                    <button key={e} onClick={() => send(e)} disabled={blocked}
                      className="text-sm px-3 py-1.5 rounded-full border border-gray-200 hover:border-primary-300 hover:bg-primary-50 disabled:opacity-50">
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
                <div className={`max-w-[90%] text-left rounded-2xl px-4 py-2.5 text-sm ${m.role === "user" ? "bg-primary-600 text-white whitespace-pre-wrap" : "bg-gray-50 text-gray-800 border border-gray-100"}`}>
                  {m.role === "user" ? m.text : <ChatMarkdown text={m.text} />}
                </div>
              </div>
            ))}
            {sending && (
              <div className="flex items-center gap-2 text-sm text-gray-500">
                <Loader2 className="h-4 w-4 animate-spin" /> Assistent wertet aus …
              </div>
            )}
            <div ref={endRef} />
          </div>

          <div className="border-t border-gray-100 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
              <QuotaBar quota={quota} />
              {quota.exhausted && <span className="text-xs text-red-600">Kontingent dieser Woche aufgebraucht – ab Montag wieder verfügbar.</span>}
              {!quota.enabled && <span className="text-xs text-red-600">Vorübergehend deaktiviert.</span>}
            </div>
            <div className="flex gap-2">
              <textarea value={input} onChange={(e) => setInput(e.target.value)} rows={2} maxLength={2000} disabled={blocked}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
                placeholder={blocked ? "Derzeit nicht verfügbar" : "Frage stellen … (Enter = senden, Shift+Enter = neue Zeile)"}
                className="flex-1 resize-none px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 disabled:bg-gray-50" />
              <button onClick={() => send()} disabled={sending || !input.trim() || blocked}
                className="px-4 rounded-lg bg-primary-600 text-white hover:bg-primary-700 disabled:opacity-50">
                {sending ? <Loader2 className="h-5 w-5 animate-spin" /> : <Send className="h-5 w-5" />}
              </button>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
