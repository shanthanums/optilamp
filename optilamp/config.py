"""Settings that come from the environment (or a .env file next to app.py)."""
import os
import pathlib
import secrets

BASE = pathlib.Path(__file__).resolve().parent.parent


def _load_env_file():
    path = BASE / '.env'
    if not path.exists():
        return
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file()

# "local" = your laptop (keeps the database, talks to the ESP32 and the camera monitor)
# "cloud" = the live website on Render (shows live readings, sends lamp commands back to the laptop)
MODE = os.environ.get('OPTILAMP_MODE', 'local').strip().lower()
IS_CLOUD = MODE == 'cloud'

DB_PATH = os.environ.get('OPTILAMP_DB', str(BASE / 'optilamp.db'))
CLIPS_DIR = BASE / 'clips'
PORT = int(os.environ.get('PORT', '8085'))

# Shared secret between the laptop and the live site. Must be the same in both places.
SYNC_KEY = os.environ.get('OPTILAMP_SYNC_KEY', '').strip()
# Address of the live site, used by the laptop, e.g. https://optilamp.onrender.com
CLOUD_URL = os.environ.get('OPTILAMP_CLOUD_URL', '').strip().rstrip('/')


def secret_key():
    key = os.environ.get('SECRET_KEY', '').strip()
    if key:
        return key
    path = BASE / 'instance' / 'secret.key'
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        path.write_text(secrets.token_hex(32))
    return path.read_text().strip()
