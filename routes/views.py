"""
Page view routes for Smart Study Monitor.
"""
# pyrefly: ignore [missing-import]
from flask import Blueprint, render_template, redirect, session
from models import current_user

views_bp = Blueprint('views', __name__)


@views_bp.route('/')
def index():
    return redirect('/dashboard' if current_user() else '/login')


@views_bp.route('/login')
def login_page():
    if current_user():
        return redirect('/dashboard')
    return render_template('login.html')


@views_bp.route('/dashboard')
def dashboard_page():
    if not current_user():
        return redirect('/login')
    return render_template('dashboard.html')


@views_bp.route('/logout')
def logout():
    session.clear()
    return redirect('/login')
