"""Encryption of secrets stored in the database (users' AI provider keys).

The Fernet key is derived from SECRET_KEY with HKDF, so no extra secret has to be managed.
Rotating SECRET_KEY makes stored provider keys unreadable; users then re-enter them.
"""

import base64
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings


class SecretDecryptionError(Exception):
    pass


@lru_cache
def _fernet(secret_key: str) -> Fernet:
    derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"acr:user-secrets:v1").derive(
        secret_key.encode()
    )
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt_secret(plaintext: str) -> str:
    return _fernet(get_settings().secret_key.get_secret_value()).encrypt(plaintext.encode()).decode()


def decrypt_secret(token: str) -> str:
    try:
        return _fernet(get_settings().secret_key.get_secret_value()).decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise SecretDecryptionError("Stored secret cannot be decrypted (was SECRET_KEY changed?).") from exc
