# SPEC — Endurecimiento panel + SQLite + fixes runtime

## §G

Endurecer panel Minecraft: auth JWT admin único, web-panel no-root, MySQL→SQLite, y fixes de bugs runtime (server.properties, JVM, UUIDs, restart, logs, backups). Scope single-server homelab.

## §C

- **Auth**: admin único vía `.env` (`PANEL_ADMIN_USER`, `PANEL_ADMIN_PASSWORD`, `PANEL_SECRET_KEY`); JWT stateless, bearer header, en localStorage frontend. Sin cookies → sin CSRF.
- **Docker socket**: se mantiene, read-only, con app no-root (`appuser` + `group_add` gid docker). Auth es la defensa principal.
- **server.properties**: SIEMPRE regenerado desde env en cada arranque (pierde edits manuales — aceptado).
- **SQLite**: stdlib, cero dependencias nuevas. API `Database` estable — `app.py` y utils no cambian firmas.
- WAL mode + thread-safe (Flask multi-thread).
- Backups: bind `./backups:/backups` + archivo `.db` incluido.
- Fresh install sin pasos extra. MySQL existente → script one-off opcional.
- API pública y shapes de respuesta inmutables (salvo auth: 401 nuevo).

## §I

- `docker-compose.yml` — servicios `mysql-db`(morir), `web-panel` (env/user/groups), volúmenes.
- `.env` / `.env.example` — `DB_*`→`DB_PATH`, `PANEL_*`, `DOCKER_HOST_GID`.
- `minecraft-server/Dockerfile` — ARG JVM, ENV XMX bug.
- `minecraft-server/entrypoint.sh` — server.properties, warning RCON.
- `web-panel/Dockerfile` + `web-panel/entrypoint.sh` (nuevo) — chown+drop a appuser.
- `web-panel/app/app.py` — auth, CORS, logs, restart, warnings secrets.
- `web-panel/app/utils/` — `database.py` (sqlite, UUID Mojang, playtime), `auth.py` (nuevo), resto intacto.
- `web-panel/requirements.txt` — quitar mysql-connector, +PyJWT.
- `web-panel/nginx.conf` — security headers.
- `web-panel/frontend/src/` — `Login.jsx` (nuevo), `App.jsx`, `Layout.jsx`, `store/store.js`, `services/api.js`.
- `database/init.sql` → `database/schema.sql` (sqlite).
- `scripts/backup.sh`, `scripts/migrate-mysql-to-sqlite.py` (nuevo).
- `README.md` — auth, DB sqlite, backups, docs obsoletas.

## §V

- V1 — sin MySQL: `docker compose ps` sin `mysql-db`; health OK.
- V2 — API `Database` estable: `app.py` sin cambios de llamadas.
- V3 — conexión sqlite con `PRAGMA journal_mode=WAL` + `foreign_keys=ON`.
- V4 — escrituras serializadas; nunca "database is locked".
- V5 — `minecraft.db` en volumen `panel-data:/data`; sobrevive `down` sin `-v`.
- V6 — backups incluyen `minecraft.db`; escritos en `./backups` del host.
- V7 — `is_connected()` = archivo existe + `PRAGMA integrity_check` ok.
- V8 — thread-safe: `check_same_thread=False` + lock por operación.
- V9 — todo `/api/*` exige token salvo `/health` y `/api/login`; sin token → 401; token inválido/expirado → 401.
- V10 — login: `compare_digest`; lockout → ver V35; password nunca en logs ni responses.
- V11 — web-panel corre `appuser` (no root); socket `ro`; `no-new-privileges`.
- V12 — `server.properties` regenerado cada arranque desde env; cambio `.env` + `restart` aplica.
- V13 — JVM: `JAVA_XMX` real (fix `$JAVA_XMS`); ARG defaults numéricos.
- V14 — UUIDs reales de Mojang en `players`; fallback offline uuid4.
- V15 — `total_playtime` suma delta al pasar online→offline.
- V16 — `/api/logs` y `/api/logs/download` usan solo `docker_client`; sin rama DB.
- V17 — restart = RCON stop → wait → `start_container()`; server vuelve solo.
- V18 — placeholders secrets (`changeme`, `tu_contraseña_*`) → log warning al arranque.
- V19 — CORS restringido a `PANEL_ALLOWED_ORIGINS` o same-origin (proxied nginx).
- V20 — whitelist sync DB↔RCON: add/remove ejecuta RCON + escribe DB; UUID real Mojang.
- V21 — migraciones: `schema_migrations` + `PRAGMA user_version`; schema evoluciona por migrations, no solo `CREATE IF NOT EXISTS`.
- V22 — auditoría: acciones admin (op/deop/kick/ban/unban/command/start/stop/restart/backups) registradas en `server_logs` (`log_type='audit'`); `GET /api/audit`.
- V23 — cambio password persiste en DB (`settings`, pbkdf2); env = bootstrap fallback; tokens vigentes no se invalidan (stateless, documentado).
- V24 — alertas: webhook (ntfy-style) en transición down→recover cuando `ALERT_WEBHOOK_URL` set; vacío = off, sin críticas.
- V25 — RCON NO publicado al host: solo red interna compose (`MC_HOST=minecraft`).
- V26 — clamps inputs: `delay` restart int 5–60; `limit` logs 1–1000; `Retry-After` header en 429.
- V27 — RCON: lectura de respuesta byte-exacta (loop `recv` hasta `response_length`); tamaño inválido (>16KB) → reset conexión, nunca parsear basura.
- V28 — nombres de jugador validados `^\w{1,16}$` antes de entrar a `players`; salida de comandos (tps/etc.) jamás se registra como jugador.
- V29 — Duck DNS opt-in (`COMPOSE_PROFILES=duckdns`); sin profile `compose config --services` no lista `duckdns`. Token solo en `.env` (gitignored). Port forward documentado SOLO 25565/TCP; 8080/3000 nunca expuestos a WAN. playit.gg queda como respaldo CGNAT.
- V30 — restore: ids validados (`^[A-Za-z0-9][\w.-]*\.tar\.gz$`, sin traversal); tar solo con `minecraft/server/world/**` + `data/minecraft.db` (sin links/abs/`..`); `pre-restore-*` obligatorio o aborta; mundo reemplazado completo (no merge); DB vía sqlite backup API conservando `settings`; extracción temporal fuera de bind mounts; fallo → 4xx/5xx (nunca 200); server online solo con `restart:true` (RCON stop → restore → start). Nombres de backup saneados; tar sin `shell=True`.
- V31 — tarjeta acceso público: `GET /api/network` (dominio, IP DNS vs IP pública cache 5 min, estado contenedor duckdns); `POST /api/network/check` bajo demanda vía mcsrvstat (cache 60s). Sin `DUCKDNS_SUBDOMAIN` válido → `configured:false`.
- V32 — kick/ban/unban: éxito SOLO si Minecraft confirma (`classify_response`: ok/noop → 200; rechazado → 409; RCON caído → 503); DB `bans` solo se escribe si el ban se aplicó; re-ban (noop) conserva razón original; un ban por uuid (`ux_bans_uuid`, migración 002 deduplica); razón sin caracteres de control, ≤200; UI: expulsar solo online, badge BANEADO, sección Baneados con desbanear.
- V33 — bans: `banned-players.json` de Minecraft = fuente de verdad. Leído vía Docker `get_archive` (sin exec; sirve con MC detenido); `bans` = espejo reemplazado en una transacción. Sync TTL 10s en GET players/bans; forzado tras ban/unban del panel y tras comando de consola `ban`/`pardon`. Lectura fallida / JSON inválido → conserva cache y `X-Bans-Source: panel-cache` (UI avisa). Flag `banned` por uuid O nombre, solo bans activos (permanentes o no vencidos).
- V34 — no premium: panel recibe `ONLINE_MODE` (mismo `.env` que minecraft). Offline → UUID = `nameUUIDFromBytes("OfflinePlayer:"+nombre)` (verificado contra Java del contenedor), sin llamar a Mojang; nombres sensibles a mayúsculas (`Steve` ≠ `steve`); flag `banned` por uuid o nombre EXACTO; al arrancar en offline se re-key players/whitelist con UUID offline (omite choques). Online → Mojang como antes. Panel y minecraft deben correr con el mismo valor (recrear ambos al cambiarlo).
- V35 — bloqueo exponencial persistente (tabla `auth_attempts`, migración 003): 5 fallos → espera 1 min, luego 2, 4, 8… tope 60 min; tras cada espera 5 intentos nuevos; éxito o 24 h sin fallos → cero. Buckets por scope (`login`, `password`, `recover`, `2fa`) × IP, + bucket global `internet` (20 fallos sumando IPs públicas; IPs privadas nunca lo consumen ni sufren). Fallos durante bloqueo no acumulan. 429 + `Retry-After` + `retry_after`; 401/403 con `remaining`. IP real: `X-Forwarded-For` solo si `remote_addr` ∈ IPs de `PANEL_TRUSTED_PROXY_HOSTS` (def. `frontend`), entrada `-PANEL_TRUSTED_PROXY_HOPS` (def. 1); directo → `remote_addr`. pbkdf2-sha256 600k (`pbkdf2_sha256$iter$salt$hash`); legacy `salt:hash` 100k valida y se rehashea en login.
- V36 — 2FA TOTP (RFC 6238, SHA1/6/30 s, ±1 paso, anti-replay `totp_last_step`) solo para: cambiar contraseña, recuperar (`POST /api/auth/recover`, público), desactivar/regenerar 2FA. Login = usuario + contraseña. Alta en 2 pasos (contraseña → QR SVG → código confirma). 10 códigos de recuperación un solo uso, guardados como sha256. Recover: mismo mensaje para usuario/código malo o 2FA inactivo (sin oráculo); éxito limpia bloqueos. Backups: DB vía sqlite backup API sin `settings` + VACUUM (hash/secretos nunca en `.tar.gz`). Último recurso: `manage.py reset-password|disable-2fa|unlock` como `appuser` (acceso host).
- V37 — `token_version` (settings) en claim `ver`: cambiar/recuperar contraseña sube versión → todas las sesiones previas 401; cambio desde panel devuelve token nuevo para la sesión actual. Fallos de contraseña/código con sesión = 403 (no 401: no cierra sesión en frontend).
- V38 — panel sirve con gunicorn (1 worker gthread × `PANEL_THREADS`=4, timeout 660 s > restore 600 s); 1 proceso porque cachés en memoria (BanSync, NetworkInfo, `token_version`) asumen proceso único. `scripts/generate_secrets.sh` imprime secretos aleatorios (no toca `.env`).

## §T v2.8 — fase 1 hardening auth (antes de panel público)

| id | st | task | V |
|----|----|------|---|
| T57 | x | `utils/limiter.py`: `AttemptLimiter` exponencial + bucket internet; `ClientIP` proxy de confianza; migración 003 | V35 |
| T58 | x | `utils/auth.py`: pbkdf2 600k + rehash legacy; `token_version`; fuera lockout en memoria | V35,V37 |
| T59 | x | `utils/totp.py` (stdlib) + `utils/twofa.py`: alta 2 pasos, verify anti-replay, códigos recuperación | V36 |
| T60 | x | `app.py`: login/password/recover/2fa con limiter; 403 vs 401; token nuevo al cambiar | V35–V37 |
| T61 | x | backups sin `settings` (`_snapshot_db`, también consistente con WAL) | V36 |
| T62 | x | gunicorn en entrypoint; `manage.py`; `scripts/generate_secrets.sh`; compose/.env.example proxy vars | V38,V36 |
| T63 | x | frontend: countdown login, `/recuperar`, `TwoFactorCard`, código 2FA al cambiar contraseña | V35,V36 |
| T64 | x | tests: hash, TOTP RFC, 2FA, limiter, ClientIP, backup sin secretos (42 total); verify en vivo 19/19 | V35–V38 |
| T65 | ~ | IP real en Docker Desktop: todo llega como `172.18.0.1` (gateway VM), CONFIRMADO 2026-12-18 desde celular en LAN → por IP = global, exención LAN no distingue. Decisión: fase 2 con Caddy en host (se mantiene Docker Desktop por su GUI); Docker Engine nativo queda como alternativa opcional en CHECKLIST | V35 |

## §T v2.7 — jugadores no premium (offline-mode)

| id | st | task | V |
|----|----|------|---|
| T54 | x | `database`: `offline_uuid`, `Database(online_mode)`, `resolve_uuid` por modo, `sync_online_players` usa `resolve_uuid`, `_rekey_offline`, match nombre exacto | V34,V14,V20 |
| T55 | x | `app.py` + compose: `ONLINE_MODE` al web-panel | V34 |
| T56 | x | tests `TestOfflineMode` (4, valores Java reales) + ajuste `TestBanSync` mayúsculas; verify en contenedor | V34 |

## §T v2.6 — bans sincronizados con Minecraft

| id | st | task | V |
|----|----|------|---|
| T49 | x | `DockerClient.read_file` (get_archive) + `utils/ban_sync.py` (`parse_banned_players`, `BanSync` TTL/force) | V33 |
| T50 | x | `Database.replace_bans` (transacción), `get_bans` +`banned_by`/`expires_at`, flag `banned` activo por uuid/nombre | V33 |
| T51 | x | `app.py`: sync en GET players/player/bans (+header `X-Bans-Source`), force tras ban/unban y comando `ban`/`pardon`; fallback DB local si sync falla | V33,V32 |
| T52 | x | frontend: indicador sincronizado / aviso cache, autor del ban, vencimiento de temporales | V33 |
| T53 | x | tests `TestBanSync` (4) + verify live (ban/pardon consola visibles al instante; desbanear desde panel jugador nunca conectado) | V33 |

## §T v2.5 — expulsar/banear/desbanear fiables

| id | st | task | V |
|----|----|------|---|
| T44 | x | `rcon_handler`: `classify_response` (textos reales verificados vía RCON) + `sanitize_reason`; kick/ban/pardon devuelven respuesta cruda | V32 |
| T45 | x | `database`: migración 002 (dedupe + UNIQUE uuid), `ban_player` upsert/`overwrite`, `get_ban`, flag `banned` en players | V32,V21 |
| T46 | x | `app.py`: endpoints kick/ban/unban con códigos reales; DB solo tras confirmación | V32 |
| T47 | x | frontend: `Players.jsx` (kick solo online, BANEADO, desbanear, sección Baneados, error en modal); store propaga errores; fix `is_op` 0 renderizado | V32 |
| T48 | x | tests `TestKickBan` (4) + verify live (kick offline 409, ban/re-ban/unban/re-unban 200, 1 fila) | V32 |

## §T v2.4 — restore desde panel + Duck DNS en panel

| id | st | task | V |
|----|----|------|---|
| T37 | x | `backup_handler`: `_safe_name`/`_resolve`, validación miembros tar, pre-restore obligatorio, clear+copytree mundo, tar sin shell | V30 |
| T38 | x | `Database.restore_from`: sqlite backup API + conservar `settings` + re-`_init_db` | V30 |
| T39 | x | `app.py` restore: `restart` (RCON stop → docker stop → restore → start), códigos HTTP reales; delete 400 en error | V30 |
| T40 | x | `utils/network.py` + `/api/network`, `/api/network/check`; `DockerClient.get_container_status`; compose `DUCKDNS_SUBDOMAIN` en web-panel | V31 |
| T41 | x | frontend: `PublicAccess.jsx` en Dashboard; Backups restore con checkbox restart + estado; `Modal confirmDisabled` | V30,V31 |
| T42 | x | tests: `TestBackupRestore` (5) + `TestNetwork` | V30,V31 |
| T43 | x | verify live: restore restart=true end-to-end (30s, stop limpio RCON, mundo reemplazado, MC vuelve) | V30 |

## §T v2.3 — acceso remoto Duck DNS

| id | st | task | V |
|----|----|------|---|
| T34 | x | compose: servicio `duckdns` (`lscr.io/linuxserver/duckdns`, `profiles: [duckdns]`, env `DUCKDNS_SUBDOMAIN`/`DUCKDNS_TOKEN`/`TZ`) | V29 |
| T35 | x | `.env.example`: sección Duck DNS + `COMPOSE_PROFILES` | V29 |
| T36 | x | `TUNNELING.md`/README: Duck DNS principal (port forward, whitelist, NAT loopback, CGNAT check), playit respaldo | V29,V25 |

## §T v2.2 — endurecimiento fino + features

| id | status | task | cites |
|----|--------|------|-------|
| T20 | x | compose: quitar `25575:25575` (RCON solo red interna) | V25 |
| T21 | x | `app.py`: clamp `delay` restart 5–60 int; clamp `limit` logs 1–1000 (también download); `Retry-After` en 429 | V26 |
| T22 | x | auditoría: `db.log_audit()` + calls op/deop/kick/ban/unban/command/start/stop/restart/backups + `GET /api/audit` | V22 |
| T23 | x | migraciones: `schema_migrations` + `user_version` + runner en `_init_db`; `001_baseline` no-op | V21 |
| T24 | x | backup consistente: RCON `save-all flush` → `save-off` → tar → `save-on` (skip si RCON down); `create_backup(name, rcon=None)` | V6 |
| T25 | x | whitelist: `GET/POST /api/whitelist`, `DELETE /api/whitelist/<uuid>`; RCON whitelist + sync DB; UI sección frontend | V20 |
| T26 | x | compose: healthchecks web-panel (`curl /health`) + frontend (`wget /`) + `start_period` | - |
| T27 | x | commit `package-lock.json` (builds reproducibles) | - |
| T28 | x | `scripts/tests/`: tests sqlite/auth/migraciones al repo (desde /tmp); skip si falta flask | V3,V10 |
| T29 | x | README: cron backup sample (`0 3 * * *`); drop `FLASK_ENV` (deprecado) de compose/.env.example | - |
| T30 | x | password: tabla `settings` + `POST /api/settings/password` (current+new, pbkdf2); env bootstrap; UI form Layout | V23 |
| T31 | x | alertas: `utils/alerting.py` thread poll estado; webhook en down/recover; env `ALERT_WEBHOOK_URL`,`ALERT_INTERVAL` | V24 |
| T32 | x | README: HTTPS docs-only (Caddyfile sample + CA local + `PANEL_ALLOWED_ORIGINS`) | - |
| T33 | x | verify final: `compose config -q` + tests + `npm run build` | V1,V9 |

## §T

| id | status | task | cites |
|----|--------|------|-------|
| T1 | x | `utils/database.py` → sqlite3: WAL, FK on, lock, conexión por request | V2,V3,V4,V8 |
| T2 | x | `database/schema.sql`: CREATE tables + índices + `is_op`; dies `init.sql` | V2,V3 |
| T3 | x | compose: quitar `mysql-db` + `depends_on`, volumen `panel-data:/data`, env `DB_PATH` en web-panel | V1,V5 |
| T4 | x | compose web-panel: quitar `user: 0:0`, `security_opt: no-new-privileges`, socket `ro` | V11 |
| T5 | x | `web-panel/entrypoint.sh` (nuevo) + Dockerfile: root chown vols + gid socket auto-detect + `setpriv` drop a appuser | V11 |
| T6 | x | `.env`/`.env.example`: `DB_*`→`DB_PATH`, `PANEL_*`, docs | V1,V9 |
| T7 | x | `requirements.txt`: quitar `mysql-connector-python`/`PyMySQL`, +`PyJWT` | V1,V9 |
| T8 | x | `utils/auth.py` (nuevo): JWT issue/verify, `compare_digest`, lockout, `@require_auth` | V9,V10 |
| T9 | x | `app.py`: `/api/login`, `/api/me`, decoradores, CORS origins env, warnings secrets | V9,V10,V18,V19 |
| T10 | x | frontend: `Login.jsx`, store auth+localStorage, axios interceptor, route guard, logout en Layout | V9 |
| T11 | x | `nginx.conf`: X-Frame-Options, nosniff, Referrer-Policy, `/api` no-store | V9 |
| T12 | x | `minecraft-server/entrypoint.sh`: server.properties siempre regenerado + vars (view-distance, pvp, white-list, motd) | V12 |
| T13 | x | `minecraft-server/Dockerfile`: `ARG JAVA_XMS=2G`/`JAVA_XMX=4G`, fix `ENV JAVA_XMX=$JAVA_XMS`→`$JAVA_XMX` | V13 |
| T14 | x | `database.py`: UUID Mojang real (`api.mojang.com`) con fallback uuid4 | V14 |
| T15 | x | `database.py`: playtime delta online→offline | V15 |
| T16 | x | `app.py`: `/api/logs` sin fallback DB; `/api/server/restart` = stop+wait+start | V16,V17 |
| T17 | x | compose: bind `./backups:/backups`; `backup.sh` + `backup_handler.py` incluyen `.db` | V6 |
| T18 | x | `scripts/migrate-mysql-to-sqlite.py` one-off: players/bans export | V2 |
| T19 | x | README: auth, DB sqlite, backups, playit scripts, MySQL no expuesto | V1,V6,V9 |

## §B

| id | date | cause | fix |
|----|------|-------|-----|
| B1 | 2026-08-10 | `user:appuser`+`group_add` hardcoded rompe volúmenes root-owned; gid docker varía por host | entrypoint root: chown vols + gid socket auto-detect + `setpriv` drop |
| B2 | 2026-08-10 | `socket.recv` parcial deja resto en buffer; texto de `forge tps` se parsea como jugador y entra a `players` | V27,V28 |
| B3 | 2026-12-16 | Docker Desktop: restore extraía tar a temp en `/backups` (bind mount virtiofs) → hilo en I/O ininterrumpible en la VM, PID1 panel zombie, `docker exec/top/restart` colgados. Además `docker stop` mata MC con 137: `run.sh` de Forge no hace `exec` java, SIGTERM no llega | temp en `/tmp` del contenedor; restore apaga MC por RCON `stop` antes de `docker stop`; `up --build` sin `--no-deps` recrea `minecraft` (dep) |
