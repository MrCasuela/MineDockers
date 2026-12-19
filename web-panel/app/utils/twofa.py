"""
2FA TOTP del admin, persistido en settings (V36)

Uso: proteger cambio de contraseña, recuperación por "olvidé mi contraseña"
y desactivación del propio 2FA. El login sigue siendo usuario + contraseña.

Claves en settings (nunca salen en backups, ver BackupHandler):
  totp_secret      secreto activo (base32)
  totp_pending     secreto en alta, aún sin confirmar
  totp_last_step   último paso TOTP aceptado (anti-replay)
  totp_recovery    JSON con hashes sha256 de códigos de recuperación
"""

import json
import threading
from typing import Dict, List, Optional

from utils import totp

KEYS = ("totp_secret", "totp_pending", "totp_last_step", "totp_recovery")


class TwoFactor:
    def __init__(self, db, issuer: str = "MC Panel"):
        self.db = db
        self.issuer = issuer
        self._lock = threading.Lock()

    # ---------- estado ----------

    def _get(self, key: str) -> Optional[str]:
        return self.db.get_setting(key)

    def _recovery_hashes(self) -> List[str]:
        try:
            return list(json.loads(self._get("totp_recovery") or "[]"))
        except ValueError:
            return []

    @property
    def enabled(self) -> bool:
        return bool(self._get("totp_secret"))

    def status(self) -> Dict:
        return {"enabled": self.enabled, "recovery_remaining": len(self._recovery_hashes()) if self.enabled else 0}

    # ---------- alta ----------

    def begin_setup(self, account: str) -> Dict[str, str]:
        """Genera secreto pendiente; no reemplaza el activo hasta confirmar"""
        secret = totp.generate_secret()
        self.db.set_setting("totp_pending", secret)
        return {"secret": secret, "otpauth_uri": totp.provisioning_uri(secret, account, self.issuer)}

    def confirm_setup(self, code: str) -> Optional[List[str]]:
        """Activa el secreto pendiente si el código es válido; devuelve códigos de recuperación"""
        with self._lock:
            pending = self._get("totp_pending")
            if not pending:
                return None
            step = totp.verify(pending, code)
            if step is None:
                return None
            codes = totp.generate_recovery_codes()
            self.db.set_setting("totp_secret", pending)
            self.db.set_setting("totp_last_step", str(step))
            self.db.set_setting("totp_recovery", json.dumps([totp.hash_recovery(c) for c in codes]))
            self.db.execute_update("DELETE FROM settings WHERE key = 'totp_pending'")
            return codes

    # ---------- verificación ----------

    def verify(self, code: str, allow_recovery: bool = True) -> Optional[str]:
        """'totp' | 'recovery' si el código vale (y lo consume), None si no"""
        with self._lock:
            secret = self._get("totp_secret")
            if not secret:
                return None
            try:
                last = int(self._get("totp_last_step") or -1)
            except ValueError:
                last = -1
            step = totp.verify(secret, code, last_step=last)
            if step is not None:
                self.db.set_setting("totp_last_step", str(step))
                return "totp"
            if allow_recovery:
                hashes = self._recovery_hashes()
                used = totp.match_recovery(code, hashes)
                if used:
                    hashes.remove(used)
                    self.db.set_setting("totp_recovery", json.dumps(hashes))
                    return "recovery"
            return None

    def regenerate_recovery(self) -> List[str]:
        codes = totp.generate_recovery_codes()
        self.db.set_setting("totp_recovery", json.dumps([totp.hash_recovery(c) for c in codes]))
        return codes

    def disable(self) -> None:
        placeholders = ",".join("?" for _ in KEYS)
        self.db.execute_update(f"DELETE FROM settings WHERE key IN ({placeholders})", KEYS)
