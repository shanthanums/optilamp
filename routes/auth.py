"""
Authentication API routes for Smart Study Monitor.
"""
# pyrefly: ignore [missing-import]
from flask import Blueprint, request, session, jsonify
from models import USERS

auth_bp = Blueprint('auth', __name__)


@auth_bp.route('/api/login', methods=['POST'])
def api_login():
    data = request.get_json(silent=True) or {}
    username = str(data.get('username', '')).strip().lower()
    password = str(data.get('password', ''))

    account = USERS.get(username)
    if account and account['password'] == password:
        session['user'] = {
            'username': username,
            'name': account['name'],
            'role': account['role'],
            'avatar': account['avatar'],
            'device_id': account['device_id'],
        }
        return jsonify({'ok': True, 'redirect': '/dashboard'})

    return jsonify({'ok': False, 'error': "That ID and password don't match. Try user1 / user123 or admin / admin123."}), 401
