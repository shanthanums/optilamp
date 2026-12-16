"""SQLite storage. The file optilamp.db is created next to app.py on first run."""
import json
import sqlite3
import threading
import time

from . import config

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    pw_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',      -- active | pending | blocked
    created_at REAL NOT NULL,
    last_login REAL,
    last_seen REAL,
    login_count INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    locked_until REAL NOT NULL DEFAULT 0,
    session_ver INTEGER NOT NULL DEFAULT 1        -- bump to sign the user out everywhere
);
CREATE TABLE IF NOT EXISTS makers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    pw_hash TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT 'viewer',          -- owner | admin | viewer
    status TEXT NOT NULL DEFAULT 'invited',       -- invited | active | blocked
    totp_secret TEXT NOT NULL DEFAULT '',
    invite_hash TEXT NOT NULL DEFAULT '',
    invite_expires REAL NOT NULL DEFAULT 0,
    invited_by TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    last_login REAL,
    last_seen REAL,
    failed INTEGER NOT NULL DEFAULT 0,
    locked_until REAL NOT NULL DEFAULT 0,
    session_ver INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started REAL NOT NULL,
    ended REAL NOT NULL,
    seconds INTEGER NOT NULL DEFAULT 0,
    conc INTEGER NOT NULL DEFAULT 0,
    drowsy_events INTEGER NOT NULL DEFAULT 0,
    yawns INTEGER NOT NULL DEFAULT 0,
    phone_s INTEGER NOT NULL DEFAULT 0,
    away_s INTEGER NOT NULL DEFAULT 0,
    lux_sum REAL NOT NULL DEFAULT 0,
    lux_n INTEGER NOT NULL DEFAULT 0,
    acts TEXT NOT NULL DEFAULT '[0,0,0,0,0]'
);
CREATE TABLE IF NOT EXISTS readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    session_id INTEGER,
    time TEXT, state INTEGER, yawn INTEGER, yawn_count INTEGER, activity INTEGER,
    concentrating INTEGER, ear REAL, mar REAL, perclos REAL,
    lux REAL, lamp_on INTEGER, lamp_b INTEGER, camera TEXT
);
CREATE INDEX IF NOT EXISTS readings_ts ON readings(ts);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    time TEXT NOT NULL,
    name TEXT NOT NULL,
    level TEXT NOT NULL,                          -- major | minor
    value TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL DEFAULT '',
    camera TEXT NOT NULL DEFAULT '',
    clip INTEGER NOT NULL DEFAULT 0               -- 0 none, 1 saved, 2 being saved
);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
CREATE TABLE IF NOT EXISTS lamp_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    lamp_on INTEGER NOT NULL,
    b INTEGER NOT NULL,
    who TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
"""

DEFAULT_SETTINGS = {
    'require_approval': True,     # new accounts wait for an admin
    'signups_open': True,
    'maintenance': False,
    'search_visible': True,
    'seo_title': 'OptiLamp: AI-Driven Adaptive Lighting and Camera Tracking',
    'seo_desc': 'A smart desk lamp that watches how you work and adapts its light to your task, '
                'with live camera tracking and a free phone app.',
    'admin_2fa': False,
    'lockout_tries': 5,
    'remember_days': 30,
    'min_password': 8,
    'lumi': {
        'tour': True, 'help': True, 'connect': True, 'announce': True, 'loader': True,
        'tour_epoch': 1,
        'version': '2.0',
        'news': [],
        'tips': {},
    },
    'device': {
        'via': 'usb',            # usb | wifi
        'port': 'auto',
        'baud': 115200,
        'ip': '',
        'bottom_url': '',
        'top_url': '',
        'auto_switch': True,
    },
    'saving': {'readings': True, 'events': True, 'clip_len': 10},
    'adaptive': True,            # lamp follows the task (brighter when drowsy, keeps the desk comfortable)
}


def connect():
    con = sqlite3.connect(config.DB_PATH, timeout=15, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def seed_defaults():
    """Ensure default user & admin accounts exist in both localhost and live DBs."""
    from werkzeug.security import generate_password_hash
    now = time.time()
    default_users = [
        ('user', 'user', '123'),
        ('user123', 'user123', 'user123'),
        ('user1', 'user1', 'user123'),
    ]
    default_makers = [
        ('admin', 'admin', 'admin123'),
        ('admin123', 'admin123', 'admin123'),
    ]
    with _lock:
        con = connect()
        try:
            for uname, name, pw in default_users:
                con.execute(
                    "INSERT OR IGNORE INTO users(username, name, pw_hash, status, created_at) VALUES(?,?,?,'active',?)",
                    (uname, name, generate_password_hash(pw), now)
                )
            for email, name, pw in default_makers:
                con.execute(
                    "INSERT OR IGNORE INTO makers(email, name, pw_hash, role, status, created_at) "
                    "VALUES(?,?,?,'owner','active',?)",
                    (email, name, generate_password_hash(pw), now)
                )
            con.commit()
        finally:
            con.close()


def init():
    with _lock:
        con = connect()
        con.execute('PRAGMA journal_mode=WAL')
        con.executescript(SCHEMA)
        con.commit()
        con.close()
    seed_defaults()
    config.CLIPS_DIR.mkdir(exist_ok=True)


def q(sql, args=(), one=False):
    with _lock:
        con = connect()
        try:
            rows = con.execute(sql, args).fetchall()
        finally:
            con.close()
    rows = [dict(r) for r in rows]
    return (rows[0] if rows else None) if one else rows


def run(sql, args=()):
    with _lock:
        con = connect()
        try:
            cur = con.execute(sql, args)
            con.commit()
            return cur.lastrowid
        finally:
            con.close()


def run_many(statements):
    """Run several (sql, args) pairs in one transaction."""
    with _lock:
        con = connect()
        try:
            for sql, args in statements:
                con.execute(sql, args)
            con.commit()
        finally:
            con.close()


# ---------------- settings ----------------
_settings_cache = {}


def get_setting(key):
    if key in _settings_cache:
        return _settings_cache[key]
    row = q('SELECT value FROM settings WHERE key=?', (key,), one=True)
    default = DEFAULT_SETTINGS.get(key)
    if row is None:
        value = default
    else:
        value = json.loads(row['value'])
        if isinstance(default, dict) and isinstance(value, dict):
            value = {**default, **value}
    _settings_cache[key] = value
    return value


def all_settings():
    return {k: get_setting(k) for k in DEFAULT_SETTINGS}


def put_setting(key, value):
    run('INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
        (key, json.dumps(value)))
    _settings_cache.pop(key, None)


def clear_settings_cache():
    _settings_cache.clear()


def audit(actor, action, detail=''):
    run('INSERT INTO audit(ts, actor, action, detail) VALUES(?,?,?,?)', (time.time(), actor, action, detail))
