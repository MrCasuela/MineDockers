#!/usr/bin/env python3
"""Migración one-off: MySQL -> SQLite.

Uso:
    python scripts/migrate-mysql-to-sqlite.py --mysql-host H --mysql-user U \
        --mysql-password P --mysql-db D --sqlite /data/minecraft.db
Sin args: lee .env (DB_HOST/DB_USER/DB_PASSWORD/DB_NAME -> DB_PATH).
"""
import argparse
import os
import sys


def parse_env(path=".env"):
    env = {}
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def main():
    env = parse_env()
    parser = argparse.ArgumentParser(description="Migra MySQL -> SQLite")
    parser.add_argument("--mysql-host", default=env.get("DB_HOST", "localhost"))
    parser.add_argument("--mysql-port", type=int, default=int(env.get("DB_PORT", "3306")))
    parser.add_argument("--mysql-user", default=env.get("DB_USER", "root"))
    parser.add_argument("--mysql-password", default=env.get("DB_PASSWORD", ""))
    parser.add_argument("--mysql-db", default=env.get("DB_NAME", "minecraft_db"))
    parser.add_argument("--sqlite", default=env.get("DB_PATH", "/data/minecraft.db"))
    args = parser.parse_args()

    try:
        import pymysql
    except ImportError:
        print("ERROR: pip install PyMySQL primero")
        sys.exit(1)

    print("Conectando a MySQL {}:{}/{}".format(args.mysql_host, args.mysql_port, args.mysql_db))
    conn = pymysql.connect(
        host=args.mysql_host, port=args.mysql_port,
        user=args.mysql_user, password=args.mysql_password,
        database=args.mysql_db, cursorclass=pymysql.cursors.DictCursor,
    )
    mysql = conn.cursor()

    import sqlite3
    sqlite = sqlite3.connect(args.sqlite)
    cur = sqlite.cursor()

    fschema = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "database", "schema.sql")
    if os.path.exists(fschema):
        cur.executescript(open(fschema).read())
    else:
        print("ADVERTENCIA: no existe database/schema.sql; crea el schema manualmente")
        sys.exit(1)

    tables = {
        "players":      ["id", "uuid", "username", "first_join", "last_join", "total_playtime", "status", "is_op"],
        "player_stats": ["id", "player_id", "kills", "deaths", "blocks_placed", "blocks_broken", "distance_traveled", "updated_at"],
        "bans":         ["id", "uuid", "username", "reason", "banned_by", "banned_at", "expires_at", "is_permanent"],
        "whitelist":    ["id", "uuid", "username", "added_by", "added_at"],
        "server_logs":  ["id", "log_type", "message", "player_id", "created_at"],
    }

    for table, cols in tables.items():
        try:
            mysql.execute("SELECT * FROM {}".format(table))
        except pymysql.err.ProgrammingError:
            print("Omitido {}: tabla no existe en MySQL".format(table))
            continue
        rows = mysql.fetchall()
        if not rows:
            print("Omitido {}: 0 filas".format(table))
            continue
        placeholders = ", ".join(["?"] * len(cols))
        colnames = ", ".join(cols)
        cur.executemany(
            "INSERT OR IGNORE INTO {} ({}) VALUES ({})".format(table, colnames, placeholders),
            [tuple(r.get(c) for c in cols) for r in rows],
        )
        print("OK {}: {} filas".format(table, len(rows)))

    sqlite.commit()
    print()
    print("Migración completa -> {}".format(args.sqlite))
    print("Levanta el panel: docker compose up -d")


if __name__ == "__main__":
    main()