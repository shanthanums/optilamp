"""Talks to the lamp's ESP32, by USB cable (serial) or over Wi-Fi.

Runs as a background thread inside app.py on the laptop. It reads the choice
(USB or Wi-Fi, port, address) from Settings, so changing it on the website
reconnects by itself.

Messages are one line of JSON each:
  ESP32 -> laptop : {"t":"status","on":1,"b":70,"lux":431.5,"fw":"1.0"}
  laptop -> ESP32 : {"cmd":"lamp","on":1,"b":70}
Over Wi-Fi the same data goes through http://<esp32>/status and /lamp?on=1&b=70.
"""
import json
import threading
import time
import urllib.parse
import urllib.request

from . import db, live

try:
    import serial
    import serial.tools.list_ports
except ImportError:  # pyserial missing: Wi-Fi still works
    serial = None

ESP_VIDS = {0x10C4, 0x1A86, 0x303A, 0x0403}   # CP210x, CH340, Espressif USB, FTDI
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # the ESP32 is on your own network: no proxy
status = {'ports': []}


def list_ports():
    if serial is None:
        return []
    out = []
    for p in serial.tools.list_ports.comports():
        out.append({'device': p.device, 'desc': p.description or '', 'esp': p.vid in ESP_VIDS})
    status['ports'] = out
    return out


def _auto_port():
    ports = list_ports()
    for p in ports:
        if p['esp']:
            return p['device']
    return None


class Bridge(threading.Thread):
    daemon = True

    def __init__(self):
        super().__init__(name='esp32-bridge')
        self.conf_key = None
        self.ser = None
        self.buf = b''

    def run(self):
        while True:
            conf = db.get_setting('device')
            key = (conf.get('via'), conf.get('port'), conf.get('baud'), conf.get('ip'))
            if key != self.conf_key:
                self._close()
                self.conf_key = key
            try:
                if conf.get('via') == 'wifi':
                    self._wifi_step(conf)
                    time.sleep(1)
                else:
                    self._usb_step(conf)
            except Exception as ex:
                live.device_lost(str(ex)[:120])
                self._close()
                time.sleep(2)

    # ---------- USB ----------
    def _close(self):
        if self.ser is not None:
            try:
                self.ser.close()
            except Exception:
                pass
        self.ser = None

    def _usb_step(self, conf):
        if serial is None:
            live.device_lost('pyserial is not installed (pip install pyserial)')
            time.sleep(3)
            return
        if self.ser is None:
            port = conf.get('port') or 'auto'
            if port == 'auto':
                port = _auto_port()
            if not port:
                live.device_lost('No ESP32 found on USB. Plug it in, or pick its port in Settings.')
                time.sleep(2)
                return
            self.ser = serial.Serial(port, int(conf.get('baud') or 115200), timeout=0.2)
            self.port = port
            time.sleep(0.3)
        # send queued lamp commands
        while live.lamp_queue:
            cmd = live.lamp_queue.popleft()
            self.ser.write((json.dumps({'cmd': 'lamp', 'on': int(cmd['on']), 'b': cmd['b']}) + '\n').encode())
            live.state['lamp_sent'] = time.time()
        data = self.ser.read(512)
        if data:
            self.buf += data
            while b'\n' in self.buf:
                line, self.buf = self.buf.split(b'\n', 1)
                self._handle(line, 'usb', self.port)

    def _handle(self, line, via, port):
        line = line.strip()
        if not line.startswith(b'{'):
            return
        try:
            msg = json.loads(line)
        except ValueError:
            return
        if msg.get('t') == 'status':
            live.device_report(on=msg.get('on'), b=msg.get('b'), lux=msg.get('lux'), fw=msg.get('fw'),
                               via=via, port=port)

    # ---------- Wi-Fi ----------
    def _wifi_step(self, conf):
        ip = (conf.get('ip') or '').strip()
        if not ip:
            live.device_lost('Add the ESP32 address in Settings.')
            return
        base = ip if ip.startswith('http') else 'http://' + ip
        while live.lamp_queue:
            cmd = live.lamp_queue.popleft()
            qs = urllib.parse.urlencode({'on': int(cmd['on']), 'b': cmd['b']})
            _direct.open(f'{base}/lamp?{qs}', timeout=3).read()
            live.state['lamp_sent'] = time.time()
        t0 = time.time()
        msg = json.loads(_direct.open(base + '/status', timeout=3).read())
        live.device_report(on=msg.get('on'), b=msg.get('b'), lux=msg.get('lux'), fw=msg.get('fw'),
                           via='wifi', port=ip, latency=round((time.time() - t0) * 1000))


def test_connection():
    d = live.snapshot()['device']
    if d['connected']:
        how = 'USB ' + d.get('port', '') if d.get('via') == 'usb' else 'Wi-Fi ' + d.get('port', '')
        ms = f" in {d['latency']} ms" if d.get('latency') else ''
        return {'ok': True, 'msg': f'ESP32 is answering over {how}{ms}.'}
    return {'ok': False, 'msg': d.get('error') or 'No answer from the ESP32 yet.'}
