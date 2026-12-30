from pydantic_settings import BaseSettings
from pydantic import field_validator
from typing import Optional, List, Union
import os
import logging

logger = logging.getLogger(__name__)

# Default Secret Key - NUR für lokale Entwicklung!
_DEFAULT_SECRET_KEY = "CHANGE-THIS-IN-PRODUCTION-USE-ENV-VAR"


class Settings(BaseSettings):
    # App Configuration
    APP_NAME: str = "IJP Portal API"
    DEBUG: bool = False  # WICHTIG: In Produktion immer False!

    # Zwei-Faktor-Anmeldung für Admins (Notschalter: ADMIN_MFA_REQUIRED=false in Render)
    ADMIN_MFA_REQUIRED: bool = True
    ADMIN_SESSION_HOURS: int = 12
    # Alarm bei Massen-Downloads von Bewerber-Dokumenten (pro Zugang und Stunde)
    DOC_DOWNLOAD_ALERT_PER_HOUR: int = 30
    API_V1_PREFIX: str = "/api/v1"
    
    # Database (SQLite für Entwicklung, PostgreSQL/MySQL für Produktion)
    DATABASE_URL: str = "sqlite:///./ijp_portal.db"
    
    # JWT - WICHTIG: SECRET_KEY muss in Produktion über Environment Variable gesetzt werden!
    SECRET_KEY: str = _DEFAULT_SECRET_KEY
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 30  # 30 Tage – Nutzer bleiben eingeloggt

    # Password Policy
    MIN_PASSWORD_LENGTH: int = 10  # NIST empfiehlt mindestens 10 (besser 12)
    REQUIRE_PASSWORD_NUMBER: bool = True
    REQUIRE_PASSWORD_SPECIAL: bool = False  # Optional: Sonderzeichen
    
    # File Upload
    UPLOAD_DIR: str = "uploads"
    MAX_FILE_SIZE: int = 10 * 1024 * 1024  # 10 MB
    ALLOWED_EXTENSIONS: str = "pdf"  # Kommasepariert für mehrere: "pdf,doc,docx"
    
    # Cloudflare R2 Storage (optional - Fallback auf lokales Filesystem)
    R2_ACCOUNT_ID: str = ""
    R2_ACCESS_KEY_ID: str = ""
    R2_SECRET_ACCESS_KEY: str = ""
    R2_BUCKET_NAME: str = "jobon-documents"
    
    # CORS - Kann als kommaseparierter String oder JSON-Array angegeben werden
    # Beispiel: "https://example.com,https://app.example.com" oder '["https://example.com"]'
    # Neue Domain jobonportal.de; alte jobon.work bleibt übergangsweise erlaubt (Migration)
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000,https://www.jobonportal.de,https://jobonportal.de,https://www.jobon.work,https://jobon.work"
    
    # Frontend URL (für E-Mail Links)
    FRONTEND_URL: str = "http://localhost:5173"

    # Backend Basis-URL (für absolute Datei-/Bild-URLs aus lokalem Storage)
    BACKEND_URL: str = "https://ijp-portal.onrender.com"
    
    # Email Settings (SendGrid)
    SMTP_HOST: str = "smtp.sendgrid.net"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""  # Muss "apikey" sein für SendGrid
    SMTP_PASSWORD: str = ""  # SendGrid API Key
    FROM_EMAIL: str = "noreply@jobonportal.de"  # neue Domain; auf Render per FROM_EMAIL überschreibbar
    FROM_NAME: str = "JobOn"

    # E-Mail-Sperrliste (Suppression): kommaseparierte Adressen, die NIE E-Mails
    # bekommen (z.B. nach Abmahnung/Opt-out). Zusätzlich zur DB-Sperrliste.
    EMAIL_SUPPRESSION_LIST: str = ""

    # Optionaler separater SMTP-Versand NUR für Kaltakquise/Vertrieb (z.B. Gmail).
    # Wenn OUTREACH_SMTP_USER + OUTREACH_SMTP_PASSWORD gesetzt sind, laufen Cold-
    # Outreach-Mails über dieses Konto (SMTP) statt über SendGrid. Transaktionsmails
    # bleiben unverändert auf SendGrid. Erst aktiv, sobald die Zugangsdaten gesetzt sind.
    OUTREACH_SMTP_HOST: str = "smtp.gmail.com"
    OUTREACH_SMTP_PORT: int = 587
    OUTREACH_SMTP_USER: str = ""      # z.B. anakova.uz@gmail.com
    OUTREACH_SMTP_PASSWORD: str = ""  # Google App-Passwort (16-stellig, NICHT das normale Passwort)
    OUTREACH_FROM_EMAIL: str = ""     # Standard: = OUTREACH_SMTP_USER
    OUTREACH_FROM_NAME: str = "IJP International Job Placement"

    # Google OAuth (nur für Bewerber)
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""

    # Bundesagentur für Arbeit – offizielle Jobsuche-API (https://jobsuche.api.bund.dev/)
    BA_CLIENT_ID: str = ""
    BA_CLIENT_SECRET: str = ""

    # KI-Aufbereitung gescrapter Jobanzeigen
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_ADMIN_KEY: str = ""
    # Firmen-KI-Assistent (Premium): Not-Aus + Wochenkontingent pro Firma
    COMPANY_AI_ENABLED: bool = False  # erst nach Datenschutz/AVV-Anpassung für alle Premium-Firmen einschalten
    COMPANY_AI_PILOT_COMPANY_IDS: str = ""  # z. B. "12,34" – diese Firmen dürfen schon vorher testen
    COMPANY_AI_WEEKLY_BUDGET_EUR: float = 1.0
    USD_PER_EUR: float = 1.15  # grober Umrechnungskurs für das Kontingent  # sk-ant-admin... nur für Kostenabfrage (Guthaben-Anzeige)
    GOOGLE_AI_API_KEY: str = ""  # Kostenlos: https://aistudio.google.com/app/apikey

    # Stripe (Premium-Abo)
    STRIPE_SECRET_KEY: str = ""          # sk_live_... / sk_test_...
    STRIPE_PUBLISHABLE_KEY: str = ""     # pk_live_... / pk_test_... (für Frontend)
    STRIPE_WEBHOOK_SECRET: str = ""      # whsec_... (Signaturprüfung der Webhooks)
    STRIPE_PRICE_ID: str = ""            # price_... (29€/Monat). Leer = wird automatisch angelegt.
    STRIPE_TAX_RATE_ID: str = ""         # txr_... (19% USt). Leer = wird automatisch angelegt.
    PREMIUM_PRICE_CENTS: int = 2900      # 29,00 € (Endpreis, inkl. USt)
    PREMIUM_TRIAL_DAYS: int = 7          # Kostenlose Testphase in Tagen (0 = keine)

    # Einmalzahlungen für Nicht-Premium-Firmen (einmaliger Kauf je Stelle)
    BOOST_PRICE_CENTS: int = 499         # 4,99 € – Stelle einmalig boostern
    FEATURE_PRICE_CENTS: int = 799       # 7,99 € – Stelle einmalig hervorheben (14 Tage)
    
    @property
    def cors_origins_list(self) -> List[str]:
        """Gibt CORS_ORIGINS als Liste zurück"""
        if not self.CORS_ORIGINS:
            return ["http://localhost:5173"]
        # Kommaseparierte Werte in Liste umwandeln
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
    
    @property
    def allowed_extensions_list(self) -> List[str]:
        """Gibt ALLOWED_EXTENSIONS als Liste zurück"""
        if not self.ALLOWED_EXTENSIONS:
            return ["pdf"]
        return [ext.strip().lower() for ext in self.ALLOWED_EXTENSIONS.split(",") if ext.strip()]
    
    class Config:
        env_file = ".env"
        case_sensitive = True
    
    def validate_security(self) -> None:
        """Validiert kritische Sicherheitseinstellungen beim Startup"""
        warnings = []
        errors = []
        
        # SECRET_KEY Prüfung
        if self.SECRET_KEY == _DEFAULT_SECRET_KEY:
            if self.DEBUG:
                warnings.append("⚠️  SECRET_KEY ist auf Default gesetzt - OK für Entwicklung")
            else:
                errors.append("🔴 KRITISCH: SECRET_KEY muss in Produktion geändert werden! Setze SECRET_KEY Environment Variable.")
        
        # DEBUG in Produktion
        if self.DEBUG and "render.com" in self.DATABASE_URL:
            warnings.append("⚠️  DEBUG ist aktiviert aber DATABASE_URL deutet auf Produktion hin")
        
        # Logging
        for warning in warnings:
            logger.warning(warning)
        
        for error in errors:
            logger.error(error)
            # In Produktion mit Default-Key nicht starten
            if not self.DEBUG and self.SECRET_KEY == _DEFAULT_SECRET_KEY:
                raise ValueError("Anwendung kann nicht mit Default SECRET_KEY in Produktion gestartet werden!")


settings = Settings()

# Sicherheitsvalidierung beim Import
settings.validate_security()
