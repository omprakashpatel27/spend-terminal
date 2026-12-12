"""Flask app factory: HTTP only. Auth decisions are delegated to AuthService,
data to the user's Workspace, chart shaping to DashboardViewBuilder."""

from __future__ import annotations

import os
from datetime import datetime, time
from functools import wraps
from typing import Optional

from flask import Flask, g, jsonify, render_template, request
from werkzeug.wrappers import Response

from spend.analytics.dashboard import DashboardViewBuilder
from spend.analytics.profile import ProfileAnalyticsBuilder
from spend.auth.service import LoginError
from spend.container import AppContainer

SESSION_COOKIE = "spend_session"
MIN_DAYS, MAX_DAYS, DEFAULT_DAYS = 7, 36500, 365

# Scripts only from this server (no inline JS); inline style attributes are used by the charts.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; "
       "form-action 'self'; frame-ancestors 'none'")

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def create_app(container: AppContainer) -> Flask:
    app = Flask(__name__, template_folder=os.path.join(ROOT, "templates"),
                static_folder=os.path.join(ROOT, "static"))
    settings = container.settings
    auth = container.auth
    views = DashboardViewBuilder(container.catalog)
    profiles = ProfileAnalyticsBuilder(container.catalog)

    # ---------------------------------------------------------- request guards
    @app.before_request
    def known_host() -> Optional[Response]:
        """Blocks DNS-rebinding: a hostile site pointing its own domain at 127.0.0.1."""
        if settings.allowed_hosts and (request.host or "").rsplit(":", 1)[0].strip("[]").lower() \
                not in settings.allowed_hosts:
            return jsonify({"error": "Unknown host."}), 400
        return None

    @app.before_request
    def same_origin_posts() -> Optional[Response]:
        """CSRF defence for state-changing requests, on top of SameSite cookies."""
        if request.method == "POST":
            if request.headers.get("Sec-Fetch-Site") == "cross-site":
                return jsonify({"error": "Cross-site request refused."}), 403
            origin = request.headers.get("Origin")
            if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
                return jsonify({"error": "Cross-site request refused."}), 403
        return None

    @app.before_request
    def load_user() -> None:
        g.user = auth.authenticate(request.cookies.get(SESSION_COOKIE))

    @app.after_request
    def security_headers(response: Response) -> Response:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Content-Security-Policy", CSP)
        if request.path.startswith(("/api/", "/auth/")):
            response.headers["Cache-Control"] = "no-store"
        return response

    def login_required(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if g.user is None:
                return jsonify({"error": "Log in to see your spending."}), 401
            return view(*args, **kwargs)
        return wrapper

    def workspace():
        return container.workspaces.start(g.user)

    # ---------------------------------------------------------- page
    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/profile")
    def profile_page():
        return render_template("profile.html")   # its script sends logged-out visitors to "/"

    # ---------------------------------------------------------- auth
    @app.post("/auth/login")
    def login():
        if not request.is_json:   # a cross-site HTML form cannot send JSON
            return jsonify({"error": "Expected a JSON body."}), 415
        body = request.get_json(silent=True) or {}
        try:
            result = auth.login(str(body.get("email", "")), str(body.get("app_password", "")),
                                client=request.remote_addr or "")
        except LoginError as exc:
            return jsonify({"error": str(exc)}), 401
        container.workspaces.start(result.user)
        response = jsonify({"email": result.user.email})
        response.set_cookie(SESSION_COOKIE, result.session_token,
                            max_age=int(auth.session_ttl.total_seconds()),
                            httponly=True, samesite="Lax", secure=settings.secure_cookies)
        return response

    @app.post("/auth/logout")
    def logout():
        auth.logout(request.cookies.get(SESSION_COOKIE))
        response = jsonify({"ok": True})
        response.delete_cookie(SESSION_COOKIE)
        return response

    # ---------------------------------------------------------- API
    @app.get("/api/me")
    @login_required
    def api_me():
        return jsonify({"email": g.user.email})

    @app.get("/api/status")
    @login_required
    def api_status():
        return jsonify(workspace().sync.snapshot())

    @app.post("/api/refresh")
    @login_required
    def api_refresh():
        ticket = workspace().sync.refresh(full=request.args.get("full") == "1")
        return jsonify({"started": True, "status": "checking", "seq": ticket})

    def requested_days() -> int:
        try:
            days = int(request.args.get("days", DEFAULT_DAYS))
        except ValueError:
            days = DEFAULT_DAYS
        return max(MIN_DAYS, min(days, MAX_DAYS))

    @app.get("/api/profile")
    @login_required
    def api_profile():
        space = workspace()
        sync = space.sync.snapshot()["sync"]
        user = g.user
        return jsonify({
            "user": {
                "email": user.email,
                "member_since": user.created_at.strftime("%Y-%m-%d") if user.created_at else None,
                "last_login": user.last_login_at.strftime("%Y-%m-%d %H:%M") if user.last_login_at else None,
            },
            "mailbox": {"emails_read": sync.get("emails_read", 0), "done": bool(sync.get("done")),
                        "percent": sync.get("percent", 0)},
            "analytics": profiles.build(space.repository.all(), requested_days()),
        })

    @app.get("/api/data")
    @login_required
    def api_data():
        days = requested_days()

        space = workspace()
        snapshot = space.sync.snapshot()
        transactions = space.repository.all()
        if not transactions and not snapshot["sync"].get("done"):
            return jsonify({"status": "scanning", "progress": snapshot["progress"]}), 202

        history_start = datetime.combine(settings.since, time.min) if settings.since else None
        view = views.build(transactions, days, history_start)
        view["meta"]["account"] = g.user.email
        view["meta"]["generated"] = snapshot["generated"] or view["meta"]["generated"]
        view["status"] = "ready"
        view["sync"] = snapshot["sync"]
        return jsonify(view)

    return app
