"""Media storage behind a minimal S3-shaped protocol.

LocalStorage (v1) writes under settings.media_dir. An S3/GCS backend later
implements the same four methods and swaps in with zero call-site changes
(same pattern as QueueBackend).
"""

from pathlib import Path
from typing import Protocol

from core.config import get_settings


class Storage(Protocol):
    def save(self, key: str, data: bytes) -> str:
        """Store bytes under key; returns the storage path/URI."""
        ...

    def load(self, key: str) -> bytes: ...

    def exists(self, key: str) -> bool: ...

    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, base_dir: str | None = None) -> None:
        self._base = Path(base_dir or get_settings().media_dir)

    def _path(self, key: str) -> Path:
        path = (self._base / key).resolve()
        base = self._base.resolve()
        if not path.is_relative_to(base):  # key traversal guard
            raise ValueError(f"storage key escapes base dir: {key!r}")
        return path

    def save(self, key: str, data: bytes) -> str:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return str(path)

    def load(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete(self, key: str) -> None:
        path = self._path(key)
        if path.is_file():
            path.unlink()
