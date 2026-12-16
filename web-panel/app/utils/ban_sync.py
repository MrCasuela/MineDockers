"""
Sincronización de bans: Minecraft (banned-players.json) es la fuente de verdad (V33).
La tabla `bans` del panel es un espejo; si no se puede leer el archivo, se conserva
la última copia conocida y `source` queda en 'panel-cache'.
"""

import json
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

BANNED_PLAYERS_PATH = "/minecraft/server/banned-players.json"
SYNC_TTL = 10  # s; el polling de la UI no relee el archivo en cada request


def _mc_date(value: Optional[str]) -> Optional[str]:
    """'2026-12-16 22:23:48 +0000' → '2026-12-16 22:23:48' (UTC, formato datetime() de SQLite).
    'forever' / vacío / inválido → None."""
    if not value or value == "forever":
        return None
    try:
        dt = datetime.strptime(value, "%Y-%m-%d %H:%M:%S %z")
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def parse_banned_players(text: str) -> List[Dict[str, Any]]:
    """Parsea banned-players.json → filas para la tabla `bans`. Lanza ValueError si es inválido."""
    data = json.loads(text)
    if not isinstance(data, list):
        raise ValueError("banned-players.json no es una lista")
    rows = []
    for entry in data:
        if not isinstance(entry, dict) or not entry.get("uuid") or not entry.get("name"):
            continue
        expires = entry.get("expires") or "forever"
        rows.append({
            "uuid": str(entry["uuid"]).lower(),
            "username": str(entry["name"]),
            "reason": entry.get("reason") or "",
            "banned_by": entry.get("source") or "",
            "banned_at": _mc_date(entry.get("created")),
            "expires_at": _mc_date(expires),
            "is_permanent": 1 if expires == "forever" else 0,
        })
    return rows


class BanSync:
    def __init__(self, db, docker_client, ttl: int = SYNC_TTL):
        self.db = db
        self.docker_client = docker_client
        self.ttl = ttl
        self._lock = threading.Lock()
        self._last_ok = 0.0
        self._last_try = 0.0
        self.source = "panel-cache"

    def sync(self, force: bool = False) -> bool:
        """Copia los bans de Minecraft a la DB. True si la DB refleja el servidor ahora."""
        with self._lock:
            now = time.time()
            if not force and now - self._last_try < self.ttl:
                return self.source == "minecraft"
            self._last_try = now
            text = self.docker_client.read_file(BANNED_PLAYERS_PATH)
            if text is None:
                self.source = "panel-cache"
                return False
            try:
                rows = parse_banned_players(text)
            except ValueError as e:  # JSONDecodeError hereda de ValueError (archivo a medio escribir)
                logger.warning(f"banned-players.json inválido: {e}")
                self.source = "panel-cache"
                return False
            if not self.db.replace_bans(rows):
                self.source = "panel-cache"
                return False
            self._last_ok = now
            self.source = "minecraft"
            return True
