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

if [ -n "$EXTRA_GROUPS" ]; then
  exec setpriv --reuid=appuser --regid=appuser --groups "$EXTRA_GROUPS" python app.py
fi
exec setpriv --reuid=appuser --regid=appuser python app.py