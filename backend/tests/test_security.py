import base64
import hashlib

from app.security import hash_password, verify_password


def django_pbkdf2_hash(password: str, salt: str, iterations: int = 1000) -> str:
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations)
    encoded = base64.b64encode(digest).decode("ascii")
    return f"pbkdf2_sha256${iterations}${salt}${encoded}"


def test_verifies_existing_django_pbkdf2_password_without_rehash():
    stored = django_pbkdf2_hash("Strong-pass-123", "existing-salt")

    assert verify_password("Strong-pass-123", stored) == (True, False)
    assert verify_password("wrong-password", stored) == (False, False)


def test_new_password_hash_is_salted_argon2():
    stored = hash_password("Strong-pass-123")

    assert stored.startswith("$argon2")
    assert stored != "Strong-pass-123"
    assert verify_password("Strong-pass-123", stored) == (True, False)


def test_unknown_or_malformed_legacy_hash_fails_closed():
    assert verify_password("password", "unsupported$format") == (False, False)
    assert verify_password("password", "pbkdf2_sha256$bad$hash$encoding") == (False, False)
