"""
Smart Study Monitor — Data Models & In-Memory State
"""

# pyrefly: ignore [missing-import]
from flask import session

USERS = {
    'user1': {'password': 'user123',  'role': 'user',  'name': 'User 1', 'avatar': 'U1', 'device_id': 'ESP32-001'},
    'user2': {'password': 'user123',  'role': 'user',  'name': 'User 2', 'avatar': 'U2', 'device_id': 'ESP32-002'},
    'user3': {'password': 'user123',  'role': 'user',  'name': 'User 3', 'avatar': 'U3', 'device_id': 'ESP32-003'},
    'admin': {'password': 'admin123', 'role': 'admin', 'name': 'Admin',  'avatar': 'AD', 'device_id': 'ADMIN-CONSOLE'},
}

DEVICE_INFO = {
    'name': 'ESP32-CAM Desk Monitor',
    'status': 'Online',
    'ip': '192.168.1.120',
    'firmware': 'v2.1.4-IoT',
    'uptime': '2h 15m',
    'model': 'ESP32-WROVER-IE',
    'sensor': 'HC-SR04 + OV2640',
    'signal': -52,
}

CURRENT_STATS = {
    'distance': 42,
    'distanceStatus': 'Good posture',
    'drowsiness': 'Alert',
    'drowsinessScore': 96,
    'eyeClosureRate': '12 blinks/min',
    'ambientLight': 480,
    'lightStatus': 'Comfortable',
    'lampBrightness': 75,
    'autoPwmMode': True,
    'colorTemp': 4500,
    'sessionDuration': '1h 45m',
    'postureScore': 92,
    'focusScore': 88,
}

REGISTERED_USERS = [
    {'id': 'USR-001', 'name': 'User 1', 'device_id': 'ESP32-001', 'sessions': 48, 'avg_posture': 89, 'avg_focus': 84, 'last_seen': 'Today 09:15', 'avatar': 'U1'},
    {'id': 'USR-002', 'name': 'User 2', 'device_id': 'ESP32-002', 'sessions': 36, 'avg_posture': 79, 'avg_focus': 76, 'last_seen': 'Today 08:40', 'avatar': 'U2'},
    {'id': 'USR-003', 'name': 'User 3', 'device_id': 'ESP32-003', 'sessions': 52, 'avg_posture': 91, 'avg_focus': 88, 'last_seen': 'Yesterday',   'avatar': 'U3'},
    {'id': 'USR-004', 'name': 'User 4', 'device_id': 'ESP32-004', 'sessions': 24, 'avg_posture': 65, 'avg_focus': 60, 'last_seen': '2 days ago',  'avatar': 'U4'},
]

DEVICES = [
    {'id': 'ESP32-001', 'assigned_to': 'User 1', 'status': 'Online', 'model': 'ESP32-WROVER-IE', 'ip': '192.168.1.120', 'firmware': 'v2.1.4', 'uptime': '2h 15m', 'signal': -52},
    {'id': 'ESP32-002', 'assigned_to': 'User 2', 'status': 'Online', 'model': 'ESP32-WROVER-IE', 'ip': '192.168.1.121', 'firmware': 'v2.1.4', 'uptime': '1h 40m', 'signal': -64},
    {'id': 'ESP32-003', 'assigned_to': 'User 3', 'status': 'Online', 'model': 'ESP32-WROVER-IE', 'ip': '192.168.1.122', 'firmware': 'v2.0.9', 'uptime': '25m',    'signal': -71},
    {'id': 'ESP32-004', 'assigned_to': 'User 4', 'status': 'Idle',   'model': 'ESP32-WROVER-IE', 'ip': '192.168.1.123', 'firmware': 'v2.1.3', 'uptime': '—',      'signal': -78},
]

SYSTEM_ALERTS = [
    {'user': 'User 3', 'timestamp': '09:12:40', 'type': 'Sitting too close', 'severity': 'Critical', 'value': '18 cm',        'action': 'Buzzer + red LED'},
    {'user': 'User 1', 'timestamp': '09:05:12', 'type': 'Slouching',         'severity': 'Warning',  'value': '28 cm',        'action': 'Short beep, amber LED'},
    {'user': 'User 2', 'timestamp': '08:53:00', 'type': 'Dim desk light',    'severity': 'Warning',  'value': '190 lux',      'action': 'Lamp raised to 90%'},
    {'user': 'User 1', 'timestamp': '08:52:30', 'type': 'Drowsiness',        'severity': 'Critical', 'value': 'Eyes shut 3s', 'action': 'RGB alarm + buzzer'},
]

USER_ALERTS = [
    {'id': 'ALT-104', 'timestamp': '09:05:12', 'type': 'Slouching',      'severity': 'Warning',  'value': '28 cm',        'action': 'Short beep, amber LED'},
    {'id': 'ALT-103', 'timestamp': '08:52:30', 'type': 'Drowsiness',     'severity': 'Critical', 'value': 'Eyes shut 3s', 'action': 'RGB alarm + buzzer'},
    {'id': 'ALT-102', 'timestamp': '08:35:00', 'type': 'Slouching',      'severity': 'Warning',  'value': '31 cm',        'action': 'Amber LED blink'},
    {'id': 'ALT-101', 'timestamp': '08:18:40', 'type': 'Dim desk light', 'severity': 'Info',     'value': '240 lux',      'action': 'Lamp raised to 90%'},
]

LIVE_FEED_LOGS = [
    {'id': 1, 'time': '09:14:02', 'event': 'Posture fine — 42 cm from the screen', 'type': 'success'},
    {'id': 2, 'time': '09:10:45', 'event': 'Lamp stepped to 75% to match the room', 'type': 'info'},
    {'id': 3, 'time': '09:05:12', 'event': 'You leaned in to 28 cm — sit back a little', 'type': 'warning'},
    {'id': 4, 'time': '08:52:30', 'event': 'Eyes closed for 2.5s — drowsiness alert', 'type': 'danger'},
    {'id': 5, 'time': '08:45:10', 'event': 'Room light changed to 470 lux', 'type': 'info'},
    {'id': 6, 'time': '08:35:00', 'event': 'Buzzer fired after a long slouch', 'type': 'warning'},
]

HISTORY_RECORDS = [
    {'date': '2026-09-14', 'duration': '2h 30m', 'distance': 44, 'posture': 88, 'focus': 91, 'alerts': 0},
    {'date': '2026-09-13', 'duration': '1h 45m', 'distance': 38, 'posture': 74, 'focus': 80, 'alerts': 2},
    {'date': '2026-09-12', 'duration': '3h 10m', 'distance': 47, 'posture': 93, 'focus': 88, 'alerts': 1},
    {'date': '2026-09-11', 'duration': '55m',    'distance': 29, 'posture': 55, 'focus': 62, 'alerts': 5},
    {'date': '2026-09-10', 'duration': '2h 05m', 'distance': 42, 'posture': 85, 'focus': 86, 'alerts': 1},
]


def describe_distance(cm):
    if cm < 25:
        return 'Too close'
    if cm < 35:
        return 'Lean back a little'
    if cm > 75:
        return 'Quite far back'
    return 'Good posture'


def describe_light(lux):
    if lux < 300:
        return 'Too dim'
    if lux > 700:
        return 'Very bright'
    return 'Comfortable'


def current_user():
    return session.get('user')
