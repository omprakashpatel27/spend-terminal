"""A signed-in user's saved Gmail login, decrypted only when the crawler connects."""

from __future__ import annotations

from typing import Optional

from spend.auth.crypto import SecretCipher
from spend.auth.repositories import UserRepository
from spend.mail.credentials import CredentialsProvider, ImapCredentials


class StoredUserCredentials(CredentialsProvider):
    """Reads the user row on every connect, so a new password saved by a later
    login is used without restarting the app."""

    def __init__(self, user_id: str, users: UserRepository, cipher: SecretCipher):
        self._user_id = user_id
        self._users = users
        self._cipher = cipher

    def get(self) -> Optional[ImapCredentials]:
        user = self._users.get(self._user_id)
        if user is None or not user.app_password_enc:
            return None
        return ImapCredentials(user.email, self._cipher.decrypt(user.app_password_enc),
                               user.imap_host, user.imap_port)
