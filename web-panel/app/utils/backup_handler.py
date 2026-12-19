"""
Backup Handler para gestionar backups del servidor
"""

import os
import re
import shutil
import sqlite3
import logging
import tarfile
import tempfile
import subprocess
from datetime import datetime
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

# Contenido permitido en un backup (rutas relativas a /) (V30)
WORLD_PREFIX = "minecraft/server/world"
DB_MEMBER = "data/minecraft.db"
PARENT_DIRS = {"minecraft", "minecraft/server", "data"}
BACKUP_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,120}\.tar\.gz$')


class BackupHandler:
    """Gestiona creación, restauración y eliminación de backups"""
    
    def __init__(self, backup_dir: str):
        self.backup_dir = backup_dir
        self.server_dir = "/minecraft/server/world"  # Ruta del mundo en Docker
        self.db_file = "/data/minecraft.db"          # Ruta de la DB SQLite (V6)
        
        # Crear directorio si no existe
        os.makedirs(self.backup_dir, exist_ok=True)

    def list_backups(self) -> List[Dict[str, Any]]:
        """Lista todos los backups disponibles"""
        try:
            backups = []
            for filename in sorted(os.listdir(self.backup_dir), reverse=True):
                filepath = os.path.join(self.backup_dir, filename)
                if os.path.isfile(filepath) and not filename.startswith('.'):
                    stat = os.stat(filepath)
                    backups.append({
                        'id': filename,
                        'name': filename,
                        'created_at': datetime.utcfromtimestamp(stat.st_ctime).isoformat() + 'Z',
                        'size': stat.st_size,
                        'size_mb': round(stat.st_size / (1024 * 1024), 2)
                    })
            return backups
        except Exception as e:
            logger.error(f"Error listing backups: {e}")
            return []
    
    def _freeze_world(self, rcon=None) -> None:
        """Congela escrituras del mundo para backup consistente (V6):
        save-all flush → save-off; restaura con save-on.
        No-op si RCON no disponible."""
        if rcon is None:
            return
        try:
            rcon.execute_command('save-all flush')
            rcon.execute_command('save-off')
        except Exception as e:
            logger.warning(f"World freeze failed (backup sin consistencia): {e}")

    def _unfreeze_world(self, rcon=None) -> None:
        if rcon is None:
            return
        try:
            rcon.execute_command('save-on')
        except Exception as e:
            logger.warning(f"World unfreeze failed: {e}")

    def _snapshot_db(self) -> Optional[str]:
        """Copia consistente de la DB (sqlite backup API, incluye WAL) SIN `settings`.

        settings guarda hash de contraseña y secreto 2FA: no deben viajar en backups
        (V36). El restore ya conserva los settings actuales (V30), así que no se pierden.
        Devuelve dir temporal con data/minecraft.db, o None si no hay DB.
        Temporal en /tmp (no en /backups: bind mount virtiofs, ver B3).
        """
        if not os.path.exists(self.db_file):
            return None
        tmp = tempfile.mkdtemp(prefix='mc-dbsnap-')
        dst_path = os.path.join(tmp, DB_MEMBER)
        os.makedirs(os.path.dirname(dst_path), exist_ok=True)
        src = sqlite3.connect(self.db_file, timeout=30)
        dst = sqlite3.connect(dst_path)
        try:
            src.backup(dst)
            has_settings = dst.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='settings'").fetchone()
            if has_settings:
                dst.execute("DELETE FROM settings")
                dst.commit()
            dst.execute("PRAGMA journal_mode=DELETE")
            dst.execute("VACUUM")  # borra restos de páginas con secretos
        finally:
            dst.close()
            src.close()
        return tmp

    def _safe_name(self, name: str) -> str:
        """Nombre de backup seguro para filesystem: [A-Za-z0-9_.-] + sufijo .tar.gz"""
        base = name[:-7] if name.endswith('.tar.gz') else name
        base = re.sub(r'[^A-Za-z0-9_.-]+', '-', base)
        base = re.sub(r'-{2,}', '-', base).strip('.-')[:100]
        if not base:
            raise ValueError('Nombre de backup inválido')
        return f"{base}.tar.gz"

    def _resolve(self, backup_id: str) -> str:
        """Ruta absoluta de un backup existente; rechaza traversal / nombres raros"""
        if not BACKUP_ID_RE.match(backup_id or ''):
            raise ValueError('Identificador de backup inválido')
        path = os.path.realpath(os.path.join(self.backup_dir, backup_id))
        if os.path.dirname(path) != os.path.realpath(self.backup_dir):
            raise ValueError('Identificador de backup inválido')
        return path

    def create_backup(self, name: Optional[str] = None, rcon=None) -> Optional[Dict[str, Any]]:
        """Crea un nuevo backup del servidor (consistente si rcon dado, V6)"""
        try:
            if not os.path.exists(self.server_dir):
                logger.error(f"World directory not found: {self.server_dir}")
                return None

            name = self._safe_name(name or f"backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}")
            filepath = os.path.join(self.backup_dir, name)

            # Crear backup comprimido (mundo + DB) (V6)
            logger.info(f"Creating backup: {name}")

            # Congelar mundo: save-all flush + save-off (V6); unfreeze solo si freeze ocurrió
            frozen = False
            if rcon is not None and rcon.is_connected():
                logger.info("World frozen (save-all flush, save-off)")
                self._freeze_world(rcon)
                frozen = True
            snap_dir = None
            try:
                cmd = ['tar', '-czf', filepath, '-C', '/', WORLD_PREFIX]
                snap_dir = self._snapshot_db()
                if snap_dir:
                    cmd += ['-C', snap_dir, DB_MEMBER]
                result = subprocess.run(cmd, capture_output=True, text=True)
            finally:
                if frozen:
                    self._unfreeze_world(rcon)
                if snap_dir:
                    shutil.rmtree(snap_dir, ignore_errors=True)

            if result.returncode != 0:
                logger.error(f"Backup creation failed: {result.stderr}")
                return None

            stat = os.stat(filepath)
            backup_info = {
                'id': name,
                'name': name,
                'created_at': datetime.utcnow().isoformat() + 'Z',
                'size': stat.st_size,
                'size_mb': round(stat.st_size / (1024 * 1024), 2)
            }

            logger.info(f"Backup created successfully: {name}")
            return backup_info
        except Exception as e:
            logger.error(f"Error creating backup: {e}")
            return None

    def _validate_members(self, tar: tarfile.TarFile) -> bool:
        """Solo mundo + DB; sin rutas absolutas, '..', links ni devices (V30).
        Devuelve True si el archivo trae DB."""
        has_world = False
        has_db = False
        for m in tar.getmembers():
            name = m.name.lstrip('./')
            parts = name.split('/')
            if m.name.startswith('/') or '..' in parts:
                raise ValueError(f'Ruta no permitida en backup: {m.name}')
            if not (m.isfile() or m.isdir()):
                raise ValueError(f'Tipo de entrada no permitido en backup: {m.name}')
            if name == WORLD_PREFIX or name.startswith(WORLD_PREFIX + '/'):
                has_world = True
            elif name == DB_MEMBER:
                has_db = True
            elif m.isdir() and name.rstrip('/') in PARENT_DIRS:
                continue
            else:
                raise ValueError(f'Entrada fuera de mundo/DB en backup: {m.name}')
        if not has_world:
            raise ValueError('El backup no contiene el mundo')
        return has_db

    def _clear_dir(self, path: str) -> None:
        """Vacía el directorio sin borrarlo (es punto de montaje del volumen)"""
        for entry in os.listdir(path):
            full = os.path.join(path, entry)
            if os.path.isdir(full) and not os.path.islink(full):
                shutil.rmtree(full)
            else:
                os.remove(full)

    def restore_backup(self, backup_id: str, db=None) -> Dict[str, Any]:
        """Restaura mundo (reemplazo completo) + DB vía sqlite backup API (V30).
        Servidor debe estar detenido (lo valida app.py). Crea pre-restore antes;
        si ese respaldo falla, aborta sin tocar nada."""
        try:
            filepath = self._resolve(backup_id)
        except ValueError as e:
            return {'error': str(e), 'success': False, 'code': 400}
        if not os.path.isfile(filepath):
            return {'error': 'Backup no encontrado', 'success': False, 'code': 404}
        if not os.path.isdir(self.server_dir):
            return {'error': 'Directorio del mundo no encontrado', 'success': False, 'code': 500}

        try:
            with tarfile.open(filepath, 'r:gz') as tar:
                has_db = self._validate_members(tar)
        except (tarfile.TarError, OSError, EOFError) as e:
            return {'error': f'Archivo de backup corrupto: {e}', 'success': False, 'code': 400}
        except ValueError as e:
            return {'error': str(e), 'success': False, 'code': 400}

        logger.info(f"Restoring backup: {backup_id}")

        # Respaldo de seguridad obligatorio del estado actual
        safety = self.create_backup(name=f"pre-restore-{datetime.now().strftime('%Y%m%d-%H%M%S')}")
        if not safety:
            return {'error': 'No se pudo crear el respaldo de seguridad; restauración abortada',
                    'success': False, 'code': 500}

        # Temporal en /tmp del contenedor, NO en /backups: en Docker Desktop /backups es
        # bind mount sobre virtiofs y extraer miles de archivos ahí puede colgar el I/O (B3)
        tmp = tempfile.mkdtemp(prefix='mc-restore-')
        try:
            with tarfile.open(filepath, 'r:gz') as tar:
                if hasattr(tarfile, 'data_filter'):
                    tar.extractall(tmp, filter='data')
                else:
                    tar.extractall(tmp)

            # Mundo: reemplazo completo (sin mezclar regiones nuevas con viejas)
            self._clear_dir(self.server_dir)
            shutil.copytree(os.path.join(tmp, WORLD_PREFIX), self.server_dir, dirs_exist_ok=True)

            db_restored = False
            if has_db and db is not None:
                db.restore_from(os.path.join(tmp, DB_MEMBER))
                db_restored = True

            logger.info(f"Backup restored: {backup_id}")
            return {
                'success': True,
                'message': f'Backup {backup_id} restaurado',
                'safety_backup': safety['name'],
                'db_restored': db_restored,
                'restored_at': datetime.utcnow().isoformat() + 'Z'
            }
        except Exception as e:
            logger.error(f"Error restoring backup: {e}")
            return {'error': f'Restauración falló: {e}. Respaldo previo: {safety["name"]}',
                    'success': False, 'code': 500}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def delete_backup(self, backup_id: str) -> Dict[str, Any]:
        """Elimina un backup específico"""
        try:
            filepath = self._resolve(backup_id)

            if not os.path.isfile(filepath):
                return {'error': 'Backup not found', 'success': False}

            logger.info(f"Deleting backup: {backup_id}")
            os.remove(filepath)

            logger.info(f"Backup deleted: {backup_id}")
            return {
                'success': True,
                'message': f'Backup {backup_id} deleted'
            }
        except Exception as e:
            logger.error(f"Error deleting backup: {e}")
            return {'error': str(e), 'success': False}

    def get_backup_info(self, backup_id: str) -> Optional[Dict[str, Any]]:
        """Obtiene información de un backup específico"""
        try:
            filepath = os.path.join(self.backup_dir, backup_id)
            
            if not os.path.exists(filepath):
                return None
            
            stat = os.stat(filepath)
            return {
                'id': backup_id,
                'name': backup_id,
                'created_at': datetime.utcfromtimestamp(stat.st_ctime).isoformat() + 'Z',
                'size': stat.st_size,
                'size_mb': round(stat.st_size / (1024 * 1024), 2)
            }
        except Exception as e:
            logger.error(f"Error getting backup info: {e}")
            return None
