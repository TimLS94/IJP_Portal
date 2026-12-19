"""KI-Assistent für Admins: Gesprächsverläufe + Audit-Log der Werkzeugaufrufe."""
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, JSON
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
