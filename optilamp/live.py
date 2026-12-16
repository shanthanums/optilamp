"""What is happening right now: the latest camera reading, light level, lamp,
camera frames, events and queued commands. Kept in memory; the laptop also
saves readings and events to optilamp.db."""
import json
import threading
import time
from collections import deque

from . import config, db

STATES = {'AWAKE': 0, 'DROWSY': 1, 'NO FACE': 2, 'CALIBRATING': 3}
ACTS = {'NO ACTIVITY': 0, 'READING': 1, 'WRITING': 2, 'USING PHONE': 3, 'HEAD DOWN': 4}
ACT_NAMES = ['No activity', 'Reading', 'Writing', 'Using phone', 'Head down']
SESSION_GAP = 300          # a new session starts after 5 minutes with no readings
FRAME_KEEP = 25            # seconds of camera frames kept in memory for clips

lock = threading.RLock()
state = {
    'reading': None, 'reading_ts': 0,
    'lux': None, 'lux_ts': 0,
    'lamp': {'on': False, 'b': 70, 'ts': 0},       # what the ESP32 reports
    'lamp_sent': 0,                                 # when the last command went to the ESP32
    'camera': {'active': 'bottom', 'blocked': False},
    'device': {'connected': False, 'via': '', 'port': '', 'last_seen': 0, 'fw': '', 'latency': None, 'error': ''},
    'monitor_ts': 0,
    'laptop_ts': 0,          # live site: last time the laptop synced
    'events_rev': 1,
    'session_id': None, 'session_start': 0,
    'recording': None,       # {'start': ts, 'frames': [...]} while "Record clip" is on
    'manual_b_ts': 0,        # last time a person set the brightness by hand
    'adapt_ts': 0,
    'dim_ts': 0,
    'cloud': {'ok': False, 'last': 0, 'error': ''},
}
rows = deque(maxlen=4 * 3600)       # this session, one row a second: [seq, time, s, yw, yc, a, conc, ear, mar, per, lux, lamp_b, cam]
seq = {'n': 0}
frames = {'bottom': deque(), 'top': deque()}   # (ts, jpeg bytes)
recent_events = deque(maxlen=200)              # live site keeps events in memory only
lamp_queue = deque(maxlen=20)                  # commands waiting for the ESP32
monitor_queue = deque(maxlen=20)               # commands waiting for the camera monitor
cloud_out = {'rows': deque(maxlen=4 * 3600), 'events': deque(maxlen=200), 'lamp_log': deque(maxlen=50)}


def now_str(ts=None):
    return time.strftime('%H:%M:%S', time.localtime(ts or time.time()))


# ---------------- events ----------------
def add_event(name, level, value='', action='', camera='', clip=False, ts=None):
    ts = ts or time.time()
    ev = {'ts': ts, 'time': now_str(ts), 'name': name, 'level': level, 'value': value, 'action': action,
          'camera': camera, 'clip': 2 if clip else 0}
    saving = db.get_setting('saving')
    if not config.IS_CLOUD and (saving.get('events', True) or level == 'major'):
        ev['id'] = db.run('INSERT INTO events(ts, time, name, level, value, action, camera, clip) VALUES(?,?,?,?,?,?,?,?)',
                          (ts, ev['time'], name, level, value, action, camera, ev['clip']))
    else:
        ev['id'] = int(ts * 1000)
    with lock:
        recent_events.appendleft(ev)
        cloud_out['events'].append(ev)
        state['events_rev'] += 1
    if clip and not config.IS_CLOUD:
        _schedule_clip(ev)
    return ev


def list_events(limit=200):
    if config.IS_CLOUD:
        with lock:
            return list(recent_events)[:limit]
    return db.q('SELECT id, ts, time, name, level, value, action, camera, clip FROM events ORDER BY id DESC LIMIT ?',
                (limit,))


def _clip_dir(event_id):
    return config.CLIPS_DIR / str(event_id)


def _save_frames(event_id, items):
    d = _clip_dir(event_id)
    d.mkdir(parents=True, exist_ok=True)
    for i, (_, jpg) in enumerate(items):
        (d / f'{i:04d}.jpg').write_bytes(jpg)
    db.run('UPDATE events SET clip=? WHERE id=?', (1 if items else 0, event_id))
    with lock:
        for e in recent_events:
            if e.get('id') == event_id:
                e['clip'] = 1 if items else 0
        state['events_rev'] += 1


def _schedule_clip(ev):
    half = max(3, int(db.get_setting('saving').get('clip_len', 10)) // 2)

    def work():
        cam = state['camera']['active']
        with lock:
            items = [f for f in frames.get(cam, ()) if ev['ts'] - half <= f[0] <= ev['ts'] + half]
        _save_frames(ev['id'], items)
    threading.Timer(half + 0.5, work).start()


def clip_frames(event_id):
    d = _clip_dir(event_id)
    if not d.exists():
        return []
    return sorted(p.name for p in d.glob('*.jpg'))


def start_recording():
    with lock:
        if state['recording'] is None:
            state['recording'] = {'start': time.time(), 'frames': []}


def stop_recording(who=''):
    with lock:
        rec, state['recording'] = state['recording'], None
    if not rec:
        return None
    secs = round(time.time() - rec['start'])
    ev = add_event('Manual clip', 'minor', f'{secs} s recorded by {who or "you"}', 'Saved to Alerts',
                   state['camera']['active'])
    if not config.IS_CLOUD:
        _save_frames(ev['id'], rec['frames'])
    return ev


# ---------------- camera frames ----------------
def add_frame(cam, jpg, ts=None):
    ts = ts or time.time()
    with lock:
        q = frames.setdefault(cam, deque())
        q.append((ts, jpg))
        while q and ts - q[0][0] > FRAME_KEEP:
            q.popleft()
        rec = state['recording']
        if rec and cam == state['camera']['active'] and len(rec['frames']) < 900:
            rec['frames'].append((ts, jpg))


def latest_frame(cam):
    with lock:
        q = frames.get(cam)
        return q[-1] if q else None


# ---------------- readings from the camera monitor ----------------
def _session_for(ts):
    """Start a new session after a long gap, otherwise keep the current one."""
    last = state['reading_ts']
    if state['session_id'] is None or ts - last > SESSION_GAP:
        with lock:
            rows.clear()
            state['session_start'] = ts
        if config.IS_CLOUD:
            state['session_id'] = int(ts)
        else:
            state['session_id'] = db.run('INSERT INTO sessions(started, ended) VALUES(?,?)', (ts, ts))
    return state['session_id']


def ingest_reading(r):
    """r: one row from optilamp_monitor.py (same columns as status_log.csv, plus camera info)."""
    ts = time.time()
    s = STATES.get(str(r.get('state', '')).upper(), 2)
    a = ACTS.get(str(r.get('activity', '')).upper(), 0)
    yw = int(bool(int(r.get('yawn', 0) or 0)))
    yc = int(r.get('yawn_count', 0) or 0)
    conc = int(bool(int(r.get('concentrating', 0) or 0)))
    ear, mar, per = (round(float(r.get(k, 0) or 0), 3) for k in ('ear', 'mar', 'perclos'))
    cam = r.get('camera') or state['camera']['active']
    blocked = bool(r.get('blocked', False))
    tstr = r.get('time') or now_str(ts)

    prev_cam = dict(state['camera'])
    prev = rows[-1] if rows else None
    sid = _session_for(ts)
    lux = state['lux']
    lamp = state['lamp']
    lamp_b = lamp['b'] if lamp['on'] else 0
    with lock:
        seq['n'] += 1
        row = [seq['n'], tstr, s, yw, yc, a, conc, ear, mar, per,
               round(lux) if lux is not None else None, lamp_b, cam]
        rows.append(row)
        cloud_out['rows'].append(row)
        state['reading'] = row
        state['reading_ts'] = ts
        state['monitor_ts'] = ts
        state['camera'] = {'active': cam, 'blocked': blocked}

    # camera switch events
    if prev_cam['active'] != cam:
        if cam == 'top':
            add_event('Bottom camera blocked', 'minor', 'something in front of it',
                      'Top camera turned on and took over tracking', cam)
        else:
            add_event('Bottom camera clear', 'minor', 'view clear', 'Back to bottom camera (main)', cam)

    # task events, minor and major
    if prev is not None:
        _, _, ps, pyw, _, pa, *_ = prev
        if s == 1 and ps != 1:
            act = 'Lamp brightened to wake you' if _adaptive_on() and lamp['on'] else 'Logged with clip'
            add_event('Drowsy', 'major', f'eyes closed {round(per * 100)}% of 30 s', act, cam, clip=True)
        if yw and not pyw:
            add_event('Yawn', 'minor', f'count {yc}', 'Logged', cam)
        if a == 3 and pa != 3:
            add_event('Phone in hand', 'major', 'seen by camera', 'Logged with clip', cam, clip=True)
        if s == 2 and ps != 2:
            add_event('Away from desk', 'minor', 'no face', 'Logged', cam)
        if s != 2 and ps == 2:
            add_event('Back at desk', 'minor', 'face found', 'Logged', cam)
        if a != pa and a in (1, 2, 4):
            add_event('Started ' + ACT_NAMES[a].lower(), 'minor', 'activity', 'Logged', cam)

    if lux is not None and lux < 200 and ts - state['dim_ts'] > 600:
        state['dim_ts'] = ts
        add_event('Desk too dim', 'minor', f'{round(lux)} lux', 'Shown on dashboard', cam)

    _adapt(s, a, ts)

    if not config.IS_CLOUD:
        _save_reading(ts, sid, row, s, a, conc, yw, yc, lux, lamp)


def _save_reading(ts, sid, row, s, a, conc, yw, yc, lux, lamp):
    statements = []
    if db.get_setting('saving').get('readings', True):
        statements.append((
            'INSERT INTO readings(ts, session_id, time, state, yawn, yawn_count, activity, concentrating, ear, mar, '
            'perclos, lux, lamp_on, lamp_b, camera) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (ts, sid, row[1], s, yw, yc, a, conc, row[7], row[8], row[9], lux, int(lamp['on']), lamp['b'], row[12])))
    sess = db.q('SELECT acts FROM sessions WHERE id=?', (sid,), one=True)
    acts = json.loads(sess['acts']) if sess else [0, 0, 0, 0, 0]
    if s != 2:
        acts[a] += 1
    prev = list(rows)[-2] if len(rows) > 1 else None
    new_drowsy = int(s == 1 and (prev is None or prev[2] != 1))
    statements.append((
        'UPDATE sessions SET ended=?, seconds=seconds+1, conc=conc+?, drowsy_events=drowsy_events+?, '
        'yawns=MAX(yawns, ?), phone_s=phone_s+?, away_s=away_s+?, lux_sum=lux_sum+?, lux_n=lux_n+?, acts=? '
        'WHERE id=?',
        (ts, conc, new_drowsy, yc, int(a == 3), int(s == 2), lux or 0, int(lux is not None), json.dumps(acts), sid)))
    db.run_many(statements)


# ---------------- lamp ----------------
def _adaptive_on():
    return bool(db.get_setting('adaptive'))


def _adapt(s, a, ts):
    """Adaptive lighting: brighter when drowsy, keep the desk comfortable while reading or writing.
    Waits 2 minutes after anyone sets the brightness by hand."""
    lamp = state['lamp']
    if not _adaptive_on() or not lamp['on'] or ts - state['manual_b_ts'] < 120 or ts - state['adapt_ts'] < 10:
        return
    target = None
    if s == 1 and lamp['b'] < 100:
        target = 100
    elif a in (1, 2) and state['lux'] is not None:
        lux = state['lux']
        if lux < 300 and lamp['b'] < 100:
            target = min(100, lamp['b'] + 10)
        elif lux > 700 and lamp['b'] > 20:
            target = max(20, lamp['b'] - 10)
    if target is not None:
        state['adapt_ts'] = ts
        set_lamp(True, target, 'OptiLamp', 'adaptive lighting', manual=False)


def set_lamp(on, b, who, source, manual=True):
    b = max(0, min(100, int(b)))
    on = bool(on)
    ts = time.time()
    with lock:
        lamp_queue.append({'on': on, 'b': b, 'ts': ts})
        if manual:
            state['manual_b_ts'] = ts
        # show the change straight away; the ESP32's report confirms it
        state['lamp'] = {'on': on, 'b': b, 'ts': ts}
        entry = {'ts': ts, 'time': now_str(ts), 'on': on, 'b': b, 'who': who, 'source': source}
        cloud_out['lamp_log'].append(entry)
        recent_lamp.appendleft(entry)
    if not config.IS_CLOUD:
        db.run('INSERT INTO lamp_log(ts, lamp_on, b, who, source) VALUES(?,?,?,?,?)', (ts, int(on), b, who, source))
    return entry


recent_lamp = deque(maxlen=30)


def lamp_log(limit=12):
    if config.IS_CLOUD:
        with lock:
            return list(recent_lamp)[:limit]
    out = db.q('SELECT ts, lamp_on AS "on", b, who, source FROM lamp_log ORDER BY id DESC LIMIT ?', (limit,))
    for e in out:
        e['time'] = now_str(e['ts'])
        e['on'] = bool(e['on'])
    return out


def device_report(on=None, b=None, lux=None, fw=None, via=None, port=None, latency=None):
    """Called by the ESP32 bridge with what the lamp says."""
    ts = time.time()
    with lock:
        d = state['device']
        d.update({'connected': True, 'last_seen': ts, 'error': ''})
        if fw:
            d['fw'] = fw
        if via:
            d['via'] = via
        if port is not None:
            d['port'] = port
        if latency is not None:
            d['latency'] = latency
        if lux is not None:
            state['lux'] = float(lux)
            state['lux_ts'] = ts
        # a command sent in the last 3 s wins over an older report
        if on is not None and ts - state['lamp']['ts'] > 3:
            state['lamp'] = {'on': bool(on), 'b': int(b if b is not None else state['lamp']['b']), 'ts': state['lamp']['ts']}


def device_lost(error=''):
    with lock:
        state['device'].update({'connected': False, 'error': error})


# ---------------- snapshot for pages ----------------
def snapshot():
    now = time.time()
    with lock:
        d = dict(state['device'])
        if d['connected'] and now - d['last_seen'] > 6:
            d['connected'] = False
        r = state['reading']
        return {
            'mode': config.MODE,
            'now': now,
            'reading': r if r and now - state['reading_ts'] < 8 else None,
            'monitor': now - state['monitor_ts'] < 8,
            'lux': round(state['lux']) if state['lux'] is not None and now - state['lux_ts'] < 15 else None,
            'lamp': dict(state['lamp']),
            'camera': dict(state['camera']),
            'device': d,
            'events_rev': state['events_rev'],
            'session_start': state['session_start'] if rows else None,
            'seq': seq['n'],
            'recording': state['recording'] is not None,
            'laptop': (now - state['laptop_ts'] < 15) if config.IS_CLOUD else True,
            'adaptive': _adaptive_on(),
        }


def rows_since(after):
    with lock:
        return [r for r in rows if r[0] > after]
