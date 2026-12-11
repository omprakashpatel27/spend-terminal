"""Spend Terminal — trading-style spending dashboard built from Gmail receipts.

Start-up only: build the object graph (spend/container.py), resume each
logged-in user's background mail sync, and serve the Flask app (spend/web/app.py).
"""

import os
import sys
import threading
import webbrowser

from werkzeug.serving import make_server

from spend.config import Settings
from spend.container import build_app
from spend.web.app import create_app

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def main() -> None:
    settings = Settings.from_env(BASE_DIR)
    container = build_app(settings)
    for user in container.users_to_sync():   # keep syncing users who logged in before
        container.workspaces.start(user)
    app = create_app(container)

    url = f"http://127.0.0.1:{settings.port}/"
    print(f"Spend Terminal running at {url}  (Ctrl+C to stop)")
    print("Log in with a Gmail address + app password. Data lives in", settings.data_dir)
    if "--no-browser" not in sys.argv:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    server = make_server("127.0.0.1", settings.port, app, threaded=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        container.workspaces.stop_all()
        server.shutdown()


if __name__ == "__main__":
    main()
