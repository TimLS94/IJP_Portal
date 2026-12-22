"""
Sicherheits-Modelle:
- AdminMFA: Zwei-Faktor-Anmeldung (TOTP) für Admin-Konten
- DocumentAccessLog: Protokoll, wer wann welche Bewerber-Dokumente geladen hat
  (Erkennung von Massen-Downloads, Nachweis im Datenschutz-Vorfall)
"""
from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, JSON, Index
from app.core.database import Base, utc_now


class AdminMFA(Base):
    __tablename__ = "admin_mfa"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    # TOTP-Geheimnis, verschlüsselt (Fernet, Schlüssel aus SECRET_KEY abgeleitet)
    secret_encrypted = Column(String(512), nullable=False)
    enabled = Column(Boolean, nullable=False, default=False)
    # Zuletzt akzeptierter Zeitschritt (verhindert Wiederverwendung desselben Codes)
    last_used_step = Column(Integer, nullable=True)
    # Notfall-Codes, nur als Hash gespeichert; verbrauchte Codes werden entfernt
    backup_codes_hashed = Column(JSON, nullable=True)
    failed_attempts = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)


class DocumentAccessLog(Base):
    __tablename__ = "document_access_log"

    id = Column(Integer, primary_key=True)
    # Wer: "user:<id>", "partner:<link_id>", "betrieb:<id>"
    actor = Column(String(64), nullable=False, index=True)
    actor_label = Column(String(255), nullable=True)   # z.B. E-Mail oder Partnername
    actor_role = Column(String(32), nullable=True)     # admin/company/applicant/partner/betrieb
    applicant_id = Column(Integer, nullable=True, index=True)
    document_id = Column(Integer, nullable=True)
    kind = Column(String(32), nullable=False, default="single")  # single | zip
    file_count = Column(Integer, nullable=False, default=1)
    ip = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, index=True)

    __table_args__ = (Index("ix_doc_access_actor_time", "actor", "created_at"),)
