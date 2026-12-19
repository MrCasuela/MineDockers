#!/bin/bash
# =============================================
# Entrypoint web-panel: init como root, drop a appuser
# - chown de volúmenes (appuser escritura)
# - gid del docker.sock auto-detectado (varía por host)
# - exec app como appuser via setpriv (no su/sudo)
# =============================================
set -e

chown -R appuser:appuser /backups /data /minecraft/server/world 2>/dev/null || true

EXTRA_GROUPS=""
if [ -S /var/run/docker.sock ]; then
  DOCKER_GID=$(stat -c '%g' /var/run/docker.sock 2>/dev/null || true)
  if [ -n "$DOCKER_GID" ]; then
    EXTRA_GROUPS="$DOCKER_GID"
  fi
fi

cd /app

# gunicorn (V38): 1 proceso + hilos — cachés en memoria (BanSync, NetworkInfo,
# token_version) asumen un solo proceso. timeout > restore máximo (600 s).
APP_CMD="gunicorn --workers 1 --threads ${PANEL_THREADS:-4} --bind 0.0.0.0:5000 \
  --timeout 660 --graceful-timeout 30 --access-logfile - app:app"

if [ -n "$EXTRA_GROUPS" ]; then
  exec setpriv --reuid=appuser --regid=appuser --groups "$EXTRA_GROUPS" $APP_CMD
fi
exec setpriv --reuid=appuser --regid=appuser $APP_CMD