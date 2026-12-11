"""Symmetric encryption for stored user secrets (BYOK, §7 of MIGRATION.md).

Users' OpenRouter keys must be decryptable (the API is called with them), so they
are stored encrypted with a Fernet key derived from SECRET_KEY via SHA-256 — never
in plaintext, and unrecoverable if SECRET_KEY rotates.
"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from kerbal_copilot.config import settings


def _fernet() -> Fernet:
    digest = hashlib.sha256(settings.secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:  # wrong SECRET_KEY: the data is unrecoverable
        raise ValueError("Stored key cannot be decrypted (SECRET_KEY changed?)") from exc
