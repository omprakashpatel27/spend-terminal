"""Encryption for secrets at rest (saved Gmail app passwords)."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod

from cryptography.fernet import Fernet, InvalidToken


class SecretCipher(ABC):
    @abstractmethod
    def encrypt(self, plaintext: str) -> str:
        ...

    @abstractmethod
    def decrypt(self, ciphertext: str) -> str:
        ...


class CipherError(ValueError):
    pass


class FernetCipher(SecretCipher):
    """AES-128-CBC + HMAC-SHA256 (Fernet) with a key kept outside the CSV files."""

    def __init__(self, key: bytes):
        self._fernet = Fernet(key)

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self._fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise CipherError("Secret could not be decrypted (wrong key?)") from exc

    @classmethod
    def from_key_file(cls, path: str) -> "FernetCipher":
        """Env SPEND_SECRET_KEY wins; otherwise the key file, created on first use
        with owner-only permissions."""
        env_key = os.environ.get("SPEND_SECRET_KEY")
        if env_key:
            return cls(env_key.encode("ascii"))
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(Fernet.generate_key())
        with open(path, "rb") as fh:
            return cls(fh.read().strip())
