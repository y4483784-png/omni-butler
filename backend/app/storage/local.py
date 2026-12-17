"""Local blob store for the desktop process. No S3 client is imported."""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
from pathlib import Path
from typing import BinaryIO

from app.core.config import settings
from app.core.tmpdir import ephemeral_dir


def local_blob_root() -> Path:
    configured = (settings.local_blob_dir or "").strip() or os.environ.get("LOCAL_BLOB_DIR", "").strip()
    if configured:
        return Path(configured)
    data = os.environ.get("OMNI_DATA_DIR", "").strip() or (settings.omni_data_dir or "").strip()
    if data:
        return Path(data) / "blobs"
    return Path("data") / "blobs"


class LocalBlobStore:
    def __init__(self, root: Path | None = None) -> None:
        self._root = (root if root is not None else local_blob_root()).resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _normalize_key(self, key: str) -> str:
        if not isinstance(key, str) or "\x00" in key:
            raise ValueError(f"invalid object key: {key!r}")
        safe = key.replace("\\", "/")
        if not safe or safe.startswith("/") or ":" in safe:
            raise ValueError(f"invalid object key: {key!r}")
        parts = [part for part in safe.split("/") if part not in ("", ".")]
        if not parts or any(part == ".." for part in parts):
            raise ValueError(f"invalid object key: {key!r}")
        return "/".join(parts)

    def _path(self, key: str) -> tuple[str, Path]:
        norm = self._normalize_key(key)
        path = (self._root / norm).resolve()
        try:
            path.relative_to(self._root)
        except ValueError as exc:
            raise ValueError(f"invalid object key: {key!r}") from exc
        return norm, path

    def put(self, key: str, data: bytes | BinaryIO) -> str:
        norm, path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        body = data if isinstance(data, (bytes, bytearray)) else data.read()
        if path.exists():
            path.chmod(stat.S_IMODE(path.stat().st_mode) | 0o200)
        path.write_bytes(bytes(body))
        return norm

    def exists(self, key: str) -> bool:
        _norm, path = self._path(key)
        return path.is_file()

    def delete(self, key: str) -> None:
        _norm, path = self._path(key)
        if not path.exists():
            return
        path.chmod(stat.S_IMODE(path.stat().st_mode) | 0o200)
        path.unlink()

    def materialize(self, key: str) -> Path:
        """Return the stored file itself, made read-only.

        Callers must not write this path. ``release_materialized`` does not
        delete it.
        """
        _norm, path = self._path(key)
        if not path.is_file():
            raise FileNotFoundError("上传文件丢失")
        path.chmod(stat.S_IMODE(path.stat().st_mode) & ~0o222)
        return path

    def release_materialized(self, path: Path, key: str) -> None:
        """No-op. Releasing a local blob must not delete the user's file."""
        return None

    def materialize_copy(self, key: str) -> Path:
        """Copy the blob to a temp file a parser may rewrite or delete."""
        source = self.materialize(key)
        suffix = source.suffix[:16]
        tmp_root = ephemeral_dir()
        fd, temp_name = tempfile.mkstemp(
            prefix="omni-blob-",
            suffix=suffix,
            dir=str(tmp_root) if tmp_root is not None else None,
        )
        os.close(fd)
        dest = Path(temp_name)
        shutil.copyfile(source, dest)
        dest.chmod(stat.S_IMODE(dest.stat().st_mode) | 0o200)
        return dest
