"""Single-owner login. Standard library only.

There is exactly one account, defined by environment variables (from `.env`):

    APP_USERNAME        the login name
    APP_PASSWORD_HASH   scrypt hash produced by `python -m app.auth`
    APP_SECRET_KEY      random key that signs session cookies (keep it stable)

There is no sign-up, no password reset and no user table: nobody can create an
account through the web. If the username or hash is missing the app fails
closed (every login is refused).

Sessions are HMAC-signed cookies (HttpOnly, SameSite=Lax). The signing key mixes
APP_SECRET_KEY with the password hash, so changing the password logs out every
existing session. Repeated failed logins from one address are locked out.

Generate the .env lines:   python -m app.auth
"""
import base64
import getpass
import hashlib
import hmac
import os
import secrets
import sys
import threading
import time

COOKIE = "bg_session"
SESSION_HOURS = float(os.environ.get("SESSION_HOURS") or 24)
MAX_FAILURES = 5                  # failed logins per address ...
LOCKOUT_SECONDS = 15 * 60         # ... before it is locked out for this long
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 14, 8, 1
# ":" separators, not "$": docker compose interpolates "$" inside env_file values.
HASH_PREFIX = "scrypt"


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def hash_password(password, *, salt=None):
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    return f"{HASH_PREFIX}:{SCRYPT_N}:{SCRYPT_R}:{SCRYPT_P}:{_b64(salt)}:{_b64(dk)}"


def verify_password(password, stored):
    try:
        kind, n, r, p, salt, want = stored.split(":")
        if kind != HASH_PREFIX:
            return False
        got = hashlib.scrypt(password.encode(), salt=_unb64(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(_unb64(want)))
        return hmac.compare_digest(got, _unb64(want))
    except (ValueError, TypeError):
        return False


# Used when the username is wrong, so a bad username costs the same time as a bad password.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


class Auth:
    def __init__(self, username=None, password_hash=None, secret_key=None, *,
                 session_hours=SESSION_HOURS, clock=time.time):
        env = os.environ
        self.username = (username if username is not None else env.get("APP_USERNAME", "")).strip()
        self.password_hash = (password_hash if password_hash is not None
                              else env.get("APP_PASSWORD_HASH", "")).strip()
        secret = secret_key if secret_key is not None else env.get("APP_SECRET_KEY", "")
        # Without a configured key, sessions still work but end when the app restarts.
        self.ephemeral_key = not secret
        secret = secret or secrets.token_urlsafe(32)
        self._key = hashlib.sha256(f"{secret}|{self.password_hash}".encode()).digest()
        self.max_age = int(session_hours * 3600)
        self.clock = clock
        self._failures = {}           # address -> [count, first_failure_ts, locked_until_ts]
        self._lock = threading.Lock()

    @property
    def configured(self):
        return bool(self.username and self.password_hash.startswith(HASH_PREFIX + ":"))

    # ---- login ------------------------------------------------------------
    def locked_for(self, addr):
        """Seconds this address must still wait, 0 if it may try."""
        with self._lock:
            rec = self._failures.get(addr)
            if not rec:
                return 0
            return max(0, int(rec[2] - self.clock()))

    def check(self, username, password, addr="?"):
        """True only for the owner's credentials. Records failures per address."""
        if self.locked_for(addr):
            return False
        user_ok = hmac.compare_digest(username.strip().encode(), self.username.encode())
        pw_ok = verify_password(password, self.password_hash if user_ok else _DUMMY_HASH)
        ok = self.configured and user_ok and pw_ok
        with self._lock:
            now = self.clock()
            if ok:
                self._failures.pop(addr, None)
            else:
                rec = self._failures.get(addr)
                if not rec or now - rec[1] > LOCKOUT_SECONDS:
                    rec = [0, now, 0]
                rec[0] += 1
                if rec[0] >= MAX_FAILURES:
                    rec[2] = now + LOCKOUT_SECONDS
                self._failures[addr] = rec
        return ok

    # ---- session cookie ---------------------------------------------------
    def issue(self):
        exp = int(self.clock()) + self.max_age
        body = f"{_b64(self.username.encode())}.{exp}.{secrets.token_urlsafe(8)}"
        return f"{body}.{self._sign(body)}"

    def valid(self, token):
        if not token or not self.configured:
            return False
        try:
            user, exp, nonce, sig = token.split(".")
        except ValueError:
            return False
        body = f"{user}.{exp}.{nonce}"
        if not hmac.compare_digest(sig, self._sign(body)):
            return False
        try:
            return int(exp) > self.clock() and _unb64(user).decode() == self.username
        except (ValueError, UnicodeDecodeError):
            return False

    def _sign(self, body):
        return _b64(hmac.new(self._key, body.encode(), hashlib.sha256).digest())


def safe_next(target):
    """Only same-site relative paths are allowed after login (no open redirects)."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return "/"
    return target


def main(argv=None):
    print("Create the owner login for betting-gala. Nothing is sent anywhere.\n")
    username = input("Username: ").strip()
    if not username:
        sys.exit("Username cannot be empty.")
    pw = getpass.getpass("Password (min 12 characters): ")
    if len(pw) < 12:
        sys.exit("Password too short: use at least 12 characters.")
    if getpass.getpass("Repeat password: ") != pw:
        sys.exit("Passwords do not match.")
    print("\nAdd these lines to .env (replace any existing ones), then restart the app:\n")
    print(f"APP_USERNAME={username}")
    print(f"APP_PASSWORD_HASH={hash_password(pw)}")
    print(f"APP_SECRET_KEY={secrets.token_urlsafe(32)}")


if __name__ == "__main__":
    main(sys.argv[1:])
