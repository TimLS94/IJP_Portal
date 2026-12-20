"""KI-Assistent für Admins: Gesprächsverläufe + Audit-Log der Werkzeugaufrufe."""
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, JSON, Float, Boolean
from app.core.database import Base, utc_now


class AIConversation(Base):
    """Ein Chat eines Admins. `messages` enthält den vollständigen API-Verlauf
    (inkl. tool_use/tool_result/thinking-Blöcke), damit er unverändert an die
    Claude-API zurückgegeben werden kann (nur anhängen, nie umschreiben)."""
    __tablename__ = "ai_conversations"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(255), nullable=True)
    messages = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class AIToolAuditLog(Base):
    """Jeder Werkzeugaufruf des Assistenten wird protokolliert (wer, was, wann)."""
    __tablename__ = "ai_tool_audit_log"

    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("ai_conversations.id", ondelete="SET NULL"), nullable=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    tool_name = Column(String(100), nullable=False)
    tool_input = Column(JSON, nullable=True)
    result_summary = Column(Text, nullable=True)
    is_error = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), default=utc_now)


class AIPendingAction(Base):
    """Vom Assistenten vorgeschlagene Änderung. Wird NIE vom Modell selbst
    ausgeführt, sondern erst, wenn der Admin im Chat auf „Bestätigen“ klickt."""
    __tablename__ = "ai_pending_actions"

    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("ai_conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    action_type = Column(String(50), nullable=False)          # z.B. "status_change"
    payload = Column(JSON, nullable=False)                    # Parameter der Änderung
    preview = Column(JSON, nullable=True)                     # Vorschau-Zeilen für die Anzeige
    summary = Column(String(500), nullable=True)
    state = Column(String(20), nullable=False, default="pending")  # pending|confirmed|cancelled|failed|expired
    result = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    resolved_at = Column(DateTime(timezone=True), nullable=True)


class AICreditTopUp(Base):
    """Manuell erfasste Aufladungen des Anthropic-Guthabens (Console → Billing).
    Die API liefert keinen Kontostand; daraus + Ausgaben wird der Rest geschätzt."""
    __tablename__ = "ai_credit_topups"

    id = Column(Integer, primary_key=True, index=True)
    amount_cents = Column(Integer, nullable=False)
    topped_up_on = Column(DateTime(timezone=True), nullable=False)
    note = Column(String(255), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)


# ---------------------------------------------------------------------------
# Firmen-KI-Assistent – bewusst eigene Tabellen, strikt pro Firma getrennt
# ---------------------------------------------------------------------------

class CompanyAIConversation(Base):
    __tablename__ = "company_ai_conversations"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(255), nullable=True)
    messages = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class CompanyAIAuditLog(Base):
    """Jeder Werkzeugaufruf + pro Antwort eine Zeile 'chat_turn' mit Kosten (usd)."""
    __tablename__ = "company_ai_audit_log"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    conversation_id = Column(Integer, nullable=True, index=True)
    tool_name = Column(String(100), nullable=False)
    tool_input = Column(JSON, nullable=True)
    result_summary = Column(Text, nullable=True)
    is_error = Column(Integer, default=0)
    usd = Column(Float, default=0.0)
    created_at = Column(DateTime(timezone=True), default=utc_now, index=True)


class CompanyAIPendingAction(Base):
    """Vom Firmen-Assistenten vorgeschlagene Änderung (z. B. neue Stelle). Wird NIE
    vom Modell ausgeführt, sondern erst nach Klick auf „Bestätigen“ – und nur von
    demselben Nutzer derselben Firma."""
    __tablename__ = "company_ai_pending_actions"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation_id = Column(Integer, ForeignKey("company_ai_conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    action_type = Column(String(50), nullable=False)          # "create_job"
    payload = Column(JSON, nullable=False)
    preview = Column(JSON, nullable=True)
    summary = Column(String(500), nullable=True)
    state = Column(String(20), nullable=False, default="pending")  # pending|running|confirmed|cancelled|failed|expired
    result = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    resolved_at = Column(DateTime(timezone=True), nullable=True)


class CompanyAIUserPref(Base):
    """Server-seitig statt localStorage: ob sich das Chat-Widget schon vorgestellt hat."""
    __tablename__ = "company_ai_user_prefs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    intro_seen_at = Column(DateTime(timezone=True), nullable=True)
    widget_hidden = Column(Boolean, nullable=False, default=False)
