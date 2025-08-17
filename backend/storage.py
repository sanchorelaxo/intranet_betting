from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

from filelock import FileLock


DATA_DIR = Path(__file__).resolve().parent / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


class JSONStore:
    """Lightweight JSON file store with file-level locking."""

    def __init__(self, filename: str, default: Optional[Dict[str, Any]] = None):
        self.path = DATA_DIR / filename
        self.lock_path = self.path.with_suffix(self.path.suffix + ".lock")
        self.default = default if default is not None else {}
        # Ensure file exists
        if not self.path.exists():
            self._write(self.default)

    def _read(self) -> Dict[str, Any]:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError:
            # Corrupted or empty file -> reset to default
            return dict(self.default)

    def _write(self, data: Dict[str, Any]) -> None:
        tmp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, self.path)

    def read(self) -> Dict[str, Any]:
        with FileLock(str(self.lock_path)):
            return self._read()

    def write(self, data: Dict[str, Any]) -> None:
        with FileLock(str(self.lock_path)):
            self._write(data)

    def update(self, updater) -> Dict[str, Any]:
        """Atomic read-modify-write. updater receives and returns dict."""
        with FileLock(str(self.lock_path)):
            data = self._read()
            new_data = updater(data)
            self._write(new_data)
            return new_data


# Stores
users_store = JSONStore("users.json", default={"users": []})
markets_store = JSONStore("markets.json", default={"markets": []})
sessions_store = JSONStore("sessions.json", default={"sessions": {}})
seq_store = JSONStore("seq.json", default={"market_id": 0})


def next_market_id() -> int:
    updated = seq_store.update(lambda d: {**d, "market_id": d.get("market_id", 0) + 1})
    return updated["market_id"]
