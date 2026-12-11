"""Gmail IMAP credentials (address + app password) and how to check them."""

from __future__ import annotations

import imaplib
import socket
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

GMAIL_IMAP_HOST = "imap.gmail.com"
GMAIL_IMAP_PORT = 993


@dataclass(frozen=True)
class ImapCredentials:
    address: str
    password: str
    host: str = GMAIL_IMAP_HOST
    port: int = GMAIL_IMAP_PORT

    def __repr__(self) -> str:   # never print the password
        return f"ImapCredentials(address={self.address!r}, host={self.host!r}, port={self.port})"


class CredentialsProvider(ABC):
    @abstractmethod
    def get(self) -> Optional[ImapCredentials]:
        ...


class InvalidCredentialsError(ValueError):
    """The mail server refused the address / app password."""


class MailServerUnavailableError(RuntimeError):
    """The mail server could not be reached; the credentials were not checked."""


class CredentialVerifier(ABC):
    @abstractmethod
    def verify(self, credentials: ImapCredentials) -> None:
        """Return if the credentials work; raise InvalidCredentialsError or
        MailServerUnavailableError otherwise."""


class ImapCredentialVerifier(CredentialVerifier):
    """Checks credentials by actually logging in to the IMAP server."""

    def __init__(self, timeout: int = 20):
        self._timeout = timeout

    def verify(self, credentials: ImapCredentials) -> None:
        try:
            conn = imaplib.IMAP4_SSL(credentials.host, credentials.port, timeout=self._timeout)
        except (OSError, socket.timeout) as exc:
            raise MailServerUnavailableError(f"Could not reach {credentials.host}") from exc
        try:
            conn.login(credentials.address, credentials.password)
        except imaplib.IMAP4.error as exc:
            raise InvalidCredentialsError("Gmail did not accept that address and app password") from exc
        finally:
            try:
                conn.logout()
            except Exception:
                pass
