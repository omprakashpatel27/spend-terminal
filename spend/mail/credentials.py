"""Gmail IMAP credentials (address + app password) and how to check them."""

from __future__ import annotations

import imaplib
import socket
import ssl
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

GMAIL_IMAP_HOST = "imap.gmail.com"
GMAIL_IMAP_PORT = 993


def open_imap(host: str, port: int, timeout: int) -> imaplib.IMAP4_SSL:
    """TLS connection that checks the server certificate and hostname.

    Python's imaplib skips certificate checks unless given a context, which
    would let anyone on the network pose as Gmail and capture the app password.
    """
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return imaplib.IMAP4_SSL(host, port, ssl_context=context, timeout=timeout)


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
            conn = open_imap(credentials.host, credentials.port, self._timeout)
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
