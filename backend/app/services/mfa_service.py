"""
TOTP (RFC 6238) für die Zwei-Faktor-Anmeldung der Admins – ohne Zusatzbibliothek.
Kompatibel mit Google Authenticator, Microsoft Authenticator, 1Password, Authy usw.
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from typing import List, Optional, Tuple
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings

STEP_SECONDS = 30
DIGITS = 6
ISSUER = "JobOn Admin"


def _fernet() -> Fernet:
    # Eigener Schlüssel, abgeleitet aus SECRET_KEY (bei Änderung des SECRET_KEY
    # müssen Admins die 2FA neu einrichten -> scripts/reset_admin_mfa.py).
    key = hashlib.sha256(("admin-mfa:" + settings.SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def encrypt_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def decrypt_secret(token: str) -> Optional[str]:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return None


def _code_at(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10 ** DIGITS)).zfill(DIGITS)


def verify_totp(secret: str, code: str, last_used_step: Optional[int], now: Optional[float] = None) -> Optional[int]:
    """Prüft den Code (±1 Zeitschritt Toleranz). Gibt den akzeptierten Zeitschritt
    zurück oder None. Bereits verwendete Zeitschritte werden abgelehnt (Replay-Schutz)."""
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(code) != DIGITS:
        return None
    current = int((now if now is not None else time.time()) // STEP_SECONDS)
    for step in (current - 1, current, current + 1):
        if last_used_step is not None and step <= last_used_step:
            continue
        if hmac.compare_digest(_code_at(secret, step), code):
            return step
    return None


def otpauth_uri(secret: str, account: str) -> str:
    label = quote(f"{ISSUER}:{account}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER)}&algorithm=SHA1&digits={DIGITS}&period={STEP_SECONDS}"


def _hash_backup(code: str) -> str:
    norm = "".join(ch for ch in code.upper() if ch.isalnum())
    return hashlib.sha256(("admin-mfa-backup:" + settings.SECRET_KEY + ":" + norm).encode()).hexdigest()


def new_backup_codes(n: int = 10) -> Tuple[List[str], List[str]]:
    """Erzeugt n Notfall-Codes (Klartext für die einmalige Anzeige, Hashes zum Speichern)."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    plain = []
    for _ in range(n):
        raw = "".join(secrets.choice(alphabet) for _ in range(10))
        plain.append(f"{raw[:5]}-{raw[5:]}")
    return plain, [_hash_backup(c) for c in plain]


def consume_backup_code(hashes: Optional[List[str]], code: str) -> Optional[List[str]]:
    """Gibt die verbleibenden Hashes zurück, wenn der Code gültig war, sonst None."""
    if not hashes or not code:
        return None
    h = _hash_backup(code)
    for stored in hashes:
        if hmac.compare_digest(stored, h):
            return [x for x in hashes if x != stored]
    return None
