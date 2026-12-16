"""Sign in, create account, keep me signed in, sign out."""
import re
import time
from collections import defaultdict, deque
from datetime import timedelta
from functools import wraps

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from . import actions, config, db, live, sync

bp = Blueprint('auth', __name__)

USER_RE = re.compile(r'^[a-z0-9_.-]{3,20}$')
WRONG = 'User ID or password is wrong.'
LAPTOP_OFF = ("OptiLamp's laptop isn't connected right now, so sign-in is paused. "
              "Start OptiLamp on the laptop and try again in a minute.")

_hits = defaultdict(deque)


def too_many(kind, limit=20, window=600):
    """Simple per-address limit on sign-in attempts."""
    key = (kind, request.headers.get('X-Forwarded-For', request.remote_addr or '').split(',')[0].strip())
    q, now = _hits[key], time.time()
    while q and now - q[0] > window:
        q.popleft()
    q.append(now)
    return len(q) > limit


def accounts_ready():
    """Allow sign-in whenever accounts exist in DB (synced from laptop or seeded defaults)."""
    return not config.IS_CLOUD or sync.cloud_state['synced'] or bool(db.q('SELECT 1 FROM users LIMIT 1'))


def get_user(username):
    return db.q('SELECT * FROM users WHERE username=?', (username,), one=True)


def current_user():
    u = session.get('u')
    if not u:
        return None
    if not accounts_ready():
        return u                       # trust the signed cookie until the laptop syncs
    row = get_user(u['username'])
    if not row or row['status'] != 'active' or row['session_ver'] != u.get('ver'):
        session.pop('u', None)
        return None
    return {'username': row['username'], 'name': row['name'], 'ver': row['session_ver'],
            'logins': row['login_count']}


def maintenance_blocked():
    return bool(db.get_setting('maintenance')) and not session.get('m')


def login_required(page=False):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if maintenance_blocked():
                if page:
                    return render_template('maintenance.html'), 503
                return jsonify(error='OptiLamp is being updated. Back soon.'), 503
            user = current_user()
            if not user:
                return redirect('/') if page else (jsonify(error='Please sign in again.'), 401)
            request.user = user
            return fn(*a, **kw)
        return wrapper
    return deco


def _start_session(row, keep):
    session.pop('u', None)
    session.permanent = bool(keep)
    current_app.permanent_session_lifetime = timedelta(days=int(db.get_setting('remember_days') or 30))
    session['u'] = {'username': row['username'], 'name': row['name'], 'ver': row['session_ver']}
    session['keep'] = bool(keep)


@bp.get('/')
def login_page():
    user = current_user()
    auto = user if (user and session.get('keep')) else None
    if user and not auto:
        return redirect('/dashboard')
    return render_template('login.html', auto=auto, signups=bool(db.get_setting('signups_open')),
                           maintenance=bool(db.get_setting('maintenance')),
                           min_pw=int(db.get_setting('min_password') or 8),
                           laptop_off=config.IS_CLOUD and not accounts_ready())


@bp.post('/api/auth/login')
def api_login():
    if not request.is_json:
        return jsonify(error='Bad request.'), 400
    if too_many('login'):
        return jsonify(error='Too many tries from this network. Wait 10 minutes.'), 429
    if not accounts_ready():
        return jsonify(error=LAPTOP_OFF), 503
    d = request.get_json(silent=True) or {}
    username = str(d.get('username', '')).strip().lower()
    password = str(d.get('password', ''))
    row = get_user(username)
    now = time.time()
    if row and row['locked_until'] > now:
        mins = max(1, round((row['locked_until'] - now) / 60))
        return jsonify(error=f'Too many wrong tries. Try again in {mins} minute{"s" if mins > 1 else ""}.',
                       field='password'), 423
    if not row or not check_password_hash(row['pw_hash'], password):
        if row:
            actions.apply('user_failed', username=username, ts=now, tries=int(db.get_setting('lockout_tries') or 5))
        return jsonify(error=WRONG, field='password' if row else 'username'), 401
    if row['status'] == 'pending':
        return jsonify(error='Your account is waiting for approval from the OptiLamp team.', pending=True), 403
    if row['status'] != 'active':
        return jsonify(error='This account is blocked. Ask the OptiLamp team for help.'), 403
    if db.get_setting('maintenance'):
        return jsonify(error='OptiLamp is being updated. Back soon.'), 503
    actions.apply('user_login', username=username, ts=now)
    _start_session(row, d.get('keep'))
    return jsonify(ok=True, name=row['name'], username=username, logins=row['login_count'] + 1)


@bp.post('/api/auth/register')
def api_register():
    if not request.is_json:
        return jsonify(error='Bad request.'), 400
    if too_many('register', limit=8, window=3600):
        return jsonify(error='Too many new accounts from this network. Try again later.'), 429
    if not db.get_setting('signups_open'):
        return jsonify(error='New accounts are closed right now.'), 403
    if not accounts_ready():
        return jsonify(error=LAPTOP_OFF), 503
    d = request.get_json(silent=True) or {}
    name = ' '.join(str(d.get('name', '')).split())[:60]
    username = str(d.get('username', '')).strip().lower()
    password = str(d.get('password', ''))
    min_pw = int(db.get_setting('min_password') or 8)
    if not name:
        return jsonify(error='Tell us your name.', field='name'), 400
    if not USER_RE.match(username):
        return jsonify(error='User ID needs 3 to 20 letters or numbers, no spaces.', field='username'), 400
    if get_user(username):
        return jsonify(error='That user ID is taken. Try another, or sign in.', field='username'), 409
    if len(password) < min_pw:
        return jsonify(error=f'Use at least {min_pw} characters for your password.', field='password'), 400
    status = 'pending' if db.get_setting('require_approval') else 'active'
    actions.apply('user_create', username=username, name=name, pw_hash=generate_password_hash(password),
                  status=status, created_at=time.time())
    actions.audit(username, 'Signed up', 'waiting for approval' if status == 'pending' else 'active')
    if status == 'pending':
        return jsonify(ok=True, pending=True,
                       message="Account created. The OptiLamp team will approve it soon, then you can sign in.")
    actions.apply('user_login', username=username, ts=time.time())
    _start_session(get_user(username), d.get('keep'))
    return jsonify(ok=True, name=name, username=username, logins=1)


@bp.post('/api/auth/logout')
def api_logout():
    session.pop('u', None)
    session.pop('keep', None)
    return jsonify(ok=True)


@bp.get('/api/auth/me')
@login_required()
def api_me():
    return jsonify(request.user)
