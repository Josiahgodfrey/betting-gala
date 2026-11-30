"""Unit tests for the single-owner login. Run: python -m unittest tests/test_auth.py"""
import unittest

from app.auth import LOCKOUT_SECONDS, MAX_FAILURES, Auth, hash_password, safe_next, verify_password

PW = "correct horse battery"
HASH = hash_password(PW)


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def make(clock=None, **kw):
    args = dict(username="owner", password_hash=HASH, secret_key="k" * 32, clock=clock or Clock())
    args.update(kw)
    return Auth(**args)


class PasswordTests(unittest.TestCase):
    def test_hash_round_trip_and_no_dollar_signs(self):
        self.assertTrue(verify_password(PW, HASH))
        self.assertFalse(verify_password(PW + "x", HASH))
        self.assertNotIn("$", HASH)                       # docker compose would mangle "$"
        self.assertNotEqual(HASH, hash_password(PW))      # salted

    def test_garbage_hash_is_rejected_not_crashing(self):
        for bad in ("", "plain", "md5:1:2:3:a:b", "scrypt:x:8:1:a:b"):
            self.assertFalse(verify_password(PW, bad))


class LoginTests(unittest.TestCase):
    def test_only_the_owner_credentials_work(self):
        a = make()
        self.assertTrue(a.check("owner", PW, "ip"))
        self.assertFalse(a.check("owner", "wrong", "ip"))
        self.assertFalse(a.check("someone", PW, "ip"))
        self.assertFalse(a.check("", "", "ip"))

    def test_unconfigured_server_refuses_everyone(self):
        for kw in ({"username": ""}, {"password_hash": ""}, {"password_hash": "plaintext"}):
            a = make(**kw)
            self.assertFalse(a.configured)
            self.assertFalse(a.check("owner", PW, "ip"))
            self.assertFalse(a.valid(a.issue()))

    def test_lockout_after_repeated_failures(self):
        clock = Clock()
        a = make(clock)
        for _ in range(MAX_FAILURES):
            self.assertFalse(a.check("owner", "wrong", "ip"))
        self.assertGreater(a.locked_for("ip"), 0)
        self.assertFalse(a.check("owner", PW, "ip"))       # even the right password waits
        self.assertEqual(a.locked_for("other-ip"), 0)
        clock.t += LOCKOUT_SECONDS + 1
        self.assertTrue(a.check("owner", PW, "ip"))

    def test_success_clears_earlier_failures(self):
        a = make()
        for _ in range(MAX_FAILURES - 1):
            a.check("owner", "wrong", "ip")
        self.assertTrue(a.check("owner", PW, "ip"))
        a.check("owner", "wrong", "ip")
        self.assertEqual(a.locked_for("ip"), 0)


class SessionTests(unittest.TestCase):
    def test_issued_token_is_valid_until_expiry(self):
        clock = Clock()
        a = make(clock, session_hours=1)
        token = a.issue()
        self.assertTrue(a.valid(token))
        clock.t += 3601
        self.assertFalse(a.valid(token))

    def test_tampered_or_foreign_tokens_are_rejected(self):
        a = make()
        token = a.issue()
        user, exp, nonce, sig = token.split(".")
        self.assertFalse(a.valid(f"{user}.{int(exp) + 9999}.{nonce}.{sig}"))   # extended expiry
        self.assertFalse(a.valid(token[:-2] + "AA"))
        self.assertFalse(a.valid(""))
        self.assertFalse(a.valid("not-a-token"))
        self.assertFalse(make(secret_key="other" * 8).valid(token))           # different key

    def test_password_change_logs_out_old_sessions(self):
        token = make().issue()
        self.assertFalse(make(password_hash=hash_password("a new password!!")).valid(token))


class NextTests(unittest.TestCase):
    def test_only_local_paths_are_allowed(self):
        self.assertEqual(safe_next("/top?date=2026-11-29"), "/top?date=2026-11-29")
        for bad in ("https://evil.example", "//evil.example", "/\\evil.example", "", None, "top"):
            self.assertEqual(safe_next(bad), "/")


if __name__ == "__main__":
    unittest.main()
