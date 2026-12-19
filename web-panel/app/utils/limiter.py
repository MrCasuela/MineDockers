"""
Bloqueo exponencial de intentos fallidos, persistido en SQLite (V35)

Regla por bucket (scope, key):
  - `max_attempts` fallos → espera base * 2^rondas (1, 2, 4, 8, 16, 32 min… tope 60 min)
  - tras cada espera vuelven a quedar `max_attempts` intentos
  - éxito o 24 h sin fallos → contador a cero

Buckets por petición:
  - (scope, ip)                 → 5 intentos por IP
  - (scope, "internet")         → 20 intentos sumando todas las IPs públicas;
                                   las IPs privadas (LAN) nunca lo consumen ni lo sufren,
                                   así un atacante externo no puede dejar fuera al admin en casa
"""

import ipaddress
import logging
import socket
import threading
import time
from typing import Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

TABLE_SQL = """
CREATE TABLE IF NOT EXISTS auth_attempts (
    scope TEXT NOT NULL,
    key TEXT NOT NULL,
    fails INTEGER NOT NULL DEFAULT 0,
    rounds INTEGER NOT NULL DEFAULT 0,
    locked_until REAL NOT NULL DEFAULT 0,
    last_fail REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (scope, key)
)
"""

INTERNET_KEY = "internet"


def is_private(ip: str) -> bool:
    """LAN / loopback / red Docker → privada. IP inválida → pública (conservador)"""
    try:
        addr = ipaddress.ip_address(ip)
        return addr.is_private or addr.is_loopback or addr.is_link_local
    except ValueError:
        return False


class AttemptLimiter:
    def __init__(self, db, max_attempts: int = 5, global_max: int = 20,
                 base_seconds: int = 60, cap_seconds: int = 3600,
                 reset_after: int = 86400, clock=time.time):
        self.db = db
        self.max_attempts = max_attempts
        self.global_max = global_max
        self.base = base_seconds
        self.cap = cap_seconds
        self.reset_after = reset_after
        self.clock = clock
        self._lock = threading.Lock()
        # Tabla creada por la migración 003 de Database (V21)

    # ---------- helpers ----------

    def _buckets(self, scope: str, ip: str) -> List[Tuple[str, str, int]]:
        buckets = [(scope, ip, self.max_attempts)]
        if not is_private(ip):
            buckets.append((scope, INTERNET_KEY, self.global_max))
        return buckets

    def _row(self, conn, scope: str, key: str) -> Optional[dict]:
        r = conn.execute(
            "SELECT fails, rounds, locked_until, last_fail FROM auth_attempts WHERE scope = ? AND key = ?",
            (scope, key)).fetchone()
        return dict(r) if r else None

    def lock_seconds(self, rounds: int) -> int:
        """Duración de la espera n-ésima (rounds = esperas previas)"""
        return int(min(self.base * (2 ** min(rounds, 30)), self.cap))

    # ---------- API ----------

    def check(self, scope: str, ip: str) -> Dict[str, int]:
        """{'retry_after': s, 'remaining': n}. retry_after > 0 → bloqueado"""
        now = self.clock()
        retry_after, remaining = 0, self.max_attempts
        conn = self.db._connect()
        if not conn:
            return {"retry_after": 0, "remaining": remaining}
        try:
            for b_scope, key, limit in self._buckets(scope, ip):
                row = self._row(conn, b_scope, key)
                if not row or now - row["last_fail"] > self.reset_after:
                    continue
                if row["locked_until"] > now:
                    retry_after = max(retry_after, int(row["locked_until"] - now + 0.999))
                if key == ip:
                    remaining = max(0, limit - row["fails"])
        finally:
            conn.close()
        return {"retry_after": retry_after, "remaining": remaining}

    def fail(self, scope: str, ip: str) -> Dict[str, int]:
        """Registra fallo; devuelve estado tras registrarlo"""
        now = self.clock()
        with self._lock:
            conn = self.db._connect()
            if not conn:
                return {"retry_after": 0, "remaining": 0}
            try:
                conn.execute("BEGIN IMMEDIATE")
                for b_scope, key, limit in self._buckets(scope, ip):
                    row = self._row(conn, b_scope, key) or {"fails": 0, "rounds": 0, "locked_until": 0, "last_fail": 0}
                    if now - row["last_fail"] > self.reset_after:
                        row = {"fails": 0, "rounds": 0, "locked_until": 0, "last_fail": 0}
                    if row["locked_until"] > now:
                        continue  # ya bloqueado: no acumula (el endpoint ni debería llegar aquí)
                    fails, rounds, locked_until = row["fails"] + 1, row["rounds"], row["locked_until"]
                    if fails >= limit:
                        locked_until = now + self.lock_seconds(rounds)
                        rounds += 1
                        fails = 0
                        logger.warning(f"AUTH lockout scope={b_scope} key={key} for {int(locked_until - now)}s")
                    conn.execute(
                        """INSERT INTO auth_attempts (scope, key, fails, rounds, locked_until, last_fail)
                           VALUES (?, ?, ?, ?, ?, ?)
                           ON CONFLICT(scope, key) DO UPDATE SET fails = excluded.fails,
                               rounds = excluded.rounds, locked_until = excluded.locked_until,
                               last_fail = excluded.last_fail""",
                        (b_scope, key, fails, rounds, locked_until, now))
                conn.commit()
            except Exception as e:
                conn.rollback()
                logger.error(f"Limiter fail() error: {e}")
            finally:
                conn.close()
        return self.check(scope, ip)

    def success(self, scope: str, ip: str) -> None:
        """Éxito → contador de esa IP a cero (el bucket global se conserva)"""
        self._delete("DELETE FROM auth_attempts WHERE scope = ? AND key = ?", (scope, ip))

    def clear(self, scopes: Iterable[str]) -> None:
        """Limpia todos los bloqueos de los scopes dados (recuperación con 2FA)"""
        for scope in scopes:
            self._delete("DELETE FROM auth_attempts WHERE scope = ?", (scope,))

    def _delete(self, sql: str, params: tuple) -> None:
        with self._lock:
            conn = self.db._connect()
            if not conn:
                return
            try:
                conn.execute(sql, params)
                conn.commit()
            finally:
                conn.close()


class ClientIP:
    """IP real del cliente (V35).

    Solo confía en X-Forwarded-For si la petición viene de un proxy conocido
    (hosts en PANEL_TRUSTED_PROXY_HOSTS, por defecto el contenedor `frontend`).
    Toma la entrada `hops` desde el final: la que escribió el proxy, no el cliente.
    Peticiones directas (p.ej. :8080) → remote_addr; su X-Forwarded-For se ignora.
    """

    def __init__(self, hosts: Iterable[str], hops: int = 1, ttl: int = 60, resolver=None):
        self.hosts = [h.strip() for h in hosts if h and h.strip()]
        self.hops = max(1, int(hops))
        self.ttl = ttl
        self._resolver = resolver or self._resolve
        self._cache: set = set()
        self._at = 0.0
        self._lock = threading.Lock()

    @staticmethod
    def _resolve(host: str) -> List[str]:
        try:
            return socket.gethostbyname_ex(host)[2]
        except OSError:
            return []

    def trusted(self) -> set:
        with self._lock:
            if time.time() - self._at > self.ttl:
                ips = set()
                for h in self.hosts:
                    ips.update(self._resolver(h))
                self._cache, self._at = ips, time.time()
            return self._cache

    def get(self, remote_addr: Optional[str], xff: Optional[str]) -> str:
        remote = remote_addr or "unknown"
        if not xff or remote not in self.trusted():
            return remote
        chain = [p.strip() for p in xff.split(",") if p.strip()]
        if len(chain) < self.hops:
            return remote
        candidate = chain[-self.hops]
        try:
            ipaddress.ip_address(candidate)
        except ValueError:
            return remote
        return candidate
