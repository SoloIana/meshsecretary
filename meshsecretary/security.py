from __future__ import annotations

import binascii
import hashlib
import hmac
import secrets


_PBKDF2_SCHEME = "pbkdf2_sha256"
_PBKDF2_ITERATIONS = 200_000
_SALT_BYTES = 16


def generate_read_password(token_bytes: int = 16) -> str:
    return secrets.token_urlsafe(token_bytes)


def hash_read_password(password: str, iterations: int = _PBKDF2_ITERATIONS) -> str:
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
    )
    return f"{_PBKDF2_SCHEME}${iterations}${salt.hex()}${digest.hex()}"


def verify_read_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, raw_iterations, raw_salt, raw_digest = stored_hash.split("$", 3)
        if scheme != _PBKDF2_SCHEME:
            return False

        iterations = int(raw_iterations)
        salt = bytes.fromhex(raw_salt)
        expected_digest = bytes.fromhex(raw_digest)
    except (ValueError, TypeError, binascii.Error):
        return False

    actual_digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
    )
    return hmac.compare_digest(actual_digest, expected_digest)
