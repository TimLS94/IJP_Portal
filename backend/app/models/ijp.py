from sqlalchemy import Column, Integer, String, DateTime, Text, JSON, Boolean, ForeignKey, LargeBinary
from sqlalchemy.orm import relationship
from app.core.database import Base, utc_now


class IJPBetrieb(Base):
    __tablename__ = "ijp_betriebe"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    contact_person = Column(String(255), nullable=True)
    street = Column(String(255), nullable=True)
    postal_code = Column(String(10), nullable=True)
    city = Column(String(100), nullable=True)
    country = Column(String(100), nullable=True)
    betriebsnummer = Column(String(50), nullable=True)
    bezeichnung = Column(String(255), nullable=True)  # z.B. "das Restaurant", "der Betrieb" – für Vollmacht
    phone = Column(String(50), nullable=True)
    email = Column(String(255), nullable=True)
    website = Column(String(500), nullable=True)
    industry = Column(String(100), nullable=True)
    status = Column(String(50), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    contacts = relationship("CRMContact", back_populates="company", cascade="all, delete-orphan", order_by="CRMContact.is_primary.desc()")
    company_documents = relationship("CompanyDocument", back_populates="company", cascade="all, delete-orphan", order_by="CompanyDocument.created_at.desc()")


class CRMContact(Base):
    __tablename__ = "crm_contacts"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("ijp_betriebe.id", ondelete="CASCADE"), nullable=False, index=True)
    first_name = Column(String(100), nullable=True)
    last_name = Column(String(100), nullable=True)
    salutation = Column(String(20), nullable=True)
    title = Column(String(100), nullable=True)
    department = Column(String(100), nullable=True)
    email = Column(String(255), nullable=True)
    phone = Column(String(50), nullable=True)
    mobile = Column(String(50), nullable=True)
    is_primary = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    company = relationship("IJPBetrieb", back_populates="contacts")


class CompanyDocument(Base):
    __tablename__ = "company_documents"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("ijp_betriebe.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    original_filename = Column(String(255), nullable=False)
    file_content = Column(LargeBinary, nullable=False)
    # "template" = befüllbare Dokumentenservice-Vorlage, "attachment" = statischer Anhang zum Mitsenden
    kind = Column(String(20), nullable=False, default="template", server_default="template")
    created_at = Column(DateTime(timezone=True), default=utc_now)

    company = relationship("IJPBetrieb", back_populates="company_documents")


class IJPTemplate(Base):
    __tablename__ = "ijp_templates"

    id = Column(Integer, primary_key=True, index=True)
    doc_type = Column(String(100), unique=True, nullable=False, index=True)
    label = Column(String(255), nullable=False)
    template_text = Column(Text, nullable=False)
    variables = Column(JSON, nullable=True, default=list)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


# ── CRM Pipeline (Vertrieb / Akquise) ─────────────────────────────────────────

# Pipeline-Stufen (als String gespeichert -> keine Postgres-Enum-Migration nötig)
DEAL_STAGES = ["lead", "contacted", "offer", "negotiation", "won", "lost"]
DEAL_STAGE_LABELS = {
    "lead": "Lead",
    "contacted": "Kontaktiert",
    "offer": "Angebot",
    "negotiation": "Verhandlung",
    "won": "Gewonnen",
    "lost": "Verloren",
}


class CRMDeal(Base):
    """Ein Vertriebsvorgang (Opportunity) zu einem Betrieb."""
    __tablename__ = "crm_deals"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("ijp_betriebe.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    stage = Column(String(30), nullable=False, default="lead", index=True)
    value = Column(Integer, nullable=True)                  # geschätzter Wert in EUR (ganzzahlig)
    person_count = Column(Integer, nullable=True)           # Anzahl Personen/Stellen
    position_type = Column(String(40), nullable=True)       # Stellenart (studentenferienjob/saisonjob/…)
    expected_close_date = Column(DateTime(timezone=True), nullable=True)
    next_action = Column(String(255), nullable=True)        # nächster Schritt (Freitext)
    next_action_date = Column(DateTime(timezone=True), nullable=True)  # Follow-up-Datum
    notes = Column(Text, nullable=True)
    sort_order = Column(Integer, nullable=True, default=0)   # Reihenfolge innerhalb der Stufe
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


# Aktivitäten / Timeline (CRM Phase 2)
ACTIVITY_TYPES = ["note", "call", "email", "meeting", "task"]
ACTIVITY_TYPE_LABELS = {
    "note": "Notiz", "call": "Anruf", "email": "E-Mail",
    "meeting": "Termin", "task": "Aufgabe",
}


class CRMActivity(Base):
    """Eine Aktivität/Aufgabe/Notiz zu einem Betrieb (optional zu einem Deal)."""
    __tablename__ = "crm_activities"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("ijp_betriebe.id", ondelete="CASCADE"), nullable=False, index=True)
    deal_id = Column(Integer, ForeignKey("crm_deals.id", ondelete="SET NULL"), nullable=True, index=True)
    type = Column(String(20), nullable=False, default="note")
    title = Column(String(500), nullable=False)
    due_date = Column(DateTime(timezone=True), nullable=True)   # Fälligkeit (bei Aufgaben)
    done = Column(Boolean, nullable=False, default=False)
    done_at = Column(DateTime(timezone=True), nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)
