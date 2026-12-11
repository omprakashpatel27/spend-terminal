import os
import stat
import tempfile
import unittest
from datetime import datetime, timedelta

from cryptography.fernet import Fernet

from spend.auth.crypto import CipherError, FernetCipher
from spend.auth.sqlite_repositories import (
    SqliteSessionRepository, SqliteUserRepository, open_app_database,
)
from spend.auth.service import AuthService, LoginError, LoginThrottle, hash_token
from spend.auth.user_credentials import StoredUserCredentials
from spend.mail.credentials import (
    CredentialVerifier, ImapCredentials, InvalidCredentialsError, MailServerUnavailableError,
)

GOOD_PASSWORD = "abcdefghijklmnop"


class FakeVerifier(CredentialVerifier):
    """Plays Gmail: accepts one address/password pair."""

    def __init__(self, accounts=None):
        self.accounts = accounts or {"me@example.com": GOOD_PASSWORD}
        self.offline = False
        self.checked = []

    def verify(self, credentials: ImapCredentials) -> None:
        self.checked.append(credentials)
        if self.offline:
            raise MailServerUnavailableError("offline")
        if self.accounts.get(credentials.address) != credentials.password:
            raise InvalidCredentialsError("refused")


class Clock:
    def __init__(self):
        self.now = datetime(2026, 1, 1, 12, 0)

    def __call__(self):
        return self.now


class AuthServiceTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.clock = Clock()
        self.verifier = FakeVerifier()
        self.db_path = os.path.join(self.dir.name, "app.db")
        self.db = open_app_database(self.db_path)
        self.users = SqliteUserRepository(self.db)
        self.sessions = SqliteSessionRepository(self.db)
        self.cipher = FernetCipher(Fernet.generate_key())
        self.auth = self._service()

    def tearDown(self):
        self.db.close()
        self.dir.cleanup()

    def _db_bytes(self) -> bytes:
        self.db.query("PRAGMA wal_checkpoint(FULL)")
        with open(self.db_path, "rb") as fh:
            return fh.read()

    def _service(self, **kwargs):
        return AuthService(self.verifier, self.users, self.sessions, self.cipher,
                           throttle=LoginThrottle(clock=self.clock), clock=self.clock, **kwargs)

    def test_login_checks_gmail_and_stores_password_encrypted(self):
        result = self.auth.login(" Me@Example.com ", "abcd efgh ijkl mnop")   # Google's spacing
        self.assertEqual(self.verifier.checked[-1].password, GOOD_PASSWORD)
        user = self.users.by_email("me@example.com")
        self.assertEqual(user.email, "me@example.com")
        self.assertNotIn(GOOD_PASSWORD, user.app_password_enc)
        self.assertEqual(self.cipher.decrypt(user.app_password_enc), GOOD_PASSWORD)
        self.assertEqual(self.auth.authenticate(result.session_token).id, user.id)
        self.assertNotIn(GOOD_PASSWORD.encode(), self._db_bytes())

    def test_wrong_password_is_refused_and_creates_nothing(self):
        with self.assertRaises(LoginError):
            self.auth.login("me@example.com", "wrong-password")
        self.assertEqual(self.users.all(), [])

    def test_blank_or_malformed_input(self):
        for email, password in (("", GOOD_PASSWORD), ("not-an-email", GOOD_PASSWORD),
                                ("me@example.com", "")):
            with self.assertRaises(LoginError):
                self.auth.login(email, password)
        self.assertEqual(self.verifier.checked, [])   # Gmail not even asked

    def test_gmail_unreachable(self):
        self.verifier.offline = True
        with self.assertRaisesRegex(LoginError, "reach Gmail"):
            self.auth.login("me@example.com", GOOD_PASSWORD)

    def test_repeated_failures_are_throttled_then_released(self):
        for _ in range(5):
            with self.assertRaises(LoginError):
                self.auth.login("me@example.com", "wrong", client="1.2.3.4")
        with self.assertRaisesRegex(LoginError, "Too many"):
            self.auth.login("me@example.com", GOOD_PASSWORD, client="1.2.3.4")
        self.clock.now += timedelta(minutes=16)
        self.assertIsNotNone(self.auth.login("me@example.com", GOOD_PASSWORD, client="1.2.3.4"))

    def test_allowlist(self):
        with self.assertRaises(LoginError):
            self._service(allowed_emails=frozenset({"friend@example.com"})).login(
                "me@example.com", GOOD_PASSWORD)
        self.assertIsNotNone(self._service(allowed_emails=frozenset({"ME@example.com"})).login(
            "me@example.com", GOOD_PASSWORD))

    def test_relogin_updates_password_and_keeps_one_user(self):
        self.auth.login("me@example.com", GOOD_PASSWORD)
        self.verifier.accounts["me@example.com"] = "newpasswordxxxxx"
        self.auth.login("me@example.com", "newpasswordxxxxx")
        users = self.users.all()
        self.assertEqual(len(users), 1)
        self.assertEqual(self.cipher.decrypt(users[0].app_password_enc), "newpasswordxxxxx")

    def test_session_token_is_stored_only_as_a_hash_and_files_are_private(self):
        token = self.auth.login("me@example.com", GOOD_PASSWORD).session_token
        content = self._db_bytes()
        self.assertNotIn(token.encode(), content)
        self.assertIn(hash_token(token).encode(), content)
        self.assertEqual(stat.S_IMODE(os.stat(self.db_path).st_mode), 0o600)

    def test_sessions_expire_when_idle_and_absolutely(self):
        token = self.auth.login("me@example.com", GOOD_PASSWORD).session_token
        self.clock.now += timedelta(days=6)
        self.assertIsNotNone(self.auth.authenticate(token))
        self.clock.now += timedelta(days=8)                         # idle > 7 days
        self.assertIsNone(self.auth.authenticate(token))

        token = self.auth.login("me@example.com", GOOD_PASSWORD).session_token
        last = None
        for _ in range(7):                                          # used every 5 days
            self.clock.now += timedelta(days=5)
            last = self.auth.authenticate(token)
        self.assertIsNone(last)                                     # past the 30-day limit

    def test_logout_and_bad_tokens(self):
        token = self.auth.login("me@example.com", GOOD_PASSWORD).session_token
        self.auth.logout(token)
        self.assertIsNone(self.auth.authenticate(token))
        self.assertIsNone(self.auth.authenticate("made-up"))
        self.assertIsNone(self.auth.authenticate(None))

    def test_stored_credentials_feed_the_mail_reader(self):
        user = self.auth.login("me@example.com", GOOD_PASSWORD).user
        creds = StoredUserCredentials(user.id, self.users, self.cipher).get()
        self.assertEqual((creds.address, creds.password, creds.host),
                         ("me@example.com", GOOD_PASSWORD, "imap.gmail.com"))
        self.assertNotIn(GOOD_PASSWORD, repr(creds))
        self.assertIsNone(StoredUserCredentials("nobody", self.users, self.cipher).get())


class CipherTest(unittest.TestCase):
    def test_key_file_is_created_owner_only_and_reused(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "secret.key")
            secret = FernetCipher.from_key_file(path).encrypt("hello")
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            self.assertEqual(FernetCipher.from_key_file(path).decrypt(secret), "hello")
            with self.assertRaises(CipherError):
                FernetCipher(Fernet.generate_key()).decrypt(secret)


if __name__ == "__main__":
    unittest.main()
