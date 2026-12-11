"""How ImapMailSource logs in. Today: Gmail address + app password."""

from __future__ import annotations

import imaplib
from abc import ABC, abstractmethod
from typing import Tuple

from spend.mail.credentials import CredentialsProvider


class ImapLoginError(RuntimeError):
    pass


class ImapAuthenticator(ABC):
    @abstractmethod
    def connect(self, timeout: int) -> Tuple[imaplib.IMAP4_SSL, str]:
        """A logged-in connection and the account it belongs to."""


class AppPasswordAuthenticator(ImapAuthenticator):
    def __init__(self, credentials: CredentialsProvider):
        self._credentials = credentials

    def connect(self, timeout: int) -> Tuple[imaplib.IMAP4_SSL, str]:
        creds = self._credentials.get()
        if creds is None:
            raise ImapLoginError("No Gmail login saved for this account; log in again.")
        conn = imaplib.IMAP4_SSL(creds.host, creds.port, timeout=timeout)
        try:
            conn.login(creds.address, creds.password)
        except imaplib.IMAP4.error as exc:
            conn.shutdown()
            raise ImapLoginError("Gmail refused the saved app password; log in again.") from exc
        return conn, creds.address
