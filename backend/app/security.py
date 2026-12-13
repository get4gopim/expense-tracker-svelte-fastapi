import base64
import binascii
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

password_hasher = PasswordHasher(time_cost=2, memory_cost=19_456, parallelism=1)


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, stored_hash: str) -> tuple[bool, bool]:
    """Return whether a hash matches and whether a replacement hash is recommended."""
    if stored_hash.startswith("$argon2"):
        try:
            valid = password_hasher.verify(stored_hash, password)
        except (InvalidHashError, VerificationError, VerifyMismatchError):
            return False, False
        return valid, password_hasher.check_needs_rehash(stored_hash)

    # Django's default PBKDF2 encoding is algorithm$iterations$salt$base64_digest.
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False, False
    try:
        iterations = int(parts[1])
        expected = base64.b64decode(parts[3], validate=True)
    except (ValueError, binascii.Error):
        return False, False
    if not 1 <= iterations <= 2_000_000:
        return False, False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode(), parts[2].encode(), iterations)
    return hmac.compare_digest(actual, expected), False


def new_session_values() -> tuple[str, str]:
    return secrets.token_urlsafe(48), secrets.token_urlsafe(32)
