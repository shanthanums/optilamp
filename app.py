"""
Smart Study Monitor — ESP32-CAM Adaptive Desk System
Flask backend entry point.

Run:  python app.py   ->  http://localhost:8085/
"""

# pyrefly: ignore [missing-import]
from flask import Flask
from routes.views import views_bp
from routes.auth import auth_bp
from routes.api import api_bp

app = Flask(
    __name__,
    template_folder='templates',
    static_folder='static',
    static_url_path='/static'
)
app.secret_key = 'smart-study-lamp-secret-key-2026'

# Register modular blueprints
app.register_blueprint(views_bp)
app.register_blueprint(auth_bp)
app.register_blueprint(api_bp)

@app.after_request
def add_cors_headers(response):
    response.headers['Access-Control-Allow-Origin'] = '*'
    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = '*'
    return response

if __name__ == '__main__':
    print('=' * 60)
    print(' Smart Study Monitor - Flask dashboard (Modular)')
    print(' Open:  http://localhost:8085/')
    print(' User:  user1 / user123')
    print(' Admin: admin / admin123')
    print('=' * 60)
    app.run(host='0.0.0.0', port=8085, debug=False)