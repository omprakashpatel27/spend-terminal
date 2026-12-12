import json
import os
import tempfile
import unittest

from cryptography.fernet import Fernet

from spend.auth.crypto import FernetCipher
from spend.auth.models import User
from spend.auth.sqlite_repositories import (
    SqliteSessionRepository, SqliteUserRepository, open_app_database,
)
from spend.auth.service import AuthService
from spend.config import CRAWL_STATE_FILE, TRANSACTIONS_FILE, Settings
from spend.container import AppContainer, WorkspaceRegistry, adopt_previous_data, build_workspace
from spend.domain.merchants import default_catalog
from spend.web.app import SESSION_COOKIE, create_app
from tests.test_auth import GOOD_PASSWORD, FakeVerifier
from tests.test_crawler import FakeMailSource, flipkart


class WebAppTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.settings = Settings(data_dir=self.dir.name, idle_check_every=3600)
        self.verifier = FakeVerifier({"me@example.com": GOOD_PASSWORD,
                                      "friend@example.com": "friendpassword12"})
        self.db = open_app_database(self.settings.app_db)
        self.users = SqliteUserRepository(self.db)
        auth = AuthService(self.verifier, self.users, SqliteSessionRepository(self.db),
                           FernetCipher(Fernet.generate_key()))
        self.mailboxes = {}

        def factory(user: User):
            source = self.mailboxes.setdefault(user.email, FakeMailSource({}))
            return build_workspace(self.settings, user.id, source)

        self.registry = WorkspaceRegistry(factory)
        self.container = AppContainer(self.settings, default_catalog(), self.registry, auth, self.users)
        self.client = create_app(self.container).test_client()

    def tearDown(self):
        self.registry.stop_all()
        self.db.close()
        self.dir.cleanup()

    def _login(self, client=None, email="me@example.com", password=GOOD_PASSWORD):
        return (client or self.client).post("/auth/login", json={"email": email, "app_password": password})

    def test_page_loads_but_data_needs_login(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        for path in ("/api/me", "/api/data", "/api/status"):
            self.assertEqual(self.client.get(path).status_code, 401, path)
        self.assertEqual(self.client.post("/api/refresh").status_code, 401)

    def test_login_sets_a_safe_session_cookie(self):
        resp = self._login()
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json(), {"email": "me@example.com"})
        cookie = next(h for h in resp.headers.getlist("Set-Cookie") if h.startswith(SESSION_COOKIE))
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertEqual(self.client.get("/api/me").get_json()["email"], "me@example.com")
        self.assertEqual(self.client.get("/api/status").status_code, 200)

    def test_wrong_password_returns_a_readable_error(self):
        resp = self._login(password="wrong")
        self.assertEqual(resp.status_code, 401)
        self.assertIn("app password", resp.get_json()["error"])
        self.assertEqual(self.client.get("/api/me").status_code, 401)

    def test_login_must_be_json(self):
        resp = self.client.post("/auth/login", data={"email": "me@example.com", "app_password": GOOD_PASSWORD})
        self.assertEqual(resp.status_code, 415)

    def test_logout_ends_the_session(self):
        self._login()
        self.assertEqual(self.client.post("/auth/logout").status_code, 200)
        self.assertEqual(self.client.get("/api/me").status_code, 401)

    def test_cross_site_posts_are_refused(self):
        evil = {"Origin": "https://evil.example"}
        self.assertEqual(self.client.post("/auth/login", headers=evil,
                                          json={"email": "me@example.com", "app_password": GOOD_PASSWORD}).status_code, 403)
        self._login()
        self.assertEqual(self.client.post("/api/refresh", headers=evil).status_code, 403)
        self.assertEqual(self.client.post("/api/refresh", headers={"Origin": "http://localhost"}).status_code, 200)

    def test_each_user_sees_only_their_own_data(self):
        self.mailboxes["me@example.com"] = FakeMailSource({1: flipkart("OD40120000001", 179, 20)})
        self._login()
        me = self.users.by_email("me@example.com")
        crawler = self.registry.for_user(me).sync._crawler
        crawler.check_new_mail()
        while crawler.backfill_step():
            pass

        friend = create_app(self.container).test_client()
        self.assertEqual(self._login(friend, "friend@example.com", "friendpassword12").status_code, 200)

        mine = self.client.get("/api/data?days=36500").get_json()
        self.assertEqual(mine["categories"]["Flipkart"]["orders"], 1)
        theirs = friend.get("/api/data?days=36500")
        if theirs.status_code == 200:
            self.assertEqual(theirs.get_json()["categories"]["Flipkart"]["orders"], 0)
        self.assertIn(theirs.status_code, (200, 202))

        profile = self.client.get("/api/profile?days=36500").get_json()
        self.assertEqual(profile["user"]["email"], "me@example.com")
        self.assertEqual(profile["analytics"]["kpis"]["orders"], 1)
        self.assertEqual(profile["analytics"]["top_merchants"][0]["name"], "Flipkart")
        self.assertEqual(friend.get("/api/profile").get_json()["analytics"]["kpis"]["orders"], 0)

    def test_security_headers_and_rebinding_guard(self):
        resp = self.client.get("/")
        self.assertIn("script-src 'self'", resp.headers["Content-Security-Policy"])
        self.assertNotIn("<script>", resp.get_data(as_text=True))   # no inline scripts for CSP
        self.assertEqual(self.client.get("/", headers={"Host": "evil.example:5075"}).status_code, 400)
        self.assertEqual(self.client.get("/", headers={"Host": "127.0.0.1:5075"}).status_code, 200)
        self.assertEqual(self.client.post("/api/refresh", headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)

    def test_profile_page_and_api(self):
        self.assertEqual(self.client.get("/profile").status_code, 200)
        self.assertEqual(self.client.get("/api/profile").status_code, 401)
        self._login()
        body = self.client.get("/api/profile?days=abc").get_json()
        self.assertEqual(body["analytics"]["kpis"]["orders"], 0)
        self.assertEqual(len(body["analytics"]["by_hour"]), 24)


class AdoptPreviousDataTest(unittest.TestCase):
    def test_previous_single_user_data_moves_to_the_matching_account(self):
        with tempfile.TemporaryDirectory() as d:
            settings = Settings(data_dir=d)
            with open(os.path.join(d, CRAWL_STATE_FILE), "w") as fh:
                json.dump({"account": "Me@Example.com"}, fh)
            with open(os.path.join(d, TRANSACTIONS_FILE), "w") as fh:
                fh.write("id\n")
            other = User(id="u2", email="friend@example.com", app_password_enc="x")
            mine = User(id="u1", email="me@example.com", app_password_enc="x")
            adopt_previous_data(settings, other)
            self.assertFalse(os.path.exists(settings.workspace_dir("u2")))
            adopt_previous_data(settings, mine)
            self.assertTrue(os.path.exists(os.path.join(settings.workspace_dir("u1"), TRANSACTIONS_FILE)))


if __name__ == "__main__":
    unittest.main()
