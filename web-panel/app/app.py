"""
Minecraft Server Panel - Flask Backend API v2.0
Maneja estadísticas del servidor, logs, jugadores y control remoto RCON
"""

from flask import Flask, jsonify, request
from flask_cors import CORS
import os
import sys
import logging
from datetime import datetime
from dotenv import load_dotenv

# Importar módulos personalizados
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from utils.database import Database
from utils.rcon_handler import RconHandler
from utils.server_stats import ServerStats
from utils.backup_handler import BackupHandler
from utils.docker_client import DockerClient
from utils.auth import AuthManager, is_placeholder
from utils.alerting import AlertManager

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

# Password persistido en DB (V23): override de env; env queda como bootstrap
auth.load_stored_hash(db.get_setting('panel_password_hash'))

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
    if request.path in ('/api/login', '/api/me', '/api/logout'):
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


@app.route('/api/login', methods=['POST'])
def login():
    """Autentica admin y emite token JWT (V9, V10)"""
    data = request.get_json(silent=True) or {}
    username = data.get('username', '')
    password = data.get('password', '')

    if not auth.enabled or not auth.configured:
        return jsonify({'error': 'Autenticación no configurada (PANEL_ADMIN_PASSWORD / PANEL_SECRET_KEY en .env)'}), 503

    client = request.headers.get('X-Forwarded-For', request.remote_addr or 'unknown')

    if auth.is_locked(client):
        response = jsonify({'error': 'Demasiados intentos fallidos. Espera 5 minutos.'})
        response.headers['Retry-After'] = '300'  # V26
        return response, 429

    if username == auth.username and auth.check_password(password):
        token = auth.issue_token(username)
        return jsonify({
            'token': token,
            'username': username,
            'expires_in': auth.ttl
        }), 200

    auth.register_failure(client)
    return jsonify({'error': 'Credenciales inválidas'}), 401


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


@app.route('/api/settings/password', methods=['POST'])
def change_password():
    """Cambia password admin: estático en DB (settings, pbkdf2); env = bootstrap (V23)"""
    data = request.get_json(silent=True) or {}
    current = data.get('current', '')
    new_password = data.get('new_password', '')

    if not auth.enabled or not auth.configured:
        return jsonify({'error': 'Autenticación no configurada'}), 503
    if len(new_password) < 8:
        return jsonify({'error': 'La nueva contraseña debe tener al menos 8 caracteres'}), 400
    if not auth.check_password(current):
        return jsonify({'error': 'Contraseña actual incorrecta'}), 401

    auth.set_password(new_password)
    db.set_setting('panel_password_hash', auth._stored_hash)
    _audit("settings.password_changed", "password rotated")
    return jsonify({'message': 'Contraseña actualizada. Tokens vigentes siguen válidos hasta expirar.'}), 200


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
        return jsonify({'command': command, 'result': result}), 200
    except Exception as e:
        logger.error(f"Error executing command: {e}")
        return jsonify({'error': str(e)}), 500


# ==================== PLAYERS ====================

@app.route('/api/players', methods=['GET'])
def get_players():
    """Lista todos los jugadores con estadísticas"""
    try:
        players = db.get_all_players()
        return jsonify(players), 200
    except Exception as e:
        logger.error(f"Error getting players: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/players/<uuid>', methods=['GET'])
def get_player(uuid):
    """Obtiene detalles de un jugador específico"""
    try:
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


@app.route('/api/players/<uuid>/kick', methods=['POST'])
def kick_player(uuid):
    """Expulsa a un jugador del servidor"""
    try:
        player = db.get_player(uuid)
        if not player:
            return jsonify({'error': 'Player not found'}), 404
        
        reason = request.json.get('reason', 'Kicked by admin') if request.is_json else 'Kicked by admin'
        result = rcon.kick_player(player['name'], reason)
        _audit("player.kick", f"{player['name']} ({reason})")
        
        return jsonify({'message': f"Player {player['name']} kicked", 'result': result}), 200
    except Exception as e:
        logger.error(f"Error kicking player: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/players/<uuid>/ban', methods=['POST'])
def ban_player(uuid):
    """Banea a un jugador"""
    try:
        player = db.get_player(uuid)
        if not player:
            return jsonify({'error': 'Player not found'}), 404
        
        reason = request.json.get('reason', 'Banned by admin') if request.is_json else 'Banned by admin'
        result = rcon.ban_player(player['name'], reason)
        db.ban_player(uuid, reason)
        _audit("player.ban", f"{player['name']} ({reason})")
        
        return jsonify({'message': f"Player {player['name']} banned", 'result': result}), 200
    except Exception as e:
        logger.error(f"Error banning player: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/players/<uuid>/unban', methods=['POST'])
def unban_player(uuid):
    """Desbanea a un jugador"""
    try:
        player = db.get_player(uuid)
        if not player:
            return jsonify({'error': 'Player not found'}), 404
        
        result = rcon.unban_player(player['name'])
        db.unban_player(uuid)
        _audit("player.unban", player['name'])
        
        return jsonify({'message': f"Player {player['name']} unbanned", 'result': result}), 200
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
    """Restaura un backup específico. Requiere que el servidor esté detenido."""
    try:
        # Bloquear restore si el servidor está corriendo
        if docker_client.is_container_running():
            return jsonify({
                'error': 'El servidor debe estar detenido antes de restaurar un backup.',
                'server_running': True
            }), 409

        force = request.json.get('force', False) if request.is_json else False
        result = backup_handler.restore_backup(backup_id, force=force)
        _audit("backup.restore", backup_id)

        return jsonify({
            'message': 'Backup restore initiated',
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
        return jsonify({'message': 'Backup deleted', 'result': result}), 200
    except Exception as e:
        logger.error(f"Error deleting backup: {e}")
        return jsonify({'error': str(e)}), 500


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
        bans = db.get_bans()
        return jsonify(bans), 200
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
