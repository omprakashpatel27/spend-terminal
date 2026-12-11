"""A thread-safe one-line status message shared by the crawler and the web app."""

from __future__ import annotations

import threading


class StatusBoard:
    def __init__(self, message: str = ""):
        self._lock = threading.Lock()
        self._message = message

    def post(self, message: str) -> None:
        with self._lock:
            self._message = message

    @property
    def message(self) -> str:
        with self._lock:
            return self._message
