"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Sparkles, X, Send, Loader2, Plus, Maximize2, Crown, ShieldCheck, EyeOff } from "lucide-react";
import toast from "react-hot-toast";
import { companyAssistantAPI } from "@/lib/api";
import { useCompanyAssistant, QuotaBar } from "./useCompanyAssistant";
import AssistantMessages from "./AssistantMessages";

const EXAMPLES = [
  "Welche neuen Bewerbungen sind diese Woche eingegangen?",
  "Wer hat mindestens Deutsch B1 und kann ab Juni?",
  "Erstelle eine Stelle für eine Servicekraft in München, Saisonjob Mai–September.",
];

/** Schwebender KI-Assistent unten rechts im Firmenbereich. Stellt sich einmal pro
 *  Nutzer kurz vor (Merker liegt serverseitig – kein Cookie/localStorage). */
export default function CompanyAssistantWidget() {
  const {
    quota, setQuota, loadQuota, items, newChat, send, sending, confirmAction, cancelAction,
  } = useCompanyAssistant();
  const [open, setOpen] = useState(false);
  const [intro, setIntro] = useState(false);
  const [input, setInput] = useState("");
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => { loadQuota(); }, [loadQuota]);
  useEffect(() => {
    if (!quota || quota.intro_seen || !quota.enabled) return;
    const t = setTimeout(() => setIntro(true), 2500);
    return () => clearTimeout(t);
  }, [quota]);
  useEffect(() => { if (open) endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [items, sending, open]);

  if (!quota || !quota.enabled || quota.widget_hidden) return null;

  const hideWidget = () => {
    setOpen(false);
    setIntro(false);
    setQuota({ ...quota, widget_hidden: true, intro_seen: true });
    companyAssistantAPI.setWidgetHidden(true).catch(() => {});
    toast("Chat-Blase ausgeblendet – der Assistent bleibt unter „KI-Assistent“ im Menü. Dort könnt ihr sie wieder einblenden.", { duration: 6000 });
  };

  const markSeen = () => {
    setIntro(false);
    if (!quota.intro_seen) {
      setQuota({ ...quota, intro_seen: true });
      companyAssistantAPI.markIntroSeen().catch(() => {});
    }
  };
  const toggle = () => { markSeen(); setOpen((o) => !o); };
  const submit = (text?: string) => {
    const msg = (text ?? input).trim();
    if (!msg || sending) return;
    setInput("");
    send(msg);
  };
  const blocked = quota.exhausted;

  return (
    <div className="fixed bottom-5 right-5 z-50 flex flex-col items-end gap-3 print:hidden">
      {open && (
        <div className="w-[400px] max-w-[calc(100vw-2.5rem)] h-[600px] max-h-[calc(100vh-7rem)] bg-white rounded-2xl shadow-2xl border border-gray-200 flex flex-col overflow-hidden">
          <div className="flex items-center gap-2 px-4 py-3 bg-primary-600 text-white">
            <Sparkles className="h-5 w-5 shrink-0" />
            <div className="flex-1 min-w-0">
              <p className="font-semibold leading-tight">KI-Assistent</p>
              <p className="text-[11px] text-primary-100 leading-tight">Nur eure Daten · Änderungen erst nach eurem Klick</p>
            </div>
            {quota.premium && (
              <button onClick={() => { newChat(); setInput(""); }} title="Neuer Chat" className="p-1.5 rounded-lg hover:bg-white/15">
                <Plus className="h-4 w-4" />
              </button>
            )}
            <button onClick={hideWidget} title="Chat-Blase ausblenden" className="p-1.5 rounded-lg hover:bg-white/15">
              <EyeOff className="h-4 w-4" />
            </button>
            <Link href="/company/assistent" onClick={() => setOpen(false)} title="Als ganze Seite öffnen (mit Verlauf)" className="p-1.5 rounded-lg hover:bg-white/15">
              <Maximize2 className="h-4 w-4" />
            </Link>
            <button onClick={() => setOpen(false)} title="Schließen" className="p-1.5 rounded-lg hover:bg-white/15">
              <X className="h-4 w-4" />
            </button>
          </div>

          {!quota.premium ? (
            <div className="flex-1 flex flex-col items-center justify-center text-center p-6">
              <Crown className="h-10 w-10 text-amber-500 mb-3" />
              <p className="font-semibold text-gray-900 mb-2">Der KI-Assistent ist Teil von Premium</p>
              <p className="text-sm text-gray-600 mb-5">
                Bewerbungen in eigenen Worten auswerten („Wer hat Deutsch B1 und kann ab Juni?“) und neue Stellen
                im Chat entwerfen – ihr bestätigt jede Änderung per Klick.
              </p>
              <Link href="/company/premium" onClick={() => setOpen(false)}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-primary-600 text-white text-sm font-medium hover:bg-primary-700">
                <Crown className="h-4 w-4" /> Premium ansehen
              </Link>
            </div>
          ) : (
            <>
              <div className="flex-1 overflow-y-auto p-3 space-y-3">
                {items.length === 0 && (
                  <div className="text-center text-gray-500 mt-4">
                    <p className="text-sm mb-1">Hallo! Was kann ich für euch tun?</p>
                    <p className="text-xs text-gray-400 mb-3 flex items-center justify-center gap-1">
                      <ShieldCheck className="h-3.5 w-3.5 text-green-600" /> Ich sehe nur eure Stellen und Bewerbungen.
                    </p>
                    <div className="flex flex-col gap-2">
                      {EXAMPLES.map((e) => (
                        <button key={e} onClick={() => submit(e)} disabled={blocked}
                          className="text-xs text-left px-3 py-2 rounded-xl border border-gray-200 text-gray-600 hover:border-primary-300 hover:bg-primary-50 disabled:opacity-50">
                          {e}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
                <AssistantMessages items={items} sending={sending} onConfirm={confirmAction} onCancel={cancelAction} compact />
                <div ref={endRef} />
              </div>
              <div className="border-t border-gray-100 p-2.5">
                <div className="flex items-center justify-between mb-1.5 px-1">
                  <QuotaBar quota={quota} />
                  {blocked && <span className="text-[11px] text-red-600">Ab Montag wieder verfügbar</span>}
                </div>
                <div className="flex gap-2">
                  <textarea value={input} onChange={(e) => setInput(e.target.value)} rows={2} maxLength={2000} disabled={blocked}
                    onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } }}
                    placeholder={blocked ? "Kontingent aufgebraucht" : "Frage oder Stelle beschreiben …"}
                    className="flex-1 resize-none px-3 py-2 border border-gray-300 rounded-xl text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 disabled:bg-gray-50" />
                  <button onClick={() => submit()} disabled={sending || !input.trim() || blocked}
                    className="px-3 rounded-xl bg-primary-600 text-white hover:bg-primary-700 disabled:opacity-50">
                    {sending ? <Loader2 className="h-5 w-5 animate-spin" /> : <Send className="h-5 w-5" />}
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      )}

      {intro && !open && (
        <div className="relative w-72 bg-white rounded-2xl shadow-xl border border-gray-200 p-4 animate-in fade-in slide-in-from-bottom-2">
          <button onClick={markSeen} className="absolute top-2 right-2 p-1 text-gray-400 hover:text-gray-600" title="Schließen">
            <X className="h-4 w-4" />
          </button>
          <p className="font-semibold text-gray-900 flex items-center gap-1.5 mb-1">
            <Sparkles className="h-4 w-4 text-primary-600" /> Hallo, ich bin euer KI-Assistent!
          </p>
          <p className="text-sm text-gray-600 mb-3">
            {quota.premium
              ? "Fragt mich zu euren Bewerbungen und Stellen – oder beschreibt eine neue Stelle, ich entwerfe sie. Gespeichert wird erst nach eurem Klick."
              : "Ich werte eure Bewerbungen per Frage aus und entwerfe neue Stellen – enthalten in Premium."}
          </p>
          <button onClick={toggle}
            className="w-full px-3 py-1.5 rounded-lg bg-primary-600 text-white text-sm font-medium hover:bg-primary-700">
            {quota.premium ? "Ausprobieren" : "Mehr erfahren"}
          </button>
          <button onClick={hideWidget} className="w-full mt-1.5 text-xs text-gray-400 hover:text-gray-600">
            Nicht mehr anzeigen
          </button>
          <span className="absolute -bottom-1.5 right-6 h-3 w-3 rotate-45 bg-white border-r border-b border-gray-200" />
        </div>
      )}

      <button onClick={toggle} aria-label="KI-Assistent öffnen"
        className="h-14 w-14 rounded-full bg-primary-600 text-white shadow-lg hover:bg-primary-700 hover:scale-105 transition flex items-center justify-center">
        {open ? <X className="h-6 w-6" /> : <Sparkles className="h-6 w-6" />}
      </button>
    </div>
  );
}
