from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

def _resource_root() -> Path:
    import os

    resource = os.environ.get("OMNI_RESOURCE_DIR", "").strip()
    if resource:
        return Path(resource)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parents[1]


_ROOT = _resource_root()
_VENDOR = _ROOT / "packages" / "hermes_basic_tools" / "vendor"
_SHIMS = _ROOT / "packages" / "hermes_basic_tools" / "shims"
for _path in (str(_SHIMS), str(_VENDOR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from utils.files import atomic_json_write

LOST_RESULT = "该操作在桌面进程崩溃前可能已经执行完成但输出已丢失。请先用只读工具检查现状，再决定下一步。"


def _dir(state_dir: Path, name: str) -> Path:
    path = Path(state_dir) / name
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    return path


def _read(path: Path) -> dict[str, Any]:
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def begin_inflight(state_dir: Path, record: dict[str, Any]) -> Path:
    request_id = str(record["request_id"])
    path = _dir(state_dir, "inflight") / f"{request_id}.json"
    atomic_json_write(path, record, mode=0o600)
    return path


def store_pending(state_dir: Path, request_id: str, tool_result: str, record: dict[str, Any] | None = None) -> Path:
    body = dict(record or {})
    body["request_id"] = request_id
    body["tool_result"] = tool_result
    path = _dir(state_dir, "pending-results") / f"{request_id}.json"
    atomic_json_write(path, body, mode=0o600)
    inflight = Path(state_dir) / "inflight" / f"{request_id}.json"
    if inflight.exists():
        inflight.unlink()
    return path


def ack(state_dir: Path, request_id: str) -> None:
    path = Path(state_dir) / "pending-results" / f"{request_id}.json"
    if path.exists():
        path.unlink()


def recover(state_dir: Path) -> dict[str, list[dict[str, Any]]]:
    pending_dir = _dir(state_dir, "pending-results")
    inflight_dir = _dir(state_dir, "inflight")
    resend = [_read(path) for path in sorted(pending_dir.glob("*.json"))]
    redo: list[dict[str, Any]] = []
    for path in sorted(inflight_dir.glob("*.json")):
        record = _read(path)
        request_id = str(record.get("request_id") or path.stem)
        if (pending_dir / f"{request_id}.json").exists():
            continue
        mutating = bool(record.get("mutating"))
        retried = bool(record.get("retried"))
        if not mutating and not retried:
            record["retried"] = True
            atomic_json_write(path, record, mode=0o600)
            redo.append(record)
            continue
        lost = dict(record)
        lost["request_id"] = request_id
        lost["tool_result"] = LOST_RESULT
        store_pending(state_dir, request_id, LOST_RESULT, lost)
        resend.append(lost)
    return {"resend": resend, "redo": redo}
