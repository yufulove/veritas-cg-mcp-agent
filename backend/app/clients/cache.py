"""Thread-safe SQLite TTL cache to respect CoinGecko & Solana RPC rate limits."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


class SqliteEvidenceCache:
    def __init__(self, db_path: Path, default_ttl: int = 240) -> None:
        self.db_path = db_path
        self.default_ttl = default_ttl
        self._lock = threading.Lock()
        self._init_schema()

    def _init_schema(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS http_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    expires_at REAL NOT NULL
                )
                """
            )
            conn.commit()

    def get(self, key: str) -> Any | None:
        now = time.time()
        with self._lock, sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT payload_json, expires_at FROM http_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if row is None:
                return None
            payload_json, expires_at = row
            if float(expires_at) < now:
                conn.execute("DELETE FROM http_cache WHERE cache_key = ?", (key,))
                conn.commit()
                return None
            return json.loads(payload_json)

    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        ttl_sec = self.default_ttl if ttl is None else ttl
        expires_at = time.time() + max(1, ttl_sec)
        serialized = json.dumps(value)
        with self._lock, sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO http_cache (cache_key, payload_json, expires_at)
                VALUES (?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    expires_at = excluded.expires_at
                """,
                (key, serialized, expires_at),
            )
            conn.commit()
