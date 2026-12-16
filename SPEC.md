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
- V10 — login: `compare_digest`, lockout 5 fallos/5 min; password nunca en logs ni responses.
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