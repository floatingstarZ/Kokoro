"""Password bootstrap for one Android installation. Never publish the password."""
import hashlib
import json
import math
import re
import secrets
import time

from kokoro.web.phone import Link


def new_account(username=None):
    username = username or secrets.token_hex(5)
    if not re.fullmatch("[a-z0-9_-]{4,32}", username):
        raise ValueError("用户名需为 4–32 位小写字母、数字、下划线或短横线")
    # The public broker can record the handshake. Only machine-generated,
    # high-entropy passwords are accepted, never a human-chosen password.
    password = secrets.token_urlsafe(18)
    keys = hashlib.pbkdf2_hmac("sha256", password.encode(), b"kokoro-login-v1/" + username.encode(),
                              600_000, dklen=64)
    return username, password, keys


class Login(Link):
    """Reuse the authenticated request/response format, with separate login keys."""
    def __init__(self, username, keys, accept):
        super().__init__(accept, [keys[:32], keys[32:]])
        self.channel = "kokoro/login/" + hashlib.sha256(username.encode()).hexdigest()

    def handle(self, request, nonce):
        if request.get("action") == "login":
            return self.api(self, request, nonce)


class PairingCode(Login):
    """Short-lived iroh login. Only the issuing HTTP response gets the QR matrix."""

    TTL = 120

    @classmethod
    def issue(cls, endpoint, hint, accept):
        try:
            import segno
        except ImportError:
            raise ValueError("请更新电脑上的 phone-iroh 依赖后再生成配对码") from None
        user, password, keys = new_account()
        payload = dict(v="kokoro-pair-1", endpoint=endpoint, hint=hint, user=user, password=password)
        code = segno.make_qr(json.dumps(payload, separators=(",", ":")), error="m")
        rows = ["".join("1" if cell else "0" for cell in row) for row in code.matrix]
        return cls(user, keys, accept), rows

    def __init__(self, username, keys, accept):
        super().__init__(username, keys, accept)
        self.id = secrets.token_hex(8)
        self.deadline = time.monotonic() + self.TTL
        self.wall_deadline = time.time() + self.TTL

    def remaining(self):
        # A suspended laptop can pause the monotonic clock. Honour both deadlines.
        return max(0, math.ceil(min(self.deadline - time.monotonic(), self.wall_deadline - time.time())))
