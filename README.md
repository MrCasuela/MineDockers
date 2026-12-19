# 🎮 Servidor Minecraft Forge con Docker

Proyecto completo para ejecutar un servidor Minecraft Forge utilizando Docker Compose, incluye base de datos SQLite y panel web de control con autenticación. Sin MySQL.

## 📋 Requisitos Previos

- Docker (v20.10+)
- Docker Compose (v1.29+)
- Mínimo 4GB de RAM disponible para el servidor
- Conexión a Internet para descargar imágenes y Forge

## 📁 Estructura del Proyecto

```
Minecraft-Dockers/
├── docker-compose.yml          # Configuración de servicios Docker
├── .env.example                # Variables de entorno (ejemplo)
├── .env                        # Variables de entorno (local)
├── README.md                   # Este archivo
│
├── minecraft-server/           # Servidor Minecraft Forge
│   ├── Dockerfile
│   ├── mods/                   # Directorio de mods
│   ├── config/                 # Configuración de mods
│   └── scripts/
│       └── entrypoint.sh       # Script de inicio
│
├── database/                   # Schema SQLite
│   └── schema.sql              # Schema canónico (mismo que SCHEMA en database.py)
│
├── backups/                    # Backups mundo + DB (bind ./backups)
│
├── web-panel/                 # Panel web de control
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app/
│       ├── app.py
│       ├── entrypoint.sh      # Root → setpriv appuser (no-root, gid socket auto)
│       ├── frontend/          # React (login JWT)
│       └── utils/
│           ├── database.py    # SQLite (WAL), sin MySQL
│           ├── auth.py        # AuthManager (JWT HS256, lockout)
│           └── backup_handler.py
│
└── scripts/                   # Scripts auxiliares
    ├── backup.sh
    ├── restore.sh
    └── migrate-mysql-to-sqlite.py
```

## 🚀 Inicio Rápido

### 1. Clonar y configurar

```bash
# Entrar al directorio del proyecto
cd Minecraft-Dockers

# Copiar archivo de configuración
cp .env.example .env

# Editar .env con tus valores (opcional)
nano .env
```

### 2. Construir e iniciar los servicios

```bash
# Construir imágenes (primera vez)
docker compose build

# Iniciar servicios en segundo plano
docker compose up -d

# Ver logs
docker compose logs -f minecraft
```

### 3. Verificar estado

```bash
# Ver servicios
docker compose ps

# Ver logs específicos
docker compose logs minecraft
docker compose logs web-panel
docker compose logs frontend
```

## ⚙️ Configuración

### Variables de Entorno

Edita el archivo `.env` para personalizar:

| Variable | Descripción | Valor por defecto |
|----------|-------------|-------------------|
| `MC_SERVER_NAME` | Nombre del servidor | Mi Servidor Forge |
| `MC_VERSION` | Versión de Minecraft | 1.20.1 |
| `FORGE_VERSION` | Versión de Forge | 47.2.0 |
| `MAX_PLAYERS` | Máximo de jugadores | 20 |
| `DIFFICULTY` | Dificultad (0-3) | 2 (Normal) |
| `JAVA_XMX` | Memoria máxima Java | 4G |
| `JAVA_XMS` | Memoria mínima Java | 2G |
| `RCON_PASSWORD` | Contraseña RCON | segura123 |
| `PANEL_ADMIN_USER` | Usuario admin del panel | admin |
| `PANEL_ADMIN_PASSWORD` | Contraseña admin (obligatoria) | — |
| `PANEL_SECRET_KEY` | Secreto JWT (obligatorio) | — |
| `PANEL_ENABLE_AUTH` | Forzar auth (siempre true si hay secret+pw) | true |
| `PANEL_ALLOWED_ORIGINS` | Orígenes CORS permitidos | localhost:8080 |
| `DB_PATH` | Ruta SQLite en volumen panel-data | /data/minecraft.db |

> **Seguridad**: sin `PANEL_SECRET_KEY` y `PANEL_ADMIN_PASSWORD` el panel arranca en modo degradado con warnings. Establece ambos. `PANEL_ADMIN_PASSWORD` es bootstrap: tras el primer cambio de contraseña desde el panel (Configuración), el hash persiste en la DB (`settings`) y el env queda como fallback. Cambiar o recuperar la contraseña cierra todas las demás sesiones.

#### Intentos fallidos y 2FA

- **Bloqueo exponencial**: 5 intentos fallidos → espera de 1 min; cada nueva tanda de 5 fallos duplica la espera (2, 4, 8… hasta 60 min). Un login correcto o 24 h sin fallos reinician el contador. Aplica a login, cambio/recuperación de contraseña y 2FA.
- **2FA (TOTP)**: actívalo en *Configuración → Verificación en dos pasos* con Google Authenticator, Aegis o 2FAS. Se pide para **cambiar la contraseña** y para **recuperarla** desde *¿Olvidaste tu contraseña?* en el login. El inicio de sesión sigue siendo usuario + contraseña. Al activarlo recibes 10 códigos de recuperación de un solo uso: guárdalos.
- **Último recurso** (sin 2FA, o teléfono y códigos perdidos), desde la terminal del servidor:
  ```bash
  docker exec -it -u appuser minecraft-panel python manage.py reset-password   # o --random
  docker exec -it -u appuser minecraft-panel python manage.py disable-2fa
  docker exec -it -u appuser minecraft-panel python manage.py unlock          # limpia bloqueos
  docker restart minecraft-panel
  ```
- **Secretos**: `./scripts/generate_secrets.sh` imprime valores aleatorios para `PANEL_SECRET_KEY`, `PANEL_ADMIN_PASSWORD` y `RCON_PASSWORD`.
- Los backups no incluyen el hash de la contraseña ni el secreto 2FA.

## 🌐 Playit.gg - Exponer Servidor en Internet

Para permitir que tus amigos se conecten sin port forwarding:

### 1. Habilitar Playit

Edita `.env`:
```bash
ENABLE_PLAYIT=true
```

Rebuild container:
```bash
docker compose build minecraft
docker compose up -d minecraft
```

### 2. Configurar Playit (Primera vez)

```bash
./scripts/playit-docker-setup.sh
```

El script te guiará por:
1. Abrir link en navegador
2. Vincular servidor a tu cuenta playit.gg
3. Configurar tunnel (puerto 25565)

### 3. Reiniciar y Obtener URL

```bash
docker compose restart minecraft
docker compose logs -f minecraft
```

Busca en logs:
```
🌐 Tu URL: play.playit.gg:XXXXX
```

### 4. Compartir con Amigos

Los jugadores conectan con:
- **Host**: `play.playit.gg`
- **Puerto**: El que te mostró playit.gg

### Opciones Avanzadas

**Ejecutar playit manualmente:**
```bash
./scripts/playit-docker-run.sh
```

**Ver logs de playit:**
```bash
docker compose logs -f minecraft | grep -i playit
```

**Resetear configuración:**
```bash
docker compose exec minecraft rm /etc/playit/playit.toml
./scripts/playit-docker-setup.sh
```

---

### Agregar Mods

```bash
# Copiar mods al directorio
cp tu_mod.jar minecraft-server/mods/

# Reiniciar el servidor
docker compose restart minecraft
```

### Configuración del Servidor

El archivo `server.properties` se regenera en cada arranque desde `.env` (V12). Cambios manuales dentro del contenedor se pierden. Personaliza vía `.env`:

```bash
# Valores disponibles en .env
ONLINE_MODE=true
PVP=true
VIEW_DISTANCE=10
WHITE_LIST=false
SPAWN_PROTECTION=16
MAX_PLAYERS=20
DIFFICULTY=2
```

Reinicia para aplicar: `docker compose restart minecraft`

## 🌐 Panel Web

El panel web está disponible en `http://localhost:8080`. El frontend hace login vía JWT bearer; todos los `/api/*` requieren token salvo `/api/login` y `/health`.

### Endpoints de API

- `GET /` - Estado del panel
- `GET /health` - Health check (público)
- `POST /api/login` - Login admin → JWT (público)
- `GET /api/me` - Información del token actual
- `POST /api/logout` - Invalidar token
- `GET /api/players` - Lista de jugadores
- `GET /api/players/<uuid>` - Detalles de jugador
- `GET /api/server/stats` - Estadísticas del servidor
- `GET /api/logs` - Logs del servidor (desde Docker)
- `GET /api/logs/download` - Descarga logs
- `POST /api/server/restart` - Reinicio (RCON stop → wait → docker start)
- `GET /api/bans` - Lista de bans activos
- `GET /api/audit` - Auditoría de acciones admin
- `GET /api/whitelist` / `POST` / `DELETE /api/whitelist/<uuid>` - Whitelist (V20)
- `POST /api/settings/password` - Cambiar contraseña admin (`current`, `new_password`, `code` si hay 2FA) (V23, V36)
- `POST /api/auth/recover` - Recuperar contraseña con código 2FA o de recuperación (público, con bloqueo) (V36)
- `GET /api/auth/2fa` · `POST /api/auth/2fa/{setup,enable,disable,recovery-codes}` - Gestión 2FA (V36)

### HTTPS (opcional)

El panel sirve HTTP plano (LAN homelab). Para HTTPS frontal con Caddy (recomendado para LAN):

```caddyfile
# Caddyfile — reverse proxy a minecraft-frontend (puerto 3000)
panel.tu.dominio.local {
    tls internal            # CA interna: browsers avisarán; importa la CA o usa dominio público
    reverse_proxy 127.0.0.1:3000
    header {
        Strict-Transport-Security "max-age=31536000"
    }
}
```

- Dominio público real + puerto 443 abierto → cambia `tls internal` por certificado automático (Caddy + Let's Encrypt).
- LAN con IP/self-signed: browsers muestran advertencia — no hay forma de evitarlo sin CA de confianza; `tls internal` ya emite cert firmado por CA local importable.
- Tras frontal: setea `PANEL_ALLOWED_ORIGINS=https://panel.tu.dominio.local` en `.env` y reinicia `web-panel` (CORS).

## 🎮 Conectar al Servidor

### Local (misma red/WiFi)
1. Abre Minecraft Java Edition
2. Multiplayer → Direct Connection
3. Ingresa: `localhost:25565` o tu IP local (ej: `192.168.1.100:25565`)
4. ¡Disfruta!

### Internet Global (Duck DNS) 🦆

Con IP pública (sin CGNAT) + port forward `25565/TCP` en el router (solo ese puerto, nunca `8080`/`3000`):

```bash
# .env
COMPOSE_PROFILES=duckdns
DUCKDNS_SUBDOMAIN=miserver
DUCKDNS_TOKEN=<token de duckdns.org>

docker compose up -d && docker compose logs -f duckdns
```

Jugadores conectan a `miserver.duckdns.org`. Recomendado: `WHITE_LIST=true`. Guía completa en `TUNNELING.md`.

### Internet Global (playit.gg, respaldo/CGNAT) 🌐

Sin port forwarding, usando el servicio playit.gg del contenedor (`ENABLE_PLAYIT=true`):

```bash
# Primera vez: vincular cuenta
./scripts/playit-docker-setup.sh

# Ver URL asignada en logs
docker compose logs -f minecraft
```

Busca en logs: `🌐 Tu URL: play.playit.gg:XXXXX` — los jugadores conectan a esa URL.

## 💾 Backup y Restauración

Los backups incluyen mundo + base de datos SQLite (V6). Se guardan en `./backups/` (bind mount compartido con web-panel).

### Crear Backup

```bash
./scripts/backup.sh
```

`backup.sh` (host-side) hace tar directo sin pausar guardado. Para backup **consistente** (mundo congelado: `save-all flush` → `save-off` → tar → `save-on`) usa la API del panel: `POST /api/backups/create` desde la UI Backups.

### Backup automático (cron)

```bash
crontab -e
# Backup diario 03:00
0 3 * * * cd /ruta/a/MineDockers && ./scripts/backup.sh >> /tmp/mc-backup.log 2>&1
```

Genera `./backups/minecraft_backup_<timestamp>.tar.gz` (mundo + `.db`) y mantiene los últimos 7.

### Restaurar Backup

```bash
./scripts/restore.sh            # pide el archivo a restaurar
```

O manualmente (servidor detenido):

```bash
docker compose stop minecraft
cat ./backups/minecraft_backup_xxx.tar.gz | docker compose exec -T web-panel tar xzf - -C /
docker compose start minecraft
```

### Migración desde MySQL (one-off)

```bash
pip install PyMySQL
python scripts/migrate-mysql-to-sqlite.py --mysql-host H --mysql-user U --mysql-password P --mysql-db D
```

Exporta players, stats, bans, whitelist y logs a la SQLite. Ver `--help`.

## 🌐 Acceso Remoto (Tunneling)

- **Duck DNS** (principal, requiere IP pública + port forward 25565): servicio `duckdns` opt-in vía `COMPOSE_PROFILES=duckdns`.
- **playit.gg** (respaldo, funciona con CGNAT): integrado en el contenedor `minecraft` (`ENABLE_PLAYIT=true` + `./scripts/playit-docker-setup.sh`).

Ver sección "Internet Global" arriba y `TUNNELING.md`.

## 🛠️ Comandos Útiles

```bash
# Ver logs en tiempo real
docker compose logs -f

# Detener servicios
docker compose down

# Detener y limpiar volúmenes (CUIDADO)
docker compose down -v

# Escalar recursos
docker compose exec minecraft bash

# Ejecutar comando en el servidor (RCON)
docker compose exec minecraft rcon-cli command

# Verificar discos utilizados
docker compose exec minecraft du -sh /minecraft/server/*
```

## 📊 Monitoreo

### Ver consumo de recursos

```bash
docker stats
```

### Ver discos ocupados

```bash
docker system df
```

## 🐛 Troubleshooting

### El servidor no inicia

```bash
# Ver logs detallados
docker compose logs minecraft

# Verificar que Java está instalado
docker compose exec minecraft java -version

# Reiniciar el contenedor
docker compose restart minecraft
```

### Problema de memoria

```bash
# Aumentar memoria en .env
JAVA_XMX=8G
JAVA_XMS=4G

# Reiniciar
docker compose restart minecraft
```

### Base de datos no responde

El panel usa SQLite en el volumen `panel-data` (ruta `DB_PATH`). Verificar:

```bash
# Estado del panel
docker compose logs web-panel

# Inspeccionar la DB desde el contenedor
docker compose exec web-panel python -c "import sqlite3; c=sqlite3.connect('/data/minecraft.db'); print(c.execute('SELECT count(*) FROM players').fetchone())"
```

Si la DB está corrupta o vacía, restaura desde un backup (`./scripts/restore.sh`).

## 📝 Notas Importantes

- **Permisos**: web-panel corre no-root (entrypoint: chown volúmenes + gid socket docker auto-detect + `setpriv` drop)
- **Almacenamiento**: datos en volúmenes Docker (`panel-data` para SQLite, `minecraft-world` para el mundo)
- **Seguridad**: establece `PANEL_ADMIN_PASSWORD` y `PANEL_SECRET_KEY` en `.env` antes de producción; socket docker montado read-only
- **Puertos**: asegúrate que estén disponibles (25565, 8080)

## 🔗 Referencias Útiles

- [Forge Minecraft](https://files.minecraftforge.net/)
- [Docker Documentation](https://docs.docker.com/)
- [Docker Compose](https://docs.docker.com/compose/)
- [SQLite](https://www.sqlite.org/)

## 📄 Licencia

Este proyecto es de código abierto. Minecraft es propiedad de Mojang Studios.

## ✨ Contribuciones

Las contribuciones son bienvenidas. Por favor, abre un issue o pull request para sugerencias.

---

**¡Disfruta tu servidor Minecraft con Docker!** 🚀
