#!/usr/bin/env python3
"""
Notfall: 2FA eines Admins zurücksetzen (z.B. Handy verloren UND keine Notfall-Codes).
Beim nächsten Login muss der Admin die 2FA neu einrichten.

Ausführen in der Render-Shell des Backends:
    python scripts/reset_admin_mfa.py admin@example.com
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.core.database import SessionLocal  # noqa: E402
import app.models  # noqa: E402,F401
from app.models.security import AdminMFA  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)
    email = sys.argv[1].strip().lower()
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        if not user or user.role != UserRole.ADMIN:
            print("Kein Admin mit dieser E-Mail gefunden.")
            sys.exit(1)
        n = db.query(AdminMFA).filter(AdminMFA.user_id == user.id).delete()
        db.commit()
        print(f"2FA für {email} zurückgesetzt ({n} Eintrag entfernt). Beim nächsten Login neu einrichten.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
