-- ============================================
-- Schema SQLite - Panel Minecraft
-- Definición canónica igual a SCHEMA en utils/database.py
-- ============================================

CREATE TABLE IF NOT EXISTS players (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid TEXT UNIQUE NOT NULL,
    username TEXT NOT NULL,
    first_join TEXT DEFAULT (datetime('now')),
    last_join TEXT,
    total_playtime INTEGER DEFAULT 0,
    status TEXT DEFAULT 'offline',
    is_op INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS player_stats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id INTEGER NOT NULL,
    kills INTEGER DEFAULT 0,
    deaths INTEGER DEFAULT 0,
    blocks_placed INTEGER DEFAULT 0,
    blocks_broken INTEGER DEFAULT 0,
    distance_traveled INTEGER DEFAULT 0,
    updated_at TEXT,
    FOREIGN KEY (player_id) REFERENCES players(id) ON DELETE CASCADE,
    UNIQUE (player_id)
);

CREATE TABLE IF NOT EXISTS bans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid TEXT NOT NULL,
    username TEXT NOT NULL,
    reason TEXT,
    banned_by TEXT,
    banned_at TEXT DEFAULT (datetime('now')),
    expires_at TEXT,
    is_permanent INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS whitelist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid TEXT UNIQUE NOT NULL,
    username TEXT NOT NULL,
    added_by TEXT,
    added_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS server_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    log_type TEXT NOT NULL,
    message TEXT NOT NULL,
    player_id INTEGER,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (player_id) REFERENCES players(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_players_uuid ON players(uuid);
CREATE INDEX IF NOT EXISTS idx_players_username ON players(username);
CREATE INDEX IF NOT EXISTS idx_server_logs_player ON server_logs(player_id);
CREATE INDEX IF NOT EXISTS idx_server_logs_type ON server_logs(log_type);
CREATE INDEX IF NOT EXISTS idx_bans_uuid ON bans(uuid);