"""
Estado de acceso público (Duck DNS) para el panel (V31).
- status(): dominio, IP que resuelve el DNS, IP pública real, contenedor actualizador.
- check(): prueba de alcance desde internet vía api.mcsrvstat.us (solo bajo demanda).
"""

import logging
import re
import socket
import time
from typing import Any, Dict, Optional

import requests

logger = logging.getLogger(__name__)

SUBDOMAIN_RE = re.compile(r'^[a-z0-9-]{1,63}$')
PUBLIC_IP_URL = "https://api.ipify.org"
MCSRVSTAT_URL = "https://api.mcsrvstat.us/3/{host}"
USER_AGENT = "MineDockers-panel/2.0"
PUBLIC_IP_TTL = 300   # s; evita spamear ipify con el polling del dashboard
CHECK_TTL = 60        # s; mcsrvstat también cachea en su lado


class NetworkInfo:
    def __init__(self, subdomain: str, docker_client, updater_container: str = "minecraft-duckdns"):
        sub = (subdomain or "").strip().lower()
        self.subdomain = sub if SUBDOMAIN_RE.match(sub) else ""
        self.docker_client = docker_client
        self.updater_container = updater_container
        self._public_ip: Optional[str] = None
        self._public_ip_at = 0.0
        self._check: Optional[Dict[str, Any]] = None
        self._check_at = 0.0

    @property
    def domain(self) -> str:
        return f"{self.subdomain}.duckdns.org" if self.subdomain else ""

    def _resolve(self) -> Optional[str]:
        try:
            return socket.gethostbyname(self.domain)
        except OSError as e:
            logger.warning(f"DNS resolve {self.domain} failed: {e}")
            return None

    def _get_public_ip(self) -> Optional[str]:
        if self._public_ip and time.time() - self._public_ip_at < PUBLIC_IP_TTL:
            return self._public_ip
        try:
            r = requests.get(PUBLIC_IP_URL, timeout=5, headers={"User-Agent": USER_AGENT})
            r.raise_for_status()
            ip = r.text.strip()
            socket.inet_aton(ip)  # valida IPv4
            self._public_ip, self._public_ip_at = ip, time.time()
            return ip
        except Exception as e:
            logger.warning(f"Public IP lookup failed: {e}")
            return self._public_ip

    def status(self) -> Dict[str, Any]:
        if not self.subdomain:
            return {"configured": False}
        resolved = self._resolve()
        public = self._get_public_ip()
        return {
            "configured": True,
            "domain": self.domain,
            "resolved_ip": resolved,
            "public_ip": public,
            "dns_ok": bool(resolved and public and resolved == public),
            "updater": self.docker_client.get_container_status(self.updater_container),
        }

    def check(self) -> Dict[str, Any]:
        """Ping Minecraft desde fuera de la red (mcsrvstat). Cache CHECK_TTL."""
        if not self.subdomain:
            return {"configured": False}
        if self._check and time.time() - self._check_at < CHECK_TTL:
            return {**self._check, "cached": True}
        r = requests.get(
            MCSRVSTAT_URL.format(host=self.domain),
            timeout=15,
            headers={"User-Agent": USER_AGENT},
        )
        r.raise_for_status()
        data = r.json()
        players = data.get("players") or {}
        motd = data.get("motd") or {}
        result = {
            "configured": True,
            "domain": self.domain,
            "online": bool(data.get("online")),
            "ip": data.get("ip"),
            "port": data.get("port"),
            "version": data.get("version"),
            "players_online": players.get("online"),
            "players_max": players.get("max"),
            "motd": " ".join(motd.get("clean") or []),
            "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        self._check, self._check_at = result, time.time()
        return {**result, "cached": False}
