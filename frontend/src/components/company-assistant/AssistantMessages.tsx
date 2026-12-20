"use client";

import ChatMarkdown from "@/components/ChatMarkdown";
import { Loader2 } from "lucide-react";
import { ChatItem, AssistantAction, JobProposalCard } from "./useCompanyAssistant";

export default function AssistantMessages({ items, sending, onConfirm, onCancel, compact = false }: {
  items: ChatItem[];
  sending: boolean;
  onConfirm: (a: AssistantAction, publish: boolean) => void;
  onCancel: (a: AssistantAction) => void;
  compact?: boolean;
}) {
  return (
    <>
      {items.map((m, idx) => {
        if (m.role === "action") {
          return (
            <JobProposalCard key={`a${m.action.action_id}`} action={m.action} compact={compact}
              onConfirm={(publish) => onConfirm(m.action, publish)} onCancel={() => onCancel(m.action)} />
          );
        }
        if (m.role === "note") {
          return <div key={idx} className="text-center text-xs text-gray-500 italic">{m.text}</div>;
        }
        return (
          <div key={idx} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
            <div className={`max-w-[90%] text-left rounded-2xl px-4 py-2.5 text-sm ${m.role === "user" ? "bg-primary-600 text-white whitespace-pre-wrap" : "bg-gray-50 text-gray-800 border border-gray-100"}`}>
              {m.role === "user" ? m.text : <ChatMarkdown text={m.text} />}
            </div>
          </div>
        );
      })}
      {sending && (
        <div className="flex items-center gap-2 text-sm text-gray-500">
          <Loader2 className="h-4 w-4 animate-spin" /> Assistent arbeitet …
        </div>
      )}
    </>
  );
}
