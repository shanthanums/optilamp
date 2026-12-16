"""Keeps the live website (Render) in step with the laptop.

Laptop -> live site, about once a second:
    accounts and settings (only when they changed), the live reading, light
    level, lamp state, new events, and a camera picture when someone is watching.
Live site -> laptop, in the reply:
    lamp commands, calibrate / record requests, and account changes made on the
    live site (sign-ups, approvals, ...), which the laptop saves to optilamp.db.

History stays on the laptop. The live site only keeps what is happening now.
"""
import base64
import hmac
import json
import threading
import time
import urllib.error
import urllib.request
from collections import deque

from . import actions, config, db, esp32, live

USER_COLS = ['username', 'name', 'pw_hash', 'status', 'created_at', 'last_login', 'last_seen', 'login_count',
             'failed', 'locked_until', 'session_ver']
MAKER_COLS = ['email', 'name', 'pw_hash', 'role', 'status', 'totp_secret', 'invite_hash', 'invite_expires',
              'invited_by', 'created_at', 'last_login', 'last_seen', 'failed', 'locked_until', 'session_ver']

# ---------------------------------------------------------------- both sides
laptop_cmds = deque(maxlen=50)     # live site: things the laptop must do
cloud_state = {'synced': False, 'rev': 0, 'want_frame_ts': 0, 'ports': [], 'monitor': False}


def command(kind, **args):
    """Do something on the laptop: straight away when we are the laptop, or via the next sync."""
    if config.IS_CLOUD:
        laptop_cmds.append({'type': kind, **args})
        if kind == 'lamp':
            live.set_lamp(args['on'], args['b'], args.get('who', ''), 'live site', manual=True)
        elif kind == 'record':
            live.state['recording'] = {'start': time.time(), 'frames': []} if args.get('on') else None
        return
    _run_command({'type': kind, **args})


def _run_command(c):
    kind = c.get('type')
    if kind == 'lamp':
        live.set_lamp(c['on'], c['b'], c.get('who', ''), c.get('source', 'website'), manual=True)
    elif kind == 'calibrate':
        live.monitor_queue.append({'cmd': 'calibrate', 'what': c.get('what', 'eyes')})
    elif kind == 'record':
        if c.get('on'):
            live.start_recording()
        else:
            live.stop_recording(c.get('who', ''))


# ---------------------------------------------------------------- live site
def check_key(given):
    return bool(config.SYNC_KEY) and hmac.compare_digest(given or '', config.SYNC_KEY)


def handle_push(data):
    """Live site: one sync message from the laptop. Returns the reply."""
    now = time.time()
    live.state['laptop_ts'] = now

    snap = data.get('snapshot')
    if snap:
        _load_snapshot(snap)
        cloud_state['rev'] = data.get('rev', 0)
        cloud_state['synced'] = True
    if 'ack' in data:
        actions.ack(int(data['ack'] or 0))

    lv = data.get('live') or {}
    with live.lock:
        if lv:
            if now - live.state['lamp']['ts'] > 4 and lv.get('lamp'):
                live.state['lamp'] = lv['lamp']
            if lv.get('session_start') and lv['session_start'] != live.state.get('laptop_session'):
                live.state['laptop_session'] = lv['session_start']
                live.rows.clear()
                live.state['session_start'] = lv['session_start']
            live.state['lux'] = lv.get('lux')
            live.state['lux_ts'] = now if lv.get('lux') is not None else 0
            live.state['device'] = {**(lv.get('device') or {}), 'last_seen': now if (lv.get('device') or {}).get('connected') else 0}
            live.state['camera'] = lv.get('camera') or live.state['camera']
            if lv.get('monitor'):
                live.state['monitor_ts'] = now
            live.state['adaptive_laptop'] = lv.get('adaptive')
            if lv.get('recording') is not None and not any(c.get('type') == 'record' for c in laptop_cmds):
                if not lv['recording']:
                    live.state['recording'] = None
                elif live.state['recording'] is None:
                    live.state['recording'] = {'start': now, 'frames': []}
        for r in data.get('rows') or []:
            live.seq['n'] += 1
            row = [live.seq['n'], *r[1:]]
            live.rows.append(row)
            live.state['reading'] = row
            live.state['reading_ts'] = now
        if data.get('events'):
            for ev in data['events']:
                live.recent_events.appendleft(ev)
            live.state['events_rev'] += 1
        for e in data.get('clip_done') or []:
            for ev in live.recent_events:
                if ev.get('id') == e:
                    ev['clip'] = 1
            live.state['events_rev'] += 1
        for entry in data.get('lamp_log') or []:
            live.recent_lamp.appendleft(entry)
    if data.get('frame'):
        cam = data.get('frame_cam') or 'bottom'
        live.add_frame(cam, base64.b64decode(data['frame']))
    if data.get('backfill'):
        cloud_state['backfilled'] = True
    if 'ports' in data:
        cloud_state['ports'] = data['ports']

    cmds = list(laptop_cmds)
    laptop_cmds.clear()
    return {
        'ok': True,
        'rev': cloud_state['rev'],
        'synced': cloud_state['synced'],
        'fresh': not cloud_state.get('backfilled'),
        'outbox': actions.outbox(),
        'commands': cmds,
        'want_frame': now - cloud_state['want_frame_ts'] < 15,
    }


def _load_snapshot(snap):
    statements = [('DELETE FROM users', ()), ('DELETE FROM makers', ()), ('DELETE FROM settings', ())]
    for u in snap.get('users', []):
        statements.append((f"INSERT INTO users({', '.join(USER_COLS)}) VALUES({', '.join('?' * len(USER_COLS))})",
                           [u.get(c) for c in USER_COLS]))
    for m in snap.get('makers', []):
        statements.append((f"INSERT INTO makers({', '.join(MAKER_COLS)}) VALUES({', '.join('?' * len(MAKER_COLS))})",
                           [m.get(c) for c in MAKER_COLS]))
    for k, v in (snap.get('settings') or {}).items():
        statements.append(('INSERT INTO settings(key, value) VALUES(?, ?)', (k, json.dumps(v))))
    for a in snap.get('audit', []):
        statements.append(('INSERT INTO audit(ts, actor, action, detail) SELECT ?,?,?,? WHERE NOT EXISTS '
                           '(SELECT 1 FROM audit WHERE ts=? AND action=?)',
                           (a['ts'], a['actor'], a['action'], a['detail'], a['ts'], a['action'])))
    db.run_many(statements)
    db.seed_defaults()
    db.clear_settings_cache()
    actions.replay_pending()


# ---------------------------------------------------------------- laptop
class CloudSync(threading.Thread):
    daemon = True

    def __init__(self):
        super().__init__(name='cloud-sync')
        self.sent_rev = None
        self.ack = 0
        self.frame_ts = 0
        self.want_frame = False
        self.pending_clip_done = []
        self.known_clip = {}

    def run(self):
        print(f' Live site sync: on ({config.CLOUD_URL})')
        backoff = 2
        while True:
            try:
                self.step()
                live.state['cloud'] = {'ok': True, 'last': time.time(), 'error': ''}
                backoff = 2
                time.sleep(1)
            except Exception as ex:  # site asleep, no internet, wrong key...
                msg = str(ex)
                if isinstance(ex, urllib.error.HTTPError) and ex.code == 403:
                    msg = 'The live site refused the sync key. Check OPTILAMP_SYNC_KEY on both sides.'
                live.state['cloud'] = {'ok': False, 'last': live.state['cloud'].get('last', 0), 'error': msg[:200]}
                time.sleep(backoff)
                backoff = min(30, backoff * 2)

    def _post(self, body, timeout=90):
        req = urllib.request.Request(config.CLOUD_URL + '/api/sync', data=json.dumps(body).encode(),
                                     headers={'Content-Type': 'application/json',
                                              'X-OptiLamp-Key': config.SYNC_KEY,
                                              'User-Agent': 'OptiLamp-laptop'})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())

    def step(self, backfill=False):
        snap = live.snapshot()
        with live.lock:
            if backfill:
                rows = list(live.rows)
                events = list(live.list_events(100))[::-1]
                lamp_log = live.lamp_log(20)[::-1]
                live.cloud_out['rows'].clear(); live.cloud_out['events'].clear(); live.cloud_out['lamp_log'].clear()
            else:
                rows = list(live.cloud_out['rows']); live.cloud_out['rows'].clear()
                events = list(live.cloud_out['events']); live.cloud_out['events'].clear()
                lamp_log = list(live.cloud_out['lamp_log']); live.cloud_out['lamp_log'].clear()
        body = {
            'rev': actions.data_rev['n'],
            'ack': self.ack,
            'live': {k: snap[k] for k in ('lamp', 'lux', 'device', 'camera', 'monitor', 'session_start',
                                           'recording', 'adaptive')},
            'rows': rows,
            'events': [{k: e[k] for k in ('id', 'ts', 'time', 'name', 'level', 'value', 'action', 'camera', 'clip')}
                       for e in events],
            'lamp_log': lamp_log,
            'ports': esp32.status.get('ports', []),
            'clip_done': self._clip_done(),
        }
        if backfill:
            body['backfill'] = True
        if self.sent_rev != actions.data_rev['n']:
            body['snapshot'] = make_snapshot()
        if self.want_frame and time.time() - self.frame_ts >= 1:
            f = live.latest_frame(snap['camera']['active'])
            if f and f[0] > self.frame_ts:
                self.frame_ts = f[0]
                body['frame'] = base64.b64encode(f[1]).decode()
                body['frame_cam'] = snap['camera']['active']
        resp = self._post(body)
        if 'snapshot' in body:
            self.sent_rev = body['rev']
        if resp.get('rev') != actions.data_rev['n'] or not resp.get('synced'):
            self.sent_rev = None           # the live site restarted: send everything again
        if resp.get('outbox'):
            self.ack = max(self.ack, actions.apply_from_cloud(resp['outbox']))
            self.sent_rev = None
        for c in resp.get('commands') or []:
            c.setdefault('source', 'live site')
            _run_command(c)
        self.want_frame = bool(resp.get('want_frame'))
        if resp.get('fresh') and not backfill:
            self.step(backfill=True)

    def _clip_done(self):
        """Tell the live site which clips finished saving on the laptop."""
        done = []
        for e in live.list_events(30):
            if e['clip'] == 1 and self.known_clip.get(e['id']) == 2:
                done.append(e['id'])
            self.known_clip[e['id']] = e['clip']
        return done


def make_snapshot():
    return {
        'users': db.q(f"SELECT {', '.join(USER_COLS)} FROM users"),
        'makers': db.q(f"SELECT {', '.join(MAKER_COLS)} FROM makers"),
        'settings': db.all_settings(),
        'audit': db.q('SELECT ts, actor, action, detail FROM audit ORDER BY id DESC LIMIT 100'),
    }
