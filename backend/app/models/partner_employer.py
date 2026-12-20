"""Wunsch-Arbeitgeber im Partner-Portal.

- PartnerEmployerOption: welche CRM-Betriebe ein Partner im Dropdown sieht (vom Admin gepflegt).
- ApplicantEmployerWish: der vom Partner vorgeschlagene Arbeitgeber je Student.
  Reiner Vorschlag – die echte Zuordnung (JobRequest.assigned_betrieb_id) trifft IJP.
"""
from sqlalchemy import Column, Integer, DateTime, ForeignKey, UniqueConstraint
from app.core.database import Base, utc_now


class PartnerEmployerOption(Base):
    __tablename__ = "partner_employer_options"
    __table_args__ = (UniqueConstraint("partner_link_id", "betrieb_id", name="uq_partner_employer_option"),)

    id = Column(Integer, primary_key=True, index=True)
    partner_link_id = Column(Integer, ForeignKey("partner_links.id", ondelete="CASCADE"), nullable=False, index=True)
    betrieb_id = Column(Integer, ForeignKey("ijp_betriebe.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)


class ApplicantEmployerWish(Base):
    __tablename__ = "applicant_employer_wishes"

    id = Column(Integer, primary_key=True, index=True)
    applicant_id = Column(Integer, ForeignKey("applicants.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    betrieb_id = Column(Integer, ForeignKey("ijp_betriebe.id", ondelete="CASCADE"), nullable=False, index=True)
    partner_link_id = Column(Integer, ForeignKey("partner_links.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)
