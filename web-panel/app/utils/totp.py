"""
TOTP (RFC 6238) + códigos de recuperación — solo stdlib (V36)

Compatible con Google Authenticator, Aegis, 2FAS, Authy: SHA1, 6 dígitos, paso 30 s.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from typing import Iterable, List, Optional
from urllib.parse import quote, urlencode

DIGITS = 6
PERIOD = 30
_RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # sin 0/o/1/l/i ambiguos


def generate_secret() -> str:
    """Secreto base32 de 160 bits (sin padding)"""
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _decode(secret: str) -> bytes:
    s = secret.strip().replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def code_at(secret: str, step: int, digits: int = DIGITS) -> str:
    """Código HOTP para el contador `step` (RFC 4226 §5.3)"""
    mac = hmac.new(_decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    value = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10 ** digits)).zfill(digits)


def current_step(now: Optional[float] = None) -> int:
    return int((time.time() if now is None else now) // PERIOD)


def verify(secret: str, code: str, last_step: int = -1, now: Optional[float] = None,
           window: int = 1) -> Optional[int]:
    """Valida código con tolerancia ±window pasos (±30 s).

    Devuelve el paso usado (para guardarlo como last_step) o None.
    Rechaza pasos <= last_step: un código no sirve dos veces (anti-replay).
    """
    code = (code or "").strip().replace(" ", "")
    if len(code) != DIGITS or not code.isdigit():
        return None
    base = current_step(now)
    for step in range(base - window, base + window + 1):
        if step <= last_step:
            continue
        if hmac.compare_digest(code_at(secret, step), code):
            return step
    return None


def provisioning_uri(secret: str, account: str, issuer: str) -> str:
    """URI otpauth:// para el QR"""
    label = quote(f"{issuer}:{account}")
    params = urlencode({"secret": secret, "issuer": issuer, "algorithm": "SHA1",
                        "digits": DIGITS, "period": PERIOD})
    return f"otpauth://totp/{label}?{params}"


# ---------- Códigos de recuperación ----------

def normalize_recovery(code: str) -> str:
    return "".join(ch for ch in (code or "").lower() if ch.isalnum())


def hash_recovery(code: str) -> str:
    return hashlib.sha256(normalize_recovery(code).encode()).hexdigest()


def generate_recovery_codes(n: int = 10) -> List[str]:
    """n códigos 'xxxxx-xxxxx' (≈49 bits c/u), un solo uso"""
    codes = []
    for _ in range(n):
        raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    return codes


def match_recovery(code: str, hashes: Iterable[str]) -> Optional[str]:
    """Hash coincidente (para consumirlo) o None — comparación timing-safe"""
    candidate = hash_recovery(code)
    found = None
    for h in hashes:
        if hmac.compare_digest(candidate, h):
            found = h
    return found
