#!/usr/bin/env bash
# =============================================
# Genera secretos aleatorios para .env (V18, V38)
# No modifica .env: imprime las líneas para copiarlas a mano.
#
#   ./scripts/generate_secrets.sh
# =============================================
set -euo pipefail

rand() { python3 -c "import secrets,sys; print(secrets.token_urlsafe(int(sys.argv[1])))" "$1"; }

cat <<EOF
# --- Copia estas líneas en .env (reemplaza las existentes) ---
PANEL_SECRET_KEY=$(rand 48)
PANEL_ADMIN_PASSWORD=$(rand 18)
RCON_PASSWORD=$(rand 24)
EOF

cat >&2 <<'EOF'

Después de editar .env:
  - PANEL_SECRET_KEY nuevo cierra todas las sesiones del panel (normal).
  - PANEL_ADMIN_PASSWORD solo se usa si nunca cambiaste la contraseña desde el panel;
    si ya la cambiaste, manda la de la base de datos.
  - RCON_PASSWORD requiere recrear Minecraft y el panel para que ambos la usen:
      docker compose up -d minecraft web-panel
    (reinicia el servidor: avisa a los jugadores).
EOF
