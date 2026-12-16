"""Every change to accounts, admins and settings goes through apply().

The laptop's optilamp.db is the real copy. When a change happens on the live
site (someone signs up, an admin approves a user, ...) the live site applies it
to its own temporary copy and also keeps it in an outbox. The laptop collects
the outbox on its next sync, applies the same change to optilamp.db, and sends
back a fresh copy of the accounts. So both stay the same.
"""
import itertools
import threading
import time

from . import config, db

USER_FIELDS = {'name', 'pw_hash', 'status', 'failed', 'locked_until'}
MAKER_FIELDS = {'name', 'pw_hash', 'role', 'status', 'totp_secret', 'invite_hash', 'invite_expires',
                'failed', 'locked_until'}

_outbox = []                      # live site only: [(id, op, args)]
_ids = itertools.count(1)
_lock = threading.Lock()
data_rev = {'n': 1}               # laptop only: bumps when accounts/settings change


def _bump():
    data_rev['n'] += 1


def _set(table, keycol, key, fields, allowed):
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    cols = ', '.join(f'{k}=?' for k in fields)
    db.run(f'UPDATE {table} SET {cols} WHERE {keycol}=?', (*fields.values(), key))


def user_create(username, name, pw_hash, status, created_at):
    db.run('INSERT OR IGNORE INTO users(username, name, pw_hash, status, created_at) VALUES(?,?,?,?,?)',
           (username, name, pw_hash, status, created_at))


def user_login(username, ts):
    db.run('UPDATE users SET last_login=?, last_seen=?, login_count=login_count+1, failed=0, locked_until=0 '
           'WHERE username=?', (ts, ts, username))


def user_failed(username, ts, tries):
    db.run('UPDATE users SET failed=failed+1 WHERE username=?', (username,))
    db.run('UPDATE users SET locked_until=?, failed=0 WHERE username=? AND failed>=?', (ts + 900, username, tries))


def user_set(username, fields):
    _set('users', 'username', username, fields, USER_FIELDS)


def user_remove(username):
    db.run('DELETE FROM users WHERE username=?', (username,))


def user_signout(username):
    db.run('UPDATE users SET session_ver=session_ver+1 WHERE username=?', (username,))


def setting_set(key, value):
    if key in db.DEFAULT_SETTINGS:
        db.put_setting(key, value)


def maker_create(email, name, pw_hash, role, status, totp_secret, invite_hash, invite_expires, invited_by,
                 created_at):
    db.run('INSERT OR IGNORE INTO makers(email, name, pw_hash, role, status, totp_secret, invite_hash, '
           'invite_expires, invited_by, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',
           (email, name, pw_hash, role, status, totp_secret, invite_hash, invite_expires, invited_by, created_at))


def maker_set(email, fields):
    _set('makers', 'email', email, fields, MAKER_FIELDS)


def maker_login(email, ts):
    db.run('UPDATE makers SET last_login=?, last_seen=?, failed=0, locked_until=0 WHERE email=?', (ts, ts, email))


def maker_failed(email, ts, tries):
    db.run('UPDATE makers SET failed=failed+1 WHERE email=?', (email,))
    db.run('UPDATE makers SET locked_until=?, failed=0 WHERE email=? AND failed>=?', (ts + 900, email, tries))


def maker_remove(email):
    db.run('DELETE FROM makers WHERE email=?', (email,))


def maker_signout(email):
    db.run('UPDATE makers SET session_ver=session_ver+1 WHERE email=?', (email,))


def audit_add(actor, action, detail, ts):
    db.run('INSERT INTO audit(ts, actor, action, detail) VALUES(?,?,?,?)', (ts, actor, action, detail))


OPS = {f.__name__: f for f in (user_create, user_login, user_failed, user_set, user_remove, user_signout,
                               setting_set, maker_create, maker_set, maker_login, maker_failed,
                               maker_remove, maker_signout, audit_add)}


def apply(op, **args):
    """Run one change here. On the live site, also queue it for the laptop."""
    OPS[op](**args)
    if config.IS_CLOUD:
        with _lock:
            _outbox.append((next(_ids), op, args))
    else:
        _bump()


def audit(actor, action, detail=''):
    apply('audit_add', actor=actor, action=action, detail=detail, ts=time.time())


# ---------- sync helpers ----------
def outbox():
    with _lock:
        return [{'id': i, 'op': op, 'args': args} for i, op, args in _outbox]


def ack(upto):
    with _lock:
        _outbox[:] = [x for x in _outbox if x[0] > upto]


def replay_pending():
    """Live site: after loading a fresh copy from the laptop, re-apply changes it hasn't seen yet."""
    with _lock:
        pending = list(_outbox)
    for _, op, args in pending:
        try:
            OPS[op](**args)
        except Exception:
            pass


def apply_from_cloud(items):
    """Laptop: apply the live site's queued changes. Returns the last id applied."""
    last = 0
    for item in items:
        op = item.get('op')
        if op in OPS:
            try:
                OPS[op](**item.get('args', {}))
            except Exception as ex:  # a bad item must not stop the rest
                print('[sync] could not apply', op, ex)
        last = max(last, int(item.get('id', 0)))
    if items:
        _bump()
    return last
