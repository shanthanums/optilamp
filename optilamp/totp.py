"""6-digit codes for authenticator apps (Google Authenticator, Microsoft Authenticator, Authy...)."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
import urllib.parse


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip('=')


def _code(secret, counter):
    key = base64.b32decode(secret + '=' * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack('>Q', counter), hashlib.sha1).digest()
    off = digest[-1] & 0x0F
    value = struct.unpack('>I', digest[off:off + 4])[0] & 0x7FFFFFFF
    return f'{value % 1_000_000:06d}'


def verify(secret, code, window=1):
    code = ''.join(ch for ch in str(code or '') if ch.isdigit())
    if not secret or len(code) != 6:
        return False
    step = int(time.time() // 30)
    return any(hmac.compare_digest(_code(secret, step + d), code) for d in range(-window, window + 1))


def uri(secret, email):
    label = urllib.parse.quote(f'OptiLamp admin:{email}')
    return f'otpauth://totp/{label}?secret={secret}&issuer=OptiLamp'


def qr_svg(text):
    try:
        import segno
    except ImportError:
        return ''
    import io
    buf = io.BytesIO()
    segno.make(text, error='m').save(buf, kind='svg', scale=5, border=2, xmldecl=False, svgns=True)
    return buf.getvalue().decode()
