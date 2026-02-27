"""QuantClaw — Audit Logger
Hash-chained immutable audit trail for all agent operations.
"""

import hashlib
import json
import os
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional


class AuditLog:
    """Hash-chained audit logger — tamper-evident log of all agent operations."""

    def __init__(self, config: Dict[str, Any]) -> None:
        db_path = config.get("memory", {}).get("db_path", "data/quantclaw.db")
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.db_path = db_path
        self._lock = threading.Lock()
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    event_type TEXT NOT NULL,
                    agent TEXT,
                    detail TEXT,
                    prev_hash TEXT,
                    hash TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS security_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    gate TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    reason TEXT,
                    content_preview TEXT
                );
            """)

    def log(self, event_type: str, agent: str = "", detail: str = "") -> None:
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                prev = conn.execute("SELECT hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
                prev_hash = prev[0] if prev else "genesis"

                payload = json.dumps({"event_type": event_type, "agent": agent, "detail": detail[:500], "prev": prev_hash}, sort_keys=True)
                new_hash = hashlib.sha256(payload.encode()).hexdigest()

                conn.execute(
                    "INSERT INTO audit (timestamp, event_type, agent, detail, prev_hash, hash) VALUES (?, ?, ?, ?, ?, ?)",
                    (time.time(), event_type, agent, detail[:500], prev_hash, new_hash),
                )

    def log_security(self, gate: str, decision: str, reason: str, content_preview: str = "") -> None:
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    "INSERT INTO security_events (timestamp, gate, decision, reason, content_preview) VALUES (?, ?, ?, ?, ?)",
                    (time.time(), gate, decision, reason, content_preview[:200]),
                )

    def recent(self, limit: int = 20) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT timestamp, event_type, agent, detail FROM audit ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [{"timestamp": r[0], "event_type": r[1], "agent": r[2], "detail": r[3]} for r in rows]

    def security_events(self, limit: int = 20) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT timestamp, gate, decision, reason FROM security_events ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [{"timestamp": r[0], "gate": r[1], "decision": r[2], "reason": r[3]} for r in rows]

    def stats(self) -> Dict[str, Any]:
        with sqlite3.connect(self.db_path) as conn:
            total = conn.execute("SELECT COUNT(*) FROM audit").fetchone()[0]
            by_type = dict(conn.execute("SELECT event_type, COUNT(*) FROM audit GROUP BY event_type").fetchall())
            security_total = conn.execute("SELECT COUNT(*) FROM security_events").fetchone()[0]
            blocked = conn.execute("SELECT COUNT(*) FROM security_events WHERE decision LIKE 'BLOCKED%'").fetchone()[0]
        return {"total_events": total, "by_type": by_type, "security_events": security_total, "blocked_count": blocked}
