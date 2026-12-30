"""
IJP-Aufträge Model

Wenn ein Bewerber IJP beauftragt, einen Job für ihn zu finden,
wird hier ein Auftrag erstellt mit Datenschutz-Zustimmung.
"""
from sqlalchemy import Column, Integer, String, ForeignKey, Text, DateTime, Boolean, Enum
from sqlalchemy.orm import relationship
import enum
from app.core.database import Base, utc_now
from app.models.applicant import PositionType


class JobRequestStatus(str, enum.Enum):
    """Status eines IJP-Auftrags - ähnlicher Workflow wie bei Bewerbungen"""
    
    # 1. Eingang
    PENDING = "pending"                     # Eingereicht, wartet auf Prüfung
    
    # 2. IJP Prüfung
    IJP_REVIEW = "ijp_review"               # IJP prüft Unterlagen
    IJP_APPROVED = "ijp_approved"           # IJP hat freigegeben
    IJP_REJECTED = "ijp_rejected"           # IJP hat abgelehnt (unvollständig etc.)
    
    # 3. Jobsuche
    SEARCHING = "searching"                 # IJP sucht aktiv nach Jobs
    MATCHED = "matched"                     # Passende Stelle gefunden
    
    # 4. An Firma weitergeleitet
    SENT_TO_COMPANY = "sent_to_company"     # An Partnerunternehmen gesendet
    COMPANY_REVIEW = "company_review"       # Firma prüft Kandidat
    
    # 5. Interview-Phase
    INTERVIEW_SCHEDULED = "interview_scheduled"  # Vorstellungsgespräch geplant
    INTERVIEW_DONE = "interview_done"            # Vorstellungsgespräch durchgeführt
    
    # 6. Entscheidung
    ACCEPTED = "accepted"                   # Von Firma angenommen
    REJECTED = "rejected"                   # Von Firma abgelehnt
    
    # 7. Vertrag
    CONTRACT_SENT = "contract_sent"         # Vertrag versendet
    CONTRACT_SIGNED = "contract_signed"     # Vertrag unterschrieben

    # 7b. Arbeitsgenehmigung (Work Permit) - fuer Studenten sichtbar
    WORK_PERMIT_REQUESTED = "work_permit_requested"   # Arbeitsgenehmigung beantragt
    WORK_PERMIT_RECEIVED = "work_permit_received"     # Arbeitsgenehmigung erhalten
    WORK_PERMIT_REJECTED = "work_permit_rejected"     # Arbeitsgenehmigung abgelehnt

    # 8. Abschluss
    PLACED = "placed"                       # Erfolgreich vermittelt
    COMPLETED = "completed"                 # Abgeschlossen

    # 9. Einreise-Logistik (intern - nur für Admins sichtbar, nicht an Bewerber kommuniziert)
    DOCUMENTS_IN_GERMANY = "documents_in_germany"           # Studentenunterlagen in Deutschland
    ZAV_REQUESTED = "zav_requested"                         # ZAV beantragt
    ZAV_INFO_PENDING = "zav_info_pending"                   # ZAV Infos nachreichen
    ZAV_COMPLETED = "zav_completed"                         # ZAV abgeschlossen
    EMBASSY_APPOINTMENT_SET = "embassy_appointment_set"     # Botschaftstermin festgelegt (Legacy, ausgeblendet)
    EMBASSY_APPOINTMENT_REQUESTED = "embassy_appointment_requested"  # Botschaftstermin beantragt
    EMBASSY_APPOINTMENT_RECEIVED = "embassy_appointment_received"    # Botschaftstermin erhalten
    VISA_RECEIVED = "visa_received"                         # Visum erhalten
    TRAVEL_DATES_SET = "travel_dates_set"                   # Reisedaten festgelegt
    ARRIVED = "arrived"                                     # Angereist

    # Sonstiges
    ON_HOLD = "on_hold"                     # Pausiert
    CANCELLED = "cancelled"                 # Abgebrochen
    WITHDRAWN = "withdrawn"                 # Vom Bewerber zurückgezogen


# Status Labels für Frontend
JOB_REQUEST_STATUS_LABELS = {
    JobRequestStatus.PENDING: "Eingereicht",
    JobRequestStatus.IJP_REVIEW: "Wird von IJP geprüft",
    JobRequestStatus.IJP_APPROVED: "Von IJP freigegeben",
    JobRequestStatus.IJP_REJECTED: "Von IJP abgelehnt",
    JobRequestStatus.SEARCHING: "Jobsuche aktiv",
    JobRequestStatus.MATCHED: "Passende Stelle gefunden",
    JobRequestStatus.SENT_TO_COMPANY: "An Unternehmen gesendet",
    JobRequestStatus.COMPANY_REVIEW: "Wird vom Unternehmen geprüft",
    JobRequestStatus.INTERVIEW_SCHEDULED: "Vorstellungsgespräch geplant",
    JobRequestStatus.INTERVIEW_DONE: "Vorstellungsgespräch durchgeführt",
    JobRequestStatus.ACCEPTED: "Von Firma angenommen",
    JobRequestStatus.REJECTED: "Von Firma abgelehnt",
    JobRequestStatus.CONTRACT_SENT: "Vertrag versendet",
    JobRequestStatus.CONTRACT_SIGNED: "Vertrag unterschrieben",
    JobRequestStatus.WORK_PERMIT_REQUESTED: "Arbeitsgenehmigung beantragt",
    JobRequestStatus.WORK_PERMIT_RECEIVED: "Arbeitsgenehmigung erhalten",
    JobRequestStatus.WORK_PERMIT_REJECTED: "Arbeitsgenehmigung abgelehnt",
    JobRequestStatus.PLACED: "Erfolgreich vermittelt",
    JobRequestStatus.COMPLETED: "Abgeschlossen",
    JobRequestStatus.DOCUMENTS_IN_GERMANY: "Studentenunterlagen in Deutschland",
    JobRequestStatus.ZAV_REQUESTED: "ZAV beantragt",
    JobRequestStatus.ZAV_INFO_PENDING: "ZAV Infos nachreichen",
    JobRequestStatus.ZAV_COMPLETED: "ZAV abgeschlossen",
    JobRequestStatus.EMBASSY_APPOINTMENT_SET: "Botschaftstermin festgelegt",
    JobRequestStatus.EMBASSY_APPOINTMENT_REQUESTED: "Botschaftstermin beantragt",
    JobRequestStatus.EMBASSY_APPOINTMENT_RECEIVED: "Botschaftstermin erhalten",
    JobRequestStatus.VISA_RECEIVED: "Visum erhalten",
    JobRequestStatus.TRAVEL_DATES_SET: "Reisedaten festgelegt",
    JobRequestStatus.ARRIVED: "Angereist",
    JobRequestStatus.ON_HOLD: "Pausiert",
    JobRequestStatus.CANCELLED: "Abgebrochen",
    JobRequestStatus.WITHDRAWN: "Zurückgezogen",
}

# Status Farben für Frontend
JOB_REQUEST_STATUS_COLORS = {
    JobRequestStatus.PENDING: "yellow",
    JobRequestStatus.IJP_REVIEW: "blue",
    JobRequestStatus.IJP_APPROVED: "green",
    JobRequestStatus.IJP_REJECTED: "red",
    JobRequestStatus.SEARCHING: "indigo",
    JobRequestStatus.MATCHED: "purple",
    JobRequestStatus.SENT_TO_COMPANY: "purple",
    JobRequestStatus.COMPANY_REVIEW: "blue",
    JobRequestStatus.INTERVIEW_SCHEDULED: "indigo",
    JobRequestStatus.INTERVIEW_DONE: "indigo",
    JobRequestStatus.ACCEPTED: "green",
    JobRequestStatus.REJECTED: "red",
    JobRequestStatus.CONTRACT_SENT: "orange",
    JobRequestStatus.CONTRACT_SIGNED: "green",
    JobRequestStatus.WORK_PERMIT_REQUESTED: "blue",
    JobRequestStatus.WORK_PERMIT_RECEIVED: "green",
    JobRequestStatus.WORK_PERMIT_REJECTED: "red",
    JobRequestStatus.PLACED: "green",
    JobRequestStatus.COMPLETED: "gray",
    JobRequestStatus.DOCUMENTS_IN_GERMANY: "orange",
    JobRequestStatus.ZAV_REQUESTED: "blue",
    JobRequestStatus.ZAV_INFO_PENDING: "orange",
    JobRequestStatus.ZAV_COMPLETED: "indigo",
    JobRequestStatus.EMBASSY_APPOINTMENT_SET: "purple",
    JobRequestStatus.EMBASSY_APPOINTMENT_REQUESTED: "blue",
    JobRequestStatus.EMBASSY_APPOINTMENT_RECEIVED: "indigo",
    JobRequestStatus.VISA_RECEIVED: "green",
    JobRequestStatus.TRAVEL_DATES_SET: "orange",
    JobRequestStatus.ARRIVED: "green",
    JobRequestStatus.ON_HOLD: "orange",
    JobRequestStatus.CANCELLED: "red",
    JobRequestStatus.WITHDRAWN: "gray",
}


# Interne Status: nur für Admins, dem Bewerber als "In Bearbeitung" maskiert.
# Botschaftstermin (beantragt/erhalten), Visum erhalten und Reisedaten festgelegt
# sind BEWUSST NICHT intern: Partner können sie setzen, Student & Admin sehen sie.
INTERNAL_JOB_REQUEST_STATUSES = frozenset({
    JobRequestStatus.DOCUMENTS_IN_GERMANY,
    JobRequestStatus.ZAV_REQUESTED,
    JobRequestStatus.ZAV_INFO_PENDING,
    JobRequestStatus.ZAV_COMPLETED,
    JobRequestStatus.EMBASSY_APPOINTMENT_SET,  # Legacy, ausgeblendet
    JobRequestStatus.ARRIVED,
})

# Status, die ein freigeschalteter Partner selbst setzen darf (Botschaft/Visum/Reise).
PARTNER_SETTABLE_STATUSES = frozenset({
    JobRequestStatus.EMBASSY_APPOINTMENT_REQUESTED,
    JobRequestStatus.EMBASSY_APPOINTMENT_RECEIVED,
    JobRequestStatus.VISA_RECEIVED,
    JobRequestStatus.TRAVEL_DATES_SET,
})


class JobRequest(Base):
    """
    Ein IJP-Auftrag - wenn ein Bewerber IJP beauftragt,
    eine Stelle für ihn zu finden.
    """
    __tablename__ = "job_requests"
    
    id = Column(Integer, primary_key=True, index=True)
    applicant_id = Column(Integer, ForeignKey("applicants.id"), nullable=False)
    
    # Stellenart für diesen Auftrag (z.B. "studentenferienjob", "fachkraft")
    position_type = Column(Enum(PositionType, values_callable=lambda x: [e.value for e in x]), nullable=True)
    
    # Status
    status = Column(Enum(JobRequestStatus, values_callable=lambda x: [e.value for e in x]), default=JobRequestStatus.PENDING)
    # Öffentlicher Status - was der Student sieht (unabhängig vom internen Status, nullable)
    public_status = Column(Enum(JobRequestStatus, values_callable=lambda x: [e.value for e in x]), nullable=True)
    
    # Datenschutz-Zustimmung
    privacy_consent = Column(Boolean, default=False)
    privacy_consent_date = Column(DateTime)
    privacy_consent_text = Column(Text)  # Der Text der Zustimmung
    
    # Optionale Präferenzen
    preferred_location = Column(String(255))  # Bevorzugte Region/Stadt
    preferred_start_date = Column(DateTime)   # Gewünschtes Startdatum
    notes = Column(Text)                      # Zusätzliche Wünsche vom Bewerber
    
    # Vermittlung - Firma
    matched_company_name = Column(String(255))  # Name des Unternehmens
    matched_job_title = Column(String(255))     # Stellentitel
    interview_date = Column(DateTime)            # Interviewtermin
    interview_link = Column(String(500))         # Zoom/Teams/Meet Link für Interview
    contract_date = Column(DateTime)             # Vertragsdatum
    travel_date = Column(DateTime)               # Reisedatum (bei Status "Reisedaten festgelegt")
    
    # Intern zugeteilter Arbeitgeber (aus CRM-Betrieben) – zum Nachverfolgen
    assigned_betrieb_id = Column(Integer, ForeignKey("ijp_betriebe.id", ondelete="SET NULL"), nullable=True)

    # Admin-Flag: Kandidat war bereits beim (zugeteilten) Arbeitgeber tätig.
    # Nur Admins setzen das; im Firmen-Portal für die Firma sichtbar.
    worked_at_employer_before = Column(Boolean, default=False, server_default="false", nullable=False)

    # Admin-Notizen (intern)
    admin_notes = Column(Text)
    assigned_admin_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    # Timestamps
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    # Relationships
    applicant = relationship("Applicant", back_populates="job_requests")
    assigned_admin = relationship("User", foreign_keys=[assigned_admin_id])
    assigned_betrieb = relationship("IJPBetrieb", foreign_keys=[assigned_betrieb_id])
