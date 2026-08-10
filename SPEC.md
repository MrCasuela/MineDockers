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
| T13 | ~ | `minecraft-server/Dockerfile`: `ARG JAVA_XMS=2G`/`JAVA_XMX=4G`, fix `ENV JAVA_XMX=$JAVA_XMS`→`$JAVA_XMX` | V13 |
| T14 | . | `database.py`: UUID Mojang real (`api.mojang.com`) con fallback uuid4 | V14 |
| T15 | . | `database.py`: playtime delta online→offline | V15 |
| T16 | . | `app.py`: `/api/logs` sin fallback DB; `/api/server/restart` = stop+wait+start | V16,V17 |
| T17 | . | compose: bind `./backups:/backups`; `backup.sh` + `backup_handler.py` incluyen `.db` | V6 |
| T18 | . | `scripts/migrate-mysql-to-sqlite.py` one-off: players/bans export | V2 |
| T19 | . | README: auth, DB sqlite, backups, playit scripts, MySQL no expuesto | V1,V6,V9 |

## §B

| id | date | cause | fix |
|----|------|-------|-----|
| B1 | 2026-08-10 | `user:appuser`+`group_add` hardcoded rompe volúmenes root-owned; gid docker varía por host | entrypoint root: chown vols + gid socket auto-detect + `setpriv` drop |