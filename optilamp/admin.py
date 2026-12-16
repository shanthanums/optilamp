"""Admin console at /admin. Separate from user sign-in: only makers (people
the owner invited) can get in, with password + authenticator code."""
import hashlib
import secrets
import time
from functools import wraps

from flask import Blueprint, abort, jsonify, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from . import actions, config, db, live, sync, totp
from .auth import too_many

bp = Blueprint('admin', __name__)
ADMIN_HOURS = 12
ROLE_RANK = {'viewer': 0, 'admin': 1, 'owner': 2}


def _maker_row(email):
    return db.q('SELECT * FROM makers WHERE email=?', (email,), one=True)


def current_maker():
    m = session.get('m')
    if not m or time.time() - m.get('ts', 0) > ADMIN_HOURS * 3600:
        session.pop('m', None)
        return None
    row = _maker_row(m['email'])
    if not row or row['status'] != 'active' or row['session_ver'] != m.get('ver'):
        session.pop('m', None)
        return None
    return row


def maker_required(role='viewer'):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            mk = current_maker()
            if not mk:
                return jsonify(error='Please sign in to the admin console again.'), 401
            if ROLE_RANK.get(mk['role'], 0) < ROLE_RANK[role]:
                return jsonify(error='Your access level does not allow this.'), 403
            if request.method == 'POST' and not request.is_json:
                abort(400)
            request.maker = mk
            return fn(*a, **kw)
        return wrapper
    return deco


def _is_local_request():
    return not config.IS_CLOUD and request.remote_addr in ('127.0.0.1', '::1')


def _needs_setup():
    return not db.q('SELECT 1 FROM makers WHERE status=\'active\' LIMIT 1')


def _hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------- pages
@bp.get('/admin')
@bp.get('/admin/')
def admin_page():
    setup = _needs_setup()
    mk = current_maker()
    return render_template('admin.html', setup=setup, setup_allowed=setup and _is_local_request(),
                           maker={'name': mk['name'], 'email': mk['email'], 'role': mk['role']} if mk else None,
                           need_code=bool(db.get_setting('admin_2fa')), mode=config.MODE)


@bp.get('/admin/join/<token>')
def join_page(token):
    row = db.q('SELECT email, role, invite_expires FROM makers WHERE invite_hash=? AND status=\'invited\'',
               (_hash_token(token),), one=True)
    ok = bool(row and row['invite_expires'] > time.time())
    return render_template('admin.html', join=ok, join_token=token if ok else '', join_email=row['email'] if ok else '',
                           setup=False, setup_allowed=False, maker=None, need_code=True, mode=config.MODE)


# ---------------------------------------------------------------- first owner + invites: authenticator setup
@bp.get('/api/admin/new-secret')
def new_secret():
    """A fresh authenticator key for the setup or join form."""
    email = request.args.get('email', 'owner')[:120]
    secret = totp.new_secret()
    session['setup_secret'] = secret
    return jsonify(secret=secret, qr=totp.qr_svg(totp.uri(secret, email)))


def _check_new_maker_form(d):
    name = ' '.join(str(d.get('name', '')).split())[:60]
    pw = str(d.get('password', ''))
    secret = session.get('setup_secret', '')
    if not name:
        return None, 'Add your name.'
    if len(pw) < 10:
        return None, 'Admin passwords need at least 10 characters.'
    if not totp.verify(secret, d.get('code')):
        return None, 'That code did not match. Check the time on your phone and use the newest code.'
    return (name, pw, secret), None


@bp.post('/api/admin/setup')
def setup_owner():
    if not request.is_json or not _needs_setup() or not _is_local_request():
        abort(403)
    d = request.get_json(silent=True) or {}
    email = str(d.get('email', '')).strip().lower()
    if '@' not in email:
        return jsonify(error='Add your email address.'), 400
    form, err = _check_new_maker_form(d)
    if err:
        return jsonify(error=err), 400
    name, pw, secret = form
    actions.apply('maker_create', email=email, name=name, pw_hash=generate_password_hash(pw), role='owner',
                  status='active', totp_secret=secret, invite_hash='', invite_expires=0, invited_by='',
                  created_at=time.time())
    actions.audit(email, 'Created the owner account')
    session.pop('setup_secret', None)
    return _start(email)


@bp.post('/api/admin/join')
def join():
    if not request.is_json:
        abort(400)
    d = request.get_json(silent=True) or {}
    row = db.q('SELECT * FROM makers WHERE invite_hash=? AND status=\'invited\'',
               (_hash_token(str(d.get('token', ''))),), one=True)
    if not row or row['invite_expires'] < time.time():
        return jsonify(error='This invite link has expired. Ask for a new one.'), 400
    form, err = _check_new_maker_form(d)
    if err:
        return jsonify(error=err), 400
    name, pw, secret = form
    actions.apply('maker_set', email=row['email'], fields={'name': name, 'pw_hash': generate_password_hash(pw),
                                                           'totp_secret': secret, 'status': 'active',
                                                           'invite_hash': '', 'invite_expires': 0})
    actions.audit(row['email'], 'Joined the admin team', row['role'])
    session.pop('setup_secret', None)
    return _start(row['email'])


def _start(email):
    row = _maker_row(email)
    actions.apply('maker_login', email=email, ts=time.time())
    session['m'] = {'email': email, 'ver': row['session_ver'], 'ts': time.time()}
    return jsonify(ok=True, name=row['name'], role=row['role'])


# ---------------------------------------------------------------- sign in / out
@bp.post('/api/admin/login')
def login():
    if not request.is_json:
        abort(400)
    if too_many('admin', limit=10):
        return jsonify(error='Too many tries from this network. Wait 10 minutes.'), 429
    if config.IS_CLOUD and not sync.cloud_state['synced'] and not db.q("SELECT 1 FROM makers WHERE status='active' LIMIT 1"):
        return jsonify(error="The OptiLamp laptop isn't connected, so admin sign-in is paused."), 503
    d = request.get_json(silent=True) or {}
    email = str(d.get('email', '')).strip().lower()
    row = _maker_row(email)
    now = time.time()
    wrong = jsonify(error='Email, password or code is wrong.'), 401
    if row and row['locked_until'] > now:
        return jsonify(error='Locked after too many wrong tries. Try again in 15 minutes.'), 423
    if not row or row['status'] != 'active' or not check_password_hash(row['pw_hash'], str(d.get('password', ''))):
        if row:
            actions.apply('maker_failed', email=email, ts=now, tries=int(db.get_setting('lockout_tries') or 5))
        return wrong
    if db.get_setting('admin_2fa') and row['totp_secret'] and not totp.verify(row['totp_secret'], d.get('code')):
        actions.apply('maker_failed', email=email, ts=now, tries=int(db.get_setting('lockout_tries') or 5))
        return wrong
    actions.audit(email, 'Signed in to admin')
    return _start(email)


@bp.post('/api/admin/logout')
def logout():
    session.pop('m', None)
    return jsonify(ok=True)


# ---------------------------------------------------------------- overview
@bp.get('/api/admin/overview')
@maker_required()
def overview():
    snap = live.snapshot()
    week = time.time() - 7 * 86400
    return jsonify(
        users=db.q('SELECT COUNT(*) n FROM users', one=True)['n'],
        pending=db.q('SELECT username, name, created_at FROM users WHERE status=\'pending\' ORDER BY created_at DESC'),
        active_week=db.q('SELECT COUNT(*) n FROM users WHERE last_login > ?', (week,), one=True)['n'],
        makers=db.q('SELECT COUNT(*) n FROM makers WHERE status=\'active\'', one=True)['n'],
        live=snap, cloud=live.state['cloud'] if not config.IS_CLOUD else None,
        cloud_url=config.CLOUD_URL, mode=config.MODE,
        audit=db.q('SELECT ts, actor, action, detail FROM audit ORDER BY ts DESC LIMIT 8'),
        me={'name': request.maker['name'], 'email': request.maker['email'], 'role': request.maker['role']})


# ---------------------------------------------------------------- users
@bp.get('/api/admin/users')
@maker_required()
def users():
    return jsonify(users=db.q('SELECT username, name, status, created_at, last_login, login_count, locked_until '
                              'FROM users ORDER BY created_at DESC'))


@bp.post('/api/admin/users/<username>/<action>')
@maker_required('admin')
def user_action(username, action):
    row = db.q('SELECT * FROM users WHERE username=?', (username,), one=True)
    if not row:
        return jsonify(error='No such user.'), 404
    who = request.maker['email']
    out = {'ok': True}
    if action == 'approve':
        actions.apply('user_set', username=username, fields={'status': 'active'})
    elif action == 'decline' or action == 'remove':
        actions.apply('user_remove', username=username)
    elif action == 'block':
        actions.apply('user_set', username=username, fields={'status': 'blocked'})
        actions.apply('user_signout', username=username)
    elif action == 'unblock':
        actions.apply('user_set', username=username, fields={'status': 'active', 'failed': 0, 'locked_until': 0})
    elif action == 'reset':
        temp = secrets.token_urlsafe(6)
        actions.apply('user_set', username=username, fields={'pw_hash': generate_password_hash(temp)})
        actions.apply('user_signout', username=username)
        out['temp_password'] = temp
    elif action == 'signout':
        actions.apply('user_signout', username=username)
    else:
        abort(404)
    actions.audit(who, f'User {action}', username)
    return jsonify(out)


# ---------------------------------------------------------------- makers (owner only)
@bp.get('/api/admin/makers')
@maker_required()
def makers():
    return jsonify(makers=db.q('SELECT email, name, role, status, last_login, invited_by, invite_expires FROM makers '
                               'ORDER BY created_at'))


@bp.post('/api/admin/makers/invite')
@maker_required('owner')
def invite():
    d = request.get_json(silent=True) or {}
    email = str(d.get('email', '')).strip().lower()
    role = d.get('role') if d.get('role') in ROLE_RANK else 'viewer'
    if '@' not in email:
        return jsonify(error='Add their email address.'), 400
    if _maker_row(email):
        return jsonify(error='That person is already on the team.'), 409
    token = secrets.token_urlsafe(24)
    actions.apply('maker_create', email=email, name='', pw_hash='', role=role, status='invited', totp_secret='',
                  invite_hash=_hash_token(token), invite_expires=time.time() + 7 * 86400,
                  invited_by=request.maker['email'], created_at=time.time())
    actions.audit(request.maker['email'], 'Invited a maker', f'{email} as {role}')
    return jsonify(ok=True, link=request.host_url.rstrip('/') + '/admin/join/' + token)


@bp.post('/api/admin/makers/<email>/<action>')
@maker_required('owner')
def maker_action(email, action):
    row = _maker_row(email)
    if not row:
        return jsonify(error='No such person.'), 404
    owners = db.q('SELECT COUNT(*) n FROM makers WHERE role=\'owner\' AND status=\'active\'', one=True)['n']
    if row['role'] == 'owner' and owners <= 1 and action in ('remove', 'block', 'role'):
        return jsonify(error='Keep at least one owner.'), 400
    if action == 'remove':
        actions.apply('maker_remove', email=email)
    elif action == 'block':
        actions.apply('maker_set', email=email, fields={'status': 'blocked'})
        actions.apply('maker_signout', email=email)
    elif action == 'unblock':
        actions.apply('maker_set', email=email, fields={'status': 'active', 'failed': 0, 'locked_until': 0})
    elif action == 'role':
        role = (request.get_json(silent=True) or {}).get('role')
        if role not in ROLE_RANK:
            abort(400)
        actions.apply('maker_set', email=email, fields={'role': role})
    elif action == 'signout':
        actions.apply('maker_signout', email=email)
    else:
        abort(404)
    actions.audit(request.maker['email'], f'Maker {action}', email)
    return jsonify(ok=True)


# ---------------------------------------------------------------- settings
SECURITY_KEYS = {'admin_2fa', 'require_approval', 'lockout_tries', 'remember_days', 'min_password'}
SITE_KEYS = {'maintenance', 'signups_open', 'search_visible', 'seo_title', 'seo_desc'}


@bp.get('/api/admin/settings')
@maker_required()
def get_settings():
    return jsonify(settings=db.all_settings())


@bp.post('/api/admin/settings')
@maker_required('admin')
def save_settings():
    d = request.get_json(silent=True) or {}
    changed = []
    for key, value in d.items():
        if key in SECURITY_KEYS and request.maker['role'] != 'owner':
            return jsonify(error='Only owners can change security settings.'), 403
        if key in SECURITY_KEYS | SITE_KEYS:
            default = db.DEFAULT_SETTINGS[key]
            if isinstance(default, bool):
                value = bool(value)
            elif isinstance(default, int):
                value = int(value)
            else:
                value = str(value)[:300]
            actions.apply('setting_set', key=key, value=value)
            changed.append(key)
        elif key == 'lumi' and isinstance(value, dict):
            lumi = dict(db.get_setting('lumi'))
            for k in ('tour', 'help', 'connect', 'announce', 'loader'):
                if k in value:
                    lumi[k] = bool(value[k])
            actions.apply('setting_set', key='lumi', value=lumi)
            changed.append('lumi')
    if changed:
        actions.audit(request.maker['email'], 'Changed settings', ', '.join(changed))
    return jsonify(ok=True)


@bp.post('/api/admin/lumi/announce')
@maker_required('admin')
def lumi_announce():
    d = request.get_json(silent=True) or {}
    version = str(d.get('version', '')).strip()[:12]
    items = [str(x).strip()[:200] for x in d.get('items', []) if str(x).strip()][:6]
    if not version or not items:
        return jsonify(error='Add a version and at least one line.'), 400
    lumi = dict(db.get_setting('lumi'))
    lumi.update(version=version, news=items, announce=True)
    actions.apply('setting_set', key='lumi', value=lumi)
    actions.audit(request.maker['email'], 'Announced an update', version)
    return jsonify(ok=True)


@bp.post('/api/admin/lumi/tip')
@maker_required('admin')
def lumi_tip():
    d = request.get_json(silent=True) or {}
    page = str(d.get('page', ''))[:20]
    text = str(d.get('text', '')).strip()[:300]
    lumi = dict(db.get_setting('lumi'))
    tips = dict(lumi.get('tips') or {})
    if text:
        tips[page] = text
    else:
        tips.pop(page, None)
    lumi['tips'] = tips
    actions.apply('setting_set', key='lumi', value=lumi)
    actions.audit(request.maker['email'], 'Edited a Lumi tip', page)
    return jsonify(ok=True)


@bp.post('/api/admin/lumi/reset-tour')
@maker_required('admin')
def lumi_reset():
    lumi = dict(db.get_setting('lumi'))
    lumi['tour_epoch'] = int(lumi.get('tour_epoch', 1)) + 1
    actions.apply('setting_set', key='lumi', value=lumi)
    actions.audit(request.maker['email'], 'Showed the Lumi tour again to everyone')
    return jsonify(ok=True)


# ---------------------------------------------------------------- sessions, audit, devices
@bp.get('/api/admin/sessions')
@maker_required()
def sessions_list():
    since = time.time() - 30 * 86400
    return jsonify(
        users=db.q('SELECT username, name, last_login FROM users WHERE last_login > ? ORDER BY last_login DESC',
                   (since,)),
        makers=db.q('SELECT email, name, role, last_login FROM makers WHERE last_login > ? ORDER BY last_login DESC',
                    (since,)))


@bp.get('/api/admin/audit')
@maker_required()
def audit_log():
    return jsonify(audit=db.q('SELECT ts, actor, action, detail FROM audit ORDER BY ts DESC LIMIT 200'))


@bp.get('/api/admin/devices')
@maker_required()
def devices():
    snap = live.snapshot()
    return jsonify(live=snap, device_settings=db.get_setting('device'), mode=config.MODE,
                   cloud=live.state['cloud'] if not config.IS_CLOUD else None, cloud_url=config.CLOUD_URL)
