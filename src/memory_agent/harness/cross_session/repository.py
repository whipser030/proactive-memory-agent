"""Strict append-only SQLite/sqlite-vec repository for cross-session LTM."""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Sequence

import sqlite_vec

from .models import LTMMatch, LTMRecord

SCHEMA_VERSION = 1


def embedding_text(content: str, scope: str) -> str:
    """Canonical embedding input: no task IDs, metadata, or trajectory text."""
    return f"{content.strip()}\n{scope.strip()}".strip()


class SQLiteLTMRepository:
    """One exact-KNN database per run/condition/split/trial lane."""

    def __init__(self, path: Path, *, embedding_model: str, dimension: int) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.embedding_model = embedding_model
        self.dimension = dimension
        self._db = sqlite3.connect(self.path)
        self._db.row_factory = sqlite3.Row
        self._db.enable_load_extension(True)
        sqlite_vec.load(self._db)
        self._db.enable_load_extension(False)
        self._initialize()

    def _initialize(self) -> None:
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS schema_meta ("
            "schema_version INTEGER NOT NULL, embedding_model TEXT NOT NULL, "
            "embedding_dimension INTEGER NOT NULL)"
        )
        row = self._db.execute("SELECT * FROM schema_meta LIMIT 1").fetchone()
        if row is None:
            self._db.execute(
                "INSERT INTO schema_meta VALUES (?, ?, ?)",
                (SCHEMA_VERSION, self.embedding_model, self.dimension),
            )
        else:
            if row["schema_version"] != SCHEMA_VERSION:
                raise ValueError("LTM schema version mismatch; migration is unsupported")
            if row["embedding_model"] != self.embedding_model:
                raise ValueError("LTM embedding model mismatch")
            if row["embedding_dimension"] != self.dimension:
                raise ValueError("LTM embedding dimension mismatch")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS memories ("
            "row_id INTEGER PRIMARY KEY AUTOINCREMENT, memory_id TEXT NOT NULL UNIQUE, "
            "scope_id TEXT NOT NULL, source_task_id TEXT NOT NULL, "
            "source_session_id TEXT NOT NULL, source_event_id TEXT NOT NULL, "
            "source_step_id INTEGER NOT NULL, memory_type TEXT NOT NULL, "
            "origin TEXT NOT NULL, content TEXT NOT NULL, scope TEXT NOT NULL, "
            "metadata_json TEXT NOT NULL, embedding_model TEXT NOT NULL, "
            "embedding_dimension INTEGER NOT NULL, embedding_text TEXT NOT NULL, "
            "created_at TEXT NOT NULL)"
        )
        self._db.execute(
            f"CREATE VIRTUAL TABLE IF NOT EXISTS memory_vectors USING vec0("
            f"embedding float[{self.dimension}])"
        )
        self._db.commit()

    def append(self, record: LTMRecord, vector: Sequence[float]) -> LTMRecord:
        if len(vector) != self.dimension:
            raise ValueError(f"embedding dimension {len(vector)} != {self.dimension}")
        value = replace(
            record,
            memory_id=record.memory_id or str(uuid.uuid4()),
            embedding_text=embedding_text(record.content, record.scope),
            created_at=record.created_at or datetime.now(UTC).isoformat(),
        )
        with self._db:
            cursor = self._db.execute(
                "INSERT INTO memories (memory_id, scope_id, source_task_id, "
                "source_session_id, source_event_id, source_step_id, memory_type, "
                "origin, content, scope, metadata_json, embedding_model, "
                "embedding_dimension, embedding_text, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    value.memory_id, value.scope_id, value.source_task_id,
                    value.source_session_id, value.source_event_id,
                    value.source_step_id, value.memory_type, value.origin,
                    value.content, value.scope,
                    json.dumps(value.metadata, ensure_ascii=False, sort_keys=True),
                    self.embedding_model, self.dimension, value.embedding_text,
                    value.created_at,
                ),
            )
            self._insert_vector(cursor.lastrowid, vector)
        return value

    def _insert_vector(self, row_id: int, vector: Sequence[float]) -> None:
        self._db.execute(
            "INSERT INTO memory_vectors(rowid, embedding) VALUES (?, ?)",
            (row_id, json.dumps(list(vector))),
        )

    def search(
        self,
        vector: Sequence[float],
        *,
        top_k: int,
        exclude_task_id: str,
    ) -> list[LTMMatch]:
        if len(vector) != self.dimension:
            raise ValueError(f"embedding dimension {len(vector)} != {self.dimension}")
        excluded = self._db.execute(
            "SELECT count(*) FROM memories WHERE source_task_id = ?",
            (exclude_task_id,),
        ).fetchone()[0]
        rows = self._db.execute(
            "SELECT m.*, v.distance FROM memory_vectors v "
            "JOIN memories m ON m.row_id = v.rowid "
            "WHERE v.embedding MATCH ? AND v.k = ? ORDER BY v.distance",
            (json.dumps(list(vector)), top_k + excluded),
        ).fetchall()
        return [
            LTMMatch(self._row_to_record(row), float(row["distance"]))
            for row in rows
            if row["source_task_id"] != exclude_task_id
        ][:top_k]

    def get(self, memory_id: str) -> LTMRecord | None:
        row = self._db.execute(
            "SELECT * FROM memories WHERE memory_id = ?", (memory_id,)
        ).fetchone()
        return self._row_to_record(row) if row else None

    def count(self) -> int:
        return int(self._db.execute("SELECT count(*) FROM memories").fetchone()[0])

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> LTMRecord:
        return LTMRecord(
            memory_id=row["memory_id"], scope_id=row["scope_id"],
            source_task_id=row["source_task_id"],
            source_session_id=row["source_session_id"],
            source_event_id=row["source_event_id"],
            source_step_id=row["source_step_id"], memory_type=row["memory_type"],
            origin=row["origin"], content=row["content"], scope=row["scope"],
            metadata=json.loads(row["metadata_json"]),
            embedding_text=row["embedding_text"], created_at=row["created_at"],
        )

    def close(self) -> None:
        self._db.close()
