"""Persist one task's read stamps across a desktop-worker restart."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from desktop.path_guard import windows_key


def _safe(task_id: str) -> str:
    text = str(task_id)
    if text and all(ch.isalnum() or ch in "-_" for ch in text):
        return text
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _encode_key(key: Any) -> str:
    if isinstance(key, str):
        return "s:" + key
    return "j:" + json.dumps(_encode(key), ensure_ascii=False, sort_keys=True)


def _encode(value: Any) -> Any:
    if isinstance(value, dict):
        return {_encode_key(key): _encode(item) for key, item in value.items()}
    if isinstance(value, set):
        return {"__set__": [_encode(item) for item in sorted(value, key=repr)]}
    if isinstance(value, tuple):
        return {"__tuple__": [_encode(item) for item in value]}
    if isinstance(value, bytes):
        return {"__bytes__": value.hex()}
    if isinstance(value, list):
        return [_encode(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _decode_key(text: str) -> Any:
    if text.startswith("s:"):
        return text[2:]
    if text.startswith("j:"):
        return _decode(json.loads(text[2:]))
    return text


def _decode(value: Any) -> Any:
    if isinstance(value, dict):
        if set(value) == {"__set__"}:
            return {_decode(item) for item in value["__set__"]}
        if set(value) == {"__tuple__"}:
            return tuple(_decode(item) for item in value["__tuple__"])
        if set(value) == {"__bytes__"}:
            return bytes.fromhex(str(value["__bytes__"]))
        return {_decode_key(str(key)): _decode(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_decode(item) for item in value]
    return value


def _path(state_dir: Path, task_id: str) -> Path:
    return Path(state_dir) / "file-state" / f"{_safe(task_id)}.json"


def _fold_file_state(payload: dict) -> dict:
    """Fold Windows-shaped read and writer keys. POSIX keys stay as stored."""
    folded = dict(payload)
    for name in ("reads", "writers"):
        table = payload.get(name)
        if not isinstance(table, dict):
            continue
        folded[name] = {windows_key(str(key)): value for key, value in table.items()}
    return folded


def save(state_dir: Path, task_id: str) -> None:
    from tools.file_state import export_task
    from tools.file_tools_read_tracking import export_tracker
    from utils.files import atomic_json_write

    directory = Path(state_dir) / "file-state"
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    payload = {
        "file_state": _fold_file_state(export_task(task_id)),
        "tracker": _encode(export_tracker(task_id)),
    }
    atomic_json_write(_path(state_dir, task_id), payload, mode=0o600)


def load(state_dir: Path, task_id: str) -> None:
    path = _path(state_dir, task_id)
    if not path.exists():
        return
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if not isinstance(payload, dict):
        return
    from tools.file_state import import_task
    from tools.file_tools_read_tracking import import_tracker

    raw_state = payload.get("file_state")
    import_task(task_id, _fold_file_state(raw_state) if isinstance(raw_state, dict) else {})
    tracker = payload.get("tracker")
    import_tracker(task_id, _decode(tracker) if isinstance(tracker, dict) else {})
