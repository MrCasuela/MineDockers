#!/usr/bin/env python3
"""
Recuperación de último recurso del panel (V36) — requiere acceso a la terminal del host.

  docker exec -it -u appuser minecraft-panel python manage.py reset-password
  docker exec -it -u appuser minecraft-panel python manage.py reset-password --random
  docker exec -it -u appuser minecraft-panel python manage.py disable-2fa
  docker exec -it -u appuser minecraft-panel python manage.py unlock

Después: docker restart minecraft-panel (el panel carga hash/versión de tokens al arrancar).
"""

import argparse
import getpass
import os
import secrets
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utils.auth import hash_password  # noqa: E402
from utils.database import Database  # noqa: E402
from utils.twofa import TwoFactor  # noqa: E402

RESTART_HINT = "Reinicia el panel para aplicar: docker restart minecraft-panel"


def _db() -> Database:
    return Database(db_path=os.getenv('DB_PATH', '/data/minecraft.db'))


def _bump_tokens(db: Database) -> None:
    try:
        current = int(db.get_setting('token_version') or 0)
    except ValueError:
        current = 0
    db.set_setting('token_version', str(current + 1))


def reset_password(random_pw: bool) -> int:
    if random_pw:
        new = secrets.token_urlsafe(18)
    else:
        new = getpass.getpass("Nueva contraseña (mín. 8): ")
        if new != getpass.getpass("Repite la contraseña: "):
            print("No coinciden.", file=sys.stderr)
            return 1
    if len(new) < 8:
        print("Mínimo 8 caracteres.", file=sys.stderr)
        return 1
    db = _db()
    db.set_setting('panel_password_hash', hash_password(new))
    _bump_tokens(db)
    db.execute_update("DELETE FROM auth_attempts")
    db.log_audit("auth.password_reset_cli", "via manage.py", actor="cli")
    if random_pw:
        print(f"Contraseña nueva: {new}")
    print("Contraseña restablecida, sesiones cerradas y bloqueos limpiados.")
    print(RESTART_HINT)
    return 0


def disable_2fa() -> int:
    db = _db()
    TwoFactor(db).disable()
    db.log_audit("auth.2fa_disabled_cli", "via manage.py", actor="cli")
    print("2FA desactivado. Vuelve a activarlo desde Configuración.")
    print(RESTART_HINT)
    return 0


def unlock() -> int:
    db = _db()
    db.execute_update("DELETE FROM auth_attempts")
    print("Bloqueos de intentos limpiados (efecto inmediato).")
    return 0


def main() -> int:
    if os.geteuid() == 0:
        print("Ejecuta como appuser para no dejar la DB con dueño root:\n"
              "  docker exec -it -u appuser minecraft-panel python manage.py ...", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(description="Recuperación del panel MC")
    sub = parser.add_subparsers(dest="cmd", required=True)
    rp = sub.add_parser("reset-password", help="Nueva contraseña admin")
    rp.add_argument("--random", action="store_true", help="Genera una aleatoria y la muestra")
    sub.add_parser("disable-2fa", help="Desactiva 2FA (teléfono y códigos perdidos)")
    sub.add_parser("unlock", help="Limpia bloqueos por intentos fallidos")
    args = parser.parse_args()
    if args.cmd == "reset-password":
        return reset_password(args.random)
    if args.cmd == "disable-2fa":
        return disable_2fa()
    return unlock()


if __name__ == "__main__":
    sys.exit(main())
