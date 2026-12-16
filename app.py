"""
OptiLamp: An AI-Driven Adaptive Lighting and Camera Tracking System
Flask web app. The same code runs in two places:

  On your laptop (default):   python app.py   ->  http://localhost:8085/
      keeps optilamp.db and clips/, talks to the lamp ESP32 (USB or Wi-Fi),
      receives the camera monitor's readings, and syncs with the live site.

  On Render (the live site):  OPTILAMP_MODE=cloud, started by gunicorn (see render.yaml)
      shows live readings and lamp controls; history stays on the laptop.
"""
import json
import os
from datetime import timedelta

from flask import Flask, Response, jsonify, render_template, request, send_from_directory
from markupsafe import Markup

from optilamp import admin, api, auth, config, db, esp32, sync

app = Flask(__name__, template_folder='templates', static_folder='static', static_url_path='/static')
app.secret_key = config.secret_key()
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=config.IS_CLOUD,
    SESSION_COOKIE_NAME='optilamp',
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    MAX_CONTENT_LENGTH=12 * 1024 * 1024,
)
if config.IS_CLOUD:
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

db.init()
app.register_blueprint(auth.bp)
app.register_blueprint(api.bp)
app.register_blueprint(admin.bp)


@app.before_request
def _session_length():
    app.permanent_session_lifetime = timedelta(days=int(db.get_setting('remember_days') or 30))


@app.after_request
def _security_headers(resp):
    resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
    resp.headers.setdefault('Referrer-Policy', 'same-origin')
    resp.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    if request.path.startswith('/admin') or request.path.startswith('/api/'):
        resp.headers['X-Robots-Tag'] = 'noindex, nofollow'
    return resp


@app.context_processor
def _page_globals():
    lumi = db.get_setting('lumi')
    client = {
        'mode': config.MODE,
        'lumi': {k: lumi.get(k) for k in ('tour', 'help', 'connect', 'announce', 'loader', 'tour_epoch',
                                         'version', 'news', 'tips')},
    }
    return {
        'OPTILAMP': Markup(json.dumps(client).replace('</', '<\\/')),
        'seo_title': db.get_setting('seo_title'),
        'seo_desc': db.get_setting('seo_desc'),
        'search_visible': bool(db.get_setting('search_visible')),
        'is_cloud': config.IS_CLOUD,
        'asset_v': lumi.get('version', '2.0'),
    }


# ---------------------------------------------------------------- pages
@app.get('/dashboard')
@auth.login_required(page=True)
def dashboard():
    return render_template('dashboard.html', user=request.user)


@app.get('/app')
@auth.login_required(page=True)
def phone_app():
    return render_template('mobile.html', user=request.user, demo=False)


@app.get('/app/demo')
@auth.login_required(page=True)
def phone_demo():
    """The phone app playing by itself, shown inside the Mobile app page."""
    return render_template('mobile.html', user=request.user, demo=True)


# ---------------------------------------------------------------- install as an app (PWA)
@app.get('/manifest.webmanifest')
def manifest():
    data = {
        'name': 'OptiLamp', 'short_name': 'OptiLamp',
        'description': 'Control your OptiLamp and see what it sees.',
        'start_url': '/app', 'scope': '/', 'display': 'standalone',
        'background_color': '#F9F8F5', 'theme_color': '#E59819',
        'icons': [
            {'src': '/static/icons/icon-192.png', 'sizes': '192x192', 'type': 'image/png'},
            {'src': '/static/icons/icon-512.png', 'sizes': '512x512', 'type': 'image/png'},
            {'src': '/static/icons/icon-maskable-512.png', 'sizes': '512x512', 'type': 'image/png',
             'purpose': 'maskable'},
        ],
    }
    return Response(json.dumps(data), mimetype='application/manifest+json')


@app.get('/sw.js')
def service_worker():
    resp = send_from_directory(app.static_folder, 'js/sw.js', max_age=0)
    resp.headers['Service-Worker-Allowed'] = '/'
    return resp


# ---------------------------------------------------------------- search engines
@app.get('/robots.txt')
def robots():
    lines = ['User-agent: *', 'Disallow: /admin', 'Disallow: /api/', 'Disallow: /dashboard', 'Disallow: /app',
             'Disallow: /clips/']
    if not db.get_setting('search_visible'):
        lines = ['User-agent: *', 'Disallow: /']
    else:
        lines.append(f'Sitemap: {request.host_url}sitemap.xml')
    return Response('\n'.join(lines) + '\n', mimetype='text/plain')


@app.get('/sitemap.xml')
def sitemap():
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           f'<url><loc>{request.host_url}</loc><changefreq>weekly</changefreq></url></urlset>\n')
    return Response(xml, mimetype='application/xml')


@app.get('/healthz')
def healthz():
    return jsonify(ok=True, mode=config.MODE)


def start_laptop_helpers():
    """On the laptop: talk to the ESP32 and, if set up, to the live site."""
    esp32.Bridge().start()
    if config.CLOUD_URL and config.SYNC_KEY:
        sync.CloudSync().start()
    elif config.CLOUD_URL or config.SYNC_KEY:
        print(' Live site sync: OFF. Put both OPTILAMP_CLOUD_URL and OPTILAMP_SYNC_KEY in .env')


if __name__ == '__main__':
    print('=' * 64)
    print(' OptiLamp - AI-Driven Adaptive Lighting and Camera Tracking')
    print(f' Open:   http://localhost:{config.PORT}/')
    print(f' Admin:  http://localhost:{config.PORT}/admin')
    print(f' Data:   {config.DB_PATH}')
    if not config.IS_CLOUD:
        start_laptop_helpers()
    print('=' * 64)
    app.run(host=os.environ.get('HOST', '127.0.0.1'), port=config.PORT, debug=False, threaded=True)
