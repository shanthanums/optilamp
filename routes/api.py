"""
Telemetry, Session & Fleet API routes for Smart Study Monitor.
Sensor simulation mirrors the Wokwi ESP32 sketch logic:
  - HC-SR04  : distance in cm. poorPosture = (distance > 0 && distance < 25).
  - LDR      : raw ADC 0-4095. brightness = map(ldr, 0, 4095, 255, 30).
  - Button   : pressed → drowsy = True.
  - Buzzer   : HIGH when drowsy OR poorPosture.
  - OLED     : Distance, Light, Posture, Alert.
"""
import random
import time
from datetime import datetime
# pyrefly: ignore [missing-import]
from flask import Blueprint, request, jsonify
from models import (
    current_user,
    DEVICE_INFO,
    CURRENT_STATS,
    REGISTERED_USERS,
    DEVICES,
    SYSTEM_ALERTS,
    USER_ALERTS,
    LIVE_FEED_LOGS,
    HISTORY_RECORDS,
    describe_distance,
    describe_light,
)

api_bp = Blueprint('api', __name__)

# ── Wokwi-compatible sensor simulation state ──────────────────────────────────
_WOKWI = {
    'distance_cm': 42.0,     # HC-SR04 reading in cm
    'ldr_raw': 1800,          # LDR ADC value (0-4095); higher = darker room
    'button_pressed': False,  # BUTTON_PIN LOW = drowsy
    'tick': 0,
    'last_hardware_time': 0,  # Timestamp when actual Wokwi/ESP32 payload arrived
    'source': 'simulated',     # 'wokwi' or 'simulated'
}


def _wokwi_step():
    """Advance simulated sensor state only when NO live Wokwi data is active."""
    w = _WOKWI
    # If live Wokwi/ESP32 data was received within the last 15 seconds, freeze random drift!
    if time.time() - w.get('last_hardware_time', 0) < 15:
        w['source'] = 'wokwi'
        return

    w['source'] = 'simulated'
    w['tick'] += 1
    drift = random.uniform(-3, 3)
    if w['tick'] % 17 == 0:      # lean-in spike
        drift = random.uniform(-12, -5)
    elif w['tick'] % 23 == 0:    # sit-back event
        drift = random.uniform(5, 15)
    w['distance_cm'] = max(14, min(80, w['distance_cm'] + drift))
    w['ldr_raw'] = max(0, min(4095, w['ldr_raw'] + random.randint(-80, 80)))
    w['button_pressed'] = random.random() < 0.04   # ~4 % of ticks


def _arduino_map(value, in_min, in_max, out_min, out_max):
    """Arduino map() function."""
    return (value - in_min) * (out_max - out_min) / (in_max - in_min) + out_min


def _wokwi_brightness(ldr_raw):
    """Arduino: brightness = map(lightValue, 0, 4095, 255, 30); constrain(…,30,255)"""
    mapped = _arduino_map(ldr_raw, 0, 4095, 255, 30)
    return int(max(30, min(255, mapped)))


def _pwm_to_pct(pwm):
    return round(pwm / 255 * 100)


def _wokwi_snapshot():
    """Return sensor state as the ESP32 sketch would display on OLED."""
    w = _WOKWI
    dist = w['distance_cm']
    ldr = w['ldr_raw']
    drowsy = w['button_pressed']
    poor_posture = (dist > 0 and dist < 25)          # sketch condition
    buzzer_on = drowsy or poor_posture               # sketch: if (drowsy || poorPosture)
    brightness_pwm = _wokwi_brightness(ldr)
    brightness_pct = _pwm_to_pct(brightness_pwm)

    # Derived scores for dashboard
    posture_score = max(10, min(99, int(100 - abs(42 - dist) * 1.8)))
    drowsiness_score = 40 if drowsy else max(60, min(
        99, CURRENT_STATS['drowsinessScore'] + random.randint(-2, 2)))
    focus_score = max(10, min(99, (posture_score + drowsiness_score) // 2))
    blinks = random.randint(9, 19)

    # OLED alert line matches sketch
    if drowsy:
        alert_status = 'DROWSY'
    elif poor_posture:
        alert_status = 'LEANING'
    else:
        alert_status = 'NORMAL'

    return {
        'distance': round(dist, 1),
        'ldrRaw': ldr,
        'buttonPressed': drowsy,
        'poorPosture': poor_posture,
        'drowsy': drowsy,
        'buzzerOn': buzzer_on,
        'postureDisplay': 'POOR' if poor_posture else 'NORMAL',
        'alertDisplay': alert_status,
        'brightnessPwm': brightness_pwm,
        'lampBrightness': brightness_pct,
        'distanceStatus': describe_distance(dist),
        'ambientLight': ldr,
        'lightStatus': describe_light(ldr / 4095 * 760),
        'drowsinessScore': drowsiness_score,
        'drowsiness': ('Alert' if drowsiness_score >= 80 else
                       'Getting tired' if drowsiness_score >= 65 else 'Drowsy'),
        'eyeClosureRate': f'{blinks} blinks/min',
        'postureScore': posture_score,
        'focusScore': focus_score,
        'autoPwmMode': CURRENT_STATS['autoPwmMode'],
        'colorTemp': CURRENT_STATS['colorTemp'],
        'source': 'wokwi' if (time.time() - w.get('last_hardware_time', 0) < 15) else 'simulated',
        'isLiveHardware': (time.time() - w.get('last_hardware_time', 0) < 15),
        'lastHardwareAge': round(time.time() - w.get('last_hardware_time', 0), 1) if w.get('last_hardware_time', 0) > 0 else None,
    }


# ── Session ───────────────────────────────────────────────────────────────────

@api_bp.route('/api/session')
def api_session():
    user = current_user()
    if not user:
        return jsonify({'ok': False}), 401

    is_admin = user['role'] == 'admin'
    return jsonify({
        'ok': True,
        'user': user,
        'is_admin': is_admin,
        'device': DEVICE_INFO,
        'stats': CURRENT_STATS,
        'registered_users': REGISTERED_USERS,
        'devices': DEVICES,
        'system_alerts': SYSTEM_ALERTS,
        'user_alerts': USER_ALERTS,
        'live_logs': LIVE_FEED_LOGS,
        'history': HISTORY_RECORDS,
        'server_time': datetime.now().strftime('%H:%M'),
    })


# ── Telemetry (Wokwi-faithful) ────────────────────────────────────────────────

@api_bp.route('/api/telemetry')
def get_telemetry():
    if not current_user():
        return jsonify({'error': 'unauthorized'}), 401

    _wokwi_step()
    snap = _wokwi_snapshot()

    # Keep CURRENT_STATS in sync
    CURRENT_STATS['distance'] = snap['distance']
    CURRENT_STATS['distanceStatus'] = snap['distanceStatus']
    CURRENT_STATS['ambientLight'] = snap['ambientLight']
    CURRENT_STATS['lightStatus'] = snap['lightStatus']
    CURRENT_STATS['drowsinessScore'] = snap['drowsinessScore']
    CURRENT_STATS['drowsiness'] = snap['drowsiness']
    CURRENT_STATS['postureScore'] = snap['postureScore']
    CURRENT_STATS['focusScore'] = snap['focusScore']
    if CURRENT_STATS['autoPwmMode']:
        CURRENT_STATS['lampBrightness'] = snap['lampBrightness']

    return jsonify({**snap, 'time': datetime.now().strftime('%H:%M:%S')})


# ── Live Wokwi / ESP32 Sensor Ingestion ────────────────────────────────────────

@api_bp.route('/api/sensor-data', methods=['GET', 'POST', 'OPTIONS'])
def ingest_sensor_data():
    """
    Open sensor ingestion endpoint for Wokwi ESP32 simulation or serial bridge.
    Accepts JSON body or query params:
      - distance / distance_cm / dist
      - light / ldr / ldr_raw / lightValue
      - button / btn / drowsy / button_pressed
    Returns full snapshot formatted for the dashboard.
    """
    if request.method == 'OPTIONS':
        resp = jsonify({'ok': True})
        resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
        resp.headers['Access-Control-Allow-Headers'] = '*'
        return resp

    data = request.get_json(force=True, silent=True) or {}
    if not data:
        if request.form:
            data = request.form.to_dict()
        elif request.args:
            data = request.args.to_dict()
        else:
            raw_text = request.get_data(as_text=True) or ''
            if raw_text:
                import re
                d_m = re.search(r'Distance:\s*([\d.]+)', raw_text, re.I)
                l_m = re.search(r'Light:\s*(\d+)', raw_text, re.I)
                b_m = re.search(r'Button:\s*(\d+)', raw_text, re.I)
                if d_m: data['distance'] = d_m.group(1)
                if l_m: data['ldr'] = l_m.group(1)
                if b_m: data['button'] = b_m.group(1)

    # Parse distance (cm)
    for k in ('distance', 'distance_cm', 'dist', 'distanceCm'):
        if k in data and data[k] is not None and data[k] != '':
            try:
                _WOKWI['distance_cm'] = max(0.0, min(400.0, float(data[k])))
                break
            except (ValueError, TypeError):
                pass

    # Parse light / LDR (0-4095)
    for k in ('light', 'ldr', 'ldr_raw', 'lightValue', 'ambientLight'):
        if k in data and data[k] is not None and data[k] != '':
            try:
                _WOKWI['ldr_raw'] = max(0, min(4095, int(float(data[k]))))
                break
            except (ValueError, TypeError):
                pass

    # Parse button / drowsiness
    for k in ('button', 'btn', 'button_pressed', 'drowsy', 'buttonPressed'):
        if k in data:
            v = str(data[k]).lower().strip()
            # If ESP32 digitalRead(BUTTON_PIN) == LOW: button is pressed -> drowsy!
            if v in ('1', 'true', 'low', 'drowsy'):
                _WOKWI['button_pressed'] = True
            elif v in ('0', 'false', 'high', 'normal'):
                _WOKWI['button_pressed'] = False
            break

    _WOKWI['last_hardware_time'] = time.time()
    _WOKWI['source'] = 'wokwi'

    snap = _wokwi_snapshot()
    CURRENT_STATS['distance'] = snap['distance']
    CURRENT_STATS['distanceStatus'] = snap['distanceStatus']
    CURRENT_STATS['ambientLight'] = snap['ambientLight']
    CURRENT_STATS['lightStatus'] = snap['lightStatus']
    CURRENT_STATS['drowsinessScore'] = snap['drowsinessScore']
    CURRENT_STATS['drowsiness'] = snap['drowsiness']
    CURRENT_STATS['postureScore'] = snap['postureScore']
    CURRENT_STATS['focusScore'] = snap['focusScore']
    if CURRENT_STATS['autoPwmMode']:
        CURRENT_STATS['lampBrightness'] = snap['lampBrightness']

    resp = jsonify({'ok': True, 'source': 'wokwi', **snap})
    resp.headers['Access-Control-Allow-Origin'] = '*'
    resp.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
    resp.headers['Access-Control-Allow-Headers'] = '*'
    return resp


# ── Manual Simulation Override ────────────────────────────────────────────────

@api_bp.route('/api/simulate', methods=['POST', 'OPTIONS'])
def simulate():
    """Allow test overrides without forcing full session if called from local scripts."""
    if request.method == 'OPTIONS':
        resp = jsonify({'ok': True})
        resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['Access-Control-Allow-Methods'] = 'POST, OPTIONS'
        resp.headers['Access-Control-Allow-Headers'] = '*'
        return resp

    data = request.get_json(silent=True) or {}
    if 'distance_cm' in data:
        _WOKWI['distance_cm'] = max(0, min(400, float(data['distance_cm'])))
    if 'ldr_raw' in data:
        _WOKWI['ldr_raw'] = max(0, min(4095, int(data['ldr_raw'])))
    if 'button_pressed' in data:
        _WOKWI['button_pressed'] = bool(data['button_pressed'])

    _WOKWI['last_hardware_time'] = time.time()
    _WOKWI['source'] = 'wokwi'

    snap = _wokwi_snapshot()
    resp = jsonify({'ok': True, **snap})
    resp.headers['Access-Control-Allow-Origin'] = '*'
    return resp


# ── Lamp Control ──────────────────────────────────────────────────────────────

@api_bp.route('/api/lamp', methods=['POST'])
def set_lamp():
    if not current_user():
        return jsonify({'error': 'unauthorized'}), 401

    data = request.get_json(silent=True) or {}
    if 'brightness' in data:
        CURRENT_STATS['lampBrightness'] = max(0, min(100, int(data['brightness'])))
        CURRENT_STATS['autoPwmMode'] = False
    if 'colorTemp' in data:
        CURRENT_STATS['colorTemp'] = max(2700, min(6500, int(data['colorTemp'])))
    if 'autoPwm' in data:
        CURRENT_STATS['autoPwmMode'] = bool(data['autoPwm'])
    return jsonify({
        'status': 'ok',
        'lampBrightness': CURRENT_STATS['lampBrightness'],
        'colorTemp': CURRENT_STATS['colorTemp'],
        'autoPwmMode': CURRENT_STATS['autoPwmMode'],
    })


# ── Admin Fleet ───────────────────────────────────────────────────────────────

@api_bp.route('/api/fleet')
def get_fleet():
    """Live snapshot of every monitored desk for the admin console."""
    if not current_user():
        return jsonify({'error': 'unauthorized'}), 401

    fleet = []
    for u in REGISTERED_USERS:
        device = next((d for d in DEVICES if d['id'] == u['device_id']), None)
        idle = bool(device and device['status'] == 'Idle')
        distance = 0 if idle else round(random.uniform(18, 65), 1)
        poor_posture = not idle and 0 < distance < 25
        focus = 0 if idle else max(45, min(99, u['avg_focus'] + random.randint(-6, 6)))
        ldr = random.randint(400, 3000)
        buzzer = poor_posture or (not idle and focus < 65 and random.random() < 0.08)
        fleet.append({
            'name': u['name'],
            'avatar': u['avatar'],
            'device': u['device_id'],
            'status': 'idle' if idle else 'online',
            'distance': distance,
            'distanceStatus': '—' if idle else describe_distance(distance),
            'poorPosture': poor_posture,
            'buzzerOn': buzzer,
            'lamp': 0 if idle else _pwm_to_pct(_wokwi_brightness(ldr)),
            'focus': focus,
            'drowsiness': '—' if idle else ('Drowsy' if focus < 65 else 'Alert'),
            'session': '—' if idle else u['last_seen'],
        })
    return jsonify({'fleet': fleet, 'time': datetime.now().strftime('%H:%M:%S')})


# ── History & Alerts ──────────────────────────────────────────────────────────

@api_bp.route('/api/history')
def get_history():
    if not current_user():
        return jsonify({'error': 'unauthorized'}), 401
    return jsonify({'history': HISTORY_RECORDS})


@api_bp.route('/api/alerts')
def get_alerts():
    if not current_user():
        return jsonify({'error': 'unauthorized'}), 401
    user = current_user()
    if user and user['role'] == 'admin':
        return jsonify({'alerts': SYSTEM_ALERTS})
    return jsonify({'alerts': USER_ALERTS})
