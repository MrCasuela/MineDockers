"""
Database handler para SQLite (panel web)
"""

import logging
import os
import sqlite3
import threading
import uuid as uuid_lib
from typing import List, Dict, Any, Optional
from datetime import datetime

import requests

logger = logging.getLogger(__name__)

# Schema canónico SQLite (misma definición en database/schema.sql)
SCHEMA = """
CREATE TABLE IF NOT EXISTS players (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid TEXT UNIQUE NOT NULL,
    username TEXT NOT NULL,
    first_join TEXT DEFAULT (datetime('now')),
    last_join TEXT,
    total_playtime INTEGER DEFAULT 0,
    status TEXT DEFAULT 'offline',
    is_op INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS player_stats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id INTEGER NOT NULL,
    kills INTEGER DEFAULT 0,
    deaths INTEGER DEFAULT 0,
    blocks_placed INTEGER DEFAULT 0,
    blocks_broken INTEGER DEFAULT 0,
    distance_traveled INTEGER DEFAULT 0,
    updated_at TEXT,
    FOREIGN KEY (player_id) REFERENCES players(id) ON DELETE CASCADE,
    UNIQUE (player_id)
);

CREATE TABLE IF NOT EXISTS bans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid TEXT NOT NULL,
    username TEXT NOT NULL,
    reason TEXT,
    banned_by TEXT,
    banned_at TEXT DEFAULT (datetime('now')),
    expires_at TEXT,
    is_permanent INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS whitelist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid TEXT UNIQUE NOT NULL,
    username TEXT NOT NULL,
    added_by TEXT,
    added_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS server_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    log_type TEXT NOT NULL,
    message TEXT NOT NULL,
    player_id INTEGER,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (player_id) REFERENCES players(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE INDEX IF NOT EXISTS idx_players_uuid ON players(uuid);
CREATE INDEX IF NOT EXISTS idx_players_username ON players(username);
CREATE INDEX IF NOT EXISTS idx_server_logs_player ON server_logs(player_id);
CREATE INDEX IF NOT EXISTS idx_server_logs_type ON server_logs(log_type);
CREATE INDEX IF NOT EXISTS idx_bans_uuid ON bans(uuid);
"""


# Versionado de migraciones (V21): cada cambio de schema = migration nueva.
# SCHEMA crea el estado base; _run_migrations avanza user_version.
def _migration_001_baseline(conn):
    """Baseline: schema ya creado por SCHEMA; marca versión 1 (V21)"""
    pass


MIGRATIONS = [
    (1, _migration_001_baseline),
]


class Database:
    """Gestiona conexiones y consultas a SQLite"""

    def __init__(self, db_path: str = "/data/minecraft.db", **kwargs):
        # kwargs acepta host/user/password/database legacy — se ignoran
        self.db_path = db_path
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> Optional[sqlite3.Connection]:
        """Abre conexión nueva: WAL + foreign_keys ON (V3, V8)"""
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
            conn = sqlite3.connect(self.db_path, timeout=30, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            return conn
        except Exception as e:
            logger.error(f"SQLite connection failed: {e}")
            return None

    def _init_db(self):
        """Crea schema si la DB no existe (fresh install sin pasos extra) + migraciones (V21)"""
        conn = self._connect()
        if not conn:
            return
        try:
            conn.executescript(SCHEMA)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT DEFAULT (datetime('now'))
                )
            """)
            conn.commit()
            self._run_migrations(conn)
        except Exception as e:
            logger.error(f"Schema init failed: {e}")
        finally:
            conn.close()

    def _run_migrations(self, conn) -> None:
        """Aplica migraciones pendientes en orden; avanza PRAGMA user_version (V21)"""
        try:
            applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
            for version, fn in MIGRATIONS:
                if version in applied:
                    continue
                fn(conn)
                conn.execute("INSERT INTO schema_migrations (version) VALUES (?)", (version,))
                conn.commit()
            conn.execute(f"PRAGMA user_version = {len(MIGRATIONS)}")
            conn.commit()
        except Exception as e:
            logger.error(f"Migration run failed: {e}")

    def is_connected(self) -> bool:
        """Archivo existe + PRAGMA integrity_check ok (V7)"""
        if not os.path.exists(self.db_path):
            return False
        conn = self._connect()
        if not conn:
            return False
        try:
            row = conn.execute("PRAGMA integrity_check").fetchone()
            return bool(row) and row[0] == "ok"
        except Exception as e:
            logger.error(f"Integrity check error: {e}")
            return False
        finally:
            conn.close()

    def execute_query(self, query: str, params: tuple = None) -> List[Dict]:
        """Ejecuta consulta SELECT"""
        with self._lock:
            conn = self._connect()
            if not conn:
                return []
            try:
                cursor = conn.execute(query, params or ())
                rows = [dict(row) for row in cursor.fetchall()]
                cursor.close()
                return rows
            except Exception as e:
                logger.error(f"Query error: {e}")
                return []
            finally:
                conn.close()

    def execute_update(self, query: str, params: tuple = None) -> bool:
        """Ejecuta INSERT, UPDATE o DELETE (escritura serializada V4)"""
        with self._lock:
            conn = self._connect()
            if not conn:
                return False
            try:
                conn.execute(query, params or ())
                conn.commit()
                return True
            except Exception as e:
                logger.error(f"Update error: {e}")
                return False
            finally:
                conn.close()

    # ==================== PLAYERS ====================

    def get_all_players(self) -> List[Dict]:
        """Obtiene lista de todos los jugadores"""
        query = """
            SELECT id, uuid, username AS name, last_join,
                   total_playtime AS playtime, status, first_join AS created_at,
                   is_op
            FROM players
            ORDER BY last_join DESC
        """
        return self.execute_query(query)

    def get_player(self, uuid: str) -> Optional[Dict]:
        """Obtiene detalles de un jugador específico"""
        query = """
            SELECT id, uuid, username AS name, last_join,
                   total_playtime AS playtime, status, first_join AS created_at,
                   is_op
            FROM players
            WHERE uuid = ?
        """
        results = self.execute_query(query, (uuid,))
        return results[0] if results else None

    def get_player_by_name(self, name: str) -> Optional[Dict]:
        """Obtiene un jugador por nombre"""
        query = """
            SELECT id, uuid, username AS name, last_join,
                   total_playtime AS playtime, status, first_join AS created_at,
                   is_op
            FROM players
            WHERE username = ?
        """
        results = self.execute_query(query, (name,))
        return results[0] if results else None

    def set_player_op(self, uuid: str, is_op: bool) -> bool:
        """Actualiza el estado de operador de un jugador"""
        return self.execute_update(
            "UPDATE players SET is_op = ? WHERE uuid = ?",
            (1 if is_op else 0, uuid)
        )

    def _fetch_mojang_uuid(self, name: str) -> Optional[str]:
        """Busca UUID real en la API de Mojang (V14)"""
        try:
            resp = requests.get(
                f"https://api.mojang.com/users/profiles/minecraft/{name}",
                timeout=5,
            )
            if resp.status_code == 200:
                uid = resp.json().get('id')
                if uid and len(uid) == 32:
                    return f"{uid[:8]}-{uid[8:12]}-{uid[12:16]}-{uid[16:20]}-{uid[20:]}"
        except Exception as e:
            logger.debug(f"Mojang API error for {name}: {e}")
        return None

    def _accrue_playtime(self, uuid: str, last_join) -> None:
        """Suma minutos transcurridos desde last_join a total_playtime (V15)"""
        try:
            last = datetime.fromisoformat(str(last_join))
            delta_min = int((datetime.now() - last).total_seconds() // 60)
            if delta_min > 0:
                self.execute_update(
                    "UPDATE players SET total_playtime = total_playtime + ? WHERE uuid = ?",
                    (delta_min, uuid)
                )
        except Exception as e:
            logger.debug(f"Playtime accrue error: {e}")

    def sync_online_players(self, player_names: list) -> None:
        """Marca jugadores de la lista como online y los demás como offline"""
        try:
            names = set(player_names or [])

            # Quienes salen de online: acumular playtime (V15)
            for row in self.execute_query(
                "SELECT uuid, username, last_join FROM players WHERE status = 'online'"
            ):
                if row['username'] not in names:
                    self._accrue_playtime(row['uuid'], row['last_join'])

            self.execute_update("UPDATE players SET status = 'offline' WHERE status = 'online'")
            if not names:
                return
            now = datetime.now()
            for name in names:
                existing = self.get_player_by_name(name)
                if existing:
                    self.execute_update(
                        "UPDATE players SET status = 'online', last_join = ? WHERE username = ?",
                        (now, name)
                    )
                else:
                    # UUID real de Mojang; fallback offline uuid4 (V14)
                    player_uuid = self._fetch_mojang_uuid(name) or str(uuid_lib.uuid4())
                    self.execute_update(
                        "INSERT INTO players (uuid, username, status, first_join, last_join) VALUES (?, ?, 'online', ?, ?)",
                        (player_uuid, name, now, now)
                    )
        except Exception as e:
            logger.error(f"Error syncing online players: {e}")

    def ban_player(self, uuid: str, reason: str = "") -> bool:
        """Marca un jugador como baneado"""
        query = """
            INSERT INTO bans (uuid, username, reason, is_permanent, banned_at)
            SELECT uuid, username, ?, 1, datetime('now') FROM players WHERE uuid = ?
        """
        return self.execute_update(query, (reason, uuid))

    def unban_player(self, uuid: str) -> bool:
        """Desbanea un jugador"""
        return self.execute_update(
            "DELETE FROM bans WHERE uuid = ?", (uuid,)
        )

    # ==================== SETTINGS (V23) ====================

    def get_setting(self, key: str) -> Optional[str]:
        """Lee setting por clave (V23)"""
        rows = self.execute_query("SELECT value FROM settings WHERE key = ?", (key,))
        return rows[0]['value'] if rows else None

    def set_setting(self, key: str, value: str) -> bool:
        """Escribe setting (upsert) (V23)"""
        return self.execute_update(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    # ==================== WHITELIST ====================

    def get_whitelist(self) -> List[Dict]:
        """Lista whitelist (V20)"""
        return self.execute_query(
            "SELECT uuid, username AS name, added_by, added_at FROM whitelist ORDER BY added_at DESC"
        )

    def add_whitelist(self, uuid: str, username: str, added_by: str = "admin") -> bool:
        """Inserta whitelist (V20)"""
        return self.execute_update(
            "INSERT OR IGNORE INTO whitelist (uuid, username, added_by) VALUES (?, ?, ?)",
            (uuid, username, added_by),
        )

    def remove_whitelist(self, uuid: str) -> bool:
        """Elimina whitelist (V20)"""
        return self.execute_update("DELETE FROM whitelist WHERE uuid = ?", (uuid,))

    def resolve_uuid(self, name: str) -> str:
        """UUID real de Mojang con fallback offline uuid4 (V14, V20)"""
        return self._fetch_mojang_uuid(name) or str(uuid_lib.uuid4())

    # ==================== LOGS ====================

    def log_audit(self, action: str, detail: str = "", actor: str = "admin") -> bool:
        """Registra acción administrativa en server_logs, log_type='audit' (V22)"""
        return self.execute_update(
            "INSERT INTO server_logs (log_type, message, created_at) VALUES ('audit', ?, datetime('now'))",
            (f"[{actor}] {action} {detail}".strip(),)
        )

    def get_audit_logs(self, limit: int = 100) -> List[Dict]:
        """Lista acciones administrativas (V22)"""
        query = """
            SELECT created_at AS timestamp, message
            FROM server_logs
            WHERE log_type = 'audit'
            ORDER BY created_at DESC
            LIMIT ?
        """
        return self.execute_query(query, (limit,))

    def get_logs(self, limit: int = 100, log_type: Optional[str] = None) -> List[Dict]:
        """Obtiene logs del servidor (reservado para futuro ingest)"""
        if log_type:
            query = """
                SELECT created_at AS timestamp, log_type AS level, message, log_type
                FROM server_logs
                WHERE log_type = ?
                ORDER BY created_at DESC
                LIMIT ?
            """
            return self.execute_query(query, (log_type, limit))
        query = """
            SELECT created_at AS timestamp, log_type AS level, message, log_type
            FROM server_logs
            ORDER BY created_at DESC
            LIMIT ?
        """
        return self.execute_query(query, (limit,))

    # ==================== BANS ====================

    def get_bans(self) -> List[Dict]:
        """Obtiene lista de bans activos"""
        query = """
            SELECT uuid, username AS name, reason, is_permanent, banned_at
            FROM bans
            WHERE is_permanent = 1 OR expires_at > datetime('now')
            ORDER BY banned_at DESC
        """
        return self.execute_query(query)

    def close(self):
        """Conexiones por request — nada persistente que cerrar"""
        logger.info("Database (sqlite): close no-op")