"""
Auth handler: JWT stateless, admin único vía .env
"""

import hmac
import hashlib
import logging
import os
import secrets
import time
from functools import wraps
from typing import Optional

import jwt

logger = logging.getLogger(__name__)

PBKDF2_ITERATIONS = 100_000


def hash_password(password: str) -> str:
    """Hash pbkdf2-sha256 con salt aleatorio: 'salt:hash' (V23)"""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PBKDF2_ITERATIONS)
    return f"{salt}:{digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Verifica password contra 'salt:hash' pbkdf2 (V23)"""
    try:
        salt, digest = stored.split(":", 1)
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PBKDF2_ITERATIONS)
        return hmac.compare_digest(candidate.hex(), digest)
    except Exception:
        return False

# Placeholders de contraseñas que deben saltar warning (V18)
PLACEHOLDER_PASSWORDS = {
    "changeme",
    "segura123",
    "tu_contraseña_rcon_segura",
    "root_password_muy_segura",
    "user_password_muy_segura",
    "cambia_esta_password",
}


def is_placeholder(value: Optional[str]) -> bool:
    """Detecta secretos placeholder (V18)"""
    if not value:
        return True
    return value.strip().lower() in PLACEHOLDER_PASSWORDS


class AuthManager:
    """Maneja login, emisión y verificación de tokens JWT"""

    def __init__(
        self,
        username: Optional[str] = None,
        password: Optional[str] = None,
        secret: Optional[str] = None,
        ttl: Optional[int] = None,
        enabled: Optional[bool] = None,
    ):
        self.username = username if username is not None else os.getenv("PANEL_ADMIN_USER", "admin")
        self.password = password if password is not None else os.getenv("PANEL_ADMIN_PASSWORD", "")
        self.secret = secret if secret is not None else os.getenv("PANEL_SECRET_KEY", "")
        try:
            self.ttl = int(ttl) if ttl is not None else int(os.getenv("PANEL_TOKEN_TTL", "43200"))
        except ValueError:
            self.ttl = 43200
        self.enabled = enabled if enabled is not None else os.getenv("PANEL_ENABLE_AUTH", "true").lower() != "false"

        # intentos fallidos por cliente: {ip: [timestamps]}
        self._attempts: dict = {}
        # password hash persistido en DB (settings) — override de env (V23)
        self._stored_hash: Optional[str] = None

    def load_stored_hash(self, stored_hash: Optional[str]) -> None:
        """Carga hash persistido (settings de DB); env queda como bootstrap (V23)"""
        self._stored_hash = stored_hash or None

    def set_password(self, new_password: str) -> None:
        """Rota password a hash pbkdf2 persistido (V23)"""
        self._stored_hash = hash_password(new_password)

    @property
    def configured(self) -> bool:
        """Auth usable: requiere secret + password (env o hash persistido, V23)"""
        return bool(self.secret and (self._stored_hash or self.password))

    def warn_if_placeholder(self) -> None:
        """Log warning si secretos son placeholders (V18)"""
        if is_placeholder(self.password):
            logger.warning("SECURITY: PANEL_ADMIN_PASSWORD es placeholder/vacía — cámbiala en .env")
        if is_placeholder(self.secret):
            logger.warning("SECURITY: PANEL_SECRET_KEY es placeholder/vacía — usa una clave aleatoria larga")

    def check_password(self, password: str) -> bool:
        """Hash persistido si existe (V23); si no, comparación timing-safe con env (V10)"""
        if self._stored_hash:
            return verify_password(password, self._stored_hash)
        if not self.password:
            return False
        return hmac.compare_digest(password, self.password)

    def is_locked(self, client: str) -> bool:
        """Lockout: 5 fallos en 5 minutos por cliente (V10)"""
        now = time.time()
        recent = [t for t in self._attempts.get(client, []) if now - t < 300]
        self._attempts[client] = recent
        return len(recent) >= 5

    def register_failure(self, client: str) -> None:
        """Registra un intento fallido"""
        self._attempts.setdefault(client, [])
        self._attempts[client].append(time.time())

    def issue_token(self, username: str) -> str:
        """Emite token JWT firmado (V9)"""
        now = int(time.time())
        payload = {"sub": username, "iat": now, "exp": now + self.ttl}
        return jwt.encode(payload, self.secret, algorithm="HS256")

    def verify_token(self, token: str) -> Optional[str]:
        """Verifica token; devuelve subject o None (V9)"""
        try:
            payload = jwt.decode(token, self.secret, algorithms=["HS256"])
            return payload.get("sub")
        except jwt.PyJWTError:
            return None

    def enforce(self) -> Optional[tuple]:
        """Middleware: valida el header Authorization Bearer.

        Devuelve None si pasa; (json, status) si 401.
        """
        if not self.enabled or not self.configured:
            return None

        from flask import jsonify, request

        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return jsonify({"error": "Unauthorized"}), 401

        token = header[len("Bearer "):]
        if self.verify_token(token) is None:
            return jsonify({"error": "Unauthorized"}), 401

        return None


def require_auth(auth_manager: AuthManager):
    """Decorator: protege endpoints del panel (V9)"""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            denied = auth_manager.enforce()
            if denied:
                return denied
            return fn(*args, **kwargs)

        return wrapper

    return decorator