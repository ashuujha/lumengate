"""Keeps the finished answers, so that a route runs once however many people buy it.

This is a cache of content. Losing it loses no money: who has paid is on the chain,
and the route simply runs again.
"""
from __future__ import annotations

import os
import sqlite3
import threading


class Shelf:
    def __init__(self, path: str = ":memory:") -> None:
        if path != ":memory:":
            os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=10)
        self._db.execute("CREATE TABLE IF NOT EXISTS answers "
                         "(resource TEXT PRIMARY KEY, media_type TEXT, body BLOB NOT NULL)")

    def get(self, resource: str) -> tuple[str | None, bytes] | None:
        with self._lock:
            return self._db.execute(
                "SELECT media_type, body FROM answers WHERE resource=?", (resource,)).fetchone()

    def put(self, resource: str, media_type: str | None, body: bytes) -> None:
        with self._lock:
            self._db.execute("INSERT OR IGNORE INTO answers VALUES (?,?,?)", (resource, media_type, body))

    def names(self) -> list[str]:
        with self._lock:
            return [r[0] for r in self._db.execute("SELECT resource FROM answers ORDER BY rowid DESC LIMIT 50")]
