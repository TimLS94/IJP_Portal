from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
import os
import logging
import asyncio
from datetime import datetime, timedelta, date

# Logging konfigurieren
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

logger.info("=== APP STARTUP: Importing modules ===")

from app.core.config import settings
logger.info("Config loaded")

from app.core.database import engine, Base, SessionLocal
logger.info("Database module loaded")

from app.api import auth, applicants, companies, jobs, applications, documents, generator, admin, blog, account, job_requests, contact, company_members, anabin, interviews, company_requests, sales, facebook, google_auth, files, notifications, ba_scraper, ijp, partner, billing, contracts, telegram, betrieb_portal, insurance, document_fill, ai_assistant, company_ai_assistant, client_errors, admin_mfa, admin_security
logger.info("API routers loaded")

# Import Models für create_all
from app.models import user, applicant, company, company_member, job_posting, application, document, blog as blog_model, password_reset, job_request, interview, company_request, facebook_post, ijp as ijp_model, contract as contract_model, job_promotion, telegram_subscriber, betrieb_access, email_suppression, insurance as insurance_model, site_metric as site_metric_model, ai_assistant as ai_assistant_model, partner_employer as partner_employer_model, security as security_model  # noqa: F401 (needed for create_all)
logger.info("Models loaded")

from app.core.seed_data import seed_database
logger.info("Seed data module loaded")

# Datenbank-Tabellen erstellen
logger.info("Creating database tables...")
Base.metadata.create_all(bind=engine)
logger.info("Database tables created")

# SEO: Slug-Spalte hinzufügen falls nicht vorhanden
def ensure_slug_column():
    """Fügt die slug Spalte zur job_postings Tabelle hinzu falls nicht vorhanden"""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        # Prüfen ob Spalte existiert
        result = db.execute(text("""
            SELECT column_name 
            FROM information_schema.columns 
            WHERE table_name = 'job_postings' AND column_name = 'slug'
        """))
        if not result.fetchone():
            logger.info("Adding 'slug' column to job_postings table...")
            db.execute(text("ALTER TABLE job_postings ADD COLUMN slug VARCHAR(255)"))
            db.execute(text("CREATE INDEX IF NOT EXISTS ix_job_postings_slug ON job_postings (slug)"))
            db.commit()
            logger.info("'slug' column added successfully")
        else:
            logger.info("'slug' column already exists")
    except Exception as e:
        logger.error(f"Error adding slug column: {e}")
        db.rollback()
    finally:
        db.close()

ensure_slug_column()

# Google OAuth: google_id Spalte hinzufügen falls nicht vorhanden
def ensure_google_id_column():
    """Fügt die google_id Spalte zur users Tabelle hinzu falls nicht vorhanden"""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        # Prüfen ob Spalte existiert
        result = db.execute(text("""
            SELECT column_name 
            FROM information_schema.columns 
            WHERE table_name = 'users' AND column_name = 'google_id'
        """))
        if not result.fetchone():
            logger.info("Adding 'google_id' column to users table...")
            db.execute(text("ALTER TABLE users ADD COLUMN google_id VARCHAR(255)"))
            db.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_google_id ON users (google_id)"))
            # password_hash nullable machen für OAuth-User
            db.execute(text("ALTER TABLE users ALTER COLUMN password_hash DROP NOT NULL"))
            db.commit()
            logger.info("'google_id' column added successfully")
        else:
            logger.info("'google_id' column already exists")
    except Exception as e:
        logger.error(f"Error adding google_id column: {e}")
        db.rollback()
    finally:
        db.close()

ensure_google_id_column()


def ensure_new_application_columns():
    """Fügt neue Spalten zur applications Tabelle hinzu falls nicht vorhanden"""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        # is_filtered: Score-Filter Flag (Boolean, default False)
        try:
            db.execute(text("ALTER TABLE applications ADD COLUMN is_filtered BOOLEAN DEFAULT FALSE"))
            db.commit()
            logger.info("'is_filtered' column added to applications table")
        except Exception:
            db.rollback()  # Spalte existiert bereits oder anderer Fehler - OK

    except Exception as e:
        logger.error(f"Error in ensure_new_application_columns: {e}")
        db.rollback()
    finally:
        db.close()


ensure_new_application_columns()


def ensure_applicant_study_columns():
    """Fügt neue Studien-Spalten zur applicants Tabelle hinzu, falls nicht vorhanden.
    Abwärtskompatibel: bestehende Datensätze bleiben NULL (im Formular aber künftig Pflicht)."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        # studying_since: Studienbeginn ("seit wann studieren Sie")
        try:
            db.execute(text("ALTER TABLE applicants ADD COLUMN studying_since DATE"))
            db.commit()
            logger.info("'studying_since' column added to applicants table")
        except Exception:
            db.rollback()  # Spalte existiert bereits oder anderer Fehler - OK
    except Exception as e:
        logger.error(f"Error in ensure_applicant_study_columns: {e}")
        db.rollback()
    finally:
        db.close()


ensure_applicant_study_columns()


def ensure_insurance_signup_columns():
    """insurance_signups: Double-Opt-In-Spalten + user_id nullable (fuer anonyme
    E-Mail-Anmeldungen ohne Konto)."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        for stmt in (
            "ALTER TABLE insurance_signups ADD COLUMN email_verified BOOLEAN NOT NULL DEFAULT TRUE",
            "ALTER TABLE insurance_signups ADD COLUMN verify_token VARCHAR(64)",
            "ALTER TABLE insurance_signups ADD COLUMN verify_token_expires TIMESTAMP",
            "ALTER TABLE insurance_signups ALTER COLUMN user_id DROP NOT NULL",
        ):
            try:
                db.execute(text(stmt))
                db.commit()
            except Exception:
                db.rollback()  # Spalte existiert bereits / SQLite - OK
    except Exception as e:
        logger.error(f"Error in ensure_insurance_signup_columns: {e}")
        db.rollback()
    finally:
        db.close()


ensure_insurance_signup_columns()


def ensure_external_job_columns():
    """Fügt Spalten für externe Jobs (BA-Scraper) hinzu, falls noch nicht vorhanden."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        db_url = str(engine.url)
        is_sqlite = db_url.startswith("sqlite")

        new_columns = [
            ("job_postings", "is_external", "BOOLEAN DEFAULT FALSE"),
            ("job_postings", "external_source", "VARCHAR(50)"),
            ("job_postings", "external_url", "VARCHAR(500)"),
            ("job_postings", "external_id", "VARCHAR(100)"),
            ("job_postings", "external_employer_name", "VARCHAR(255)"),
            ("job_postings", "enrichment_source", "VARCHAR(50)"),
            ("job_postings", "country", "VARCHAR(2) DEFAULT 'DE'"),
            ("job_postings", "expiry_reminder_sent_at", "DATE"),
            ("job_postings", "email_click_count", "INTEGER DEFAULT 0"),
            ("job_postings", "phone_click_count", "INTEGER DEFAULT 0"),
            ("job_postings", "work_authorization_requirement", "VARCHAR(20) DEFAULT 'not_relevant'"),
            ("job_postings", "german_importance", "VARCHAR(12) DEFAULT 'required'"),
            ("job_postings", "english_importance", "VARCHAR(12) DEFAULT 'required'"),
            ("applicants", "work_authorized", "BOOLEAN"),
            ("applicants", "work_support_needed", "JSON"),
            ("applicants", "needs_employer_support", "BOOLEAN"),
            ("applications", "work_authorized", "BOOLEAN"),
            ("applications", "needs_employer_support", "BOOLEAN"),
            ("companies", "is_scraped", "BOOLEAN DEFAULT FALSE"),
            ("companies", "weekly_report_enabled", "BOOLEAN DEFAULT TRUE"),
            ("companies", "expiry_reminder_enabled", "BOOLEAN DEFAULT TRUE"),
            ("users", "preferred_language", "VARCHAR(5)"),
            ("email_logs", "sender_email", "VARCHAR(255)"),
            ("partner_links", "can_add_students", "BOOLEAN DEFAULT TRUE"),
            ("partner_links", "can_edit_students", "BOOLEAN DEFAULT FALSE"),
            ("partner_links", "send_onboarding_email", "BOOLEAN DEFAULT TRUE"),
            ("partner_links", "password_hash", "VARCHAR(255)"),
            ("partner_links", "password_plain", "VARCHAR(255)"),
            ("partner_links", "can_add_interview_candidates", "BOOLEAN DEFAULT FALSE"),
            ("partner_links", "notification_emails", "TEXT"),
            ("partner_links", "documents_to_partner", "BOOLEAN DEFAULT FALSE"),
            ("partner_links", "can_import_students", "BOOLEAN DEFAULT FALSE"),
            ("partner_links", "import_template", "VARCHAR(50)"),
            ("partner_links", "can_import_documents", "BOOLEAN DEFAULT FALSE"),
            ("applicants", "documents_recipient", "VARCHAR(16)"),
            ("applicants", "partner_ref", "VARCHAR(50)"),
            ("applicants", "has_drivers_license", "BOOLEAN"),
            ("applicants", "drivers_license_classes", "VARCHAR(100)"),
            ("job_requests", "worked_at_employer_before", "BOOLEAN DEFAULT FALSE"),
            ("documents", "shared_with_partner", "BOOLEAN DEFAULT FALSE"),
            ("documents", "uploaded_by_betrieb", "BOOLEAN DEFAULT FALSE"),
            ("betrieb_access_links", "notify_email", "VARCHAR(255)"),
            ("betrieb_access_links", "can_upload_documents", "BOOLEAN DEFAULT FALSE"),
            ("betrieb_access_links", "last_status_email_at", "TIMESTAMP"),
        ]
        allowed_tables = {t for t, _, _ in new_columns}
        allowed_cols = {c for _, c, _ in new_columns}

        for table, col, col_def in new_columns:
            assert table in allowed_tables and col in allowed_cols
            try:
                if is_sqlite:
                    result = db.execute(text(f"PRAGMA table_info({table})"))
                    existing = {row[1] for row in result.fetchall()}
                    if col not in existing:
                        db.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}"))
                        db.commit()
                        logger.info(f"Spalte '{col}' zu '{table}' hinzugefügt")
                else:
                    # PostgreSQL: parametrisierte SELECT-Query
                    result = db.execute(text("""
                        SELECT column_name FROM information_schema.columns
                        WHERE table_name = :table AND column_name = :col
                    """), {"table": table, "col": col})
                    if not result.fetchone():
                        db.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}"))
                        db.commit()
                        logger.info(f"Spalte '{col}' zu '{table}' hinzugefügt (PostgreSQL)")
            except Exception as e:
                db.rollback()
                logger.debug(f"Spalte '{col}' existiert bereits oder Fehler: {e}")

        # Index für externe Job-Deduplizierung (funktioniert für beide DBs)
        try:
            db.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_job_postings_external_id ON job_postings (external_id)"
            ))
            db.commit()
        except Exception:
            db.rollback()

    except Exception as exc:
        logger.error(f"Fehler in ensure_external_job_columns: {exc}")
        db.rollback()
    finally:
        db.close()


ensure_external_job_columns()


def ensure_applicant_invite_columns():
    """Fügt Spalten für Bewerber-Einladungs-Tracking hinzu, falls noch nicht vorhanden."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        db_url = str(engine.url)
        is_sqlite = db_url.startswith("sqlite")

        new_columns = [
            ("applicants", "invite_source", "VARCHAR(255)"),
            ("applicants", "invite_source_country", "VARCHAR(100)"),
            ("applicants", "invite_token_id", "INTEGER"),
            ("applicants", "portal", "VARCHAR(20) DEFAULT 'jobon'"),
            ("applicants", "partner_edit_override", "BOOLEAN DEFAULT FALSE"),
            ("applicant_invite_tokens", "portal_type", "VARCHAR(20) DEFAULT 'jobon'"),
            ("insurance_signups", "document_provided", "BOOLEAN DEFAULT FALSE"),
            ("insurance_signups", "document_id", "INTEGER"),
            ("companies", "ijp_managed_posting", "BOOLEAN DEFAULT FALSE"),
            ("companies", "ijp_managed_consent_at", "TIMESTAMP"),
        ]
        allowed_tables = {t for t, _, _ in new_columns}
        allowed_cols = {c for _, c, _ in new_columns}

        for table, col, col_def in new_columns:
            assert table in allowed_tables and col in allowed_cols
            try:
                if is_sqlite:
                    result = db.execute(text(f"PRAGMA table_info({table})"))
                    existing = {row[1] for row in result.fetchall()}
                    if col not in existing:
                        db.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}"))
                        db.commit()
                        logger.info(f"Spalte '{col}' zu '{table}' hinzugefügt")
                else:
                    # PostgreSQL: parametrisierte SELECT-Query
                    result = db.execute(text("""
                        SELECT column_name FROM information_schema.columns
                        WHERE table_name = :table AND column_name = :col
                    """), {"table": table, "col": col})
                    if not result.fetchone():
                        db.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}"))
                        db.commit()
                        logger.info(f"Spalte '{col}' zu '{table}' hinzugefügt (PostgreSQL)")
            except Exception as e:
                db.rollback()
                logger.debug(f"Spalte '{col}' existiert bereits oder Fehler: {e}")

    except Exception as exc:
        logger.error(f"Fehler in ensure_applicant_invite_columns: {exc}")
        db.rollback()
    finally:
        db.close()


ensure_applicant_invite_columns()


def ensure_published_at_column():
    """Fügt published_at Spalte zu job_postings hinzu und befüllt sie für aktive Stellen"""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        result = db.execute(text("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'job_postings' AND column_name = 'published_at'
        """))
        if not result.fetchone():
            logger.info("Adding 'published_at' column to job_postings table...")
            db.execute(text("ALTER TABLE job_postings ADD COLUMN published_at TIMESTAMP WITH TIME ZONE"))
            db.execute(text("""
                UPDATE job_postings
                SET published_at = created_at
                WHERE is_active = TRUE AND published_at IS NULL
            """))
            db.commit()
            logger.info("'published_at' column added and backfilled successfully")
        else:
            logger.info("'published_at' column already exists")
    except Exception as e:
        logger.error(f"Error adding published_at column: {e}")
        db.rollback()
    finally:
        db.close()

ensure_published_at_column()


def ensure_telegram_posted_at_column():
    """Fügt telegram_posted_at zu job_postings hinzu. Beim ERSTEN Anlegen werden ALLE
    bestehenden Stellen als 'bereits gepostet' markiert -> kein Telegram-Backlog-Spam;
    danach werden nur neu veröffentlichte Stellen (mit Verzögerung) gepostet."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        result = db.execute(text("""
            SELECT column_name FROM information_schema.columns
            WHERE table_name = 'job_postings' AND column_name = 'telegram_posted_at'
        """))
        if not result.fetchone():
            logger.info("Adding 'telegram_posted_at' column to job_postings...")
            db.execute(text("ALTER TABLE job_postings ADD COLUMN telegram_posted_at TIMESTAMP WITH TIME ZONE"))
            # Bestand als erledigt markieren, damit der Deferred-Poster nichts nachträglich spammt
            db.execute(text("UPDATE job_postings SET telegram_posted_at = NOW() WHERE telegram_posted_at IS NULL"))
            db.commit()
            logger.info("'telegram_posted_at' added and existing jobs backfilled")
    except Exception as e:
        logger.error(f"Error adding telegram_posted_at column: {e}")
        db.rollback()
    finally:
        db.close()

ensure_telegram_posted_at_column()


def ensure_external_click_count_column():
    """Fügt external_click_count Spalte zu job_postings hinzu"""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        result = db.execute(text("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'job_postings' AND column_name = 'external_click_count'
        """))
        if not result.fetchone():
            logger.info("Adding 'external_click_count' column to job_postings table...")
            db.execute(text("ALTER TABLE job_postings ADD COLUMN external_click_count INTEGER DEFAULT 0"))
            db.commit()
            logger.info("'external_click_count' column added successfully")
        else:
            logger.info("'external_click_count' column already exists")
    except Exception as e:
        logger.error(f"Error adding external_click_count column: {e}")
        db.rollback()
    finally:
        db.close()

ensure_external_click_count_column()


def ensure_notification_key_columns():
    """Fügt notification_key und notification_params Spalten zur notifications Tabelle hinzu"""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        result = db.execute(text("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'notifications' AND column_name = 'notification_key'
        """))
        if not result.fetchone():
            logger.info("Adding 'notification_key' and 'notification_params' columns to notifications table...")
            db.execute(text("ALTER TABLE notifications ADD COLUMN notification_key VARCHAR(100)"))
            db.execute(text("ALTER TABLE notifications ADD COLUMN notification_params TEXT"))
            db.commit()
            logger.info("notification_key columns added successfully")
        else:
            logger.info("'notification_key' column already exists")
    except Exception as e:
        logger.error(f"Error adding notification_key columns: {e}")
        db.rollback()
    finally:
        db.close()

ensure_notification_key_columns()


def fix_active_draft_jobs():
    """Setzt is_draft=False für Jobs die aktiviert wurden aber noch als Draft markiert sind."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        result = db.execute(text(
            "UPDATE job_postings SET is_draft = FALSE, "
            "published_at = COALESCE(published_at, updated_at, created_at) "
            "WHERE is_active = TRUE AND is_draft = TRUE AND is_archived = FALSE"
        ))
        if result.rowcount > 0:
            db.commit()
            import logging
            logging.getLogger(__name__).info(f"fix_active_draft_jobs: {result.rowcount} Jobs korrigiert")
    except Exception:
        db.rollback()
    finally:
        db.close()

fix_active_draft_jobs()


def ensure_blog_language_column():
    """Fügt language-Spalte zu blog_posts hinzu falls noch nicht vorhanden."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        db.execute(text(
            "ALTER TABLE blog_posts ADD COLUMN IF NOT EXISTS language VARCHAR(5) NOT NULL DEFAULT 'de'"
        ))
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()

ensure_blog_language_column()


def seed_ijp_templates_on_startup():
    """Schreibt fehlende IJP-Vorlagen in die DB (nur beim allerersten Start)."""
    db = SessionLocal()
    try:
        from app.api.ijp import seed_ijp_templates
        seed_ijp_templates(db)
    except Exception as e:
        logger.error(f"Fehler beim Seeden der IJP-Vorlagen: {e}")
    finally:
        db.close()


seed_ijp_templates_on_startup()


def ensure_crm_columns():
    """Fügt CRM-Spalten zu ijp_betriebe hinzu und erstellt crm_contacts Tabelle."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        new_cols = [
            ("ijp_betriebe", "website", "VARCHAR(500)"),
            ("ijp_betriebe", "industry", "VARCHAR(100)"),
            ("ijp_betriebe", "status", "VARCHAR(50)"),
            ("ijp_betriebe", "country", "VARCHAR(100)"),
            ("ijp_betriebe", "notes", "TEXT"),
            ("ijp_betriebe", "bezeichnung", "VARCHAR(255)"),
            ("company_documents", "kind", "VARCHAR(20) DEFAULT 'template'"),
        ]
        allowed_tables = {t for t, _, _ in new_cols}
        allowed_cols = {c for _, c, _ in new_cols}
        for table, col, col_def in new_cols:
            assert table in allowed_tables and col in allowed_cols
            try:
                result = db.execute(text("""
                    SELECT column_name FROM information_schema.columns
                    WHERE table_name = :table AND column_name = :col
                """), {"table": table, "col": col})
                if not result.fetchone():
                    db.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}"))
                    db.commit()
                    logger.info(f"CRM: Spalte '{col}' zu '{table}' hinzugefügt")
            except Exception as e:
                db.rollback()
                logger.debug(f"CRM: Spalte '{col}' — {e}")

        # Nullable constraints für bestehende Pflichtfelder
        for col in ("contact_person", "street", "postal_code", "city"):
            try:
                db.execute(text(f"ALTER TABLE ijp_betriebe ALTER COLUMN {col} DROP NOT NULL"))
                db.commit()
            except Exception:
                db.rollback()

        # crm_contacts Tabelle
        db.execute(text("""
            CREATE TABLE IF NOT EXISTS crm_contacts (
                id SERIAL PRIMARY KEY,
                company_id INTEGER NOT NULL REFERENCES ijp_betriebe(id) ON DELETE CASCADE,
                first_name VARCHAR(100),
                last_name VARCHAR(100),
                salutation VARCHAR(20),
                title VARCHAR(100),
                department VARCHAR(100),
                email VARCHAR(255),
                phone VARCHAR(50),
                mobile VARCHAR(50),
                is_primary BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
            )
        """))
        db.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_crm_contacts_company_id ON crm_contacts (company_id)"
        ))
        db.commit()
        logger.info("CRM: crm_contacts Tabelle bereit")
    except Exception as e:
        logger.error(f"Fehler in ensure_crm_columns: {e}")
        db.rollback()
    finally:
        db.close()


ensure_crm_columns()


def ensure_job_request_public_status_column():
    """Fügt public_status Spalte zu job_requests hinzu."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        result = db.execute(text("""
            SELECT column_name FROM information_schema.columns
            WHERE table_name = 'job_requests' AND column_name = 'public_status'
        """))
        if not result.fetchone():
            db.execute(text("ALTER TABLE job_requests ADD COLUMN public_status VARCHAR(100) DEFAULT NULL"))
            db.commit()
            logger.info("job_requests: Spalte 'public_status' hinzugefügt")
    except Exception as e:
        db.rollback()
        logger.debug(f"job_requests public_status: {e}")
    finally:
        db.close()


ensure_job_request_public_status_column()


def ensure_job_request_travel_date_column():
    """Fügt travel_date Spalte zu job_requests hinzu (Reisedatum)."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        result = db.execute(text("""
            SELECT column_name FROM information_schema.columns
            WHERE table_name = 'job_requests' AND column_name = 'travel_date'
        """))
        if not result.fetchone():
            db.execute(text("ALTER TABLE job_requests ADD COLUMN travel_date TIMESTAMP DEFAULT NULL"))
            db.commit()
            logger.info("job_requests: Spalte 'travel_date' hinzugefügt")
    except Exception as e:
        db.rollback()
        logger.debug(f"job_requests travel_date: {e}")
    finally:
        db.close()


ensure_job_request_travel_date_column()


def ensure_crm_deal_columns():
    """Ergänzt neue Spalten in crm_deals (person_count, position_type)."""
    from sqlalchemy import text
    db = SessionLocal()
    cols = [
        ("person_count", "INTEGER"),
        ("position_type", "VARCHAR(40)"),
    ]
    try:
        for name, ddl in cols:
            try:
                res = db.execute(text("""
                    SELECT column_name FROM information_schema.columns
                    WHERE table_name = 'crm_deals' AND column_name = :c
                """), {"c": name})
                if not res.fetchone():
                    db.execute(text(f"ALTER TABLE crm_deals ADD COLUMN {name} {ddl} DEFAULT NULL"))
                    db.commit()
                    logger.info(f"crm_deals: Spalte '{name}' hinzugefügt")
            except Exception as e:
                db.rollback()
                logger.debug(f"crm_deals {name}: {e}")
    finally:
        db.close()


ensure_crm_deal_columns()


def ensure_job_request_status_enum_values():
    """Ergänzt fehlende Werte im Postgres-Enum 'jobrequeststatus'.

    Die internen Status (zav_requested, visa_received …) wurden später im Code
    ergänzt, der DB-Enum-Typ kannte sie aber noch nicht -> Speichern schlug fehl.
    ALTER TYPE ... ADD VALUE IF NOT EXISTS ist idempotent (Postgres 12+).
    Auf SQLite/lokal gibt es keinen Enum-Typ -> Fehler wird ignoriert.
    """
    from sqlalchemy import text
    from app.models.job_request import JobRequestStatus
    db = SessionLocal()
    try:
        for st in JobRequestStatus:
            try:
                db.execute(text(f"ALTER TYPE jobrequeststatus ADD VALUE IF NOT EXISTS '{st.value}'"))
                db.commit()
            except Exception:
                db.rollback()
    finally:
        db.close()


ensure_job_request_status_enum_values()


def ensure_documenttype_enum_values():
    """Ergänzt fehlende Werte im Postgres-Enum 'documenttype'.

    Neue Dokumenttypen (z.B. 'enrollment_trans', 'ba_declaration', 'cover_letter')
    wurden im Python-Enum DocumentType ergänzt, der DB-Enum-Typ kannte sie aber
    nicht -> Upload/Abfrage schlug mit 'invalid input value for enum documenttype'
    fehl. ALTER TYPE ... ADD VALUE IF NOT EXISTS ist idempotent (Postgres 12+).
    Auf SQLite/lokal gibt es keinen Enum-Typ -> Fehler wird ignoriert.
    """
    from sqlalchemy import text
    from app.models.document import DocumentType
    db = SessionLocal()
    try:
        for dt in DocumentType:
            try:
                db.execute(text(f"ALTER TYPE documenttype ADD VALUE IF NOT EXISTS '{dt.value}'"))
                db.commit()
            except Exception:
                db.rollback()
    finally:
        db.close()


ensure_documenttype_enum_values()


def backfill_privacy_consent():
    """Einmaliges, idempotentes Nachtragen: Bewerber, die im IJP-Auftrag der
    Datenschutz-Einwilligung zugestimmt haben (privacy_consent=True), deren
    applicant.privacy_accepted aber noch nicht True ist, rueckwirkend setzen.
    Laeuft bei jedem Start, findet aber nach dem ersten Mal nichts mehr."""
    from sqlalchemy import or_
    from app.models.applicant import Applicant
    from app.models.job_request import JobRequest
    db = SessionLocal()
    try:
        consent_exists = db.query(JobRequest).filter(
            JobRequest.applicant_id == Applicant.id,
            JobRequest.privacy_consent == True,  # noqa: E712
        ).exists()
        applicants = (
            db.query(Applicant)
            .filter(consent_exists)
            .filter(or_(Applicant.privacy_accepted == False, Applicant.privacy_accepted.is_(None)))  # noqa: E712
            .all()
        )
        count = 0
        for a in applicants:
            jr = (
                db.query(JobRequest)
                .filter(JobRequest.applicant_id == a.id, JobRequest.privacy_consent == True)  # noqa: E712
                .order_by(JobRequest.privacy_consent_date.asc())
                .first()
            )
            a.privacy_accepted = True
            cd = jr.privacy_consent_date if jr else None
            if cd is not None:
                a.privacy_accepted_at = cd.date() if hasattr(cd, "date") else cd
            count += 1
        if count:
            db.commit()
            logger.info(f"Backfill privacy_accepted: {count} Bewerber aktualisiert")
    except Exception as exc:
        logger.error(f"Fehler im backfill_privacy_consent: {exc}")
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()


backfill_privacy_consent()


def ensure_job_request_assigned_betrieb_column():
    """Fügt assigned_betrieb_id (intern zugeteilter Arbeitgeber) zu job_requests hinzu."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        result = db.execute(text("""
            SELECT column_name FROM information_schema.columns
            WHERE table_name = 'job_requests' AND column_name = 'assigned_betrieb_id'
        """))
        if not result.fetchone():
            db.execute(text("ALTER TABLE job_requests ADD COLUMN assigned_betrieb_id INTEGER REFERENCES ijp_betriebe(id) ON DELETE SET NULL"))
            db.commit()
            logger.info("job_requests: Spalte 'assigned_betrieb_id' hinzugefügt")
    except Exception as e:
        db.rollback()
        logger.debug(f"job_requests assigned_betrieb_id: {e}")
    finally:
        db.close()


ensure_job_request_assigned_betrieb_column()


def ensure_partner_links_table():
    """Erstellt die partner_links Tabelle falls sie noch nicht existiert."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        db.execute(text("""
            CREATE TABLE IF NOT EXISTS partner_links (
                id SERIAL PRIMARY KEY,
                name VARCHAR(255) NOT NULL,
                partner_source VARCHAR(255) NOT NULL,
                token VARCHAR(64) UNIQUE NOT NULL,
                is_active BOOLEAN DEFAULT TRUE,
                notes VARCHAR(500),
                created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                last_accessed_at TIMESTAMP WITH TIME ZONE
            )
        """))
        db.execute(text("CREATE INDEX IF NOT EXISTS ix_partner_links_token ON partner_links (token)"))
        db.execute(text("CREATE INDEX IF NOT EXISTS ix_partner_links_partner_source ON partner_links (partner_source)"))
        db.commit()
        logger.info("partner_links: Tabelle sichergestellt")
    except Exception as e:
        db.rollback()
        logger.debug(f"partner_links: {e}")
    finally:
        db.close()


ensure_partner_links_table()


def ensure_interview_candidates_table():
    """Erstellt die interview_candidates Tabelle falls sie noch nicht existiert."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        db.execute(text("""
            CREATE TABLE IF NOT EXISTS interview_candidates (
                id SERIAL PRIMARY KEY,
                first_name VARCHAR(255) NOT NULL,
                last_name VARCHAR(255) NOT NULL,
                german_level VARCHAR(50),
                english_level VARCHAR(50),
                notes TEXT,
                interview_done BOOLEAN NOT NULL DEFAULT FALSE,
                interview_date DATE,
                cv_content BYTEA,
                cv_filename VARCHAR(255),
                cv_mime VARCHAR(100),
                cv_uploaded_at TIMESTAMP WITH TIME ZONE,
                partner_link_id INTEGER REFERENCES partner_links(id) ON DELETE SET NULL,
                partner_source VARCHAR(255),
                created_by_user_id INTEGER REFERENCES users(id),
                applicant_id INTEGER REFERENCES applicants(id) ON DELETE SET NULL,
                created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
            )
        """))
        db.execute(text("CREATE INDEX IF NOT EXISTS ix_interview_candidates_partner_source ON interview_candidates (partner_source)"))
        db.execute(text("CREATE INDEX IF NOT EXISTS ix_interview_candidates_partner_link_id ON interview_candidates (partner_link_id)"))
        db.commit()
        # Nachträgliche Spalten für bereits bestehende Tabelle (Lebenslauf-Anhang)
        for stmt in (
            "ALTER TABLE interview_candidates ADD COLUMN IF NOT EXISTS cv_content BYTEA",
            "ALTER TABLE interview_candidates ADD COLUMN IF NOT EXISTS cv_filename VARCHAR(255)",
            "ALTER TABLE interview_candidates ADD COLUMN IF NOT EXISTS cv_mime VARCHAR(100)",
            "ALTER TABLE interview_candidates ADD COLUMN IF NOT EXISTS cv_uploaded_at TIMESTAMP WITH TIME ZONE",
            "ALTER TABLE interview_candidates ADD COLUMN IF NOT EXISTS applicant_id INTEGER REFERENCES applicants(id) ON DELETE SET NULL",
        ):
            try:
                db.execute(text(stmt))
                db.commit()
            except Exception:
                db.rollback()  # Spalte existiert bereits / SQLite - OK
        logger.info("interview_candidates: Tabelle sichergestellt")
    except Exception as e:
        db.rollback()
        logger.debug(f"interview_candidates: {e}")
    finally:
        db.close()


ensure_interview_candidates_table()



def ensure_company_ai_pref_columns():
    """Nachträgliche Spalte widget_hidden (Chat-Blase ausblenden) für company_ai_user_prefs.
    Fehlt die Tabelle noch, legt create_all sie inkl. Spalte an."""
    from sqlalchemy import text
    from app.core.database import SessionLocal
    db = SessionLocal()
    try:
        db.execute(text("ALTER TABLE company_ai_user_prefs ADD COLUMN IF NOT EXISTS widget_hidden BOOLEAN NOT NULL DEFAULT FALSE"))
        db.commit()
    except Exception as e:
        db.rollback()
        logger.debug(f"company_ai_user_prefs.widget_hidden: {e}")
    finally:
        db.close()


ensure_company_ai_pref_columns()


def ensure_company_premium_column():
    """Fügt is_premium zu companies hinzu. Bestehende Firmen werden einmalig
    auf Premium gesetzt (Bestandskunden), neue Firmen sind standardmäßig False."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        result = db.execute(text("""
            SELECT column_name FROM information_schema.columns
            WHERE table_name = 'companies' AND column_name = 'is_premium'
        """))
        if not result.fetchone():
            db.execute(text("ALTER TABLE companies ADD COLUMN is_premium BOOLEAN DEFAULT FALSE"))
            # Bestandskunden: alle bisher existierenden Firmen auf Premium
            db.execute(text("UPDATE companies SET is_premium = TRUE"))
            db.commit()
            logger.info("companies: Spalte 'is_premium' hinzugefügt, Bestandsfirmen auf Premium gesetzt")
    except Exception as e:
        db.rollback()
        logger.debug(f"companies is_premium: {e}")
    finally:
        db.close()


ensure_company_premium_column()


def ensure_company_stripe_columns():
    """Fügt die Stripe-Abo-Spalten zu companies hinzu (idempotent)."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        cols = {
            "stripe_customer_id": "VARCHAR(255)",
            "stripe_subscription_id": "VARCHAR(255)",
            "premium_status": "VARCHAR(50)",
            "premium_until": "TIMESTAMP NULL",
            "premium_cancel_at_period_end": "BOOLEAN DEFAULT FALSE",
        }
        for col, ddl in cols.items():
            result = db.execute(text("""
                SELECT column_name FROM information_schema.columns
                WHERE table_name = 'companies' AND column_name = :col
            """), {"col": col})
            if not result.fetchone():
                db.execute(text(f"ALTER TABLE companies ADD COLUMN {col} {ddl}"))
                logger.info(f"companies: Spalte '{col}' hinzugefügt")
        db.commit()
    except Exception as e:
        db.rollback()
        logger.debug(f"companies stripe columns: {e}")
    finally:
        db.close()


ensure_company_stripe_columns()


def ensure_premium_cancellations_table():
    """Erstellt die Tabelle premium_cancellations (idempotent)."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        db.execute(text("""
            CREATE TABLE IF NOT EXISTS premium_cancellations (
                id SERIAL PRIMARY KEY,
                company_id INTEGER,
                company_name VARCHAR(255),
                stripe_subscription_id VARCHAR(255),
                feedback VARCHAR(100),
                comment TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """))
        db.commit()
        logger.info("Tabelle 'premium_cancellations' sichergestellt")
    except Exception as e:
        db.rollback()
        logger.debug(f"premium_cancellations table: {e}")
    finally:
        db.close()


ensure_premium_cancellations_table()


def ensure_facebook_job_posts_table():
    """Erstellt facebook_job_posts + kind-Spalte auf facebook_posts (idempotent)."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        db.execute(text("""
            CREATE TABLE IF NOT EXISTS facebook_job_posts (
                id SERIAL PRIMARY KEY,
                job_id INTEGER NOT NULL UNIQUE,
                content_de TEXT,
                content_es TEXT,
                comment_text TEXT,
                generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP
            )
        """))
        res = db.execute(text("""
            SELECT column_name FROM information_schema.columns
            WHERE table_name = 'facebook_posts' AND column_name = 'kind'
        """))
        if not res.fetchone():
            db.execute(text("ALTER TABLE facebook_posts ADD COLUMN kind VARCHAR(20) DEFAULT 'post'"))
        db.commit()
        logger.info("facebook_job_posts/kind sichergestellt")
    except Exception as e:
        db.rollback()
        logger.debug(f"facebook_job_posts table: {e}")
    finally:
        db.close()


def ensure_facebook_schema():
    """Fügt fehlende Spalten zu den facebook_* Tabellen hinzu (Schema-Drift-Fix).
    create_all legt nur neue Tabellen an, ergänzt aber keine Spalten in bestehenden."""
    from sqlalchemy import text
    fb_columns = {
        "facebook_groups": [
            "facebook_group_id VARCHAR(100)",
            "type VARCHAR(50) DEFAULT 'external'",
            "cluster VARCHAR(100)",
            "members INTEGER DEFAULT 0",
            "notes TEXT",
            "last_posted_at TIMESTAMP",
            "is_active BOOLEAN DEFAULT TRUE",
            "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP",
            "updated_at TIMESTAMP",
        ],
        "facebook_post_templates": [
            "category VARCHAR(100)",
            "is_default BOOLEAN DEFAULT FALSE",
            "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP",
            "updated_at TIMESTAMP",
        ],
        "facebook_posts": [
            "title VARCHAR(255)",
            "kind VARCHAR(20) DEFAULT 'post'",
            "template_id INTEGER",
            "variables JSON",
            "is_favorite BOOLEAN DEFAULT FALSE",
            "times_used INTEGER DEFAULT 0",
            "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP",
            "updated_at TIMESTAMP",
        ],
        "facebook_post_logs": [
            "post_id INTEGER",
            "group_id INTEGER",
            "group_name VARCHAR(255)",
            "content TEXT",
            "status VARCHAR(50) DEFAULT 'manual'",
            "facebook_post_id VARCHAR(100)",
            "error_message TEXT",
            "posted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP",
        ],
        "facebook_job_posts": [
            "boost_emails_sent_at TIMESTAMP",
            "boost_emails_count INTEGER DEFAULT 0",
        ],
    }
    db = SessionLocal()
    try:
        for table, cols in fb_columns.items():
            for col_def in cols:
                col_name = col_def.split()[0]
                try:
                    db.execute(text(f'ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col_def}'))
                except Exception as ce:
                    logger.debug(f"{table}.{col_name}: {ce}")
        db.commit()
        logger.info("facebook_* Spalten sichergestellt")
    except Exception as e:
        db.rollback()
        logger.debug(f"ensure_facebook_schema: {e}")
    finally:
        db.close()


ensure_facebook_job_posts_table()
ensure_facebook_schema()


def ensure_telegram_schema():
    """Fügt fehlende Telegram-bezogene Spalten hinzu (Schema-Drift-Fix)."""
    from sqlalchemy import text
    table_cols = {
        "telegram_subscribers": ["language VARCHAR DEFAULT 'de'"],
        "job_postings": ["telegram_teaser JSON"],
    }
    db = SessionLocal()
    try:
        for table, cols in table_cols.items():
            for col_def in cols:
                col_name = col_def.split()[0]
                try:
                    db.execute(text(f'ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col_def}'))
                except Exception as ce:
                    logger.debug(f"{table}.{col_name}: {ce}")
        db.commit()
        logger.info("Telegram-Spalten sichergestellt")
    except Exception as e:
        db.rollback()
        logger.debug(f"ensure_telegram_schema: {e}")
    finally:
        db.close()


ensure_telegram_schema()


def ensure_job_promotions_table():
    """Erstellt die job_promotions Tabelle und last_boosted_at auf job_postings."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        db.execute(text("""
            CREATE TABLE IF NOT EXISTS job_promotions (
                id SERIAL PRIMARY KEY,
                company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
                job_id INTEGER NOT NULL REFERENCES job_postings(id) ON DELETE CASCADE,
                kind VARCHAR(20) NOT NULL,
                created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
            )
        """))
        db.execute(text("CREATE INDEX IF NOT EXISTS ix_job_promotions_company ON job_promotions (company_id)"))
        db.execute(text("CREATE INDEX IF NOT EXISTS ix_job_promotions_created ON job_promotions (created_at)"))
        res = db.execute(text("""
            SELECT column_name FROM information_schema.columns
            WHERE table_name = 'job_postings' AND column_name = 'last_boosted_at'
        """))
        if not res.fetchone():
            db.execute(text("ALTER TABLE job_postings ADD COLUMN last_boosted_at TIMESTAMP WITH TIME ZONE"))
        db.commit()
        logger.info("job_promotions: Tabelle + last_boosted_at sichergestellt")
    except Exception as e:
        db.rollback()
        logger.debug(f"job_promotions: {e}")
    finally:
        db.close()


ensure_job_promotions_table()


def ensure_document_betrieb_share_column():
    """documents.shared_with_betrieb (Freigabe fürs passwortgeschützte Betrieb-Portal)."""
    from sqlalchemy import text
    db = SessionLocal()
    try:
        db.execute(text("ALTER TABLE documents ADD COLUMN shared_with_betrieb BOOLEAN DEFAULT FALSE"))
        db.commit()
        logger.info("'shared_with_betrieb' column added to documents table")
    except Exception:
        db.rollback()  # Spalte existiert bereits – ok
    finally:
        db.close()


ensure_document_betrieb_share_column()


def backfill_is_filtered():
    """
    Setzt is_filtered korrekt für bestehende Bewerbungen:
    - Hat die Firma auto_reject aktiviert und der Score liegt unter dem Schwellenwert → is_filtered=True
    - Für Bewerbungen ohne gespeicherten Score wird der Score live berechnet und gespeichert.
    """
    db = SessionLocal()
    try:
        from app.models.company import Company
        from app.models.job_posting import JobPosting
        from app.models.application import Application
        from app.services.matching_service import calculate_match_score
        from app.services.settings_service import is_company_matching_enabled

        if not is_company_matching_enabled(db):
            return

        companies = db.query(Company).filter(Company.auto_reject_enabled == True).all()
        total_updated = 0

        for company in companies:
            threshold = company.auto_reject_threshold or 50

            # Alle nicht-gefilterten Bewerbungen dieser Firma
            apps = db.query(Application).join(
                JobPosting, Application.job_posting_id == JobPosting.id
            ).filter(
                JobPosting.company_id == company.id,
                Application.is_filtered == False
            ).all()

            for app in apps:
                score = app.match_score

                # Score fehlt → live berechnen und persistieren
                if score is None and app.applicant and app.job_posting:
                    try:
                        result = calculate_match_score(app.applicant, app.job_posting)
                        score = int(round(result.get('total_score', 0)))
                        app.match_score = score
                    except Exception:
                        continue

                if score is not None and score < threshold:
                    app.is_filtered = True
                    total_updated += 1

        if total_updated > 0:
            db.commit()
            logger.info(f"Backfill: {total_updated} Bewerbung(en) als gefiltert markiert")

    except Exception as e:
        logger.error(f"Error in backfill_is_filtered: {e}")
        db.rollback()
    finally:
        db.close()


backfill_is_filtered()


# Testdaten einfügen (nur in Entwicklung)
if settings.DEBUG:
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()


def cleanup_jobs():
    """
    Cleanup-Funktion für Jobs:
    1. Archiviert Stellen, deren Deadline abgelaufen ist
    2. Löscht Stellen endgültig, die seit mehr als X Tagen archiviert sind (konfigurierbar, Standard: 90 Tage)
    """
    db = SessionLocal()
    try:
        from app.models.job_posting import JobPosting
        from app.models.application import Application
        from app.services.settings_service import get_setting
        
        today = date.today()
        
        # Archiv-Löschfrist aus Einstellungen laden (Standard: 90 Tage = 3 Monate)
        archive_deletion_days = get_setting(db, "archive_deletion_days", 90)
        deletion_cutoff = datetime.utcnow() - timedelta(days=archive_deletion_days)
        
        logger.info(f"Job-Cleanup: Archiv-Löschfrist ist {archive_deletion_days} Tage")
        
        # 1. Abgelaufene Stellen archivieren
        from app.models.job_posting import JobDeletionReason
        
        expired_jobs = db.query(JobPosting).filter(
            JobPosting.is_archived == False,
            JobPosting.deadline != None,
            JobPosting.deadline < today
        ).all()
        
        for job in expired_jobs:
            job.is_active = False
            job.is_archived = True
            job.archived_at = datetime.utcnow()
            job.deletion_reason = JobDeletionReason.EXPIRED
            job.deleted_at = datetime.utcnow()
            logger.info(f"Job {job.id} '{job.title}' archiviert (Deadline abgelaufen)")
        
        if expired_jobs:
            db.commit()
            logger.info(f"{len(expired_jobs)} Jobs wegen abgelaufener Deadline archiviert")
        
        # 2. Alte Archive endgültig löschen (nach konfigurierbarer Frist)
        old_archived_jobs = db.query(JobPosting).filter(
            JobPosting.is_archived == True,
            JobPosting.archived_at != None,
            JobPosting.archived_at < deletion_cutoff
        ).all()
        
        deleted_count = 0
        for job in old_archived_jobs:
            # Bewerbungen über ORM löschen, damit abhängige Dokumente/Interviews
            # per Cascade mitgelöscht werden (Bulk-DELETE umgeht die Cascade und
            # verletzt den FK application_documents_application_id_fkey)
            applications = db.query(Application).filter(Application.job_posting_id == job.id).all()
            for application in applications:
                db.delete(application)
            db.flush()
            # Job-Interactions (Likes etc.) mitlöschen: FK ist NOT NULL und hat keinen
            # Delete-Cascade -> sonst versucht SQLAlchemy job_posting_id=NULL zu setzen
            # und verletzt die NOT-NULL-Constraint (bricht den gesamten Cleanup ab).
            from app.models.job_interaction import JobInteraction
            db.query(JobInteraction).filter(JobInteraction.job_posting_id == job.id).delete(synchronize_session=False)
            db.flush()
            db.delete(job)
            deleted_count += 1
            logger.info(f"Job {job.id} '{job.title}' endgültig gelöscht ({archive_deletion_days} Tage im Archiv)")
        
        if deleted_count > 0:
            db.commit()
            logger.info(f"{deleted_count} alte archivierte Jobs endgültig gelöscht")
            
    except Exception as e:
        logger.error(f"Fehler beim Job-Cleanup: {e}")
        db.rollback()
    finally:
        db.close()


async def periodic_cleanup(interval_hours: int = 6):
    """Background-Task für regelmäßiges Cleanup"""
    while True:
        await asyncio.sleep(interval_hours * 60 * 60)  # Warte interval_hours Stunden
        logger.info("Starte periodisches Job-Cleanup...")
        cleanup_jobs()


async def telegram_daily_promo():
    """Background-Task: postet an ausgewählten Wochentagen eine Abo-Werbung in die Gruppe.

    Wochentage: Python-Konvention (Montag=0 … Sonntag=6). Default: Mo & Do (2×/Woche).
    """
    from datetime import datetime, timedelta
    from app.core.database import SessionLocal
    from app.services.settings_service import get_setting
    from app.services import telegram_service as tg

    while True:
        db = SessionLocal()
        try:
            enabled = get_setting(db, "telegram_promo_enabled", True)
            hour = int(get_setting(db, "telegram_promo_hour", 10))
            days = get_setting(db, "telegram_promo_days", [0, 3])  # Mo & Do
        finally:
            db.close()

        if not enabled or not tg.is_configured() or not days:
            await asyncio.sleep(3600)  # deaktiviert/keine Tage: in 1h erneut prüfen
            continue

        # Nächsten Zeitpunkt zur Uhrzeit an einem ausgewählten Wochentag finden
        now = datetime.utcnow()
        candidate = now.replace(hour=hour, minute=0, second=0, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)
        for _ in range(8):
            if candidate.weekday() in days:
                break
            candidate += timedelta(days=1)
        await asyncio.sleep((candidate - now).total_seconds())

        db = SessionLocal()
        try:
            days_now = get_setting(db, "telegram_promo_days", [0, 3])
            if get_setting(db, "telegram_promo_enabled", True) and datetime.utcnow().weekday() in days_now:
                tg.send_group_promo(db)
                logger.info("Telegram-Promo in Gruppe gepostet")
        except Exception as e:
            logger.warning(f"Telegram-Promo fehlgeschlagen: {e}")
        finally:
            db.close()


async def weekly_job_digest():
    """Background-Task für wöchentliche Job-Digest E-Mails (konfigurierbare Wochentage und Uhrzeit)"""
    from datetime import datetime, timedelta
    from app.core.database import SessionLocal
    from app.services.settings_service import get_setting
    
    while True:
        # Hole aktuelle Einstellungen
        db = SessionLocal()
        try:
            digest_days = get_setting(db, "weekly_digest_days", [1])  # Default: Montag
            digest_hour = get_setting(db, "weekly_digest_hour", 9)    # Default: 9:00 UTC
            digest_enabled = get_setting(db, "weekly_digest_enabled", True)
        finally:
            db.close()
        
        if not digest_enabled or not digest_days:
            # Wenn deaktiviert, warte 1 Stunde und prüfe erneut
            await asyncio.sleep(3600)
            continue
        
        # Berechne Zeit bis zum nächsten Versand-Zeitpunkt
        now = datetime.utcnow()
        current_weekday = now.weekday()  # 0=Montag, 6=Sonntag
        # Konvertiere zu JS-Format (0=Sonntag) für Vergleich
        current_weekday_js = (current_weekday + 1) % 7
        
        # Finde nächsten passenden Tag
        days_to_wait = None
        for i in range(8):  # Max 7 Tage + heute
            check_day = (current_weekday_js + i) % 7
            if check_day in digest_days:
                if i == 0 and now.hour >= digest_hour:
                    continue  # Heute schon vorbei
                days_to_wait = i
                break
        
        if days_to_wait is None:
            days_to_wait = 1  # Fallback
        
        next_send = now.replace(hour=digest_hour, minute=0, second=0, microsecond=0) + timedelta(days=days_to_wait)
        wait_seconds = max(0, (next_send - now).total_seconds())
        
        day_names = ['So', 'Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa']
        logger.info(f"Weekly digest scheduled for {next_send} (in {wait_seconds/3600:.1f} hours)")
        await asyncio.sleep(wait_seconds)
        
        logger.info("Starte wöchentlichen Job-Digest...")
        try:
            from app.services.job_notification_service import send_weekly_job_digest
            db = SessionLocal()
            try:
                emails_sent = send_weekly_job_digest(db)
                logger.info(f"Weekly digest: {emails_sent} E-Mails gesendet")
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Fehler beim Weekly Digest: {e}")


async def company_applicant_digest():
    """Background-Task für tägliche Bewerber-Digest E-Mails an Firmen"""
    from datetime import datetime, timedelta
    from app.core.database import SessionLocal
    from app.models.company import Company
    from app.models.application import Application
    from app.models.job_posting import JobPosting
    from app.models.applicant import Applicant
    from app.services.email_service import email_service
    from app.services.matching_service import calculate_match_score
    
    while True:
        now = datetime.utcnow()
        current_weekday = now.weekday()  # 0=Mo, 6=So
        current_hour = now.hour
        
        db = SessionLocal()
        try:
            # Alle Firmen mit aktiviertem Digest laden
            companies = db.query(Company).filter(
                Company.applicant_digest_enabled == True,
                Company.is_scraped == False,
            ).all()
            
            for company in companies:
                # Prüfe ob heute ein Digest-Tag ist
                digest_days = company.applicant_digest_days or "1,2,3,4,5"
                digest_days_list = [int(d) for d in digest_days.split(",") if d.strip()]
                
                # Konvertiere Python-Wochentag (0=Mo) zu unserem Format (1=Mo)
                current_day_num = current_weekday + 1  # 1=Mo, 7=So
                if current_day_num == 7:
                    current_day_num = 0  # Sonntag = 0
                
                if current_day_num not in digest_days_list:
                    continue
                
                # Prüfe ob es die richtige Stunde ist
                digest_hour = company.applicant_digest_hour or 8
                if current_hour != digest_hour:
                    continue
                
                # Hole neue Bewerbungen der letzten 24h
                yesterday = now - timedelta(hours=24)
                
                new_applications = db.query(Application).join(
                    JobPosting, Application.job_posting_id == JobPosting.id
                ).filter(
                    JobPosting.company_id == company.id,
                    Application.applied_at >= yesterday
                ).all()
                
                if not new_applications:
                    continue
                
                # Bewerber-Daten mit Matching Score sammeln
                applicants_data = []
                for app in new_applications:
                    applicant = app.applicant
                    job = app.job_posting
                    
                    if not applicant:
                        continue
                    
                    # Matching Score berechnen
                    try:
                        match_result = calculate_match_score(applicant, job)
                        matching_score = match_result.get('total_score', 0)
                    except:
                        matching_score = 0
                    
                    applicants_data.append({
                        'name': f"{applicant.first_name} {applicant.last_name}",
                        'job_title': job.title if job else '-',
                        'matching_score': matching_score,
                        'applied_at': app.applied_at.strftime('%d.%m.%Y') if app.applied_at else '-',
                        'application_id': app.id
                    })
                
                if applicants_data:
                    # E-Mail senden
                    email_service.send_company_applicant_digest(
                        to_email=company.user.email,
                        company_name=company.company_name,
                        applicants_data=applicants_data
                    )
                    logger.info(f"Bewerber-Digest an {company.company_name} gesendet ({len(applicants_data)} Bewerber)")
        
        except Exception as e:
            logger.error(f"Fehler beim Company Applicant Digest: {e}")
        finally:
            db.close()
        
        # Warte 1 Stunde bis zur nächsten Prüfung
        await asyncio.sleep(3600)


async def company_weekly_report():
    """Wöchentlicher Stellen-Report an Firmen (Montag 08:00 UTC):
    offene Stellen, Aufrufe, Bewerbungen, Merkungen. Nur wenn aktiviert."""
    from datetime import datetime
    from app.core.database import SessionLocal
    from app.models.company import Company
    from app.models.job_posting import JobPosting
    from app.models.application import Application
    from app.models.job_interaction import JobInteraction, InteractionType
    from app.services.email_service import email_service
    from sqlalchemy import func

    REPORT_WEEKDAY = 0  # Montag
    REPORT_HOUR = 8     # UTC

    while True:
        now = datetime.utcnow()
        if now.weekday() == REPORT_WEEKDAY and now.hour == REPORT_HOUR:
            db = SessionLocal()
            try:
                companies = db.query(Company).filter(
                    Company.weekly_report_enabled == True,
                    Company.is_scraped == False,
                ).all()
                for company in companies:
                    jobs = db.query(JobPosting).filter(
                        JobPosting.company_id == company.id,
                        JobPosting.is_active == True,
                        JobPosting.is_draft == False,
                        JobPosting.is_archived == False,
                    ).all()
                    if not jobs:
                        continue
                    stats = []
                    for job in jobs:
                        apps = db.query(func.count(Application.id)).filter(
                            Application.job_posting_id == job.id
                        ).scalar() or 0
                        likes = db.query(func.count(JobInteraction.id)).filter(
                            JobInteraction.job_posting_id == job.id,
                            JobInteraction.interaction_type == InteractionType.LIKE,
                        ).scalar() or 0
                        stats.append({
                            "title": job.title,
                            "clicks": job.view_count or 0,
                            "applications": apps,
                            "likes": likes,
                        })
                    if company.user and company.user.email:
                        email_service.send_company_weekly_report(
                            to_email=company.user.email,
                            company_name=company.company_name,
                            open_count=len(jobs),
                            jobs_stats=stats,
                        )
                        logger.info(f"Wochen-Report an {company.company_name} gesendet ({len(jobs)} Stellen)")
            except Exception as e:
                logger.error(f"Fehler beim Company Weekly Report: {e}")
            finally:
                db.close()
            await asyncio.sleep(3700)  # >1h: verhindert Doppelversand in derselben Stunde
        else:
            await asyncio.sleep(1800)  # alle 30 min prüfen


async def company_expiry_reminder():
    """Täglich (09:00 UTC): erinnert Firmen an Stellen, die in <=3 Tagen ablaufen.
    Einmalig pro Stelle (Dedup über expiry_reminder_sent_at). Nur wenn aktiviert."""
    from datetime import datetime, timedelta
    from app.core.database import SessionLocal
    from app.models.job_posting import JobPosting
    from app.services.email_service import email_service

    CHECK_HOUR = 9  # UTC

    while True:
        now = datetime.utcnow()
        if now.hour == CHECK_HOUR:
            db = SessionLocal()
            try:
                today = now.date()
                window_end = today + timedelta(days=3)
                jobs = db.query(JobPosting).filter(
                    JobPosting.is_active == True,
                    JobPosting.is_draft == False,
                    JobPosting.is_archived == False,
                    JobPosting.deadline != None,
                    JobPosting.deadline >= today,
                    JobPosting.deadline <= window_end,
                    JobPosting.expiry_reminder_sent_at == None,
                ).all()

                by_company = {}
                for job in jobs:
                    company = job.company
                    if not company or not company.expiry_reminder_enabled or company.is_scraped:
                        continue
                    entry = by_company.setdefault(company.id, {"company": company, "jobs": []})
                    entry["jobs"].append({
                        "title": job.title,
                        "deadline": job.deadline.strftime("%d.%m.%Y"),
                        "days_left": (job.deadline - today).days,
                        "job_id": job.id,
                    })
                    job.expiry_reminder_sent_at = today

                for entry in by_company.values():
                    company = entry["company"]
                    if company.user and company.user.email:
                        email_service.send_company_expiry_reminder(
                            to_email=company.user.email,
                            company_name=company.company_name,
                            jobs=entry["jobs"],
                        )
                        logger.info(f"Ablauf-Erinnerung an {company.company_name} gesendet ({len(entry['jobs'])} Stellen)")
                db.commit()  # sent_at-Flags persistieren
            except Exception as e:
                logger.error(f"Fehler bei der Ablauf-Erinnerung: {e}")
                db.rollback()
            finally:
                db.close()
            await asyncio.sleep(3700)  # >1h: einmal pro Tag
        else:
            await asyncio.sleep(1800)



async def daily_retention_job():
    """Täglich 03:00 UTC: Löschfristen anwenden (Reisepässe, falls eingeschaltet;
    Dokument-Zugriffsprotokoll > 12 Monate). Siehe docs/datenschutz/loeschkonzept.md."""
    from datetime import datetime
    from app.core.database import SessionLocal
    from app.services import retention_service

    CHECK_HOUR = 3  # UTC
    while True:
        if datetime.utcnow().hour == CHECK_HOUR:
            db = SessionLocal()
            try:
                await retention_service.run(db, triggered_by="zeitplan")
            except Exception as e:
                logger.error(f"Fehler beim Löschfrist-Lauf: {e}")
                db.rollback()
            finally:
                db.close()
            await asyncio.sleep(3700)  # >1h: einmal pro Tag
        else:
            await asyncio.sleep(1800)

async def weekly_blog_writer():
    """Background-Task: Generiert automatisch Blog-Posts mit Claude (Intervall und Modus konfigurierbar).
    Restart-sicher: speichert Datum des letzten Laufs in der DB, damit ein Neustart nach dem
    geplanten Zeitpunkt keinen Run überspringt."""
    from datetime import datetime, timedelta, date
    from app.core.database import SessionLocal
    from app.services.settings_service import get_setting, set_setting

    while True:
        db = SessionLocal()
        try:
            enabled = get_setting(db, "blog_writer_enabled", True)
            interval_days = int(get_setting(db, "blog_writer_interval_days", 7))
            auto_publish = get_setting(db, "blog_writer_auto_publish", False)
            run_hour = int(get_setting(db, "blog_writer_hour", 8))
            weekdays = get_setting(db, "blog_writer_weekdays", [0])  # 0=Montag
            last_run_str = get_setting(db, "blog_writer_last_run_date", "")  # "YYYY-MM-DD"
        finally:
            db.close()

        if not enabled:
            await asyncio.sleep(3600)
            continue

        now = datetime.utcnow()
        today_str = now.date().isoformat()
        already_ran_today = last_run_str == today_str

        if interval_days in (7, 14) and weekdays:
            current_wd = now.weekday()  # 0=Montag
            days_to_wait = None
            for i in range(interval_days + 1):
                check_wd = (current_wd + i) % 7
                if check_wd in weekdays:
                    if i == 0:
                        if already_ran_today:
                            # Heute bereits gelaufen → nächsten passenden Tag suchen
                            continue
                        if now.hour < run_hour:
                            # Heute noch nicht an der Reihe (vor Uhrzeit)
                            days_to_wait = 0
                            break
                        # Heute ist der richtige Tag, Uhrzeit ist schon vorbei,
                        # aber noch nicht gelaufen (z.B. nach Deployment) → sofort ausführen
                        days_to_wait = 0
                        break
                    days_to_wait = i
                    break
            if days_to_wait is None:
                days_to_wait = interval_days
        else:
            # Tagesintervall-Modus
            if already_ran_today:
                days_to_wait = interval_days
            else:
                last_run_date = date.fromisoformat(last_run_str) if last_run_str else date.min
                days_since = (now.date() - last_run_date).days
                days_to_wait = max(0, interval_days - days_since)

        if days_to_wait == 0 and now.hour >= run_hour and not already_ran_today:
            # Sofort ausführen (catch-up nach Neustart)
            wait_seconds = 0
        elif days_to_wait == 0:
            # Heute, aber noch vor run_hour warten
            next_run = now.replace(hour=run_hour, minute=0, second=0, microsecond=0)
            wait_seconds = max(60, (next_run - now).total_seconds())
        else:
            next_run = (now + timedelta(days=days_to_wait)).replace(hour=run_hour, minute=0, second=0, microsecond=0)
            wait_seconds = max(60, (next_run - now).total_seconds())

        if wait_seconds > 0:
            logger.info(f"Blog-Writer: nächster Lauf in {wait_seconds/3600:.1f}h (Intervall: {interval_days}d, Auto-Publish: {auto_publish})")
            await asyncio.sleep(wait_seconds)
        else:
            logger.info("Blog-Writer: catch-up nach Neustart, starte sofort")

        logger.info("Starte automatischen Blog-Writer...")
        try:
            from app.services.blog_writer_service import generate_and_publish_blog_post
            db = SessionLocal()
            try:
                result = await generate_and_publish_blog_post(db, auto_publish=auto_publish)
                if result:
                    mode = "veröffentlicht" if auto_publish else "als Entwurf gespeichert"
                    logger.info(f"✅ Blog-Writer: '{result['title']}' {mode}")
                    set_setting(db, "blog_writer_last_run_date", datetime.utcnow().date().isoformat())
                    db.commit()
                else:
                    logger.warning("Blog-Writer: kein Post generiert (API-Key fehlt?)")
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Fehler im Blog-Writer: {e}")


async def telegram_post_pending_jobs():
    """Postet neu veröffentlichte Stellen mit ~5 Min Verzögerung in Telegram –
    und nur, wenn sie ausreichend ausgefüllt sind. Die Verzögerung verhindert Spam
    bei versehentlichen oder sofort wieder gelöschten Posts."""
    from datetime import datetime, timedelta
    from app.core.database import SessionLocal
    from app.models.job_posting import JobPosting
    from app.services.settings_service import get_setting
    from app.services import telegram_service as tg

    while True:
        try:
            if tg.is_configured():
                db = SessionLocal()
                try:
                    min_score = int(get_setting(db, "telegram_min_job_score", 60))
                    delay_min = int(get_setting(db, "telegram_post_delay_minutes", 5))
                    now = datetime.utcnow()
                    ready_before = now - timedelta(minutes=delay_min)
                    window_start = now - timedelta(hours=2)

                    pending = db.query(JobPosting).filter(
                        JobPosting.is_active == True,
                        JobPosting.is_draft == False,
                        JobPosting.is_archived == False,
                        JobPosting.telegram_posted_at == None,
                    ).all()

                    for job in pending:
                        pub = job.published_at or job.created_at
                        if not pub:
                            continue
                        pub_naive = pub.replace(tzinfo=None) if getattr(pub, "tzinfo", None) else pub
                        # Zu alt (Backlog-Schutz): ausmustern, nie mehr prüfen
                        if pub_naive < window_start:
                            job.telegram_posted_at = now
                            db.commit()
                            continue
                        # Verzögerung noch nicht erreicht -> nächste Runde
                        if pub_naive > ready_before:
                            continue
                        # Noch zu leer -> innerhalb des Fensters evtl. später (falls ausgefüllt wird)
                        if tg.job_completeness_score(job) < min_score:
                            continue
                        try:
                            tg.broadcast_new_job(job, db)
                        except Exception as e:
                            logger.warning(f"telegram_post_pending_jobs broadcast {job.id}: {e}")
                        job.telegram_posted_at = datetime.utcnow()
                        db.commit()
                finally:
                    db.close()
        except Exception as e:
            logger.warning(f"telegram_post_pending_jobs: {e}")
        await asyncio.sleep(90)  # alle 90 Sekunden prüfen


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifecycle-Handler für App-Start und -Stopp"""
    logger.info("=== Running startup cleanup ===")
    cleanup_jobs()

    # Starte periodischen Cleanup-Task
    cleanup_task = asyncio.create_task(periodic_cleanup(6))  # Alle 6 Stunden

    # Starte wöchentlichen Job-Digest Task
    digest_task = asyncio.create_task(weekly_job_digest())

    # Starte Firmen-Bewerber-Digest Task
    company_digest_task = asyncio.create_task(company_applicant_digest())

    # Starte Firmen-Wochen-Report + Ablauf-Erinnerung
    company_weekly_report_task = asyncio.create_task(company_weekly_report())
    company_expiry_reminder_task = asyncio.create_task(company_expiry_reminder())

    # Starte wöchentlichen Blog-Writer (jeden Montag 08:00 UTC)
    blog_writer_task = asyncio.create_task(weekly_blog_writer())

    # Starte täglichen Telegram-Promo-Post
    telegram_promo_task = asyncio.create_task(telegram_daily_promo())

    # Starte verzögerten Telegram-Poster für neue Stellen (5 Min Delay + Vollständigkeits-Gate)
    telegram_jobs_task = asyncio.create_task(telegram_post_pending_jobs())

    # Löschfristen (Reisepässe, Zugriffsprotokoll) – täglich 03:00 UTC
    retention_task = asyncio.create_task(daily_retention_job())

    yield

    # Cleanup bei Shutdown
    cleanup_task.cancel()
    digest_task.cancel()
    company_digest_task.cancel()
    company_weekly_report_task.cancel()
    company_expiry_reminder_task.cancel()
    blog_writer_task.cancel()
    telegram_promo_task.cancel()
    telegram_jobs_task.cancel()
    retention_task.cancel()
    try:
        await cleanup_task
        await digest_task
        await company_digest_task
        await company_weekly_report_task
        await company_expiry_reminder_task
        await blog_writer_task
        await telegram_promo_task
        await telegram_jobs_task
    except asyncio.CancelledError:
        pass


# FastAPI App erstellen
app = FastAPI(
    title=settings.APP_NAME,
    description="API für das IJP Portal - Jobvermittlung für internationale Arbeitskräfte",
    version="1.0.0",
    # API-Dokumentation nur im Debug-Modus sichtbar
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
    openapi_url="/openapi.json" if settings.DEBUG else None,
    lifespan=lifespan
)

# Security-Header-Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request as StarletteRequest

class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: StarletteRequest, call_next):
        response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        # Das Backend liefert nur JSON und Dateien (Bilder/PDF) – NIE Inline-Skripte.
        # Eine strikte CSP verhindert u.a. Script-Ausführung in hochgeladenen SVGs,
        # ohne JSON-Antworten zu beeinflussen.
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; "
            "font-src 'self'; script-src 'none'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'"
        )
        if not settings.DEBUG:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

app.add_middleware(SecurityHeadersMiddleware)

# CORS Middleware - Eingeschränkte Methods für bessere Sicherheit
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "Accept", "Origin", "X-Requested-With", "X-Partner-Token"],
    expose_headers=["Content-Disposition"],  # Für Datei-Downloads
)

# Globaler Handler fuer unbehandelte Fehler (HTTP 500):
# schickt einen gedrosselten Telegram-Alert und liefert eine generische 500-Antwort.
# HTTPException/Validierungsfehler haben eigene Handler und loesen KEINEN Alert aus.
from fastapi.responses import JSONResponse


@app.exception_handler(Exception)
async def unhandled_exception_alert(request: StarletteRequest, exc: Exception):
    try:
        from app.services.alert_service import notify_exception
        notify_exception(request.method, request.url.path, exc)
    except Exception:
        pass
    logger.error("Unhandled exception on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Internal Server Error"})


# Upload-Verzeichnis erstellen
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

# Static files für Uploads
app.mount("/uploads", StaticFiles(directory=settings.UPLOAD_DIR), name="uploads")

# API Router einbinden
app.include_router(auth.router, prefix=settings.API_V1_PREFIX)
app.include_router(applicants.router, prefix=settings.API_V1_PREFIX)
app.include_router(companies.router, prefix=settings.API_V1_PREFIX)
app.include_router(jobs.router, prefix=settings.API_V1_PREFIX)
app.include_router(applications.router, prefix=settings.API_V1_PREFIX)
app.include_router(documents.router, prefix=settings.API_V1_PREFIX)
app.include_router(generator.router, prefix=settings.API_V1_PREFIX)
app.include_router(admin.router, prefix=settings.API_V1_PREFIX)
app.include_router(blog.router, prefix=settings.API_V1_PREFIX)
app.include_router(account.router, prefix=settings.API_V1_PREFIX)
app.include_router(job_requests.router, prefix=settings.API_V1_PREFIX)
app.include_router(contact.router, prefix=settings.API_V1_PREFIX)
app.include_router(company_members.router, prefix=settings.API_V1_PREFIX)
app.include_router(anabin.router, prefix=settings.API_V1_PREFIX)
app.include_router(interviews.router, prefix=settings.API_V1_PREFIX)
app.include_router(company_requests.router, prefix=settings.API_V1_PREFIX)
app.include_router(sales.router, prefix=settings.API_V1_PREFIX)
app.include_router(facebook.router, prefix=settings.API_V1_PREFIX)
app.include_router(google_auth.router, prefix=settings.API_V1_PREFIX)
app.include_router(files.router, prefix=settings.API_V1_PREFIX)
app.include_router(notifications.router, prefix=settings.API_V1_PREFIX)
app.include_router(ba_scraper.router, prefix=settings.API_V1_PREFIX)
app.include_router(ijp.router, prefix=settings.API_V1_PREFIX)
app.include_router(partner.router, prefix=settings.API_V1_PREFIX)
app.include_router(betrieb_portal.router, prefix=settings.API_V1_PREFIX)
app.include_router(billing.router, prefix=settings.API_V1_PREFIX)
app.include_router(contracts.router, prefix=settings.API_V1_PREFIX)
app.include_router(telegram.router, prefix=settings.API_V1_PREFIX)
app.include_router(insurance.router, prefix=settings.API_V1_PREFIX)
app.include_router(document_fill.router, prefix=settings.API_V1_PREFIX)
app.include_router(ai_assistant.router, prefix=settings.API_V1_PREFIX)
app.include_router(company_ai_assistant.router, prefix=settings.API_V1_PREFIX)
app.include_router(company_ai_assistant.admin_router, prefix=settings.API_V1_PREFIX)
app.include_router(client_errors.router, prefix=settings.API_V1_PREFIX)
app.include_router(admin_mfa.router, prefix=settings.API_V1_PREFIX)
app.include_router(admin_security.router, prefix=settings.API_V1_PREFIX)


@app.get("/")
async def root():
    return {
        "message": "Willkommen beim IJP Portal API",
        "docs": "/docs",
        "version": "1.0.0"
    }


@app.get("/health")
async def health_check():
    return {"status": "healthy"}


# ============ FEEDBACK ENDPOINT ============
from pydantic import BaseModel
from typing import Optional

class FeedbackRequest(BaseModel):
    type: str  # bug, idea, question
    message: str
    page_url: Optional[str] = None
    user_email: Optional[str] = None
    user_agent: Optional[str] = None

@app.post(f"{settings.API_V1_PREFIX}/feedback")
async def submit_feedback(feedback: FeedbackRequest):
    """Empfängt Feedback von Nutzern und sendet es per E-Mail"""
    from app.services.email_service import email_service
    
    type_labels = {
        "bug": "🐛 Fehler",
        "idea": "💡 Verbesserungsvorschlag", 
        "question": "❓ Frage"
    }
    
    subject = f"{type_labels.get(feedback.type, feedback.type)} - JobOn Feedback"
    
    html_content = f"""
    <h2>{type_labels.get(feedback.type, feedback.type)}</h2>
    <p><strong>Nachricht:</strong></p>
    <p style="background: #f5f5f5; padding: 15px; border-radius: 8px;">{feedback.message}</p>
    <hr>
    <p><strong>Seite:</strong> {feedback.page_url or 'Nicht angegeben'}</p>
    <p><strong>User:</strong> {feedback.user_email or 'Anonym'}</p>
    <p><strong>Browser:</strong> {feedback.user_agent[:100] if feedback.user_agent else 'Nicht angegeben'}...</p>
    """
    
    try:
        await email_service.send_email(
            to_email="business@jobon.work",
            subject=subject,
            html_content=html_content
        )
        return {"success": True, "message": "Feedback erhalten"}
    except Exception as e:
        logger.error(f"Feedback email failed: {e}")
        # Trotzdem OK zurückgeben - Frontend hat Fallback
        return {"success": True, "message": "Feedback erhalten (Email-Versand fehlgeschlagen)"}


logger.info("=== APP STARTUP COMPLETE ===")
