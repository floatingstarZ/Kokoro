"""Password bootstrap for one Android installation. Never publish the password."""
import hashlib
import re
import secrets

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
