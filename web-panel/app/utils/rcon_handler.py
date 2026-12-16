"""
RCON Handler para comunicación con servidor Minecraft
"""

import socket
import struct
import logging
import re
from typing import Dict, Any, Optional, Tuple

logger = logging.getLogger(__name__)


def sanitize_reason(reason: str, limit: int = 200) -> str:
    """Razón de kick/ban: sin caracteres de control, longitud acotada (V32)"""
    return re.sub(r'[\x00-\x1f\x7f]+', ' ', reason or '').strip()[:limit]


# Respuestas de Minecraft 1.20 (verificadas en vivo vía RCON) → resultado (V32)
#   ok:          la acción se aplicó
#   noop:        ya estaba en ese estado (idempotente: tratar como éxito)
#   rejected:    Minecraft la rechazó (jugador offline / inexistente)
#   unavailable: RCON no respondió
_RESPONSES = {
    'kick':   {'ok': ('kicked ',), 'noop': (),
               'rejected': {'no player was found': 'El jugador no está conectado'}},
    'ban':    {'ok': ('banned ',), 'noop': ('already banned',),
               'rejected': {'does not exist': 'Minecraft no reconoce ese jugador'}},
    'pardon': {'ok': ('unbanned ',), 'noop': ("isn't banned",),
               'rejected': {}},
}


def classify_response(action: str, response: Optional[str]) -> Tuple[str, str]:
    """Clasifica la respuesta RCON de kick/ban/pardon → (estado, mensaje)"""
    if response is None:
        return 'unavailable', 'RCON no disponible (¿servidor apagado?)'
    text = response.strip()
    low = text.lower()
    rules = _RESPONSES[action]
    if any(low.startswith(p) for p in rules['ok']):
        return 'ok', text
    if any(m in low for m in rules['noop']):
        return 'noop', text
    for marker, msg in rules['rejected'].items():
        if marker in low:
            return 'rejected', msg
    return 'rejected', text or 'Respuesta vacía del servidor'

# Nombres de jugador válidos (MC): 1-16 chars alfanuméricos/underscore (V28)
PLAYER_NAME_RE = re.compile(r"^\w{1,16}$")


def is_valid_player_name(name: str) -> bool:
    """Salida de comandos (tps, etc.) jamás pasa como nombre de jugador (V28)"""
    return bool(PLAYER_NAME_RE.match(name.strip()))


class RconHandler:
    """Maneja conexión RCON con servidor Minecraft"""
    
    def __init__(self, host: str, port: int = 25575, password: str = ""):
        self.host = host
        self.port = port
        self.password = password
        self.socket = None
        self.authenticated = False
    
    def _recv_exact(self, n: int) -> bytes:
        """Lee exactamente n bytes; TCP puede entregar parcial (V27)"""
        data = b""
        while len(data) < n:
            chunk = self.socket.recv(n - len(data))
            if not chunk:
                break
            data += chunk
        return data

    def _send_packet(self, packet_type: int, payload: str) -> Optional[str]:
        """Envía un paquete RCON y recibe respuesta (byte-exacta, V27)"""
        try:
            if not self.socket:
                self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self.socket.connect((self.host, self.port))
            
            # Construir paquete RCON
            packet_id = 0
            packet_body = struct.pack('<i', packet_id) + struct.pack('<i', packet_type)
            packet_body += payload.encode('utf-8') + b'\x00' * 2
            packet = struct.pack('<i', len(packet_body)) + packet_body
            
            self.socket.sendall(packet)
            
            # Recibir respuesta: header exacto + tamaño válido (V27)
            header = self._recv_exact(4)
            if len(header) < 4:
                raise ConnectionError("RCON response header truncated")
            response_length = struct.unpack('<i', header)[0]
            if not (0 < response_length <= 16 * 1024):
                raise ValueError(f"RCON invalid response length: {response_length}")

            body = self._recv_exact(response_length)
            if len(body) < response_length:
                raise ConnectionError("RCON response body truncated")

            # Cuerpo RCON = id(4) | type(4) | datos; saltar id/type si coincide (V27)
            if len(body) >= 8 and body[:4] == struct.pack('<i', packet_id):
                body = body[8:]

            response = body.decode('utf-8', errors='ignore').rstrip('\x00')
            return response
        except Exception as e:
            logger.error(f"RCON packet error: {e}")
            self.socket = None
            self.authenticated = False
            return None
    
    def authenticate(self) -> bool:
        """Autentica con el servidor RCON"""
        try:
            response = self._send_packet(3, self.password)
            self.authenticated = response is not None
            return self.authenticated
        except Exception as e:
            logger.error(f"RCON authentication failed: {e}")
            return False
    
    def is_connected(self) -> bool:
        """Verifica si está conectado y autenticado"""
        if not self.authenticated:
            return self.authenticate()
        return True
    
    def execute_command(self, command: str) -> Optional[str]:
        """Ejecuta un comando en el servidor"""
        try:
            if not self.is_connected():
                return None
            
            response = self._send_packet(2, command)
            return response
        except Exception as e:
            logger.error(f"Command execution failed: {e}")
            return None
    
    def get_server_info(self) -> Dict[str, Any]:
        """Obtiene información del servidor (online, jugadores, etc)"""
        try:
            if not self.is_connected():
                return {'status': 'offline'}

            response = self.execute_command('list')

            if response:
                online_players, current, max_p = self._parse_list(response)
                return {
                    'status': 'online',
                    'info': response,
                    'currentPlayers': current,
                    'maxPlayers': max_p,
                    'onlinePlayers': online_players,
                    'tps': self.get_tps()
                }
            return {'status': 'offline'}
        except Exception as e:
            logger.error(f"Error getting server info: {e}")
            return {'status': 'offline'}

    def _parse_list(self, response: str):
        """Parsea respuesta de 'list': 'There are X of a max of Y players online: name1, name2'"""
        try:
            m = re.search(r'There are (\d+) of a max(?: of)? (\d+) players online', response, re.IGNORECASE)
            if not m:
                m = re.search(r'(\d+)/(\d+)', response)
            current = int(m.group(1)) if m else 0
            max_p = int(m.group(2)) if m else 20
            players = []
            if ':' in response:
                names_part = response.split(':', 1)[1].strip()
                if names_part:
                    players = [n.strip() for n in names_part.split(',') if n.strip() and is_valid_player_name(n)]
            return players, current, max_p
        except Exception as e:
            logger.error(f"Error parsing list response: {e}")
            return [], 0, 20

    def get_tps(self) -> Optional[float]:
        """Obtiene TPS desde comandos RCON si están disponibles"""
        try:
            if not self.is_connected():
                return None

            for command in ("forge tps", "tps"):
                response = self.execute_command(command)
                if not response:
                    continue

                tps_value = self._parse_tps(response)
                if tps_value is not None:
                    return tps_value
        except Exception as e:
            logger.error(f"Error getting TPS: {e}")
        return None

    def _parse_tps(self, response: str) -> Optional[float]:
        """Extrae un valor de TPS razonable desde la respuesta"""
        try:
            numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", response)]
            candidates = [n for n in numbers if 0 < n <= 20.5]
            if not candidates:
                return None
            return round(candidates[0], 2)
        except Exception as e:
            logger.error(f"Error parsing TPS: {e}")
            return None
    
    def get_memory_usage(self) -> Dict[str, Any]:
        """Obtiene uso de memoria del servidor"""
        try:
            if not self.is_connected():
                return {'error': 'Not connected'}
            
            response = self.execute_command('info')
            return {
                'info': response,
                'timestamp': __import__('datetime').datetime.utcnow().isoformat()
            }
        except Exception as e:
            logger.error(f"Error getting memory: {e}")
            return {'error': str(e)}
    
    def stop_server(self, force: bool = False) -> str:
        """Detiene el servidor"""
        try:
            if force:
                return self.execute_command('stop') or "Stop command sent (force)"
            else:
                self.execute_command('say [PANEL] Server stopping in 10 seconds...')
                return self.execute_command('stop') or "Stop command sent"
        except Exception as e:
            logger.error(f"Error stopping server: {e}")
            return f"Error: {e}"
    
    def restart_server(self, delay: int = 10) -> str:
        """Reinicia el servidor con retraso opcional"""
        try:
            self.execute_command(f'say [PANEL] Server restarting in {delay} seconds...')
            self.execute_command('stop')
            return f"Restart initiated with {delay}s delay"
        except Exception as e:
            logger.error(f"Error restarting server: {e}")
            return f"Error: {e}"
    
    # kick/ban/pardon devuelven la respuesta cruda de Minecraft (None si RCON falla);
    # interpretar con classify_response() — nunca asumir éxito (V32)
    def kick_player(self, player_name: str, reason: str = "Kicked by admin") -> Optional[str]:
        """Expulsa a un jugador"""
        return self.execute_command(f'kick {player_name} {sanitize_reason(reason)}')

    def ban_player(self, player_name: str, reason: str = "Banned by admin") -> Optional[str]:
        """Banea a un jugador"""
        return self.execute_command(f'ban {player_name} {sanitize_reason(reason)}')
    
    def op_player(self, player_name: str) -> str:
        """Da permisos de operador a un jugador"""
        try:
            return self.execute_command(f'op {player_name}') or f"{player_name} opped"
        except Exception as e:
            logger.error(f"Error opping player: {e}")
            return f"Error: {e}"

    def deop_player(self, player_name: str) -> str:
        """Quita permisos de operador a un jugador"""
        try:
            return self.execute_command(f'deop {player_name}') or f"{player_name} deopped"
        except Exception as e:
            logger.error(f"Error deopping player: {e}")
            return f"Error: {e}"

    def unban_player(self, player_name: str) -> Optional[str]:
        """Desbanea a un jugador"""
        return self.execute_command(f'pardon {player_name}')

    def whitelist_add(self, player_name: str) -> str:
        """Añade jugador a whitelist (V20)"""
        try:
            return self.execute_command(f'whitelist add {player_name}') or f"{player_name} whitelisted"
        except Exception as e:
            logger.error(f"Error whitelisting player: {e}")
            return f"Error: {e}"

    def whitelist_remove(self, player_name: str) -> str:
        """Quita jugador de whitelist (V20)"""
        try:
            return self.execute_command(f'whitelist remove {player_name}') or f"{player_name} removed from whitelist"
        except Exception as e:
            logger.error(f"Error removing whitelist: {e}")
            return f"Error: {e}"
    
    def close(self):
        """Cierra la conexión RCON"""
        if self.socket:
            self.socket.close()
            self.socket = None
            self.authenticated = False
