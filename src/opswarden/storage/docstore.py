"""Durable document store with two interchangeable backends.

Everything that must outlive a process — LangGraph checkpoints (so a paused
human-approval survives a restart/redeploy), long-term incident memory,
approval records, rate-limit counters and the audit log — goes through this
interface. Nothing durable is kept in process memory.

* SQLiteDocStore    – local / Docker deployment, file on a mounted volume.
* FirestoreDocStore – Cloud Run deployment; Cloud Run's filesystem is
  ephemeral, so Firestore is the system of record there.

Collections are '/'-separated paths ("threads/abc/checkpoints"), which map
1:1 onto Firestore sub-collections. Queries are restricted to ordering by
document id so that Firestore needs no composite indexes.
"""
from __future__ import annotations

import base64
import json
import sqlite3
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Iterator

_BYTES_TAG = "b64bytes_v1"  # Firestore reserves __names__


def _encode(v: Any) -> Any:
    if isinstance(v, (bytes, bytearray)):
        return {_BYTES_TAG: base64.b64encode(bytes(v)).decode()}
    if isinstance(v, dict):
        return {k: _encode(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_encode(x) for x in v]
    return v


def _decode(v: Any) -> Any:
    if isinstance(v, dict):
        if set(v) == {_BYTES_TAG}:
            return base64.b64decode(v[_BYTES_TAG])
        return {k: _decode(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_decode(x) for x in v]
    return v


class DocStore(ABC):
    """Minimal document-store contract shared by both backends."""

    @abstractmethod
    def get(self, collection: str, doc_id: str) -> dict[str, Any] | None: ...

    @abstractmethod
    def set(self, collection: str, doc_id: str, doc: dict[str, Any]) -> None: ...

    @abstractmethod
    def delete(self, collection: str, doc_id: str) -> None: ...

    @abstractmethod
    def list(self, collection: str, *, descending: bool = False, limit: int | None = None,
             start_before: str | None = None) -> Iterator[tuple[str, dict[str, Any]]]: ...

    def delete_collection(self, collection: str) -> None:
        for doc_id, _ in list(self.list(collection)):
            self.delete(collection, doc_id)

    def update(self, collection: str, doc_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        doc = self.get(collection, doc_id) or {}
        doc.update(patch)
        self.set(collection, doc_id, doc)
        return doc


class SQLiteDocStore(DocStore):
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=FULL")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS docs (collection TEXT NOT NULL, id TEXT NOT NULL, body TEXT NOT NULL,"
            " PRIMARY KEY (collection, id))"
        )
        self._lock = threading.RLock()

    def get(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT body FROM docs WHERE collection=? AND id=?",
                                     (collection, doc_id)).fetchone()
        return _decode(json.loads(row[0])) if row else None

    def set(self, collection: str, doc_id: str, doc: dict[str, Any]) -> None:
        body = json.dumps(_encode(doc), default=str)
        with self._lock:
            self._conn.execute("INSERT OR REPLACE INTO docs (collection, id, body) VALUES (?,?,?)",
                               (collection, doc_id, body))

    def delete(self, collection: str, doc_id: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM docs WHERE collection=? AND id=?", (collection, doc_id))

    def list(self, collection: str, *, descending: bool = False, limit: int | None = None,
             start_before: str | None = None) -> Iterator[tuple[str, dict[str, Any]]]:
        q = "SELECT id, body FROM docs WHERE collection=?"
        args: list[Any] = [collection]
        if start_before is not None:
            q += " AND id < ?" if descending else " AND id > ?"
            args.append(start_before)
        q += f" ORDER BY id {'DESC' if descending else 'ASC'}"
        if limit:
            q += " LIMIT ?"
            args.append(limit)
        with self._lock:
            rows = self._conn.execute(q, args).fetchall()
        for doc_id, body in rows:
            yield doc_id, _decode(json.loads(body))


class FirestoreDocStore(DocStore):
    def __init__(self, project: str | None, database: str = "(default)", prefix: str = "ow"):
        from google.cloud import firestore  # imported lazily: not needed for local runs

        self._fs = firestore
        self._db = firestore.Client(project=project, database=database)
        self._prefix = prefix

    def _col(self, collection: str):
        parts = collection.split("/")
        parts[0] = f"{self._prefix}_{parts[0]}"
        ref = self._db.collection(parts[0])
        for i in range(1, len(parts), 2):
            ref = ref.document(parts[i]).collection(parts[i + 1])
        return ref

    def get(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        snap = self._col(collection).document(doc_id).get()
        return _decode(snap.to_dict()) if snap.exists else None

    def set(self, collection: str, doc_id: str, doc: dict[str, Any]) -> None:
        # Firestore stores bytes natively, but we keep the same encoding as
        # SQLite so documents are portable between backends.
        self._col(collection).document(doc_id).set(json.loads(json.dumps(_encode(doc), default=str)))

    def delete(self, collection: str, doc_id: str) -> None:
        self._col(collection).document(doc_id).delete()

    def list(self, collection: str, *, descending: bool = False, limit: int | None = None,
             start_before: str | None = None) -> Iterator[tuple[str, dict[str, Any]]]:
        # Only ascending __name__ ordering is index-free in Firestore; descending
        # listings (small collections: incidents, approvals, memory) are
        # reversed client-side instead of requiring composite indexes.
        col = self._col(collection)
        q = col.order_by("__name__")
        if start_before is not None:
            ref = {"__name__": col.document(start_before)}
            q = q.end_before(ref) if descending else q.start_after(ref)
        if limit and not descending:
            q = q.limit(limit)
        snaps = list(q.stream())
        if descending:
            snaps = snaps[::-1][:limit] if limit else snaps[::-1]
        for snap in snaps:
            yield snap.id, _decode(snap.to_dict())


_store: DocStore | None = None
_store_lock = threading.Lock()


def get_store() -> DocStore:
    global _store
    with _store_lock:
        if _store is None:
            from opswarden.config import get_settings

            s = get_settings()
            if s.store_backend == "firestore":
                _store = FirestoreDocStore(s.gcp_project, s.firestore_database, s.collection_prefix)
            else:
                _store = SQLiteDocStore(s.sqlite_path)
        return _store


def set_store(store: DocStore | None) -> None:
    """Used by tests and the eval harness to inject an isolated store."""
    global _store
    _store = store
