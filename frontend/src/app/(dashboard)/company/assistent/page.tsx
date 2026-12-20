"use client";

import { useState, useEffect, useRef } from "react";
import Link from "next/link";
import { Sparkles, Send, Loader2, Plus, MessageSquare, ShieldCheck, Crown, Lock } from "lucide-react";
import { useCompanyAssistant, QuotaBar } from "@/components/company-assistant/useCompanyAssistant";
import { companyAssistantAPI } from "@/lib/api";
import AssistantMessages from "@/components/company-assistant/AssistantMessages";

const EXAMPLES = [
  "Welche neuen Bewerbungen sind diese Woche eingegangen?",
  "Zeig mir alle Bewerber mit mindestens Deutsch B1, die bis 1. Juni verfügbar sind.",
  "Wie viele Bewerbungen hat jede meiner Stellen, und wie viele pro 100 Aufrufe?",
  "Erstelle eine Stelle: Servicekraft in München, Saisonjob Mai bis September, 15 € pro Stunde.",
];

export default function FirmenKIAssistent() {
  const {
    quota, setQuota, loadQuota, items, conversationId, conversations, loadConversations,
    openConversation, newChat, send, sending, confirmAction, cancelAction,
  } = useCompanyAssistant();
  const [input, setInput] = useState("");
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => { loadQuota(); loadConversations(); }, [loadQuota, loadConversations]);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [items, sending]);

  const submit = (text?: string) => {
    const msg = (text ?? input).trim();
    if (!msg || sending) return;
    setInput("");
    send(msg);
  };

  const header = (
    <div className="flex items-center gap-3 mb-4">
      <Sparkles className="h-7 w-7 text-primary-600" />
      <div>
        <h1 className="text-2xl font-bold text-gray-900">KI-Assistent</h1>
        <p className="text-sm text-gray-500 flex items-center gap-1">
          <ShieldCheck className="h-4 w-4 text-green-600 shrink-0" />
          Nur eure eigenen Stellen und Bewerbungen, ohne Kontaktdaten. Änderungen erst nach eurem Klick – Entscheidungen trefft ihr.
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
          <button onClick={() => { newChat(); setInput(""); }} className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-lg bg-primary-600 text-white text-sm font-medium hover:bg-primary-700">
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
            {items.length === 0 && (
              <div className="text-center text-gray-500 mt-10">
                <Sparkles className="h-10 w-10 mx-auto text-primary-300 mb-3" />
                <p className="mb-4">Frag mich etwas zu euren Stellen und Bewerbungen – oder lass mich eine neue Stelle entwerfen.</p>
                <div className="flex flex-wrap justify-center gap-2">
                  {EXAMPLES.map((e) => (
                    <button key={e} onClick={() => submit(e)} disabled={blocked}
                      className="text-sm px-3 py-1.5 rounded-full border border-gray-200 hover:border-primary-300 hover:bg-primary-50 disabled:opacity-50">
                      {e}
                    </button>
                  ))}
                </div>
              </div>
            )}
            <AssistantMessages items={items} sending={sending} onConfirm={confirmAction} onCancel={cancelAction} />
            <div ref={endRef} />
          </div>

          <div className="border-t border-gray-100 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
              <QuotaBar quota={quota} />
              <label className="flex items-center gap-1.5 text-xs text-gray-500 cursor-pointer">
                <input type="checkbox" checked={!quota.widget_hidden}
                  onChange={(e) => {
                    const hidden = !e.target.checked;
                    setQuota({ ...quota, widget_hidden: hidden });
                    companyAssistantAPI.setWidgetHidden(hidden).catch(() => {});
                  }} />
                Chat-Blase unten rechts anzeigen
              </label>
              {quota.exhausted && <span className="text-xs text-red-600">Kontingent dieser Woche aufgebraucht – ab Montag wieder verfügbar.</span>}
              {!quota.enabled && <span className="text-xs text-red-600">Vorübergehend deaktiviert.</span>}
            </div>
            <div className="flex gap-2">
              <textarea value={input} onChange={(e) => setInput(e.target.value)} rows={2} maxLength={2000} disabled={blocked}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } }}
                placeholder={blocked ? "Derzeit nicht verfügbar" : "Frage stellen … (Enter = senden, Shift+Enter = neue Zeile)"}
                className="flex-1 resize-none px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 disabled:bg-gray-50" />
              <button onClick={() => submit()} disabled={sending || !input.trim() || blocked}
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
