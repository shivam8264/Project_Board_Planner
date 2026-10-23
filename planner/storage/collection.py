"""
A single JSON-file backed collection of records with in-memory secondary indexes.

* The file is loaded once and cached in memory; it is re-read only when its
  modification signature changes (another process wrote to it).
* Secondary indexes (e.g. ``name -> ids``, ``team_id -> board ids``) make
  uniqueness checks and lookups O(1) instead of scanning every record.
* Writes are atomic: data goes to a temp file which then replaces the original
  via ``os.replace`` so a crash can never leave a half written file behind.
"""

import copy
import json
import os
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Set

IndexFn = Callable[[dict], Iterable[str]]

FORMAT_VERSION = 1


class Collection:
    def __init__(self, name: str, path: Path, indexes: Optional[Dict[str, IndexFn]] = None):
        self.name = name
        self.path = Path(path)
        self._index_fns: Dict[str, IndexFn] = indexes or {}
        self._records: Dict[str, dict] = {}
        self._indexes: Dict[str, Dict[str, Set[str]]] = {}
        self._signature = object()  # forces the first load
        self.dirty = False

    # ------------------------------------------------------------------ persistence
    def _file_signature(self):
        try:
            stat = self.path.stat()
            return stat.st_mtime_ns, stat.st_size
        except FileNotFoundError:
            return None

    def refresh(self) -> None:
        """Reload from disk if the file changed since we last read/wrote it."""
        signature = self._file_signature()
        if signature != self._signature:
            self._load(signature)

    def discard_changes(self) -> None:
        """Drop un-flushed in-memory changes (used to roll back a failed transaction)."""
        if self.dirty:
            self._load(self._file_signature())

    def _load(self, signature) -> None:
        records: Dict[str, dict] = {}
        if signature is not None:
            with self.path.open("r", encoding="utf-8") as handle:
                content = handle.read().strip()
            if content:
                data = json.loads(content)
                records = data.get("records", {}) if isinstance(data, dict) else {}
        self._records = records
        self._rebuild_indexes()
        self._signature = signature
        self.dirty = False

    def flush(self) -> None:
        if not self.dirty:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"collection": self.name, "version": FORMAT_VERSION, "records": self._records}
        fd, tmp_path = tempfile.mkstemp(prefix=f".{self.name}.", suffix=".tmp", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, self.path)
        except BaseException:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise
        self._signature = self._file_signature()
        self.dirty = False

    # ------------------------------------------------------------------ indexes
    def _rebuild_indexes(self) -> None:
        self._indexes = {name: defaultdict(set) for name in self._index_fns}
        for record in self._records.values():
            self._index(record)

    def _index(self, record: dict) -> None:
        for name, fn in self._index_fns.items():
            for key in fn(record):
                self._indexes[name][key].add(record["id"])

    def _unindex(self, record: dict) -> None:
        for name, fn in self._index_fns.items():
            for key in fn(record):
                bucket = self._indexes[name].get(key)
                if bucket is not None:
                    bucket.discard(record["id"])
                    if not bucket:
                        del self._indexes[name][key]

    # ------------------------------------------------------------------ queries
    def __contains__(self, record_id: str) -> bool:
        return record_id in self._records

    def __len__(self) -> int:
        return len(self._records)

    def get(self, record_id: str) -> Optional[dict]:
        record = self._records.get(record_id)
        return copy.deepcopy(record) if record is not None else None

    def all(self) -> List[dict]:
        return [copy.deepcopy(r) for r in self._records.values()]

    def ids_by(self, index: str, key: str) -> Set[str]:
        return set(self._indexes[index].get(key, ()))

    def find(self, index: str, key: str) -> List[dict]:
        return [copy.deepcopy(self._records[i]) for i in self._indexes[index].get(key, ())]

    def first(self, index: str, key: str) -> Optional[dict]:
        ids = self._indexes[index].get(key)
        return copy.deepcopy(self._records[next(iter(ids))]) if ids else None

    # ------------------------------------------------------------------ mutations
    def put(self, record: dict) -> None:
        existing = self._records.get(record["id"])
        if existing is not None:
            self._unindex(existing)
        stored = copy.deepcopy(record)
        self._records[stored["id"]] = stored
        self._index(stored)
        self.dirty = True

    def delete(self, record_id: str) -> None:
        existing = self._records.pop(record_id, None)
        if existing is not None:
            self._unindex(existing)
            self.dirty = True
