import time

import jwt
import pytest

from backend.app.core.config import ConfigError, Settings
from backend.app.security.passwords import hash_password, verify_password
from backend.app.security.throttle import LoginThrottle
from backend.app.security.tokens import ALGORITHM, create_access_token, decode_access_token

SECRET = "s" * 40


def test_password_roundtrip_and_wrong_password():
    h = hash_password("correct horse battery")
    assert h != "correct horse battery" and h.startswith("$argon2")
    assert verify_password("correct horse battery", h)
    assert not verify_password("wrong password!!", h)


def test_unknown_user_never_verifies_even_with_the_dummy_password():
    assert not verify_password("anything-at-all", None)
    assert not verify_password("not-a-real-password", None)


def test_short_password_rejected():
    with pytest.raises(ValueError):
        hash_password("short")


def test_garbage_hash_does_not_crash():
    assert not verify_password("whatever-pass", "not a hash")


def test_token_roundtrip():
    tok = create_access_token(user_id=7, username="asha", role="ADMIN", secret=SECRET, minutes=5)
    d = decode_access_token(tok, secret=SECRET)
    assert (d.user_id, d.username, d.role) == (7, "asha", "ADMIN")


def test_expired_token_rejected():
    tok = create_access_token(user_id=1, username="a", role="VIEWER", secret=SECRET, minutes=1, now=time.time() - 3600)
    assert decode_access_token(tok, secret=SECRET) is None


def test_wrong_secret_and_tampered_token_rejected():
    tok = create_access_token(user_id=1, username="a", role="VIEWER", secret=SECRET, minutes=5)
    assert decode_access_token(tok, secret="x" * 40) is None
    head, body, sig = tok.split(".")
    assert decode_access_token(f"{head}.{body}x.{sig}", secret=SECRET) is None


def test_alg_none_token_rejected():
    forged = jwt.encode({"sub": "1", "role": "ADMIN", "exp": int(time.time()) + 600}, key="", algorithm="none")
    assert decode_access_token(forged, secret=SECRET) is None


def test_token_without_expiry_rejected():
    tok = jwt.encode({"sub": "1"}, SECRET, algorithm=ALGORITHM)
    assert decode_access_token(tok, secret=SECRET) is None


def test_throttle_blocks_then_expires_and_resets():
    t = LoginThrottle(max_failures=3, window_s=60)
    for i in range(3):
        assert not t.blocked("k", now=i)
        t.record_failure("k", now=i)
    assert t.blocked("k", now=10)
    assert not t.blocked("other", now=10)
    assert not t.blocked("k", now=100)          # window passed
    t.record_failure("k", now=100); t.reset("k")
    assert not t.blocked("k", now=101)


def test_settings_reject_missing_or_weak_secrets():
    with pytest.raises(ConfigError):
        Settings(jwt_secret="short", service_api_key="b" * 40).validate_for_serving()
    with pytest.raises(ConfigError):
        Settings(jwt_secret="a" * 40, service_api_key="").validate_for_serving()
    with pytest.raises(ConfigError):
        Settings(jwt_secret="a" * 40, service_api_key="a" * 40).validate_for_serving()
    Settings(jwt_secret="a" * 40, service_api_key="b" * 40).validate_for_serving()
