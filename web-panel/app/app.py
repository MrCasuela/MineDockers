"""
Minecraft Server Panel - Flask Backend API v2.0
Maneja estadísticas del servidor, logs, jugadores y control remoto RCON
"""

from flask import Flask, jsonify, request
from flask_cors import CORS
import os
import sys
import hmac
import logging
from datetime import datetime
from dotenv import load_dotenv

# Importar módulos personalizados
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from utils.database import Database
from utils.rcon_handler import RconHandler, classify_response, sanitize_reason
from utils.server_stats import ServerStats
from utils.backup_handler import BackupHandler
from utils.docker_client import DockerClient
from utils.auth import AuthManager, is_placeholder, needs_rehash, hash_password
from utils.limiter import AttemptLimiter, ClientIP
from utils.twofa import TwoFactor
from utils.alerting import AlertManager
from utils.network import NetworkInfo
from utils.ban_sync import BanSync

# Configuración
load_dotenv()
app = Flask(__name__)

# CORS restringido: orígenes desde env o solo same-origin (V19)
_allowed_origins = os.getenv('PANEL_ALLOWED_ORIGINS', '')
if _allowed_origins:
    CORS(app, origins=[o.strip() for o in _allowed_origins.split(',') if o.strip()])
else:
    CORS(app, resources={r"/api/*": {"origins": []}})

# Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Autenticación del panel (V9, V10, V18)
auth = AuthManager()
auth.warn_if_placeholder()

# Inicializar módulos
db = Database(
    db_path=os.getenv('DB_PATH', '/data/minecraft.db'),
    # Mismo valor que el servidor: false = no premium → UUIDs offline (V34)
    online_mode=os.getenv('ONLINE_MODE', 'true').strip().lower() != 'false',
)

rcon = RconHandler(
    host=os.getenv('MC_HOST', 'minecraft'),
    port=int(os.getenv('RCON_PORT', 25575)),
    password=os.getenv('RCON_PASSWORD', '')
)

if is_placeholder(rcon.password):
    logger.warning("SECURITY: RCON_PASSWORD es placeholder/vacía — cámbiala en .env (V18)")

server_stats = ServerStats(db, rcon)
backup_handler = BackupHandler(os.getenv('BACKUP_DIR', '/backups'))
docker_client = DockerClient()
network = NetworkInfo(os.getenv('DUCKDNS_SUBDOMAIN', ''), docker_client)
# Bans espejo de banned-players.json de Minecraft (V33)
ban_sync = BanSync(db, docker_client)

# Password persistido en DB (V23): override de env; env queda como bootstrap
auth.load_stored_hash(db.get_setting('panel_password_hash'))
auth.load_token_version(db.get_setting('token_version'))

# Bloqueo exponencial persistente (V35) + IP real solo vía proxy de confianza
limiter = AttemptLimiter(db)
client_ip = ClientIP(
    hosts=os.getenv('PANEL_TRUSTED_PROXY_HOSTS', 'frontend').split(','),
    hops=int(os.getenv('PANEL_TRUSTED_PROXY_HOPS', '1') or 1),
)
# 2FA TOTP para cambio/recuperación de contraseña (V36)
twofa = TwoFactor(db, issuer=os.getenv('PANEL_TOTP_ISSUER', 'MC Panel'))

# Alertas: webhook en transición down/recover (V24); off si ALERT_WEBHOOK_URL vacío
alert_manager = AlertManager(
    webhook_url=os.getenv('ALERT_WEBHOOK_URL', ''),
    interval=int(os.getenv('ALERT_INTERVAL', '60') or 60),
    title=os.getenv('ALERT_TITLE', 'MC Panel'),
)
if alert_manager.enabled:
    alert_manager.start(docker_client.is_container_running)


# ==================== AUTH ====================

@app.before_request
def _enforce_auth():
    """Protege todo /api/* salvo /health y /api/login (V9)"""
    if not request.path.startswith('/api/'):
        return
    if request.path in ('/api/login', '/api/me', '/api/logout', '/api/auth/recover'):
        return
    return auth.enforce()


def _audit(action: str, detail: str = ""):
    """Registra acción admin con actor del token (V22)"""
    try:
        actor = 'admin'
        header = request.headers.get('Authorization', '')
        if header.startswith('Bearer '):
            actor = auth.verify_token(header[len('Bearer '):]) or 'admin'
        db.log_audit(action, detail, actor=actor)
    except Exception as e:
        logger.error(f"Audit log failed: {e}")


def _audit_anon(action: str, detail: str = ""):
    """Audit de eventos sin sesión (login/recuperación)"""
    try:
        db.log_audit(action, detail, actor='anon')
    except Exception as e:
        logger.error(f"Audit log failed: {e}")


def _ip() -> str:
    return client_ip.get(request.remote_addr, request.headers.get('X-Forwarded-For'))


def _locked_response(state: dict):
    """429 + Retry-After con la espera exponencial restante (V26, V35)"""
    wait = state['retry_after']
    minutes = max(1, -(-wait // 60))
    response = jsonify({
        'error': f'Demasiados intentos fallidos. Espera {minutes} min.',
        'retry_after': wait,
    })
    response.headers['Retry-After'] = str(wait)
    return response, 429


def _guarded(scope: str):
    """Estado del bucket; devuelve respuesta 429 si está bloqueado"""
    state = limiter.check(scope, _ip())
    if state['retry_after'] > 0:
        return state, _locked_response(state)
    return state, None


def _failed(scope: str, status: int, message: str):
    """Registra fallo y responde con intentos restantes o 429 si recién se bloqueó"""
    state = limiter.fail(scope, _ip())
    if state['retry_after'] > 0:
        return _locked_response(state)
    return jsonify({'error': message, 'remaining': state['remaining']}), status


def _store_password(new_password: str) -> None:
    """Rota hash + invalida todas las sesiones (V23, V37)"""
    auth.set_password(new_password)
    db.set_setting('panel_password_hash', auth.stored_hash)
    db.set_setting('token_version', str(auth.bump_token_version()))


@app.route('/api/login', methods=['POST'])
def login():
    """Autentica admin y emite token JWT (V9, V10, V35)"""
    data = request.get_json(silent=True) or {}
    username = data.get('username', '')
    password = data.get('password', '')

    if not auth.enabled or not auth.configured:
        return jsonify({'error': 'Autenticación no configurada (PANEL_ADMIN_PASSWORD / PANEL_SECRET_KEY en .env)'}), 503

    _, locked = _guarded('login')
    if locked:
        return locked

    if hmac.compare_digest(str(username), auth.username) and auth.check_password(password):
        limiter.success('login', _ip())
        if needs_rehash(auth.stored_hash):
            # migra hash legacy a 600k iteraciones sin cambiar la contraseña (V35)
            auth.load_stored_hash(hash_password(password))
            db.set_setting('panel_password_hash', auth.stored_hash)
        token = auth.issue_token(username)
        return jsonify({
            'token': token,
            'username': username,
            'expires_in': auth.ttl
        }), 200

    _audit_anon("auth.login_failed", f"ip={_ip()}")
    return _failed('login', 401, 'Credenciales inválidas')


@app.route('/api/me', methods=['GET'])
def me():
    """Devuelve el usuario autenticado (V9)"""
    header = request.headers.get('Authorization', '')
    if not header.startswith('Bearer '):
        return jsonify({'error': 'Unauthorized'}), 401
    user = auth.verify_token(header[len('Bearer '):])
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    return jsonify({'username': user}), 200


@app.route('/api/logout', methods=['POST'])
def logout():
    """JWT stateless: el cliente descarta el token (V9)"""
    return jsonify({'message': 'Sesión cerrada'}), 200


def _new_password_error(new_password: str):
    if not isinstance(new_password, str) or len(new_password) < 8:
        return jsonify({'error': 'La nueva contraseña debe tener al menos 8 caracteres'}), 400
    if len(new_password) > 256:
        return jsonify({'error': 'Contraseña demasiado larga'}), 400
    return None


@app.route('/api/settings/password', methods=['POST'])
def change_password():
    """Cambia password: actual + código 2FA si está activo (V23, V36). Cierra otras sesiones (V37)"""
    data = request.get_json(silent=True) or {}
    current = data.get('current', '')
    new_password = data.get('new_password', '')
    code = str(data.get('code', '') or '')

    if not auth.enabled or not auth.configured:
        return jsonify({'error': 'Autenticación no configurada'}), 503
    invalid = _new_password_error(new_password)
    if invalid:
        return invalid
    _, locked = _guarded('password')
    if locked:
        return locked
    # 403 (no 401): un fallo aquí no debe cerrar la sesión en el frontend
    if not auth.check_password(current):
        return _failed('password', 403, 'Contraseña actual incorrecta')
    if twofa.enabled and not twofa.verify(code):
        return _failed('password', 403, 'Código 2FA inválido')

    limiter.success('password', _ip())
    _store_password(new_password)
    _audit("settings.password_changed", "password rotated; sessions revoked")
    return jsonify({
        'message': 'Contraseña actualizada. Las demás sesiones se cerraron.',
        'token': auth.issue_token(auth.username),
        'expires_in': auth.ttl,
    }), 200


@app.route('/api/auth/recover', methods=['POST'])
def recover_password():
    """Olvidé mi contraseña: usuario + código TOTP o de recuperación (V36)"""
    data = request.get_json(silent=True) or {}
    username = str(data.get('username', '') or '')
    code = str(data.get('code', '') or '')
    new_password = data.get('new_password', '')

    if not auth.enabled or not auth.configured:
        return jsonify({'error': 'Autenticación no configurada'}), 503
    invalid = _new_password_error(new_password)
    if invalid:
        return invalid
    _, locked = _guarded('recover')
    if locked:
        return locked

    # Mismo mensaje para usuario malo / código malo / 2FA no activado (sin oráculo)
    user_ok = hmac.compare_digest(username, auth.username)
    method = twofa.verify(code) if user_ok else None
    if not method:
        _audit_anon("auth.recover_failed", f"ip={_ip()}")
        return _failed('recover', 403,
                       'Usuario o código inválido. Si no activaste 2FA, usa el comando de recuperación por terminal.')

    limiter.clear(('login', 'recover', 'password'))
    _store_password(new_password)
    _audit_anon("auth.password_recovered", f"via={method} ip={_ip()}")
    return jsonify({'message': 'Contraseña restablecida. Inicia sesión con la nueva.',
                    'recovery_remaining': twofa.status()['recovery_remaining']}), 200


# ---------- 2FA (V36) ----------

@app.route('/api/auth/2fa', methods=['GET'])
def twofa_status():
    return jsonify(twofa.status()), 200


@app.route('/api/auth/2fa/setup', methods=['POST'])
def twofa_setup():
    """Paso 1 del alta: exige contraseña; devuelve secreto + QR (SVG)"""
    data = request.get_json(silent=True) or {}
    _, locked = _guarded('password')
    if locked:
        return locked
    if not auth.check_password(data.get('password', '')):
        return _failed('password', 403, 'Contraseña incorrecta')
    if twofa.enabled:
        return jsonify({'error': '2FA ya está activo. Desactívalo primero para cambiar de dispositivo.'}), 409
    limiter.success('password', _ip())
    info = twofa.begin_setup(auth.username)
    try:
        import qrcode
        import qrcode.image.svg
        img = qrcode.make(info['otpauth_uri'], image_factory=qrcode.image.svg.SvgPathImage, box_size=8)
        info['qr_svg'] = img.to_string(encoding='unicode')
    except Exception as e:
        logger.warning(f"QR no disponible: {e}")
        info['qr_svg'] = None
    return jsonify(info), 200


@app.route('/api/auth/2fa/enable', methods=['POST'])
def twofa_enable():
    """Paso 2 del alta: confirma con un código; entrega códigos de recuperación (una vez)"""
    data = request.get_json(silent=True) or {}
    _, locked = _guarded('2fa')
    if locked:
        return locked
    codes = twofa.confirm_setup(str(data.get('code', '') or ''))
    if not codes:
        return _failed('2fa', 403, 'Código inválido. Revisa la hora del teléfono e inténtalo de nuevo.')
    limiter.success('2fa', _ip())
    _audit("auth.2fa_enabled")
    return jsonify({'recovery_codes': codes}), 200


def _password_and_code(scope: str):
    """Valida contraseña + código 2FA (operaciones sensibles sobre el propio 2FA)"""
    data = request.get_json(silent=True) or {}
    _, locked = _guarded(scope)
    if locked:
        return locked
    if not twofa.enabled:
        return jsonify({'error': '2FA no está activo'}), 409
    if not auth.check_password(data.get('password', '')):
        return _failed(scope, 403, 'Contraseña incorrecta')
    if not twofa.verify(str(data.get('code', '') or '')):
        return _failed(scope, 403, 'Código 2FA inválido')
    limiter.success(scope, _ip())
    return None


@app.route('/api/auth/2fa/disable', methods=['POST'])
def twofa_disable():
    denied = _password_and_code('2fa')
    if denied:
        return denied
    twofa.disable()
    _audit("auth.2fa_disabled")
    return jsonify({'message': '2FA desactivado'}), 200


@app.route('/api/auth/2fa/recovery-codes', methods=['POST'])
def twofa_regenerate():
    denied = _password_and_code('2fa')
    if denied:
        return denied
    codes = twofa.regenerate_recovery()
    _audit("auth.2fa_recovery_regenerated")
    return jsonify({'recovery_codes': codes}), 200


# ==================== HEALTH & INFO ====================

@app.route('/', methods=['GET'])
@app.route('/health', methods=['GET'])
def health_check():
    """Verifica el estado del panel y sus conexiones"""
    status = {
        'status': 'ok',
        'timestamp': datetime.utcnow().isoformat(),
        'version': '2.0.0',
        'connections': {
            'database': db.is_connected(),
            'rcon': rcon.is_connected()
        }
    }
    return jsonify(status), 200 if status['connections']['database'] else 503



# ==================== SERVER STATS ====================

@app.route('/api/server/stats', methods=['GET'])
def get_server_stats():
    """Obtiene estadísticas del servidor"""
    try:
        stats = server_stats.get_stats()
        return jsonify(stats), 200
    except Exception as e:
        logger.error(f"Error getting server stats: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/server/info', methods=['GET'])
def get_server_info():
    """Retorna info estática del servidor: versiones desde env"""
    return jsonify({
        'mc_version': os.getenv('MC_VERSION', 'unknown'),
        'forge_version': os.getenv('FORGE_VERSION', 'unknown'),
        'server_port': os.getenv('MC_PORT', '25565'),
        'rcon_port': os.getenv('MC_RCON_PORT', '25575'),
    }), 200


@app.route('/api/server/status', methods=['GET'])
def get_server_status():
    """Obtiene estado actual del servidor (online/offline, jugadores, etc)"""
    try:
        status = rcon.get_server_info()
        online_players = status.get('onlinePlayers', []) if status.get('status') == 'online' else []
        db.sync_online_players(online_players)
        return jsonify(status), 200
    except Exception as e:
        logger.error(f"Error getting server status: {e}")
        return jsonify({'error': str(e), 'status': 'offline'}), 200


@app.route('/api/server/memory', methods=['GET'])
def get_server_memory():
    """Obtiene uso de memoria del servidor"""
    try:
        memory = docker_client.get_memory_usage()
        if memory:
            return jsonify(memory), 200

        fallback = rcon.get_memory_usage()
        return jsonify(fallback), 200
    except Exception as e:
        logger.error(f"Error getting memory: {e}")
        return jsonify({'error': str(e)}), 500


# ==================== SERVER CONTROL ====================

@app.route('/api/server/start', methods=['POST'])
def start_server():
    """Inicia el servidor (requiere docker-compose)"""
    try:
        container_status = docker_client.start_container()
        _audit("server.start", f"status={container_status}")
        response = {'message': 'Server start initiated'}
        if container_status:
            response['container'] = container_status
        return jsonify(response), 200
    except Exception as e:
        logger.error(f"Error starting server: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/server/stop', methods=['POST'])
def stop_server():
    """Detiene el servidor gracefully"""
    try:
        force = request.json.get('force', False) if request.is_json else False
        result = rcon.stop_server(force=force)
        container_status = docker_client.stop_container(timeout=30)
        _audit("server.stop", f"force={force}")
        response = {
            'message': 'Server stop initiated',
            'result': result,
        }
        if container_status:
            response['container'] = container_status
        return jsonify(response), 200
    except Exception as e:
        logger.error(f"Error stopping server: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/server/restart', methods=['POST'])
def restart_server():
    """Reinicia el servidor: RCON stop → wait → docker start (V17)"""
    import time
    try:
        try:
            delay = int(request.json.get('delay', 10)) if request.is_json else 10
        except (TypeError, ValueError):
            delay = 10
        delay = max(5, min(delay, 60))  # clamp 5-60 (V26)
        result = rcon.restart_server(delay=delay)
        time.sleep(delay + 2)
        container_status = docker_client.start_container()
        _audit("server.restart", f"delay={delay}")
        return jsonify({
            'message': 'Server restart initiated',
            'result': result,
            'container': container_status
        }), 200
    except Exception as e:
        logger.error(f"Error restarting server: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/server/command', methods=['POST'])
def execute_command():
    """Ejecuta un comando RCON personalizado"""
    try:
        data = request.get_json()
        command = data.get('command')
        
        if not command:
            return jsonify({'error': 'command is required'}), 400
        
        result = rcon.execute_command(command)
        _audit("rcon.command", command)
        # ban/pardon desde la consola del panel: reflejar de inmediato, sin esperar TTL (V33)
        if command.strip().lstrip('/').split(' ', 1)[0].lower() in ('ban', 'pardon'):
            ban_sync.sync(force=True)
        return jsonify({'command': command, 'result': result}), 200
    except Exception as e:
        logger.error(f"Error executing command: {e}")
        return jsonify({'error': str(e)}), 500


# ==================== PLAYERS ====================

@app.route('/api/players', methods=['GET'])
def get_players():
    """Lista todos los jugadores con estadísticas"""
    try:
        ban_sync.sync()  # flag `banned` refleja Minecraft (V33, TTL)
        players = db.get_all_players()
        return jsonify(players), 200
    except Exception as e:
        logger.error(f"Error getting players: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/players/<uuid>', methods=['GET'])
def get_player(uuid):
    """Obtiene detalles de un jugador específico"""
    try:
        ban_sync.sync()
        player = db.get_player(uuid)
        if not player:
            return jsonify({'error': 'Player not found'}), 404
        return jsonify(player), 200
    except Exception as e:
        logger.error(f"Error getting player: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/players/<uuid>/op', methods=['POST'])
def op_player(uuid):
    """Da permisos de operador a un jugador"""
    try:
        player = db.get_player(uuid)
        if not player:
            return jsonify({'error': 'Player not found'}), 404
        result = rcon.op_player(player['name'])
        db.set_player_op(uuid, True)
        _audit("player.op", player['name'])
        return jsonify({'message': f"Player {player['name']} opped", 'result': result}), 200
    except Exception as e:
        logger.error(f"Error opping player: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/players/<uuid>/deop', methods=['POST'])
def deop_player(uuid):
    """Quita permisos de operador a un jugador"""
    try:
        player = db.get_player(uuid)
        if not player:
            return jsonify({'error': 'Player not found'}), 404
        result = rcon.deop_player(player['name'])
        db.set_player_op(uuid, False)
        _audit("player.deop", player['name'])
        return jsonify({'message': f"Player {player['name']} deopped", 'result': result}), 200
    except Exception as e:
        logger.error(f"Error deopping player: {e}")
        return jsonify({'error': str(e)}), 500


# kick/ban/unban (V32): éxito solo si Minecraft confirma; DB solo se toca si se aplicó
_RCON_STATUS_HTTP = {'unavailable': 503, 'rejected': 409}


def _reason(default: str) -> str:
    data = request.get_json(silent=True) or {}
    return sanitize_reason(data.get('reason') or '') or default


@app.route('/api/players/<uuid>/kick', methods=['POST'])
def kick_player(uuid):
    """Expulsa a un jugador conectado"""
    try:
        player = db.get_player(uuid)
        if not player:
            return jsonify({'error': 'Player not found'}), 404

        reason = _reason('Kicked by admin')
        status, msg = classify_response('kick', rcon.kick_player(player['name'], reason))
        _audit("player.kick", f"{player['name']} ({reason}) -> {status}")
        if status not in ('ok', 'noop'):
            return jsonify({'error': msg, 'status': status}), _RCON_STATUS_HTTP[status]

        return jsonify({'message': f"{player['name']} expulsado", 'result': msg}), 200
    except Exception as e:
        logger.error(f"Error kicking player: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/players/<uuid>/ban', methods=['POST'])
def ban_player(uuid):
    """Banea a un jugador (Minecraft primero; DB solo si se aplicó)"""
    try:
        player = db.get_player(uuid)
        if not player:
            return jsonify({'error': 'Player not found'}), 404

        reason = _reason('Banned by admin')
        status, msg = classify_response('ban', rcon.ban_player(player['name'], reason))
        _audit("player.ban", f"{player['name']} ({reason}) -> {status}")
        if status not in ('ok', 'noop'):
            return jsonify({'error': msg, 'status': status}), _RCON_STATUS_HTTP[status]

        # Espejo desde Minecraft; si no se puede leer el archivo, registro local (V33)
        if not ban_sync.sync(force=True):
            db.ban_player(uuid, reason, overwrite=(status == 'ok'))
        return jsonify({'message': f"{player['name']} baneado", 'result': msg}), 200
    except Exception as e:
        logger.error(f"Error banning player: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/players/<uuid>/unban', methods=['POST'])
def unban_player(uuid):
    """Desbanea a un jugador (pardon; 'no estaba baneado' también limpia la DB)"""
    try:
        player = db.get_player(uuid) or db.get_ban(uuid)
        if not player:
            return jsonify({'error': 'Player not found'}), 404

        status, msg = classify_response('pardon', rcon.unban_player(player['name']))
        _audit("player.unban", f"{player['name']} -> {status}")
        if status not in ('ok', 'noop'):
            return jsonify({'error': msg, 'status': status}), _RCON_STATUS_HTTP[status]

        if not ban_sync.sync(force=True):
            db.unban_player(uuid)
        return jsonify({'message': f"{player['name']} desbaneado", 'result': msg}), 200
    except Exception as e:
        logger.error(f"Error unbanning player: {e}")
        return jsonify({'error': str(e)}), 500


# ==================== LOGS ====================

@app.route('/api/logs', methods=['GET'])
def get_logs():
    """Obtiene logs del servidor desde Docker (V16, sin rama DB)"""
    try:
        limit = max(1, min(request.args.get('limit', 100, type=int) or 100, 1000))  # clamp (V26)
        log_type = request.args.get('type', None)

        logs = docker_client.get_logs(limit=limit)
        if log_type:
            logs = [log for log in logs if log.get('level') == log_type]

        return jsonify(logs), 200
    except Exception as e:
        logger.error(f"Error getting logs: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/logs/download', methods=['GET'])
def download_logs():
    """Descarga logs del servidor en formato texto desde Docker (V16)"""
    try:
        limit = max(1, min(request.args.get('limit', 1000, type=int) or 1000, 1000))  # clamp (V26)
        logs = docker_client.get_logs(limit=limit)
        log_text = '\n'.join([f"{log['timestamp']} [{log['level']}] {log['message']}" for log in logs])

        return log_text, 200, {
            'Content-Type': 'text/plain',
            'Content-Disposition': 'attachment; filename="server-logs.txt"'
        }
    except Exception as e:
        logger.error(f"Error downloading logs: {e}")
        return jsonify({'error': str(e)}), 500


# ==================== BACKUPS ====================

@app.route('/api/backups', methods=['GET'])
def get_backups():
    """Lista todos los backups disponibles"""
    try:
        backups = backup_handler.list_backups()
        return jsonify(backups), 200
    except Exception as e:
        logger.error(f"Error listing backups: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/backups/create', methods=['POST'])
def create_backup():
    """Crea un nuevo backup del servidor (consistente, V6)"""
    try:
        name = request.json.get('name', None) if request.is_json else None
        result = backup_handler.create_backup(name=name, rcon=rcon)
        _audit("backup.create", result.get('filename', '') if result else '')

        if not result:
            return jsonify({'error': 'Backup creation failed'}), 500

        return jsonify({
            'message': 'Backup created successfully',
            'backup': result
        }), 201
    except Exception as e:
        logger.error(f"Error creating backup: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/backups/<backup_id>/restore', methods=['POST'])
def restore_backup(backup_id):
    """Restaura un backup (V30). Servidor detenido, o `restart: true` para
    detener → restaurar → volver a encender en un solo paso."""
    try:
        restart = bool(request.json.get('restart', False)) if request.is_json else False
        was_running = docker_client.is_container_running()

        if was_running and not restart:
            return jsonify({
                'error': 'El servidor debe estar detenido antes de restaurar un backup.',
                'server_running': True
            }), 409

        if was_running:
            # Apagado limpio por RCON `stop` (guarda el mundo); SIGTERM no llega a java
            # porque run.sh de Forge no hace exec (B3). docker stop queda de respaldo.
            if rcon.is_connected():
                rcon.stop_server(force=True)
            docker_client.stop_container(timeout=60)
            if docker_client.is_container_running():
                return jsonify({'error': 'No se pudo detener el servidor'}), 500

        result = backup_handler.restore_backup(backup_id, db=db)
        _audit("backup.restore", f"{backup_id} ok={result.get('success')}")

        if not result.get('success'):
            code = result.pop('code', 500)
            return jsonify({'error': result.get('error', 'Restore failed'), 'result': result}), code

        if was_running:
            result['container'] = docker_client.start_container()

        return jsonify({
            'message': 'Backup restaurado',
            'result': result
        }), 200
    except Exception as e:
        logger.error(f"Error restoring backup: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/backups/<backup_id>/delete', methods=['DELETE'])
def delete_backup(backup_id):
    """Elimina un backup específico"""
    try:
        result = backup_handler.delete_backup(backup_id)
        _audit("backup.delete", backup_id)
        if not result.get('success'):
            return jsonify({'error': result.get('error', 'Delete failed')}), 400
        return jsonify({'message': 'Backup deleted', 'result': result}), 200
    except Exception as e:
        logger.error(f"Error deleting backup: {e}")
        return jsonify({'error': str(e)}), 500


# ==================== RED / DUCK DNS (V31) ====================

@app.route('/api/network', methods=['GET'])
def get_network():
    """Dominio Duck DNS, IP resuelta vs IP pública, estado del actualizador"""
    try:
        return jsonify(network.status()), 200
    except Exception as e:
        logger.error(f"Error getting network status: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/network/check', methods=['POST'])
def check_network():
    """Prueba de alcance desde internet (mcsrvstat), bajo demanda"""
    try:
        return jsonify(network.check()), 200
    except Exception as e:
        logger.error(f"Error checking external reachability: {e}")
        return jsonify({'error': 'No se pudo consultar el servicio externo de prueba'}), 502


# ==================== WHITELIST (V20) ====================

@app.route('/api/whitelist', methods=['GET'])
def get_whitelist():
    """Lista jugadores en whitelist"""
    try:
        return jsonify(db.get_whitelist()), 200
    except Exception as e:
        logger.error(f"Error getting whitelist: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/whitelist', methods=['POST'])
def add_whitelist():
    """Añade jugador: RCON whitelist add + sync DB (V20)"""
    try:
        data = request.get_json(silent=True) or {}
        username = (data.get('username') or '').strip()
        if not username:
            return jsonify({'error': 'username is required'}), 400

        player_uuid = db.resolve_uuid(username)
        result = rcon.whitelist_add(username)
        db.add_whitelist(player_uuid, username)
        _audit("whitelist.add", username)
        return jsonify({
            'message': f'{username} added to whitelist',
            'uuid': player_uuid,
            'result': result
        }), 200
    except Exception as e:
        logger.error(f"Error adding whitelist: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/whitelist/<uuid>', methods=['DELETE'])
def remove_whitelist(uuid):
    """Quita jugador: RCON whitelist remove + sync DB (V20)"""
    try:
        row = db.execute_query("SELECT username FROM whitelist WHERE uuid = ?", (uuid,))
        name = row[0]['username'] if row else 'unknown'
        result = rcon.whitelist_remove(name)
        db.remove_whitelist(uuid)
        _audit("whitelist.remove", name)
        return jsonify({'message': f'{name} removed from whitelist', 'result': result}), 200
    except Exception as e:
        logger.error(f"Error removing whitelist: {e}")
        return jsonify({'error': str(e)}), 500


# ==================== BANS ====================

@app.route('/api/audit', methods=['GET'])
def get_audit():
    """Lista acciones administrativas registradas (V22)"""
    try:
        limit = max(1, min(request.args.get('limit', 100, type=int) or 100, 500))
        return jsonify(db.get_audit_logs(limit=limit)), 200
    except Exception as e:
        logger.error(f"Error getting audit log: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/bans', methods=['GET'])
def get_bans():
    """Lista de bans activos"""
    try:
        ban_sync.sync()
        resp = jsonify(db.get_bans())
        # 'minecraft' = recién sincronizado; 'panel-cache' = no se pudo leer el servidor (V33)
        resp.headers['X-Bans-Source'] = ban_sync.source
        return resp, 200
    except Exception as e:
        logger.error(f"Error getting bans: {e}")
        return jsonify({'error': str(e)}), 500



# ==================== ERROR HANDLERS ====================

@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': 'Not found'}), 404


@app.errorhandler(500)
def internal_error(error):
    logger.error(f"Internal error: {error}")
    return jsonify({'error': 'Internal server error'}), 500


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)
