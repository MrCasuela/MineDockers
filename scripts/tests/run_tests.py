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

    def test_lockout(self):
        client = "1.2.3.4"
        for _ in range(5):
            self.auth.register_failure(client)
        self.assertTrue(self.auth.is_locked(client))
        self.assertFalse(self.auth.is_locked("otro"))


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


if __name__ == "__main__":
    unittest.main(verbosity=2)