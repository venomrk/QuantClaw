"""QuantClaw — Semantic Memory System
Short-term conversation + long-term TF-IDF retrieval + learning journal.
"""

import json
import math
import os
import re
import sqlite3
import threading
import time
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple


class Memory:
    """Persistent semantic memory with TF-IDF retrieval."""

    def __init__(self, config: Dict[str, Any]) -> None:
        mc = config.get("memory", {})
        db_path = mc.get("db_path", "data/quantclaw.db")
        os.makedirs(os.path.dirname(db_path), exist_ok=True)

        self.db_path = db_path
        self.short_term_limit: int = mc.get("short_term_limit", 10)
        self.retrieval_count: int = mc.get("long_term_retrieval_count", 5)
        self.min_score: float = mc.get("tfidf_min_score", 0.1)
        self._lock = threading.Lock()
        self._conversation: List[Dict[str, str]] = []
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS long_term (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    content TEXT NOT NULL,
                    tags TEXT DEFAULT '[]',
                    source TEXT DEFAULT 'conversation',
                    tokens TEXT DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS learnings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    question TEXT,
                    outcome TEXT,
                    lesson TEXT,
                    score REAL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    session_id TEXT,
                    role TEXT,
                    content TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_lt_tokens ON long_term(tokens);
                CREATE INDEX IF NOT EXISTS idx_conv_session ON conversations(session_id);
            """)

    # ────────────────────────────────────────────
    #  Short-term (conversation) memory
    # ────────────────────────────────────────────

    def add_message(self, role: str, content: str, session_id: str = "default") -> None:
        self._conversation.append({"role": role, "content": content})
        if len(self._conversation) > self.short_term_limit:
            self._conversation = self._conversation[-self.short_term_limit:]

        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    "INSERT INTO conversations (timestamp, session_id, role, content) VALUES (?, ?, ?, ?)",
                    (time.time(), session_id, role, content),
                )

    def get_conversation(self) -> List[Dict[str, str]]:
        return list(self._conversation)

    def clear_conversation(self) -> None:
        self._conversation.clear()

    # ────────────────────────────────────────────
    #  Long-term memory with TF-IDF retrieval
    # ────────────────────────────────────────────

    def store(self, content: str, tags: Optional[List[str]] = None, source: str = "conversation") -> None:
        tokens = self._tokenize(content)
        token_str = " ".join(tokens)
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    "INSERT INTO long_term (timestamp, content, tags, source, tokens) VALUES (?, ?, ?, ?, ?)",
                    (time.time(), content, json.dumps(tags or []), source, token_str),
                )

    def recall(self, query: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """Retrieve most relevant memories using TF-IDF scoring."""
        limit = limit or self.retrieval_count
        query_tokens = self._tokenize(query)
        if not query_tokens:
            return self._recent(limit)

        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute("SELECT id, content, tags, source, tokens, timestamp FROM long_term").fetchall()

        if not rows:
            return []

        # Build document frequency
        total_docs = len(rows)
        doc_freq: Counter = Counter()
        doc_token_lists = []
        for row in rows:
            tokens = row[4].split()
            unique = set(tokens)
            for t in unique:
                doc_freq[t] += 1
            doc_token_lists.append(tokens)

        # Score each document
        scored = []
        query_tf = Counter(query_tokens)
        for i, row in enumerate(rows):
            doc_tokens = doc_token_lists[i]
            doc_tf = Counter(doc_tokens)
            score = 0.0
            for token in query_tokens:
                if token in doc_tf:
                    tf = doc_tf[token] / max(len(doc_tokens), 1)
                    idf = math.log((total_docs + 1) / (doc_freq.get(token, 0) + 1)) + 1
                    score += tf * idf

            if score >= self.min_score:
                scored.append((score, row))

        scored.sort(key=lambda x: x[0], reverse=True)

        results = []
        for score, row in scored[:limit]:
            results.append({
                "id": row[0],
                "content": row[1],
                "tags": json.loads(row[2]),
                "source": row[3],
                "relevance": round(score, 3),
                "timestamp": row[5],
            })
        return results

    def _recent(self, limit: int) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT id, content, tags, source, timestamp FROM long_term ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {"id": r[0], "content": r[1], "tags": json.loads(r[2]), "source": r[3], "relevance": 0, "timestamp": r[4]}
            for r in rows
        ]

    # ────────────────────────────────────────────
    #  Learning journal
    # ────────────────────────────────────────────

    def record_learning(self, question: str, outcome: str, lesson: str, score: float = 0.0) -> None:
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    "INSERT INTO learnings (timestamp, question, outcome, lesson, score) VALUES (?, ?, ?, ?, ?)",
                    (time.time(), question, outcome, lesson, score),
                )
        # Also store in long-term for retrieval
        self.store(f"LEARNING: {lesson} (from: {question[:100]})", tags=["learning"], source="self-improvement")

    def get_learnings(self, limit: int = 10) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT question, outcome, lesson, score, timestamp FROM learnings ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [{"question": r[0], "outcome": r[1], "lesson": r[2], "score": r[3], "timestamp": r[4]} for r in rows]

    # ────────────────────────────────────────────
    #  Stats
    # ────────────────────────────────────────────

    def stats(self) -> Dict[str, int]:
        with sqlite3.connect(self.db_path) as conn:
            long_term = conn.execute("SELECT COUNT(*) FROM long_term").fetchone()[0]
            learnings = conn.execute("SELECT COUNT(*) FROM learnings").fetchone()[0]
            conversations = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
        return {"long_term_memories": long_term, "learnings": learnings, "conversation_messages": conversations}

    # ────────────────────────────────────────────
    #  Tokenization
    # ────────────────────────────────────────────

    @staticmethod
    def _tokenize(text: str) -> List[str]:
        """Simple whitespace + lowercase tokenizer with stopword removal."""
        STOPWORDS = {
            "the", "a", "an", "is", "are", "was", "were", "be", "been", "being",
            "have", "has", "had", "do", "does", "did", "will", "would", "could",
            "should", "may", "might", "shall", "can", "to", "of", "in", "for",
            "on", "with", "at", "by", "from", "as", "into", "through", "during",
            "before", "after", "above", "below", "between", "and", "but", "or",
            "not", "no", "nor", "so", "if", "then", "than", "that", "this",
            "it", "its", "i", "me", "my", "we", "our", "you", "your", "he",
            "she", "they", "them", "their", "what", "which", "who", "when",
            "where", "how", "all", "each", "every", "both", "few", "more",
        }
        words = re.findall(r"[a-z0-9]+", text.lower())
        return [w for w in words if w not in STOPWORDS and len(w) > 2]
