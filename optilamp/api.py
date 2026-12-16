"""Data for the dashboard and phone app, plus the doors the laptop's helpers use."""
import json
import time

from flask import Blueprint, abort, jsonify, request, send_from_directory

from . import actions, config, db, esp32, live, sync
from .auth import login_required

bp = Blueprint('api', __name__)


def _json():
    if not request.is_json:
        abort(400)
    return request.get_json(silent=True) or {}


# ---------------------------------------------------------------- live data
@bp.get('/api/live')
@login_required()
def api_live():
    after = request.args.get('after', type=int, default=0)
    snap = live.snapshot()
    if config.IS_CLOUD:
        snap['adaptive'] = live.state.get('adaptive_laptop', snap['adaptive'])
    rows = live.rows_since(after)
    if after and rows and rows[0][0] != after + 1:
        snap['reset'] = True            # new session or the server restarted
    return jsonify(live=snap, rows=rows)


@bp.get('/api/events')
@login_required()
def api_events():
    return jsonify(events=live.list_events(int(request.args.get('limit', 200))),
                   laptop_only=config.IS_CLOUD)


@bp.get('/api/events/<int:event_id>/clip')
@login_required()
def api_clip(event_id):
    if config.IS_CLOUD:
        return jsonify(frames=[], laptop_only=True)
    names = live.clip_frames(event_id)
    return jsonify(frames=[f'/clips/{event_id}/{n}' for n in names], fps=5)


@bp.get('/clips/<int:event_id>/<name>')
@login_required()
def clip_file(event_id, name):
    if config.IS_CLOUD or not name.endswith('.jpg'):
        abort(404)
    return send_from_directory(config.CLIPS_DIR / str(event_id), name, max_age=3600)


@bp.get('/api/camera/<cam>.jpg')
@login_required()
def camera_frame(cam):
    if cam == 'auto':
        cam = live.state['camera']['active']
    if cam not in ('bottom', 'top'):
        abort(404)
    if config.IS_CLOUD:
        sync.cloud_state['want_frame_ts'] = time.time()
        if cam != live.state['camera']['active']:
            cam = live.state['camera']['active']
    f = live.latest_frame(cam)
    if not f or time.time() - f[0] > 10:
        return ('', 204)
    resp = live_frame_response(f[1])
    resp.headers['X-Frame-Age'] = f'{time.time() - f[0]:.1f}'
    resp.headers['X-Camera'] = cam
    return resp


def live_frame_response(jpg):
    from flask import Response
    return Response(jpg, mimetype='image/jpeg', headers={'Cache-Control': 'no-store'})


# ---------------------------------------------------------------- lamp
@bp.post('/api/lamp')
@login_required()
def api_lamp():
    d = _json()
    cur = live.state['lamp']
    on = bool(d.get('on', cur['on']))
    b = int(d.get('b', cur['b']))
    sync.command('lamp', on=on, b=max(0, min(100, b)), who=request.user['name'],
                 source='live site' if config.IS_CLOUD else 'website')
    return jsonify(ok=True, lamp=live.state['lamp'])


@bp.get('/api/lamp/log')
@login_required()
def api_lamp_log():
    return jsonify(log=live.lamp_log(12))


@bp.post('/api/adaptive')
@login_required()
def api_adaptive():
    on = bool(_json().get('on'))
    actions.apply('setting_set', key='adaptive', value=on)
    if config.IS_CLOUD:
        live.state['adaptive_laptop'] = on
    return jsonify(ok=True, adaptive=on)


# ---------------------------------------------------------------- camera monitor controls
@bp.post('/api/monitor/calibrate')
@login_required()
def api_calibrate():
    what = 'yawn' if _json().get('what') == 'yawn' else 'eyes'
    sync.command('calibrate', what=what)
    return jsonify(ok=True)


@bp.post('/api/record')
@login_required()
def api_record():
    on = bool(_json().get('on'))
    sync.command('record', on=on, who=request.user['name'])
    return jsonify(ok=True, recording=on)


# ---------------------------------------------------------------- history (laptop only)
@bp.get('/api/history')
@login_required()
def api_history():
    if config.IS_CLOUD:
        return jsonify(laptop_only=True, sessions=[])
    out = []
    for s in db.q('SELECT * FROM sessions WHERE seconds > 0 ORDER BY id DESC LIMIT 100'):
        acts = json.loads(s['acts'])
        main = max(range(1, 5), key=lambda i: acts[i]) if any(acts[1:]) else 0
        out.append({
            'started': s['started'], 'seconds': s['seconds'],
            'focus': round(s['conc'] / s['seconds'] * 100) if s['seconds'] else 0,
            'main': live.ACT_NAMES[main], 'drowsy': s['drowsy_events'], 'yawns': s['yawns'],
            'phone_s': s['phone_s'], 'away_s': s['away_s'],
            'lux': round(s['lux_sum'] / s['lux_n']) if s['lux_n'] else None,
        })
    return jsonify(laptop_only=False, sessions=out)


# ---------------------------------------------------------------- settings
@bp.get('/api/settings/device')
@login_required()
def api_device_settings():
    ports = sync.cloud_state['ports'] if config.IS_CLOUD else esp32.list_ports()
    return jsonify(device=db.get_setting('device'), saving=db.get_setting('saving'), ports=ports,
                   mode=config.MODE)


@bp.post('/api/settings/device')
@login_required()
def api_device_save():
    d = _json()
    dev = dict(db.get_setting('device'))
    for k in ('via', 'port', 'ip', 'bottom_url', 'top_url'):
        if k in d:
            dev[k] = str(d[k]).strip()[:200]
    if 'baud' in d:
        dev['baud'] = int(d['baud']) if str(d['baud']).isdigit() else 115200
    if 'auto_switch' in d:
        dev['auto_switch'] = bool(d['auto_switch'])
    if dev['via'] not in ('usb', 'wifi'):
        dev['via'] = 'usb'
    actions.apply('setting_set', key='device', value=dev)
    if 'saving' in d and isinstance(d['saving'], dict):
        sv = dict(db.get_setting('saving'))
        for k in ('readings', 'events'):
            if k in d['saving']:
                sv[k] = bool(d['saving'][k])
        if 'clip_len' in d['saving']:
            sv['clip_len'] = max(4, min(30, int(d['saving']['clip_len'])))
        actions.apply('setting_set', key='saving', value=sv)
    return jsonify(ok=True)


@bp.post('/api/device/test')
@login_required()
def api_device_test():
    if config.IS_CLOUD and not live.snapshot()['laptop']:
        return jsonify(ok=False, msg="The laptop isn't connected to the live site.")
    return jsonify(esp32.test_connection())


# ---------------------------------------------------------------- helpers on the laptop
def _local_only():
    """Only programs on this laptop (or holding the sync key) may send readings."""
    if config.IS_CLOUD:
        abort(404)
    if request.remote_addr in ('127.0.0.1', '::1'):
        return
    if sync.check_key(request.headers.get('X-OptiLamp-Key')):
        return
    abort(403)


@bp.get('/api/monitor/config')
def api_monitor_config():
    _local_only()
    dev = db.get_setting('device')
    return jsonify(bottom_url=dev.get('bottom_url', ''), top_url=dev.get('top_url', ''),
                   auto_switch=dev.get('auto_switch', True))


@bp.post('/api/ingest/reading')
def api_ingest_reading():
    _local_only()
    live.ingest_reading(request.get_json(silent=True) or {})
    cmds = []
    while live.monitor_queue:
        cmds.append(live.monitor_queue.popleft())
    dev = db.get_setting('device')
    return jsonify(ok=True, commands=cmds, auto_switch=dev.get('auto_switch', True))


@bp.post('/api/ingest/frame')
def api_ingest_frame():
    _local_only()
    cam = request.args.get('cam', 'bottom')
    if cam not in ('bottom', 'top') or not request.data:
        abort(400)
    live.add_frame(cam, request.data)
    return ('', 204)


@bp.post('/api/sync')
def api_sync():
    if not config.IS_CLOUD:
        abort(404)
    if not sync.check_key(request.headers.get('X-OptiLamp-Key')):
        abort(403)
    return jsonify(sync.handle_push(request.get_json(silent=True) or {}))
