"""Resident desktop worker. This slice runs the read-only pickup thread."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from desktop import path_guard
from desktop.file_state_disk import load as load_file_state
from desktop.file_state_disk import save as save_file_state
from desktop.result_outbox import ack, begin_inflight, recover, store_pending

_READONLY = frozenset({"read_file", "search_files"})
_POLL_SECONDS = 2.0


def configure_stdio() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            continue


def enrolled_device_id() -> int:
    raw = os.environ.get("DESKTOP_DEVICE_ID", "").strip()
    if not raw.isdigit():
        raise RuntimeError("DESKTOP_DEVICE_ID")
    return int(raw)


def state_dir() -> Path:
    from hermes_constants import get_hermes_home

    return Path(get_hermes_home())


def allow_roots() -> list[str]:
    raw = os.environ.get("OMNI_PATH_ALLOWLIST", "")
    if not raw.strip():
        return []
    return [part for part in raw.split(os.pathsep) if part.strip()]


def workdir() -> str:
    return os.environ.get("OMNI_WORKDIR") or os.getcwd()


class UrllibTransport:
    def __init__(self, base: str, token: str, cookie: str) -> None:
        self.base = base.rstrip("/")
        self.token = token
        self.cookie = cookie

    def post(self, path: str, body: dict) -> dict:
        data = json.dumps(body).encode("utf-8")
        headers = {
            "X-Omni-Package": self.token,
            "Content-Type": "application/json",
        }
        if self.cookie:
            headers["Cookie"] = self.cookie
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=30) as response:
            parsed = json.loads(response.read().decode("utf-8"))
        if not isinstance(parsed, dict):
            raise RuntimeError("desktop work response")
        return parsed


def _scrub(text: str, tool_name: str, tool_use_id: str) -> str:
    from agent.redact import redact_sensitive_text
    from tools.results import maybe_persist_tool_result

    cleaned = redact_sensitive_text(text, force=True, file_read=True)
    return maybe_persist_tool_result(cleaned, tool_name, tool_use_id or "read")


def _run(action: str, arguments: dict, task_id: str) -> str:
    from tools.file_tools import read_file_tool, search_tool

    if action == "read_file":
        kwargs: dict = {"path": str(arguments.get("path") or ""), "task_id": task_id}
        if "offset" in arguments:
            kwargs["offset"] = arguments["offset"]
        if "limit" in arguments:
            kwargs["limit"] = arguments["limit"]
        return read_file_tool(**kwargs)
    kwargs = {"task_id": task_id, "path": str(arguments.get("path") or ".")}
    if "pattern" in arguments:
        kwargs["pattern"] = arguments["pattern"]
    else:
        kwargs["pattern"] = ""
    for name in ("target", "file_glob", "limit", "offset", "output_mode", "context", "order"):
        if name in arguments:
            kwargs[name] = arguments[name]
    return search_tool(**kwargs)


def _deliver(transport, directory: Path, request_id: str, tool_result: str) -> None:
    transport.post(
        "/api/desktop/work/finish",
        {
            "device_id": enrolled_device_id(),
            "request_id": request_id,
            "tool_result": tool_result,
        },
    )
    ack(directory, request_id)


def execute_claimed(claim: dict, *, directory: Path, transport, retried: bool = False) -> str:
    """Run one claimed read. The inflight file is written before the tool runs."""
    enrolled = enrolled_device_id()
    presented = claim.get("device_id")
    if type(presented) is not int or presented != enrolled:
        raise RuntimeError("device mismatch")
    action = str(claim.get("action") or "")
    arguments = claim.get("arguments") if isinstance(claim.get("arguments"), dict) else {}
    request_id = str(claim["request_id"])
    task_id = str(claim.get("task_run_id") or "default")
    record = {
        "request_id": request_id,
        "channel": "work",
        "action": action,
        "arguments": arguments,
        "task_run_id": claim.get("task_run_id"),
        "tool_call_id": claim.get("tool_call_id"),
        "device_id": enrolled,
        "mutating": False,
        "started_at": time.time(),
    }
    if retried:
        record["retried"] = True
    begin_inflight(directory, record)
    denial = path_guard.refusal(action, arguments, allow_roots(), workdir())
    if denial is not None:
        result = json.dumps({"error": denial}, ensure_ascii=False)
    elif action not in _READONLY:
        result = json.dumps({"error": "当前无法执行。"}, ensure_ascii=False)
    else:
        load_file_state(directory, task_id)
        try:
            result = _run(action, arguments, task_id)
        except Exception as exc:
            result = json.dumps({"error": str(exc)}, ensure_ascii=False)
        save_file_state(directory, task_id)
    result = _scrub(result, action, str(claim.get("tool_call_id") or request_id))
    store_pending(directory, request_id, result, record)
    _deliver(transport, directory, request_id, result)
    return result


def _ids(directory: Path, name: str) -> list[str]:
    folder = directory / name
    if not folder.is_dir():
        return []
    return sorted(path.stem for path in folder.glob("*.json"))


def recover_local(transport, directory: Path) -> None:
    transport.post(
        "/api/desktop/work/reconcile",
        {
            "device_id": enrolled_device_id(),
            "inflight_ids": _ids(directory, "inflight"),
            "pending_ids": _ids(directory, "pending-results"),
        },
    )
    recovered = recover(directory)
    for record in recovered["resend"]:
        request_id = str(record.get("request_id") or "")
        if not request_id:
            continue
        _deliver(transport, directory, request_id, str(record.get("tool_result") or ""))
    for record in recovered["redo"]:
        claim = dict(record)
        claim["device_id"] = enrolled_device_id()
        execute_claimed(claim, directory=directory, transport=transport, retried=True)


def pickup_once(transport, directory: Path) -> bool:
    claimed = transport.post("/api/desktop/work/claim", {"device_id": enrolled_device_id()})
    if claimed.get("kind") != "claimed":
        return False
    execute_claimed(claimed, directory=directory, transport=transport)
    return True


def pickup_loop(transport, directory: Path, stop: threading.Event) -> None:
    try:
        recover_local(transport, directory)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise SystemExit(0) from exc
    except Exception:
        pass
    while not stop.is_set():
        try:
            worked = pickup_once(transport, directory)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise SystemExit(0) from exc
            worked = False
        except Exception:
            worked = False
        if not worked:
            stop.wait(_POLL_SECONDS)


def main() -> None:
    configure_stdio()
    base = os.environ.get("DESKTOP_API_URL", "").strip()
    token = os.environ.get("DESKTOP_PACKAGE_TOKEN", "").strip()
    if not base or not token:
        raise SystemExit("DESKTOP_API_URL")
    transport = UrllibTransport(base, token, os.environ.get("DESKTOP_COOKIE", ""))
    pickup_loop(transport, state_dir(), threading.Event())


if __name__ == "__main__":
    main()
