"""Lightweight, thread-safe Document-Oriented NoSQL Database Engine.

Stores each collection as a JSON document array under `nosql/data/<collection>.json`
and exposes a MongoDB-style query and update API (`find`, `find_one`, `insert_one`,
`insert_many`, `update_one`, `delete_one`, `count_documents`, `distinct`).
"""

from __future__ import annotations

import copy
import json
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data"


def _match_condition(doc_value: Any, condition: Any) -> bool:
    """Evaluate a field value against a scalar or NoSQL operator dictionary."""
    if isinstance(condition, dict):
        for op, expected in condition.items():
            if op == "$in":
                if isinstance(doc_value, list):
                    if not any(item in expected for item in doc_value):
                        return False
                elif doc_value not in expected:
                    return False
            elif op == "$nin":
                if isinstance(doc_value, list):
                    if any(item in expected for item in doc_value):
                        return False
                elif doc_value in expected:
                    return False
            elif op == "$gte":
                if doc_value is None or doc_value < expected:
                    return False
            elif op == "$lte":
                if doc_value is None or doc_value > expected:
                    return False
            elif op == "$gt":
                if doc_value is None or doc_value <= expected:
                    return False
            elif op == "$lt":
                if doc_value is None or doc_value >= expected:
                    return False
            elif op == "$ne":
                if doc_value == expected:
                    return False
            elif op == "$regex":
                flags = re.IGNORECASE if condition.get("$options", "") == "i" else 0
                if isinstance(doc_value, list):
                    if not any(re.search(expected, str(v), flags) for v in doc_value):
                        return False
                elif not re.search(expected, str(doc_value or ""), flags):
                    return False
            elif op == "$options":
                continue
            elif op == "$all":
                if not isinstance(doc_value, list) or not all(x in doc_value for x in expected):
                    return False
            else:
                return False
        return True

    if isinstance(doc_value, list) and not isinstance(condition, list):
        return condition in doc_value
    return doc_value == condition


def _match_query(doc: Dict[str, Any], query: Optional[Dict[str, Any]]) -> bool:
    """Return True if a document satisfies a NoSQL filter query."""
    if not query:
        return True
    for key, condition in query.items():
        if key == "$or":
            if not any(_match_query(doc, sub_q) for sub_q in condition):
                return False
        elif key == "$and":
            if not all(_match_query(doc, sub_q) for sub_q in condition):
                return False
        else:
            # Support dot-notation for nested fields
            value: Any = doc
            for part in key.split("."):
                if isinstance(value, dict) and part in value:
                    value = value[part]
                else:
                    value = None
                    break
            if not _match_condition(value, condition):
                return False
    return True


class NoSQLCollection:
    """Thread-safe JSON-backed NoSQL document collection."""

    def __init__(self, name: str, file_path: Path) -> None:
        self.name = name
        self.file_path = file_path
        self._lock = threading.RLock()
        self._ensure_file()

    def _ensure_file(self) -> None:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.exists():
            self._write_all([])

    def _read_all(self) -> List[Dict[str, Any]]:
        try:
            with self.file_path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
                return data if isinstance(data, list) else []
        except (json.JSONDecodeError, FileNotFoundError):
            return []

    def _write_all(self, docs: List[Dict[str, Any]]) -> None:
        tmp_path = self.file_path.with_suffix(".json.tmp")
        with tmp_path.open("w", encoding="utf-8") as fh:
            json.dump(docs, fh, indent=2, ensure_ascii=False)
        os.replace(tmp_path, self.file_path)

    def find(
        self,
        query: Optional[Dict[str, Any]] = None,
        sort: Optional[List[Tuple[str, int]]] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Return matching documents with optional sorting and limit."""
        with self._lock:
            docs = [copy.deepcopy(d) for d in self._read_all() if _match_query(d, query)]
            if sort:
                for field, direction in reversed(sort):
                    docs.sort(key=lambda d: (d.get(field) is None, d.get(field)), reverse=(direction < 0))
            if limit is not None and limit >= 0:
                docs = docs[:limit]
            return docs

    def find_one(self, query: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """Return the first matching document or None."""
        with self._lock:
            for doc in self._read_all():
                if _match_query(doc, query):
                    return copy.deepcopy(doc)
            return None

    def insert_one(self, document: Dict[str, Any]) -> Dict[str, Any]:
        """Insert a single document, generating `_id` if absent."""
        with self._lock:
            docs = self._read_all()
            doc = copy.deepcopy(document)
            doc.setdefault("_id", uuid.uuid4().hex[:12])
            docs.append(doc)
            self._write_all(docs)
            return copy.deepcopy(doc)

    def insert_many(self, documents: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Insert multiple documents in one atomic write."""
        with self._lock:
            docs = self._read_all()
            inserted: List[Dict[str, Any]] = []
            for item in documents:
                doc = copy.deepcopy(item)
                doc.setdefault("_id", uuid.uuid4().hex[:12])
                docs.append(doc)
                inserted.append(copy.deepcopy(doc))
            self._write_all(docs)
            return inserted

    def update_one(
        self,
        query: Dict[str, Any],
        update: Dict[str, Any],
        upsert: bool = False,
    ) -> bool:
        """Update the first matching document using `$set`, `$inc`, `$push`, `$addToSet`, `$pull`."""
        with self._lock:
            docs = self._read_all()
            for idx, doc in enumerate(docs):
                if _match_query(doc, query):
                    self._apply_update(doc, update)
                    docs[idx] = doc
                    self._write_all(docs)
                    return True

            if upsert:
                new_doc = {k: copy.deepcopy(v) for k, v in query.items() if not k.startswith("$")}
                new_doc.setdefault("_id", uuid.uuid4().hex[:12])
                self._apply_update(new_doc, update)
                docs.append(new_doc)
                self._write_all(docs)
                return True
            return False

    @staticmethod
    def _apply_update(doc: Dict[str, Any], update: Dict[str, Any]) -> None:
        if "$set" in update:
            for k, v in update["$set"].items():
                doc[k] = copy.deepcopy(v)
        if "$inc" in update:
            for k, v in update["$inc"].items():
                doc[k] = (doc.get(k) or 0) + v
        if "$push" in update:
            for k, v in update["$push"].items():
                arr = doc.setdefault(k, [])
                if isinstance(arr, list):
                    arr.append(copy.deepcopy(v))
        if "$addToSet" in update:
            for k, v in update["$addToSet"].items():
                arr = doc.setdefault(k, [])
                if isinstance(arr, list) and v not in arr:
                    arr.append(copy.deepcopy(v))
        if "$pull" in update:
            for k, v in update["$pull"].items():
                arr = doc.get(k)
                if isinstance(arr, list):
                    doc[k] = [item for item in arr if item != v]

    def delete_one(self, query: Dict[str, Any]) -> bool:
        """Delete the first document matching query."""
        with self._lock:
            docs = self._read_all()
            for idx, doc in enumerate(docs):
                if _match_query(doc, query):
                    docs.pop(idx)
                    self._write_all(docs)
                    return True
            return False

    def delete_many(self, query: Optional[Dict[str, Any]] = None) -> int:
        """Delete all documents matching query and return count removed."""
        with self._lock:
            docs = self._read_all()
            if not query:
                removed = len(docs)
                self._write_all([])
                return removed
            remaining = [d for d in docs if not _match_query(d, query)]
            removed = len(docs) - len(remaining)
            if removed:
                self._write_all(remaining)
            return removed

    def count_documents(self, query: Optional[Dict[str, Any]] = None) -> int:
        """Return count of documents matching query."""
        with self._lock:
            if not query:
                return len(self._read_all())
            return sum(1 for d in self._read_all() if _match_query(d, query))

    def distinct(self, field: str, query: Optional[Dict[str, Any]] = None) -> List[Any]:
        """Return sorted unique values for a field (flattening list fields)."""
        values = set()
        for doc in self.find(query):
            val = doc.get(field)
            if isinstance(val, list):
                values.update(val)
            elif val is not None:
                values.add(val)
        return sorted(values)

    def stats(self) -> Dict[str, Any]:
        """Return collection statistics."""
        size_bytes = self.file_path.stat().st_size if self.file_path.exists() else 0
        return {
            "collection": self.name,
            "document_count": self.count_documents(),
            "storage_bytes": size_bytes,
            "path": str(self.file_path),
        }


class NoSQLDatabase:
    """Container managing named NoSQL collections on disk."""

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self.data_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._collections: Dict[str, NoSQLCollection] = {}
        self._lock = threading.RLock()

    def get_collection(self, name: str) -> NoSQLCollection:
        """Return (or create) a named NoSQL collection."""
        with self._lock:
            if name not in self._collections:
                self._collections[name] = NoSQLCollection(name, self.data_dir / f"{name}.json")
            return self._collections[name]

    def __getitem__(self, name: str) -> NoSQLCollection:
        return self.get_collection(name)

    def stats(self) -> Dict[str, Any]:
        """Return database-wide collection stats."""
        collection_names = {p.stem for p in self.data_dir.glob("*.json")} | set(self._collections.keys())
        collections = [self.get_collection(name).stats() for name in sorted(collection_names)]
        return {
            "engine": "CineVault Document NoSQL Store",
            "data_dir": str(self.data_dir),
            "collections": collections,
            "total_documents": sum(c["document_count"] for c in collections),
        }


def get_database(data_dir: Optional[Path] = None) -> NoSQLDatabase:
    """Convenience factory returning the default NoSQL database instance."""
    return NoSQLDatabase(data_dir=data_dir)
