#!/usr/bin/env python3
"""Suite de tests del panel (smoke funcional, sin pytest obligatorio).

Cubre invariantes V3 (WAL+FK), V10 (auth), V21 (migraciones), V8 (thread).
Módulos que dependen de flask se saltan si flask no está instalado.

Uso: python3 scripts/tests/run_tests.py
"""
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP_DIR = os.path.join(REPO, "web-panel", "app")
sys.path.insert(0, APP_DIR)


class TestDatabase(unittest.TestCase):
    """V3: sqlite WAL + FK on; V21: migraciones"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        from utils.database import Database, MIGRATIONS
        self.db = Database(os.path.join(self.tmp, "test.db"))
        self.Database = Database
        self.MIGRATIONS = MIGRATIONS

    def test_wal_and_fk(self):
        import sqlite3
        # _connect() aplica PRAGMAs (V3); verificar en la conexión del pool interno
        conn = self.db._connect()
        journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
        fk = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        conn.close()
        self.assertEqual(journal, "wal")
        self.assertEqual(fk, 1)

    def test_migrations_applied(self):
        import sqlite3
        conn = sqlite3.connect(self.db.db_path)
        ver = conn.execute("PRAGMA user_version").fetchone()[0]
        rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
        conn.close()
        self.assertEqual(ver, len(self.MIGRATIONS))
        self.assertEqual(sorted(r[0] for r in rows), [m[0] for m in self.MIGRATIONS])

    def test_audit(self):
        self.assertTrue(self.db.log_audit("test.action", "x", actor="tester"))
        rows = self.db.get_audit_logs()
        self.assertEqual(len(rows), 1)
        self.assertIn("[tester] test.action x", rows[0]["message"])

    def test_playtime_accrue(self):
        from datetime import datetime, timedelta
        now = datetime.now()
        self.db.execute_update(
            "INSERT INTO players (uuid, username, status, last_join) VALUES (?, ?, 'online', ?)",
            ("u-1", "steve", (now - timedelta(minutes=65)).isoformat())
        )
        self.db._accrue_playtime("u-1", (now - timedelta(minutes=65)).isoformat())
        row = self.db.execute_query("SELECT total_playtime FROM players WHERE uuid = 'u-1'")
        self.assertGreaterEqual(row[0]["total_playtime"], 64)


class TestAuth(unittest.TestCase):
    """V10: compare_digest + lockout"""

    def setUp(self):
        from utils.auth import AuthManager
        self.auth = AuthManager(username="admin", password="s3cret!", secret="k" * 32, enabled=True)

    def test_password_timing_safe(self):
        self.assertTrue(self.auth.check_password("s3cret!"))

    def test_token_roundtrip(self):
        token = self.auth.issue_token("admin")
        self.assertEqual(self.auth.verify_token(token), "admin")
        self.assertIsNone(self.auth.verify_token(token + "x"))

    def test_token_revoked_on_version_bump(self):
        token = self.auth.issue_token("admin")
        self.auth.bump_token_version()
        self.assertIsNone(self.auth.verify_token(token))
        self.assertEqual(self.auth.verify_token(self.auth.issue_token("admin")), "admin")

    def test_non_string_password_rejected(self):
        self.assertFalse(self.auth.check_password(12345))
        self.assertFalse(self.auth.check_password(None))


class TestWhitelist(unittest.TestCase):
    """V20: sync DB whitelist"""

    def test_crud(self):
        from utils.database import Database
        tmp = tempfile.mkdtemp()
        db = Database(os.path.join(tmp, "w.db"))
        self.assertTrue(db.add_whitelist("u-1", "steve"))
        rows = db.get_whitelist()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "steve")
        db.add_whitelist("u-1", "otro")  # INSERT OR IGNORE
        self.assertEqual(len(db.get_whitelist()), 1)
        self.assertTrue(db.remove_whitelist("u-1"))
        self.assertEqual(db.get_whitelist(), [])


class TestRconParse(unittest.TestCase):
    """V28: salida de comandos (tps) jamás entra como jugador"""

    def setUp(self):
        from utils.rcon_handler import RconHandler
        self.rcon = RconHandler("localhost", 25575, "x")

    def test_tps_garbage_not_player(self):
        resp = ("There are 1 of a max of 20 players online: "
                "overworld (minecraft:overworld): Mean tick time: 2.118 ms. Mean TPS: 20.000")
        players, cur, mx = self.rcon._parse_list(resp)
        self.assertEqual(players, [])
        self.assertEqual(cur, 1)

    def test_valid_names(self):
        players, cur, mx = self.rcon._parse_list(
            "There are 2 of a max of 20 players online: Steve, alex_123")
        self.assertEqual(players, ["Steve", "alex_123"])


class TestRconRecvExact(unittest.TestCase):
    """V27: recv parcial se ensambla; tamaño malo resetea conexión"""

    class FakeSocket:
        def __init__(self, chunks):
            self.buf = b"".join(chunks)
        def recv(self, n):
            out = self.buf[:n]
            self.buf = self.buf[n:]
            return out
        def sendall(self, data):
            return None
        def close(self):
            pass

    def test_partial_read_assembles(self):
        import struct
        from utils.rcon_handler import RconHandler
        payload = b"hello world\x00\x00"
        # Formato de RESPUESTA RCON: size | id | type | body(+2 nuls)
        body = struct.pack("<i", 0) + struct.pack("<i", 2) + payload
        msg = struct.pack("<i", len(body)) + body
        s = self.FakeSocket([msg[:1], msg[1:5], msg[5:12], msg[12:]])  # 4 trozos parciales
        r = RconHandler("h", 1, "p")
        r.socket = s
        r.authenticated = True
        out = r._send_packet(2, "hello")
        self.assertEqual(out, "hello world")

    def test_bad_size_raises_reset(self):
        import struct
        from utils.rcon_handler import RconHandler
        s = self.FakeSocket([struct.pack("<i", 10 ** 9)])
        r = RconHandler("h", 1, "p")
        r.socket = s
        r.authenticated = True
        out = r._send_packet(2, "x")
        self.assertIsNone(out)
        self.assertIsNone(r.socket)


class TestBackupRestore(unittest.TestCase):
    """V30: restore reemplaza mundo completo, DB vía backup API, settings conservados,
    rechaza traversal / entradas fuera de mundo+DB, aborta sin pre-restore"""

    def setUp(self):
        import sqlite3
        import tarfile
        from utils.backup_handler import BackupHandler
        from utils.database import Database
        self.tmp = tempfile.mkdtemp()
        self.backups = os.path.join(self.tmp, "backups")
        self.world = os.path.join(self.tmp, "world")
        os.makedirs(self.world)
        self.h = BackupHandler(self.backups)
        self.h.server_dir = self.world
        self.h.create_backup = lambda name=None, rcon=None: {"name": name}  # tar -C / no disponible en test
        self.db = Database(os.path.join(self.tmp, "live.db"))

        # Backup fuente: mundo con level.dat + DB con un jugador
        src = os.path.join(self.tmp, "src")
        os.makedirs(os.path.join(src, "minecraft/server/world/region"))
        os.makedirs(os.path.join(src, "data"))
        with open(os.path.join(src, "minecraft/server/world/level.dat"), "w") as f:
            f.write("old-world")
        src_db = Database(os.path.join(src, "data/minecraft.db"))
        src_db.execute_update("INSERT INTO players (uuid, username) VALUES ('u-b', 'fromBackup')")
        src_db.execute_update("INSERT INTO settings (key, value) VALUES ('panel_password_hash', 'OLD')")
        sqlite3.connect(src_db.db_path).execute("PRAGMA wal_checkpoint(TRUNCATE)").connection.close()
        with tarfile.open(os.path.join(self.backups, "good.tar.gz"), "w:gz") as tar:
            tar.add(os.path.join(src, "minecraft"), arcname="minecraft")
            tar.add(os.path.join(src, "data/minecraft.db"), arcname="data/minecraft.db")
        self.src = src

    def test_restore_replaces_world_and_db(self):
        with open(os.path.join(self.world, "stale.mca"), "w") as f:
            f.write("chunk-after-backup")
        self.db.execute_update("INSERT INTO settings (key, value) VALUES ('panel_password_hash', 'NEW')")
        res = self.h.restore_backup("good.tar.gz", db=self.db)
        self.assertTrue(res["success"], res)
        self.assertFalse(os.path.exists(os.path.join(self.world, "stale.mca")))
        with open(os.path.join(self.world, "level.dat")) as f:
            self.assertEqual(f.read(), "old-world")
        names = [r["username"] for r in self.db.execute_query("SELECT username FROM players")]
        self.assertEqual(names, ["fromBackup"])
        self.assertEqual(self.db.get_setting("panel_password_hash"), "NEW")
        self.assertEqual([f for f in os.listdir(self.backups) if f.startswith(".")], [])

    def test_rejects_bad_ids(self):
        for bad in ("../x.tar.gz", "a;b.tar.gz", "x", ".hidden.tar.gz"):
            res = self.h.restore_backup(bad, db=self.db)
            self.assertFalse(res["success"])
            self.assertEqual(res["code"], 400, bad)

    def test_rejects_member_outside_world(self):
        import tarfile
        evil = os.path.join(self.src, "app.py")
        with open(evil, "w") as f:
            f.write("pwned")
        with tarfile.open(os.path.join(self.backups, "evil.tar.gz"), "w:gz") as tar:
            tar.add(os.path.join(self.src, "minecraft"), arcname="minecraft")
            tar.add(evil, arcname="app/app.py")
        with open(os.path.join(self.world, "keep.dat"), "w") as f:
            f.write("x")
        res = self.h.restore_backup("evil.tar.gz", db=self.db)
        self.assertFalse(res["success"])
        self.assertEqual(res["code"], 400)
        self.assertTrue(os.path.exists(os.path.join(self.world, "keep.dat")))

    def test_aborts_without_safety_backup(self):
        self.h.create_backup = lambda name=None, rcon=None: None
        with open(os.path.join(self.world, "keep.dat"), "w") as f:
            f.write("x")
        res = self.h.restore_backup("good.tar.gz", db=self.db)
        self.assertFalse(res["success"])
        self.assertTrue(os.path.exists(os.path.join(self.world, "keep.dat")))

    def test_safe_name(self):
        from utils.backup_handler import BackupHandler
        h = BackupHandler(self.backups)
        self.assertEqual(h._safe_name("x; rm -rf /"), "x-rm-rf.tar.gz")
        self.assertEqual(h._safe_name("ok.tar.gz"), "ok.tar.gz")


class TestKickBan(unittest.TestCase):
    """V32: respuestas RCON clasificadas (textos reales MC 1.20); un ban por uuid"""

    def test_classify(self):
        from utils.rcon_handler import classify_response as c
        self.assertEqual(c('kick', None)[0], 'unavailable')
        self.assertEqual(c('kick', 'Kicked Steve: bye\n')[0], 'ok')
        self.assertEqual(c('kick', 'No player was found\n'), ('rejected', 'El jugador no está conectado'))
        self.assertEqual(c('ban', 'Banned jeb_: prueba\n')[0], 'ok')
        self.assertEqual(c('ban', 'Nothing changed. The player is already banned\n')[0], 'noop')
        self.assertEqual(c('ban', 'That player does not exist\n')[0], 'rejected')
        self.assertEqual(c('pardon', 'Unbanned jeb_\n')[0], 'ok')
        self.assertEqual(c('pardon', "Nothing changed. The player isn't banned\n")[0], 'noop')
        self.assertEqual(c('ban', 'Unknown or incomplete command')[0], 'rejected')

    def test_sanitize_reason(self):
        from utils.rcon_handler import sanitize_reason
        self.assertEqual(sanitize_reason("a\nb\x00c"), "a b c")
        self.assertEqual(len(sanitize_reason("x" * 500)), 200)

    def test_ban_upsert_and_flag(self):
        from utils.database import Database
        db = Database(os.path.join(tempfile.mkdtemp(), "t.db"))
        db.execute_update("INSERT INTO players (uuid, username) VALUES ('u1', 'steve')")
        self.assertTrue(db.ban_player("u1", "r1"))
        self.assertTrue(db.ban_player("u1", "r2", overwrite=False))  # re-ban noop: conserva razón
        self.assertEqual(db.get_bans()[0]["reason"], "r1")
        self.assertTrue(db.ban_player("u1", "r3"))
        bans = db.get_bans()
        self.assertEqual(len(bans), 1)
        self.assertEqual(bans[0]["reason"], "r3")
        self.assertEqual(db.get_player("u1")["banned"], 1)
        self.assertTrue(db.unban_player("u1"))
        self.assertEqual(db.get_player("u1")["banned"], 0)

    def test_migration_dedupes_existing(self):
        import sqlite3
        from utils.database import Database, SCHEMA
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        conn = sqlite3.connect(path)
        conn.executescript(SCHEMA)
        conn.execute("CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT)")
        conn.execute("INSERT INTO schema_migrations (version) VALUES (1)")
        for r in ("viejo", "nuevo"):
            conn.execute("INSERT INTO bans (uuid, username, reason, is_permanent) VALUES ('u1', 'steve', ?, 1)", (r,))
        conn.commit()
        conn.close()
        db = Database(path)
        bans = db.get_bans()
        self.assertEqual([b["reason"] for b in bans], ["nuevo"])


class TestBanSync(unittest.TestCase):
    """V33: banned-players.json de Minecraft = fuente de verdad; fallo de lectura conserva cache"""

    SAMPLE = """[
      {"uuid": "853C80EF-3C37-49FD-AA49-938B674ADAE6", "name": "jeb_",
       "created": "2026-12-16 22:23:48 +0000", "source": "Rcon", "expires": "forever", "reason": "consola"},
      {"uuid": "aaaa-temp", "name": "Temporal", "created": "2020-01-01 00:00:00 -0300",
       "source": "Notch", "expires": "2020-01-02 00:00:00 +0000", "reason": "vencido"}
    ]"""

    class FakeDocker:
        def __init__(self, text):
            self.text = text
            self.reads = 0

        def read_file(self, path):
            self.reads += 1
            return self.text

    def setUp(self):
        from utils.database import Database
        self.db = Database(os.path.join(tempfile.mkdtemp(), "t.db"))

    def test_parse(self):
        from utils.ban_sync import parse_banned_players
        rows = parse_banned_players(self.SAMPLE)
        self.assertEqual(rows[0]["uuid"], "853c80ef-3c37-49fd-aa49-938b674adae6")
        self.assertEqual(rows[0]["is_permanent"], 1)
        self.assertIsNone(rows[0]["expires_at"])
        self.assertEqual(rows[1]["banned_at"], "2020-01-01 03:00:00")  # -0300 → UTC
        self.assertEqual(rows[1]["is_permanent"], 0)
        with self.assertRaises(ValueError):
            parse_banned_players('{"no": "lista"}')

    def test_sync_replaces_and_flags(self):
        from utils.ban_sync import BanSync
        # ban local obsoleto (ya no está en Minecraft) + jugador conocido por nombre con uuid distinto
        self.db.execute_update("INSERT INTO players (uuid, username) VALUES ('u-old', 'viejo')")
        self.db.ban_player("u-old", "obsoleto")
        self.db.execute_update("INSERT INTO players (uuid, username) VALUES ('offline-uuid4', 'jeb_')")
        self.db.execute_update("INSERT INTO players (uuid, username) VALUES ('otro', 'JEB_')")
        self.db.execute_update("INSERT INTO players (uuid, username) VALUES ('t1', 'Temporal')")
        sync = BanSync(self.db, self.FakeDocker(self.SAMPLE))
        self.assertTrue(sync.sync())
        self.assertEqual(sync.source, "minecraft")
        names = sorted(b["name"] for b in self.db.get_bans())
        self.assertEqual(names, ["jeb_"])  # temporal vencido no se lista; obsoleto eliminado
        self.assertEqual(self.db.get_bans()[0]["banned_by"], "Rcon")
        self.assertEqual(self.db.get_player("offline-uuid4")["banned"], 1)  # match por nombre exacto
        self.assertEqual(self.db.get_player("otro")["banned"], 0)  # offline: JEB_ ≠ jeb_ (V34)
        self.assertEqual(self.db.get_player("u-old")["banned"], 0)
        self.assertEqual(self.db.get_player("t1")["banned"], 0)  # ban vencido

    def test_read_failure_keeps_cache(self):
        from utils.ban_sync import BanSync
        self.assertTrue(BanSync(self.db, self.FakeDocker(self.SAMPLE)).sync())
        for broken in (None, "[{trunc"):
            sync = BanSync(self.db, self.FakeDocker(broken))
            self.assertFalse(sync.sync())
            self.assertEqual(sync.source, "panel-cache")
            self.assertEqual(len(self.db.get_bans()), 1)

    def test_ttl(self):
        from utils.ban_sync import BanSync
        docker = self.FakeDocker("[]")
        sync = BanSync(self.db, docker, ttl=60)
        sync.sync()
        sync.sync()
        self.assertEqual(docker.reads, 1)
        sync.sync(force=True)
        self.assertEqual(docker.reads, 2)


class TestOfflineMode(unittest.TestCase):
    """V34: no premium → UUID offline idéntico a Minecraft, sin Mojang; rekey al cambiar de modo"""

    # Valores calculados con java.util.UUID.nameUUIDFromBytes en el contenedor minecraft
    JAVA = {"Steve": "5627dd98-e6be-3c21-b8a8-e92344183641",
            "steve": "53909932-f794-33c0-9329-948045a4c1ce"}

    def _db(self, path=None, online=False):
        from utils.database import Database
        return Database(path or os.path.join(tempfile.mkdtemp(), "t.db"), online_mode=online)

    def test_offline_uuid_matches_java(self):
        from utils.database import offline_uuid
        for name, expected in self.JAVA.items():
            self.assertEqual(offline_uuid(name), expected)

    def test_resolve_offline_never_calls_mojang(self):
        db = self._db()
        db._fetch_mojang_uuid = lambda name: self.fail("offline no debe consultar Mojang")
        self.assertEqual(db.resolve_uuid("Steve"), self.JAVA["Steve"])
        db.sync_online_players(["steve"])
        self.assertIsNotNone(db.get_player(self.JAVA["steve"]))

    def test_case_variants_are_distinct_players(self):
        db = self._db()
        db.sync_online_players(["Steve", "steve"])
        db.ban_player(self.JAVA["steve"], "solo minuscula")
        self.assertEqual(db.get_player(self.JAVA["steve"])["banned"], 1)
        self.assertEqual(db.get_player(self.JAVA["Steve"])["banned"], 0)

    def test_rekey_when_switching_to_offline(self):
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        online = self._db(path, online=True)
        online.execute_update("INSERT INTO players (uuid, username) VALUES ('premium-uuid', 'Steve')")
        online.execute_update("INSERT INTO whitelist (uuid, username) VALUES ('premium-uuid', 'Steve')")
        offline = self._db(path, online=False)
        self.assertIsNotNone(offline.get_player(self.JAVA["Steve"]))
        self.assertIsNone(offline.get_player("premium-uuid"))
        wl = offline.execute_query("SELECT uuid FROM whitelist")
        self.assertEqual(wl[0]["uuid"], self.JAVA["Steve"])


class TestNetwork(unittest.TestCase):
    """V31: subdominio validado; sin subdominio → configured False"""

    def test_unconfigured_and_invalid(self):
        from utils.network import NetworkInfo
        self.assertEqual(NetworkInfo("", None).status(), {"configured": False})
        self.assertEqual(NetworkInfo("bad.sub/../x", None).status(), {"configured": False})
        self.assertEqual(NetworkInfo("MiServer", None).domain, "miserver.duckdns.org")


class TestPasswordHash(unittest.TestCase):
    """V35: pbkdf2 600k, legacy 'salt:hash' (100k) sigue validando y pide rehash"""

    def test_new_and_legacy(self):
        import hashlib
        import secrets
        from utils.auth import hash_password, verify_password, needs_rehash
        h = hash_password("clave-larga")
        self.assertTrue(h.startswith("pbkdf2_sha256$600000$"))
        self.assertTrue(verify_password("clave-larga", h))
        self.assertFalse(verify_password("otra", h))
        self.assertFalse(needs_rehash(h))
        salt = secrets.token_hex(16)
        legacy = f"{salt}:" + hashlib.pbkdf2_hmac("sha256", b"vieja", bytes.fromhex(salt), 100_000).hex()
        self.assertTrue(verify_password("vieja", legacy))
        self.assertTrue(needs_rehash(legacy))


class TestTotp(unittest.TestCase):
    """V36: RFC 6238 (vectores oficiales SHA1), ventana ±1, anti-replay, recuperación"""
    SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # base32("12345678901234567890")

    def test_rfc6238_vectors(self):
        from utils import totp
        self.assertEqual(totp.code_at(self.SECRET, 59 // 30, digits=8), "94287082")
        self.assertEqual(totp.code_at(self.SECRET, 1111111109 // 30, digits=8), "07081804")
        self.assertEqual(totp.code_at(self.SECRET, 1234567890 // 30, digits=8), "89005924")

    def test_window_and_replay(self):
        from utils import totp
        now = 1_700_000_000
        prev = totp.code_at(self.SECRET, totp.current_step(now) - 1)
        step = totp.verify(self.SECRET, prev, now=now)
        self.assertEqual(step, totp.current_step(now) - 1)
        self.assertIsNone(totp.verify(self.SECRET, prev, last_step=step, now=now))  # replay
        old = totp.code_at(self.SECRET, totp.current_step(now) - 3)
        self.assertIsNone(totp.verify(self.SECRET, old, now=now))  # fuera de ventana
        self.assertIsNone(totp.verify(self.SECRET, "12ab56", now=now))

    def test_recovery_codes(self):
        from utils import totp
        codes = totp.generate_recovery_codes()
        self.assertEqual(len(set(codes)), 10)
        hashes = [totp.hash_recovery(c) for c in codes]
        self.assertEqual(totp.match_recovery(codes[3].upper().replace("-", " "), hashes), hashes[3])
        self.assertIsNone(totp.match_recovery("zzzzz-zzzzz", hashes))


class TestTwoFactor(unittest.TestCase):
    """V36: alta en 2 pasos, códigos de un uso, desactivar borra todo"""

    def setUp(self):
        from utils.database import Database
        from utils.twofa import TwoFactor
        self.db = Database(os.path.join(tempfile.mkdtemp(), "t.db"))
        self.tf = TwoFactor(self.db)

    def test_flow(self):
        from utils import totp
        self.assertFalse(self.tf.enabled)
        info = self.tf.begin_setup("admin")
        self.assertIn("otpauth://totp/", info["otpauth_uri"])
        self.assertFalse(self.tf.enabled)  # pendiente hasta confirmar
        good = totp.code_at(info["secret"], totp.current_step())
        self.assertIsNone(self.tf.confirm_setup("000000" if good != "000000" else "111111"))
        codes = self.tf.confirm_setup(totp.code_at(info["secret"], totp.current_step()))
        self.assertEqual(len(codes), 10)
        self.assertTrue(self.tf.enabled)
        # el código usado en el alta no sirve otra vez
        self.assertIsNone(self.tf.verify(totp.code_at(info["secret"], totp.current_step()), allow_recovery=False))
        self.assertEqual(self.tf.verify(codes[0]), "recovery")
        self.assertIsNone(self.tf.verify(codes[0]))  # un solo uso
        self.assertEqual(self.tf.status()["recovery_remaining"], 9)
        self.tf.disable()
        self.assertFalse(self.tf.enabled)
        self.assertIsNone(self.db.get_setting("totp_recovery"))


class TestLimiter(unittest.TestCase):
    """V35: 5 intentos → espera 1,2,4…min tope 60; reset 24h; global solo IPs públicas"""

    def setUp(self):
        from utils.database import Database
        from utils.limiter import AttemptLimiter
        self.now = [1_000_000.0]
        self.db = Database(os.path.join(tempfile.mkdtemp(), "t.db"))
        self.lim = AttemptLimiter(self.db, clock=lambda: self.now[0])

    def _fail(self, n, ip="192.168.1.50"):
        state = None
        for _ in range(n):
            state = self.lim.fail("login", ip)
        return state

    def test_exponential_schedule_and_cap(self):
        st = self._fail(4)
        self.assertEqual(st, {"retry_after": 0, "remaining": 1})
        waits = []
        for i in range(9):
            st = self._fail(1 if i == 0 else 5)
            waits.append(st["retry_after"])
            self.now[0] += st["retry_after"]  # espera cumplida → 5 intentos nuevos
            self.assertEqual(self.lim.check("login", "192.168.1.50"), {"retry_after": 0, "remaining": 5})
        self.assertEqual(waits[:7], [60, 120, 240, 480, 960, 1920, 3600])
        self.assertEqual(waits[7:], [3600, 3600])

    def test_reset_after_quiet_day_and_success(self):
        self._fail(5)
        self.now[0] += 86401
        self.assertEqual(self._fail(1)["remaining"], 4)
        self.lim.success("login", "192.168.1.50")
        self.assertEqual(self.lim.check("login", "192.168.1.50")["remaining"], 5)

    def test_scopes_and_ips_independent(self):
        self._fail(5)
        self.assertGreater(self.lim.check("login", "192.168.1.50")["retry_after"], 0)
        self.assertEqual(self.lim.check("login", "192.168.1.51")["retry_after"], 0)
        self.assertEqual(self.lim.check("recover", "192.168.1.50")["retry_after"], 0)

    def test_global_internet_bucket_spares_lan(self):
        for i in range(20):  # 20 IPs públicas distintas, 1 intento c/u
            self.lim.fail("login", f"8.8.{i}.1")
        self.assertGreater(self.lim.check("login", "9.9.9.9")["retry_after"], 0)
        self.assertEqual(self.lim.check("login", "192.168.1.50")["retry_after"], 0)
        self.lim.clear(["login"])
        self.assertEqual(self.lim.check("login", "9.9.9.9")["retry_after"], 0)


class TestClientIP(unittest.TestCase):
    """V35: X-Forwarded-For solo vale desde proxy de confianza; se toma la entrada del proxy"""

    def setUp(self):
        from utils.limiter import ClientIP
        self.c = ClientIP(["frontend"], hops=1, resolver=lambda h: ["172.18.0.3"])

    def test_spoofing(self):
        # directo (p.ej. :8080): XFF ignorado
        self.assertEqual(self.c.get("172.18.0.1", "6.6.6.6"), "172.18.0.1")
        # vía nginx: nginx añade la IP real al final; lo que mandó el cliente queda antes
        self.assertEqual(self.c.get("172.18.0.3", "6.6.6.6, 192.168.100.20"), "192.168.100.20")
        self.assertEqual(self.c.get("172.18.0.3", "basura"), "172.18.0.3")
        self.assertEqual(self.c.get("172.18.0.3", None), "172.18.0.3")


class TestBackupNoSecrets(unittest.TestCase):
    """V36: el snapshot de DB del backup no lleva settings (hash, 2FA)"""

    def test_snapshot_strips_settings(self):
        import shutil
        import sqlite3
        from utils.backup_handler import BackupHandler, DB_MEMBER
        from utils.database import Database
        tmp = tempfile.mkdtemp()
        db = Database(os.path.join(tmp, "live.db"))
        db.set_setting("panel_password_hash", "SECRET-HASH")
        db.set_setting("totp_secret", "SECRET-TOTP")
        db.execute_update("INSERT INTO players (uuid, username) VALUES ('u1', 'steve')")
        h = BackupHandler(os.path.join(tmp, "backups"))
        h.db_file = db.db_path
        snap = h._snapshot_db()
        try:
            path = os.path.join(snap, DB_MEMBER)
            conn = sqlite3.connect(path)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT username FROM players").fetchone()[0], "steve")
            conn.close()
            with open(path, "rb") as f:
                raw = f.read()
            self.assertNotIn(b"SECRET-TOTP", raw)
            self.assertNotIn(b"SECRET-HASH", raw)
        finally:
            shutil.rmtree(snap, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)